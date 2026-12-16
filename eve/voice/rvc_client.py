"""RVC 작업자 프로세스 관리 (사전 로딩·재시작·시간 초과·상태 표시)."""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import numpy as np

from ..paths import models_dir, voices_dir

log = logging.getLogger("eve.rvc")


def worker_cmd() -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, "--rvc-worker"]
    return [sys.executable, "-m", "eve.voice.rvc_worker"]


def resolve_model(name: str) -> Path | None:
    if not name:
        # 사용자 음성 폴더에 모델이 하나라도 있으면 자동 사용
        c = sorted(voices_dir().glob("*.pth"))
        return c[0] if c else None
    p = Path(name)
    if not p.is_absolute():
        p = voices_dir() / name
    return p if p.exists() else None


def resolve_index(model: Path | None, name: str) -> Path | None:
    if name:
        p = Path(name)
        p = p if p.is_absolute() else voices_dir() / name
        return p if p.exists() else None
    if model:
        c = sorted(model.parent.glob(model.stem + "*.index")) or sorted(model.parent.glob("*.index"))
        return c[0] if c else None
    return None


def gpu_candidate() -> bool:
    """자동 모드에서 GPU 를 시도할 만한지: Windows + 전용 GPU(NVIDIA·AMD, VRAM 2GB 이상)"""
    if not sys.platform.startswith("win"):
        return False            # Ubuntu 배포판은 CPU 전용 PyTorch (GPU 변환 미지원)
    try:
        from ..ai import hardware
        hw = hardware.detect()
        if hw.get("nvidia"):
            return True
        return any(g.get("vendor") == "AMD" and (g.get("vram_total_gb") or 0) >= 2 for g in hw.get("gpus", []))
    except Exception:  # noqa: BLE001
        return False


def fast_mode(settings) -> bool:
    """빠른 모드(길이 구간 예열, 메모리 약 +1.5GB) 여부. auto: RAM 15GB 이상이면 빠른 모드"""
    m = (settings.get("voice") or {}).get("rvc_speed_mode", "auto")
    if m in ("fast", "lowmem"):
        return m == "fast"
    try:
        import psutil
        return psutil.virtual_memory().total / 2**30 >= 15
    except Exception:  # noqa: BLE001
        return False


def rvc_threads(settings, gpu: bool) -> int:
    """음색 변환 CPU 스레드. 내장 AI 가 켜져 있으면 코어를 나눠 씀 (동시에 돌 때 서로 느려지지 않게)"""
    n = os.cpu_count() or 2
    if gpu:
        return max(1, min(4, n // 4))
    if (settings.get("ai") or {}).get("local_enabled", True):
        return max(2, round(n * 0.4))
    return n


class PriorityLock:
    """변환 순서: 경고(0) → 대화 답변(1) → 능동 안내(2) → 사전 생성(3)"""
    def __init__(self):
        import heapq
        import itertools
        self._h, self._heapq, self._seq = [], heapq, itertools.count()
        self._cv = threading.Condition()
        self._busy = False

    def acquire(self, prio: int):
        with self._cv:
            ticket = (prio, next(self._seq))
            self._heapq.heappush(self._h, ticket)
            while self._busy or self._h[0] != ticket:
                self._cv.wait()
            self._heapq.heappop(self._h)
            self._busy = True

    def release(self):
        with self._cv:
            self._busy = False
            self._cv.notify_all()

    def waiting(self) -> int:
        return len(self._h)


class RVCClient:
    def __init__(self, settings):
        self.settings = settings
        self.proc: subprocess.Popen | None = None
        self.lock = threading.Lock()
        self.state = "off"           # off | loading | ready | error
        self.detail = "사용 안 함"
        self.info: dict = {}
        self.last_ms = None
        self.model: Path | None = None
        self.index: Path | None = None
        self.plock = PriorityLock()
        self.rtf = None              # 최근 변환 속도 (변환 시간 / 음성 길이)
        self._threads = 0
        self._fast = True
        self.warm = {"done": 0, "total": 0}

    def status(self) -> dict:
        return {"state": self.state, "detail": self.detail, "model": self.model.name if self.model else None,
                "index": self.index.name if self.index else None, "last_ms": self.last_ms,
                "rtf": round(self.rtf, 2) if self.rtf else None, "warm": self.warm, **self.info}

    @property
    def ready(self) -> bool:
        return self.state == "ready"

    def check_prereq(self) -> str | None:
        v = self.settings.get("voice")
        if not v.get("rvc_enabled"):
            return "사용 안 함 (설정에서 켜기)"
        self.model = resolve_model(v.get("rvc_model") or "")
        self.index = resolve_index(self.model, v.get("rvc_index") or "")
        if not self.model:
            return f"음성 모델(.pth) 없음 — 설정 > 음성 > 음성 모델 추가 (보관 위치: {voices_dir()})"
        base = models_dir() / "rvcbase"
        if not (base / "rmvpe.pt").exists() or not (base / "hubert_base" / "pytorch_model.bin").exists():
            return f"RVC 기본 모델(hubert_base, rmvpe) 없음: {base}"
        return None

    def start(self):
        """백그라운드에서 작업자를 띄우고 모델을 미리 올림."""
        threading.Thread(target=self._start, name="eve-rvc-start", daemon=True).start()

    def _start(self):
        with self.lock:
            self._kill()
            err = self.check_prereq()
            if err:
                self.state, self.detail = ("off" if "사용 안 함" in err else "error"), err
                return
            self.state, self.detail = "loading", f"모델 불러오는 중: {self.model.name}"
            try:
                proc = self.settings.get("voice", "processing") or "auto"
                want_gpu = proc == "gpu" or (proc == "auto" and gpu_candidate())
                r = self._spawn_and_load(gpu=want_gpu)
                dv = r.get("device", "")
                gpu = "cuda" in dv or "DirectML" in dv
                note = ""
                # 자동 모드에서 GPU 가 오히려 느리거나(내장 그래픽 등) 실패하면 CPU 로 다시
                if proc == "auto" and gpu and (r.get("rtf") or 9) > 0.9:
                    note = f" (GPU 변환이 느려서 CPU 사용 · GPU 속도 ×{r.get('rtf')})"
                    r = self._spawn_and_load(gpu=False)
                    dv, gpu = r.get("device", ""), False
                self.rtf = r.get("rtf")
                self.info = {"version": r.get("version"), "sr": r.get("sr"),
                             "device": ("GPU · " + dv.replace("cuda:0", "").strip()) if gpu else "CPU",
                             "load_ms": r.get("ms"), "bench_rtf": r.get("rtf"), "threads": self._threads}
                self.state = "ready"
                self.detail = f"{self.model.name} · RVC {r.get('version')} · {self.info['device']}{note}"
                self.warm = {"done": 0, "total": 0}
                self.info["mode"] = "빠른 모드" if self._fast else "메모리 절약 모드"
                if self._fast:
                    threading.Thread(target=self._warm_buckets, daemon=True, name="eve-rvc-warm").start()
                if proc == "gpu" and not gpu:
                    self.detail += " (GPU 요청했으나 사용 가능한 GPU 없음 → CPU)"
            except Exception as e:  # noqa: BLE001
                self.state, self.detail = "error", f"음색 변환 준비 실패: {e}"
                log.warning(self.detail)
                self._kill()

    def _warm_buckets(self):
        """0.5~8초 길이 구간을 짧은 것부터 미리 데움 (가장 낮은 우선순위 — 실제 말하기가 언제나 먼저)"""
        secs = [x / 2 for x in range(1, 11)]      # 0.5~5초 (긴 문장은 말하기 전에 약 4초 이하로 나눔)
        proc = self.proc
        self.warm = {"done": 0, "total": len(secs)}
        for sec in secs:
            if self.proc is not proc or not self.ready:
                return
            self.plock.acquire(4)
            try:
                with self.lock:
                    if self.proc is not proc or not self.ready:
                        return
                    self._send({"op": "warm", "secs": sec})
                    self._read(120)
                self.warm["done"] += 1
            except Exception as e:  # noqa: BLE001
                log.debug("RVC 예열 중단: %s", e)
                return
            finally:
                self.plock.release()

    def _spawn_and_load(self, gpu: bool) -> dict:
        self._kill()
        env = dict(os.environ, PYTHONIOENCODING="utf-8", EVE_MODELS=str(models_dir()), MALLOC_ARENA_MAX="2")
        if gpu:
            env["EVE_ALLOW_DML"] = "1"      # Windows: DirectML (NVIDIA·AMD·Intel 공용)
        else:
            env["CUDA_VISIBLE_DEVICES"] = ""
        self.proc = subprocess.Popen(worker_cmd(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, text=True, encoding="utf-8", env=env,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        hello = self._read(60)
        if not hello.get("ok"):
            raise RuntimeError(hello.get("error", "작업자 시작 실패"))
        self._threads = rvc_threads(self.settings, gpu)
        self._fast = fast_mode(self.settings) or gpu
        self._send({"op": "load", "model": str(self.model), "index": str(self.index or ""),
                    "device": "auto" if gpu else "cpu", "threads": self._threads,
                    "pad_s": float(self.settings.get("voice", "rvc_pad_s") or 0.3), "mkldnn": self._fast})
        r = self._read(300)
        if not r.get("ok"):
            if gpu:
                log.warning("GPU 음색 변환 준비 실패 → CPU: %s", r.get("error"))
                return self._spawn_and_load(gpu=False)
            raise RuntimeError(r.get("error", "모델 로드 실패"))
        return r

    def _send(self, o):
        self.proc.stdin.write(json.dumps(o, ensure_ascii=True) + "\n")   # ASCII 로만 전송 → 한글 경로 안전
        self.proc.stdin.flush()

    def _read(self, timeout: float) -> dict:
        res: dict = {}

        def rd():
            while True:
                line = self.proc.stdout.readline()
                if not line:
                    res.update({"ok": False, "error": "작업자 종료됨"})
                    return
                if line.strip().startswith("{"):
                    try:
                        res.update(json.loads(line))
                        return
                    except ValueError:
                        pass
        t = threading.Thread(target=rd, daemon=True)
        t.start()
        t.join(timeout)
        if t.is_alive():
            raise TimeoutError(f"RVC 작업자 응답 없음 ({timeout:.0f}초)")
        return res

    def convert(self, pcm: np.ndarray, sr: int, timeout: float = 90, prio: int = 1):
        if not self.ready:
            raise RuntimeError(self.detail)
        self.plock.acquire(prio)
        try:
            return self._convert_locked(pcm, sr, timeout)
        finally:
            self.plock.release()

    def _convert_locked(self, pcm, sr, timeout):
        import soundfile as sf
        v = self.settings.get("voice")
        with self.lock, tempfile.TemporaryDirectory() as d:
            if not self.ready:
                raise RuntimeError(self.detail)
            src, dst = Path(d) / "in.wav", Path(d) / "out.wav"
            sf.write(src, pcm, sr, subtype="PCM_16")
            t0 = time.time()
            try:
                self._send({"op": "convert", "in": str(src), "out": str(dst), "pitch": int(v.get("pitch") or 0),
                            "index_rate": float(v.get("rvc_index_rate", 0.6)),
                            "protect": float(v.get("rvc_protect", 0.33)), "rms_mix": float(v.get("rvc_rms_mix", 0.25))})
                r = self._read(timeout)
            except Exception as e:  # noqa: BLE001
                self.state, self.detail = "error", f"변환 중 오류 — 작업자 재시작: {e}"
                self._kill()
                threading.Thread(target=self._start, daemon=True).start()
                raise
            if not r.get("ok"):
                raise RuntimeError(r.get("error", "변환 실패"))
            self.last_ms = int((time.time() - t0) * 1000)
            out, osr = sf.read(dst, dtype="float32")
            dur = len(pcm) / sr
            if dur > 0.3:
                self.rtf = (self.last_ms / 1000) / dur
            return out, osr

    def _kill(self):
        if self.proc and self.proc.poll() is None:
            try:
                self._send({"op": "quit"})
                self.proc.wait(2)
            except Exception:  # noqa: BLE001
                self.proc.kill()
        self.proc = None

    def restart(self):
        self.start()

    def close(self):
        with self.lock:
            self._kill()
            self.state = "off"
