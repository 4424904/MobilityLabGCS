"""내장 AI 엔진 — llama.cpp `llama-server` 를 EVE 가 직접 실행·감시·종료합니다.

- 사용자는 서버·터미널을 다룰 필요가 없습니다. EVE 시작 시 자동 실행, 종료 시 자동 종료.
- 127.0.0.1 의 빈 포트에만 열리므로 외부에서 접근할 수 없습니다.
- 가속 순서: CUDA 가속 팩(설치된 경우) → Vulkan(GPU 공용) → CPU. GPU 실행이 실패하면 CPU 로 자동 전환합니다.
- EVE 가 비정상 종료돼도 남지 않도록: Windows 는 작업 개체(Job Object), Linux 는 부모 종료 신호를 사용하고,
  다음 시작 때 PID 파일로 남은 프로세스를 정리합니다.
"""
from __future__ import annotations

import json
import logging
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path

from ..paths import app_root, log_dir, user_dir
from . import catalog, hardware

log = logging.getLogger("eve.ai.engine")
EXE = "llama-server.exe" if sys.platform.startswith("win") else "llama-server"


def bundled_runtime(kind: str) -> Path | None:
    """설치 파일에 포함된 실행 파일: <앱>/runtime/llama/<cpu|vulkan>/llama-server"""
    env = os.environ.get("EVE_LLAMA_DIR")
    roots = [Path(env)] if env else []
    roots.append(app_root() / "runtime" / "llama")
    for r in roots:
        p = r / kind / EXE
        if p.exists():
            return p
    return None


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _arg_path(path: Path) -> str:
    """llama-server 에 넘길 모델 경로. 실행 위치를 모델 폴더로 하므로 파일 이름만 넘기고,
    파일 이름에 한글 등이 있으면 Windows 짧은 경로(8.3)를 시도"""
    name = path.name
    if name.isascii():
        return name
    if sys.platform.startswith("win"):
        try:
            import ctypes
            buf = ctypes.create_unicode_buffer(1024)
            if ctypes.windll.kernel32.GetShortPathNameW(str(path), buf, 1024) and buf.value.isascii():
                return buf.value
        except Exception:  # noqa: BLE001
            pass
    return str(path)


class _WinJob:
    """Windows 작업 개체 — EVE 프로세스가 끝나면 자식(llama-server)도 OS 가 강제 종료"""

    def __init__(self):
        self.h = None
        try:
            import ctypes
            from ctypes import wintypes
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            self.k32 = k32
            h = k32.CreateJobObjectW(None, None)

            class BASIC(ctypes.Structure):
                _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                            ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                            ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                            ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                            ("SchedulingClass", wintypes.DWORD)]

            class IOC(ctypes.Structure):
                _fields_ = [(n, ctypes.c_uint64) for n in ("a", "b", "c", "d", "e", "f")]

            class EXT(ctypes.Structure):
                _fields_ = [("Basic", BASIC), ("Io", IOC), ("ProcessMemoryLimit", ctypes.c_size_t),
                            ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                            ("PeakJobMemoryUsed", ctypes.c_size_t)]
            info = EXT()
            info.Basic.LimitFlags = 0x2000          # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            k32.SetInformationJobObject(h, 9, ctypes.byref(info), ctypes.sizeof(info))
            self.h = h
        except Exception as e:  # noqa: BLE001
            log.debug("작업 개체 생성 실패: %s", e)

    def add(self, pid: int):
        if not self.h:
            return
        try:
            hp = self.k32.OpenProcess(0x1F0FFF, False, pid)
            self.k32.AssignProcessToJobObject(self.h, hp)
            self.k32.CloseHandle(hp)
        except Exception:  # noqa: BLE001
            pass


def _linux_pdeathsig():
    try:
        import ctypes
        ctypes.CDLL("libc.so.6").prctl(1, signal.SIGTERM)      # PR_SET_PDEATHSIG
    except Exception:  # noqa: BLE001
        pass


class LocalEngine:
    """상태: off | starting | ready | error | no_model | no_runtime"""
    PID = "llama.pid"
    ROLE = "main"

    def __init__(self, settings, models, on_change=None):
        self.settings = settings
        self.models = models
        self.on_change = on_change or (lambda: None)
        self.proc: subprocess.Popen | None = None
        self.port = 0
        self.state = "off"
        self.detail = ""
        self.backend = ""
        self.model_id = ""
        self.logs: deque[str] = deque(maxlen=80)
        self._lock = threading.RLock()
        self._job = _WinJob() if sys.platform.startswith("win") else None
        self.busy = 0
        self.stats = {"first_token_ms": None, "tok_s": None, "total_ms": None, "prompt_tok_s": None, "n": 0,
                      "avg_first_ms": None, "avg_tok_s": None}
        self.load_s = None
        self._want = False
        # v0.16 자동 복구 상태 — 같은 장애로 재시작이 겹겹이 쌓이지 않게 (CI 60분 실행 실측: 재시작이 4초마다 쌓여 끝내 다시 켜지지 못함)
        self._recover_pending = False
        self._recoveries: list[float] = []
        self._ready_t = 0.0
        # 실행·중지는 항상 같은 상주 스레드에서 처리 (Linux 의 '부모 종료 시 함께 종료' 신호가
        # 프로세스를 띄운 스레드 기준이라, 잠깐 쓰고 끝나는 스레드에서 띄우면 바로 종료됨)
        import queue
        self._cmdq: "queue.Queue" = queue.Queue()
        self._done = threading.Event()
        threading.Thread(target=self._worker, daemon=True, name="llama-supervisor").start()

    def _worker(self):
        while True:
            cmd, ev = self._cmdq.get()
            try:
                if cmd == "start":
                    try:
                        self._start()
                    finally:
                        self._recover_pending = False
                elif cmd == "stop":
                    with self._lock:
                        self._stop_proc()
                        self._set("off", "")
            except Exception as e:  # noqa: BLE001
                log.exception("내장 AI 관리 오류")
                self._set("error", str(e))
            finally:
                if ev:
                    ev.set()

    # ---------------- 설정 ----------------
    @property
    def cfg(self) -> dict:
        c = self.settings.get("ai") or {}
        if c.get("mode") == "cloud" and c.get("cloud_fallback", "small") == "small":
            # v0.18.1 클라우드 두뇌: 대화는 외부 AI 가 하고, 내장 AI 는 끊겼을 때만 쓰는 작은 모델을 CPU 로 대기
            # → GPU 메모리를 Winter 음색 변환과 화면에 온전히 남김
            c = dict(c)
            phys = (hardware.detect().get("cpu") or {}).get("physical") or 2
            c.update(local_model=c.get("fallback_model") or "qwen3-1.7b-q4km", accel="cpu", gpu_layers=0,
                     ctx=4096, threads=max(1, min(4, phys // 2)))
        return c

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def runtimes(self) -> dict:
        return {"cuda": self.models.pack_ready("cuda"), "vulkan": bundled_runtime("vulkan"),
                "cpu": bundled_runtime("cpu")}

    _dev_cache: dict = {}

    def gpu_devices(self, kind: str) -> list[str] | None:
        """해당 실행 파일이 쓸 수 있는 실제 GPU 목록 (소프트웨어 렌더러 제외). 확인 실패 시 None"""
        if kind in self._dev_cache:
            return self._dev_cache[kind]
        exe = self.runtimes().get(kind)
        res = None
        if exe:
            env = dict(os.environ)
            if not sys.platform.startswith("win"):
                env["LD_LIBRARY_PATH"] = str(exe.parent) + os.pathsep + env.get("LD_LIBRARY_PATH", "")
            try:
                out = subprocess.run([str(exe), "--list-devices"], capture_output=True, text=True, timeout=20,
                                     cwd=str(exe.parent), env=env, errors="replace",
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
                lines = out.split("Available devices:", 1)[-1].strip().splitlines()
                res = [x.strip() for x in lines if x.strip() and "(none)" not in x
                       and not re.search(r"llvmpipe|lavapipe|swiftshader|microsoft basic|software", x, re.I)]
            except Exception:  # noqa: BLE001
                res = None
        self._dev_cache[kind] = res
        return res

    def _order(self) -> list[str]:
        want = self.cfg.get("accel", "auto")            # auto | cuda | vulkan | cpu
        rt = self.runtimes()
        hw = hardware.detect()
        if want == "cpu":
            order = ["cpu"]
        elif want in ("cuda", "vulkan"):
            order = [want, "cpu"]
        else:
            order = []
            if hw.get("nvidia"):
                order.append("cuda")
            if hw.get("nvidia") or any((g.get("vram_total_gb") or 0) >= 2 for g in hw.get("gpus", [])):
                order.append("vulkan")
            order.append("cpu")
        out = []
        for k in order:
            if not rt.get(k):
                continue
            if k != "cpu" and want != k:
                devs = self.gpu_devices(k)
                if devs is not None and not devs:      # 실제 GPU 없음(소프트웨어 렌더러뿐) → CPU 가 더 빠름
                    continue
            out.append(k)
        return out

    def _model_path(self) -> tuple[str, Path | None]:
        mid = self.cfg.get("local_model") or ""
        p = self.models.path_of(mid) if mid else None
        a = self.settings.get("ai") or {}
        if not p and a.get("mode") == "cloud" and a.get("cloud_fallback", "small") == "small":
            return mid, None              # 클라우드 두뇌의 대기 모델이 없으면 큰 모델을 대신 띄우지 않음(무거워짐)
        if not p:                        # 설정된 모델이 없으면 설치된 것 중 첫 번째
            for k in self.models.installed():
                mid, p = k, self.models.path_of(k)
                break
        return mid, p

    def kv_dir(self) -> Path | None:
        """v0.15 문맥 캐시 저장 폴더. llama-server 가 Windows 에서 한글 경로를 못 다룰 수 있어 영문 경로일 때만 사용"""
        if str((self.cfg or {}).get("kv_persist", True)).lower() in ("false", "0", "off", "no"):
            return None
        p = user_dir() / "runtime" / "kv"
        try:
            str(p).encode("ascii")
        except UnicodeEncodeError:
            return None
        p.mkdir(parents=True, exist_ok=True)
        return p

    def kv_file(self) -> str:
        import re as _re
        return f"{self.ROLE}-{_re.sub(r'[^A-Za-z0-9._-]', '_', self.model_id or 'model')}.bin"

    # ---------------- 실행 ----------------
    def start(self, wait: bool = False):
        self._want = True
        ev = threading.Event()
        self._cmdq.put(("start", ev))
        if wait:
            ev.wait()

    def _set(self, state, detail=""):
        self.state, self.detail = state, detail
        self.on_change()

    def _start(self):
        with self._lock:
            # 끄는 동안에도 '준비됨'으로 보이면 그 사이 요청이 연결 오류를 내고 또 재시작을 부름 → 먼저 '시작 중'으로
            self._set("starting", (self.detail or "") if self.state == "starting" else "다시 시작하는 중")
            self._stop_proc()
            self._cleanup_orphan()
            mid, path = self._model_path()
            if not path:
                return self._set("no_model", "설치된 AI 모델이 없습니다 — 설정 > AI 엔진 > 모델 관리에서 설치하세요.")
            order = self._order()
            if not order:
                return self._set("no_runtime", "내장 AI 실행 파일(llama.cpp)을 찾지 못했습니다. 설치 파일을 다시 실행해 주세요.")
            m = catalog.get(mid) or {}
            last_err = ""
            for kind in order:
                if not self._want:
                    return self._set("off", "")
                self._set("starting", f"{m.get('name', mid)} 불러오는 중 ({kind.upper()})")
                ok, err = self._launch(kind, path, m)
                if ok:
                    if (self.model_id, self.backend) != (mid, kind):          # 다른 모델·방식이면 속도 기록을 새로
                        self.stats.update(first_token_ms=None, tok_s=None, total_ms=None, prompt_tok_s=None, n=0,
                                          avg_first_ms=None, avg_tok_s=None)
                    self.backend, self.model_id = kind, mid
                    self.load_speed()
                    self._ready_t = time.time()
                    return self._set("ready", f"{m.get('name', mid)} · {kind.upper()}")
                last_err = err
                log.warning("내장 AI %s 실행 실패 → 다음 방식 시도: %s", kind, err)
            self._set("error", f"내장 AI 를 시작하지 못했습니다: {last_err}")

    def _args(self, kind: str, path: Path, m: dict) -> list[str]:
        hw = hardware.detect()
        c = self.cfg
        phys = hw["cpu"]["physical"] or 2
        v = self.settings.get("voice") or {}
        # 답을 만드는 동안 음색 변환(RVC)도 함께 돌므로 코어를 나눔: CPU 변환이면 약 1/3 을 음성용으로 남김
        reserve = max(1, round(phys * 0.35)) if v.get("rvc_enabled") and v.get("processing") != "gpu" else 1
        threads = int(c.get("threads") or 0) or max(1, phys - reserve)
        from .. import perf
        if perf.light(self.settings) and not int(c.get("threads") or 0) and phys >= 6:
            threads = max(3, min(threads, phys // 2))        # v0.18.1 가볍게: 코어 6개 이상이면 절반만 (나머지는 PC·GCS 몫)
        ctx = int(c.get("ctx") or m.get("ctx") or 4096)
        exe = str(self.runtimes()[kind])
        a = [exe, "-m", _arg_path(path), "--host", "127.0.0.1", "--port", str(self.port), "-c", str(ctx),
             "-t", str(threads), "-np", "1", "--no-webui", "-cram", "256", "--reasoning", "off"]
        if not os.environ.get("EVE_LLAMA_VERBOSE"):
            a.append("--log-disable")             # 진단할 때만 llama-server 로그를 남김
        a += self.swa_args(path)
        kv = self.kv_dir()
        if kv:
            a += ["--slot-save-path", str(kv)]            # v0.15 예열 문맥을 디스크에 저장 → 다시 켤 때 다시 계산하지 않음
        if kind == "cpu":
            a += ["-ngl", "0", "-dev", "none"]
        else:
            a += self.gpu_args(hw, v)
        return a

    def swa_args(self, path: Path) -> list[str]:
        """v0.15 슬라이딩 윈도 주의(SWA) 모델(Gemma 계열)의 문맥 재사용.
        llama-server 는 SWA 모델에서 앞부분이 같아도 '되돌릴 지점'이 없으면 문맥 전체를 다시 읽음 → 1차 CI 실측 E4B 캐시 0, 첫 글자 50~90초.
        swa_full: SWA 층도 전체 길이로 저장(메모리 조금 더) → 일반 모델처럼 앞부분 재사용. auto = Gemma 계열이면 켬"""
        c = self.cfg
        out = []
        sw = str(c.get("swa_full", "auto"))
        big = False
        try:
            import psutil
            size_gb = path.stat().st_size / 2**30
            big = size_gb > 5.5 or psutil.virtual_memory().total / 2**30 < 12
        except Exception:  # noqa: BLE001
            pass
        # auto: Gemma 계열이면서 모델이 5.5GB 이하·메모리 12GB 이상일 때만 — 2차 CI 실측: E4B 첫 글자 중앙값 52.6→6.7초,
        # 12B(6.6GB)는 16GB PC 에서 메모리가 모자라 오히려 응답 불가 → 켜지 않음
        if sw == "on" or (sw == "auto" and "gemma" in path.name.lower() and not big):
            out.append("--swa-full")
        if int(c.get("ctx_checkpoints") or 0):
            out += ["-ctxcp", str(int(c["ctx_checkpoints"]))]
        if int(c.get("checkpoint_step") or 0):
            out += ["-cms", str(int(c["checkpoint_step"]))]
        return out

    def gpu_args(self, hw: dict, voice: dict) -> list[str]:
        """v0.12 GPU 실행 인자.
        - gpu_layers='auto'(기본): llama.cpp 의 --fit 으로 남은 VRAM 에 맞게 층 수·문맥을 자동 결정
          → 모델이 VRAM 에 다 안 들어가면 일부 층만 GPU 에 올리는 CPU/GPU 혼합 추론이 됨
        - 음색 변환(RVC)도 GPU 에서 돌면 그 몫(약 2GB)을 남김
        - Flash Attention 은 'auto'(지원할 때만), VRAM 8GB 미만이면 KV 캐시를 q8_0 으로 줄여 문맥을 더 담음
        GPU 환경에서의 실제 속도는 이 개발 환경에서 측정하지 못함(docs/VERIFICATION_v0.12.md)"""
        c = self.cfg
        ngl = c.get("gpu_layers", "auto")
        vram = max([g.get("vram_total_gb") or 0 for g in hw.get("nvidia", [])] +
                   [g.get("vram_total_gb") or 0 for g in hw.get("gpus", [])] + [0])
        out = ["-fa", "auto"]
        if ngl in ("auto", None, ""):
            # v0.16 음색 변환 처리 방식 기본값은 'auto'(GPU 가 있으면 GPU) — 'gpu' 로 고른 경우만 몫을 남기던 것을 고침
            from .gpu_profile import rvc_margin_mb
            margin = rvc_margin_mb(hw, voice)              # v0.17 8GB 는 1.5GB (2GB 를 남기면 E4B 일부가 CPU 로 밀림)
            out += ["-fit", "on", "-fitt", str(margin)]
        else:
            out += ["-ngl", str(int(ngl))]
        if 0 < vram < 8 and c.get("kv_quant", "auto") in ("auto", "q8_0"):
            out += ["-ctk", "q8_0", "-ctv", "q8_0"]
        return out

    def _launch(self, kind: str, path: Path, m: dict) -> tuple[bool, str]:
        self.port = free_port()
        args = self._args(kind, path, m)
        exe_dir = str(Path(args[0]).parent)
        cwd = str(path.parent)          # 모델 폴더에서 실행 → 모델은 파일 이름(ASCII)만 전달 (한글 사용자 폴더 대응)
        env = dict(os.environ)
        if not sys.platform.startswith("win"):
            env["LD_LIBRARY_PATH"] = exe_dir + os.pathsep + env.get("LD_LIBRARY_PATH", "")
        flags = 0
        kw = {}
        if sys.platform.startswith("win"):
            flags = 0x08000000 | 0x00004000      # CREATE_NO_WINDOW | BELOW_NORMAL_PRIORITY_CLASS (UI·음성 우선)
        else:
            kw["preexec_fn"] = lambda: (_linux_pdeathsig(), os.nice(5))
        t0 = time.time()
        logf = open(log_dir() / "llama-server.log", "a", encoding="utf-8", errors="replace")
        logf.write(f"\n==== {time.strftime('%F %T')} {kind} {' '.join(args[1:])}\n")
        logf.flush()
        try:
            self.proc = subprocess.Popen(args, cwd=cwd, env=env, stdout=logf, stderr=subprocess.STDOUT,
                                         stdin=subprocess.DEVNULL, creationflags=flags, **kw)
        except OSError as e:
            return False, str(e)
        finally:
            logf.close()
        if self._job:
            self._job.add(self.proc.pid)
        try:
            (user_dir() / "runtime").mkdir(exist_ok=True)
            (user_dir() / "runtime" / self.PID).write_text(str(self.proc.pid))
        except OSError:
            pass
        import httpx
        deadline = time.time() + float(self.cfg.get("load_timeout_s", 180))
        while time.time() < deadline:
            if self.proc.poll() is not None:
                return False, f"종료 코드 {self.proc.returncode} — {self._tail()}"
            if not self._want:
                self._stop_proc()
                return False, "중지됨"
            try:
                r = httpx.get(self.url + "/health", timeout=2, trust_env=False)
                if r.status_code == 200 and r.json().get("status") == "ok":
                    self.load_s = round(time.time() - t0, 1)
                    return True, ""
            except Exception:  # noqa: BLE001
                pass
            time.sleep(0.4)
        self._stop_proc()
        return False, "모델을 불러오는 시간이 초과되었습니다"

    def _tail(self) -> str:
        try:
            lines = (log_dir() / "llama-server.log").read_text(encoding="utf-8", errors="replace").splitlines()
            keep = [x for x in lines[-30:] if any(w in x.lower() for w in ("error", "fail", "unable", "out of memory"))]
            return (keep or lines[-3:])[-1][:200] if lines else ""
        except OSError:
            return ""

    def _cleanup_orphan(self):
        pf = user_dir() / "runtime" / self.PID
        if not pf.exists():
            return
        try:
            import psutil
            pid = int(pf.read_text().strip())
            p = psutil.Process(pid)
            if "llama-server" in p.name().lower():
                p.kill()
                log.info("이전에 남아 있던 내장 AI 프로세스 정리 (pid %s)", pid)
        except Exception:  # noqa: BLE001
            pass
        pf.unlink(missing_ok=True)

    def _stop_proc(self):
        p, self.proc = self.proc, None
        if p and p.poll() is None:
            try:
                p.terminate()
                p.wait(timeout=5)
            except Exception:  # noqa: BLE001
                try:
                    p.kill()
                except Exception:  # noqa: BLE001
                    pass
        (user_dir() / "runtime" / self.PID).unlink(missing_ok=True)

    def stop(self, wait: bool = True):
        self._want = False
        ev = threading.Event()
        self._cmdq.put(("stop", ev))
        if wait:
            ev.wait(10)

    def restart(self):
        self.start()

    def recover(self, why: str = "") -> bool:
        """v0.16 장애 자동 복구 — 이미 다시 켜는 중이거나 방금 켜졌으면 또 재시작하지 않음, 반복되면 간격을 늘림(30초→최대 5분).
        반환: 실제로 재시작을 걸었는지"""
        if not self._want or not self.cfg.get("auto_restart", True):
            return False
        now = time.time()
        if self._recover_pending or self.state == "starting":
            return False
        alive = bool(self.proc and self.proc.poll() is None)
        if alive and now - self._ready_t < 20:
            return False                                    # 막 켜진 엔진 — 첫 요청이 늦는 건 장애가 아님
        recent = [t for t in self._recoveries if now - t < 900]
        if recent and now - recent[-1] < min(300, 30 * 2 ** (len(recent) - 1)):
            return False
        self._recoveries = recent + [now]
        self._recover_pending = True
        log.warning("내장 AI 자동 복구(%d번째, 15분 안): %s", len(self._recoveries), why)
        self.start()
        return True

    def ready(self) -> bool:
        if self.state == "ready" and self.proc and self.proc.poll() is not None:
            self._set("error", f"내장 AI 가 예기치 않게 종료되었습니다 — {self._tail()}")
            self.recover("프로세스 종료")
        elif self.state == "error" and self._want and not self._recover_pending:
            self.recover("오류 상태")                       # 간격 제한 안에서 다시 시도 (이전에는 오류 상태면 계속 꺼진 채)
        return self.state == "ready"

    # ---------------- 통계·자원 ----------------
    def record(self, first_ms, tok_s, total_ms, prompt_tok_s=None):
        s = self.stats
        s.update(first_token_ms=first_ms, tok_s=tok_s, total_ms=total_ms, prompt_tok_s=prompt_tok_s, n=s["n"] + 1)
        a = 0.3
        if first_ms is not None:
            s["avg_first_ms"] = round(first_ms if s["avg_first_ms"] is None else (1 - a) * s["avg_first_ms"] + a * first_ms)
        if tok_s:
            s["avg_tok_s"] = round(tok_s if s["avg_tok_s"] is None else (1 - a) * s["avg_tok_s"] + a * tok_s, 1)
        self._save_speed()

    # v0.15 이 PC 에서 잰 모델별 속도를 저장 — 다시 켠 직후에도 라우팅이 실제 속도로 판단(2차 CI: 12B 재시작 직후 크기 추정 31초, 실제 1~2분)
    def _speed_file(self) -> Path:
        return user_dir() / "runtime" / "speed.json"

    def _save_speed(self):
        try:
            f = self._speed_file()
            d = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
            d[f"{self.model_id}|{self.backend}"] = {k: self.stats.get(k) for k in ("avg_first_ms", "avg_tok_s", "n")}
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(d), encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass

    def load_speed(self):
        try:
            d = json.loads(self._speed_file().read_text(encoding="utf-8")).get(f"{self.model_id}|{self.backend}") or {}
            if d.get("avg_first_ms") and not self.stats.get("avg_first_ms"):
                self.stats.update(avg_first_ms=d["avg_first_ms"], avg_tok_s=d.get("avg_tok_s"), n=max(self.stats["n"], min(int(d.get("n") or 0), 2)))
        except Exception:  # noqa: BLE001
            pass

    def usage(self) -> dict:
        out = {"rss_gb": None, "cpu_pct": None}
        if self.proc and self.proc.poll() is None:
            try:
                import psutil
                p = psutil.Process(self.proc.pid)
                out["rss_gb"] = round(p.memory_info().rss / 2**30, 2)
                out["cpu_pct"] = round(p.cpu_percent(interval=None) / max(1, os.cpu_count() or 1), 1)
            except Exception:  # noqa: BLE001
                pass
        return out

    def status(self) -> dict:
        m = catalog.get(self.model_id) or {}
        if not m and self.model_id:                       # 직접 등록한 모델은 등록 이름
            try:
                m = self.models.installed().get(self.model_id) or {}
            except Exception:  # noqa: BLE001
                m = {}
        return {"state": self.state, "detail": self.detail, "backend": self.backend, "model_id": self.model_id,
                "model_name": m.get("name") or self.model_id, "port": self.port if self.state == "ready" else None,
                "load_s": self.load_s, "stats": self.stats, "busy": self.busy > 0,
                "runtimes": {k: bool(v) for k, v in self.runtimes().items()}, "usage": self.usage(),
                "build": catalog.LLAMA_BUILD}


def dumps(x) -> str:
    return json.dumps(x, ensure_ascii=False)


class FastEngine(LocalEngine):
    """v0.15 보조(빠른) 내장 모델 — 큰 모델이 CPU 에서 느릴 때(예: 12B 첫 마디 1분 이상) 인사·짧은 질문·상태 확인은
    작은 모델이 바로 답하고, 기술 판단·분석·유머·긴 기억 대화는 큰 모델이 맡게 하기 위한 두 번째 llama-server.
    - 설정 ai.fast_model 이 비어 있으면 켜지지 않음(기본). 메모리가 모자라면 켜지 않음(라우터가 판단)
    - 문맥 2048, 스레드는 큰 모델과 나눠 씀(코어의 1/3), 프로세스·pid 파일은 큰 모델과 따로"""
    PID = "llama-fast.pid"
    ROLE = "fast"

    @property
    def cfg(self) -> dict:
        c = dict(self.settings.get("ai") or {})
        phys = (hardware.detect().get("cpu") or {}).get("physical") or 2
        c.update(ctx=int(c.get("fast_ctx") or 2048), threads=max(1, round(phys / 3)), gpu_layers=c.get("fast_gpu_layers", 0),
                 accel=c.get("fast_accel", "cpu"), load_timeout_s=90)
        return c

    def _model_path(self):
        mid = (self.settings.get("ai") or {}).get("fast_model") or ""
        p = self.models.path_of(mid) if mid else None
        return (mid, p) if p else ("", None)

    def _order(self):
        o = super()._order()
        want = self.cfg.get("accel", "cpu")
        return ["cpu"] if want == "cpu" and "cpu" in o else o
