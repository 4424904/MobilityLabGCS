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
VERIFY_LABEL = {"finite": "출력 수치 이상", "audible": "소리가 거의 없음", "pitch_follows": "억양이 원래 문장을 따라가지 않음",
                "pitch_level": "음높이가 설정과 다름", "voiced": "목소리 구간이 사라짐", "timbre_changed": "음색이 바뀌지 않음(변환 안 됨)"}


def verify_wav() -> Path:
    """v0.15 변환 점검용 기준 문장(MeloTTS 한국어로 만든 '관제 시스템을 시작합니다', 16 kHz) — 패키지에 포함"""
    base = getattr(sys, "_MEIPASS", None)
    root = Path(base) if base else Path(__file__).resolve().parents[2]
    return root / "eve" / "voice" / "assets" / "verify_ko.wav"


def model_hash(p: Path | None) -> str:
    """모델 파일의 앞 1MB + 크기로 만든 짧은 지문 (어떤 파일이 실제로 쓰이는지 화면에 표시)"""
    if not p or not p.exists():
        return ""
    import hashlib
    h = hashlib.sha256()
    with open(p, "rb") as f:
        h.update(f.read(1 << 20))
    h.update(str(p.stat().st_size).encode())
    return h.hexdigest()[:12]


def worker_cmd() -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, "--rvc-worker"]
    return [sys.executable, "-m", "eve.voice.rvc_worker"]


AMBIGUOUS = ""                    # v0.17 모델을 정하지 못한 이유 (여러 개라서 등) — 상태 표시용


def resolve_model(name: str) -> Path | None:
    """v0.17 정확한 모델 매칭 — 설정된 이름의 파일만 씀. 설정이 비어 있을 때는 음성 폴더에 모델이 딱 하나일 때만 그걸 씀.
    (이전에는 이름순 첫 번째 .pth 를 골라, 모델이 여러 개면 Winter 가 아닌 다른 음성이 자동 선택될 수 있었음)"""
    global AMBIGUOUS
    AMBIGUOUS = ""
    if not name:
        c = sorted(voices_dir().glob("*.pth"))
        if len(c) == 1:
            return c[0]
        if len(c) > 1:
            AMBIGUOUS = "음성 모델이 여러 개라 자동으로 고르지 않았어요: " + ", ".join(p.name for p in c[:6]) + " — 설정 > 음성에서 하나를 고르세요"
        return None
    p = Path(name)
    if not p.is_absolute():
        p = voices_dir() / name
    return p if p.exists() else None


def _index_for(model: Path, folder: Path) -> Path | None:
    """모델의 짝 .index — 이름에 모델 이름(stem)이 든 것만. 폴더에 모델·index 가 하나씩뿐일 때만 이름이 달라도 짝으로 봄"""
    st = model.stem.lower()
    ix = [p for p in sorted(folder.glob("*.index")) if st in p.name.lower()]
    if ix:
        return ix[0]
    allix, allpth = sorted(folder.glob("*.index")), sorted(folder.glob("*.pth"))
    if len(allix) == 1 and len(allpth) == 1:
        return allix[0]
    return None


def find_existing_models() -> list[Path]:
    """v0.15 이 PC 의 다른 EVE 폴더(이전 버전 포터블판·설치판 사용자 폴더)에 이미 등록된 음성 모델 찾기.
    포터블판은 새 버전을 다른 폴더에 풀면 사용자 폴더도 새로 생겨서 Winter 모델이 '없음'이 되고,
    예전에는 그때 기본 음성으로 말해 '목소리가 달라졌다'로 느껴질 수 있었음. EVE 가 만든 폴더만 봄(사용자 문서 폴더는 뒤지지 않음)."""
    from ..paths import app_root
    here = voices_dir().resolve()
    cands: list[Path] = []
    roots = []
    if sys.platform.startswith("win"):
        roots.append(Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / "MobilityLab" / "EVE" / "voices")
    else:
        roots.append(Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "mobilitylab-eve" / "voices")
    try:
        parent = app_root().parent
        for d in sorted(parent.iterdir())[:200]:          # 같은 위치에 풀어 둔 다른 버전 포터블판
            if d.is_dir() and "eve" in d.name.lower():
                roots.append(d / "userdata" / "voices")
    except OSError:
        pass
    for r in roots:
        try:
            if r.resolve() == here or not r.is_dir():
                continue
            cands += sorted(r.glob("*.pth"), key=lambda p: -p.stat().st_mtime)
        except OSError:
            continue
    return cands


def import_model(src: Path) -> Path | None:
    """찾은 모델(.pth)과 같은 폴더의 짝 .index 를 이 EVE 의 음성 폴더로 복사"""
    import shutil
    try:
        dst = voices_dir() / src.name
        if not dst.exists():
            shutil.copy2(src, dst)
        ix = _index_for(src, src.parent)
        if ix and not (voices_dir() / ix.name).exists():
            shutil.copy2(ix, voices_dir() / ix.name)
        return dst
    except OSError as e:
        log.warning("음성 모델 가져오기 실패: %s", e)
        return None


def resolve_index(model: Path | None, name: str) -> Path | None:
    if name:
        p = Path(name)
        p = p if p.is_absolute() else voices_dir() / name
        return p if p.exists() else None
    if model:
        return _index_for(model, model.parent)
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
    from .. import perf
    if (settings.get("ai") or {}).get("local_enabled", True):
        return max(2, round(n * 0.4))
    return max(2, round(n * 0.6)) if perf.light(settings) else n


class PriorityLock:
    """변환 순서: 경고(0) → 대화 답변(1) → 능동 안내(2) → 사전 생성(3)"""
    def __init__(self):
        import heapq
        import itertools
        self._h, self._heapq, self._seq = [], heapq, itertools.count()
        self._cv = threading.Condition()
        self._busy = False

    def acquire(self, prio: int, order: float | None = None):
        """order: 같은 우선순위 안에서의 순서(작을수록 먼저). v0.16: 한 답의 조각들은 '만들어진 순서'로 변환 —
        뒤 조각의 기본 음성이 먼저 끝나 변환을 먼저 차지하면 앞 조각 재생이 밀렸음(개발 PC 측정)"""
        with self._cv:
            n = next(self._seq)
            ticket = (prio, time.time() if order is None else order, n)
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
        self.verified: dict = {}
        self.imported = ""
        self._force_cpu = False              # v0.17 GPU 메모리 부족을 겪은 뒤에는 이번 실행 동안 CPU

    def status(self) -> dict:
        return {"state": self.state, "detail": self.detail, "model": self.model.name if self.model else None,
                "imported": self.imported, "enabled": bool((self.settings.get("voice") or {}).get("rvc_enabled")),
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
        if not self.model and AMBIGUOUS:
            return AMBIGUOUS
        if self.model and not v.get("rvc_model"):
            try:                                   # v0.17 처음 쓴 모델을 설정에 고정 — 나중에 모델을 더 넣어도 바뀌지 않게
                self.settings.update({"voice": {"rvc_model": self.model.name}})
            except Exception:  # noqa: BLE001
                pass
        if not self.model and not v.get("rvc_model"):
            found = find_existing_models()
            if found and len({p.name for p in found}) > 1:
                return ("이전 EVE 폴더에 음성 모델이 여러 개 있어 자동으로 가져오지 않았어요: "
                        + ", ".join(sorted({p.name for p in found})[:6]) + " — 설정 > 음성에서 고르세요")
            if found:
                got = import_model(found[0])
                if got:
                    self.model = got
                    self.imported = f"이전 EVE 폴더에서 음성 모델을 가져왔습니다: {found[0]}"
                    log.info(self.imported)
        self.index = resolve_index(self.model, v.get("rvc_index") or "")
        if not self.model and v.get("rvc_model"):
            return f"설정된 음성 모델 '{v.get('rvc_model')}' 파일이 없어요 — 다른 모델로 바꾸지 않았어요 (보관 위치: {voices_dir()})"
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
                want_gpu = (proc == "gpu" or (proc == "auto" and gpu_candidate())) and not self._force_cpu
                r = self._spawn_and_load(gpu=want_gpu)
                dv = r.get("device", "")
                gpu = "cuda" in dv or "DirectML" in dv
                note = ""
                # 자동 모드에서 GPU 가 오히려 느리거나(내장 그래픽 등) 실패하면 CPU 로 다시
                if proc == "auto" and gpu and (r.get("rtf") or 9) > 0.9:
                    note = f" (GPU 변환이 느려서 CPU 사용 · GPU 속도 ×{r.get('rtf')})"
                    r = self._spawn_and_load(gpu=False)
                    dv, gpu = r.get("device", ""), False
                # v0.15 실제 변환 점검 — 기준 문장을 지금 장치로 변환해 억양·음색·소리를 확인. GPU 결과가 이상하면 CPU 로
                ver = self._verify()
                if gpu and not ver.get("pass"):
                    note = " (GPU 변환 점검 실패 → CPU 사용)"
                    log.warning("GPU 음색 변환 점검 실패 → CPU: %s", ver)
                    r = self._spawn_and_load(gpu=False)
                    dv, gpu = r.get("device", ""), False
                    ver = self._verify()
                self.verified = ver
                if ver.get("ok") and not ver.get("pass"):
                    bad = [k for k, v in (ver.get("checks") or {}).items() if not v]
                    raise RuntimeError("변환 점검 실패 — " + ", ".join(VERIFY_LABEL.get(k, k) for k in bad))
                self.rtf = r.get("rtf")
                self.info = {"version": r.get("version"), "sr": r.get("sr"), "model_hash": model_hash(self.model),
                             "model_path": str(self.model), "index_path": str(self.index or ""),
                             "verify": {k: ver.get(k) for k in ("pass", "f0_corr", "f0_ratio", "timbre_dist", "ms", "secs")},
                             "device": ("GPU · " + dv.replace("cuda:0", "").strip()) if gpu else "CPU",
                             "load_ms": r.get("ms"), "bench_rtf": r.get("rtf"), "threads": self._threads}
                self.state = "ready"
                self.detail = f"{self.model.name} · RVC {r.get('version')} · {self.info['device']}{note}"
                self.warm = {"done": 0, "total": 0}
                self.info["mode"] = "빠른 모드" if self._fast else "메모리 절약 모드"
                if self._fast:
                    threading.Thread(target=self._warm_buckets, daemon=True, name="eve-rvc-warm").start()
                if self._force_cpu:
                    self.detail += " (GPU 메모리 부족으로 CPU 사용 — 다시 켜면 GPU 를 다시 시도)"
                elif proc == "gpu" and not gpu:
                    self.detail += " (GPU 요청했으나 사용 가능한 GPU 없음 → CPU)"
            except Exception as e:  # noqa: BLE001
                self.state, self.detail = "error", f"음색 변환 준비 실패: {e}"
                log.warning(self.detail)
                self._kill()

    def _verify(self) -> dict:
        """작업자에게 기준 문장 변환 점검을 시킴. 기준 문장 파일이 없으면 점검 생략({"ok": False})"""
        w = verify_wav()
        if not w.exists():
            return {"ok": False, "pass": None, "detail": "기준 문장 없음"}
        v = self.settings.get("voice")
        try:
            self._send({"op": "verify", "in": str(w), "pitch": int(v.get("pitch") or 0),
                        "index_rate": float(v.get("rvc_index_rate", 0.6)), "protect": float(v.get("rvc_protect", 0.33)),
                        "rms_mix": float(v.get("rvc_rms_mix", 0.25))})
            return self._read(120)
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "pass": None, "detail": str(e)[:120]}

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
        from .. import perf
        kw = perf.merge_popen({"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}, self.settings)
        self.proc = subprocess.Popen(worker_cmd(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, text=True, encoding="utf-8", env=env, **kw)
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

    def convert(self, pcm: np.ndarray, sr: int, timeout: float = 90, prio: int = 1, order: float | None = None):
        if not self.ready:
            raise RuntimeError(self.detail)
        self.plock.acquire(prio, order)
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
                if str(r.get("error", "")).startswith("gpu_oom") and not self._force_cpu:
                    # v0.17 AI 엔진과 GPU 메모리를 나눠 쓰다 모자람 → 같은 모델을 CPU 로 다시 올림(다른 모델로 바꾸지 않음)
                    log.warning("음색 변환 GPU 메모리 부족 → CPU 로 전환")
                    self._force_cpu = True
                    self.state, self.detail = "loading", "GPU 메모리가 부족해 음색 변환을 CPU 로 옮기는 중"
                    threading.Thread(target=self._start, daemon=True).start()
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
        self._force_cpu = False
        self.start()

    def close(self):
        with self.lock:
            self._kill()
            self.state = "off"
