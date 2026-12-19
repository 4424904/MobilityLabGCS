"""EVE RVC 음색 변환 작업자 (별도 프로세스).

EVE 본체와 분리된 프로세스에서 모델을 한 번 올려 두고(사전 로딩) 문장마다 변환합니다.
그래서 RVC가 느리거나 멈춰도 관제 엔진·경고 안내는 영향을 받지 않습니다.

실행: (소스) python -m eve.voice.rvc_worker  /  (설치판) EVE.exe --rvc-worker
통신: 표준입력·출력 JSON 한 줄씩
  → {"op":"load","model":..,"index":..,"device":"auto|cpu|gpu"}   ← {"ok":true,"version":"v1","sr":40000,"device":"cpu","ms":..}
  → {"op":"convert","in":wav,"out":wav,"pitch":0,"index_rate":0.6,"protect":0.33,"rms_mix":0.25}  ← {"ok":true,"ms":..}
보안: torch.load 를 weights_only=True 로 강제 → .pth 안의 pickle 코드가 실행되지 않음.
"""
from __future__ import annotations

import json
import os
import sys
import time
import traceback
from pathlib import Path


def _vendor_dir() -> Path:
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / "rvc_vendor"
    return Path(__file__).resolve().parents[2] / "rvc_vendor"


def _models_dir() -> Path:
    from ..paths import models_dir
    return models_dir()


_PROTO = None


def out(o):
    """통신 전용 출력. 라이브러리가 print 하는 내용은 stderr 로 돌려 통신이 깨지지 않게 함."""
    global _PROTO
    if _PROTO is None:
        _PROTO = os.fdopen(os.dup(1), "w", encoding="utf-8", buffering=1)
        os.dup2(2, 1)
        sys.stdout = sys.stderr
    _PROTO.write(json.dumps(o, ensure_ascii=False) + "\n")
    _PROTO.flush()


def _trim_heap():
    """변환 후 남은 메모리를 운영체제에 돌려줌 (Linux). 긴 문장 뒤 메모리가 계속 커지는 것 방지"""
    if sys.platform.startswith("linux"):
        try:
            import ctypes
            ctypes.CDLL("libc.so.6").malloc_trim(0)
        except Exception:  # noqa: BLE001
            pass


class Engine:
    def __init__(self):
        self.vc = None
        self.np = None

    def load(self, model: str, index: str, device: str = "auto", threads: int = 0, pad_s: float = 0.3,
             mkldnn: bool = True):
        t0 = time.time()
        if device == "cpu":
            os.environ["CUDA_VISIBLE_DEVICES"] = ""
        base = _models_dir() / "rvcbase"
        if not (base / "rmvpe.pt").exists() or not (base / "hubert_base" / "config.json").exists():
            raise FileNotFoundError(f"RVC 기본 모델 없음: {base} (rmvpe.pt, hubert_base/)")
        vend = _vendor_dir()
        sys.path.insert(0, str(vend))
        os.environ["weight_root"] = str(Path(model).resolve().parent)
        os.environ["index_root"] = str(Path(index).resolve().parent) if index else str(vend)
        os.environ["outside_index_root"] = os.environ["index_root"]
        os.environ["rmvpe_root"] = str(base)
        argv, sys.argv = sys.argv, [sys.argv[0]]   # RVC Config 가 명령줄을 읽지 않도록
        cwd = os.getcwd()
        os.chdir(vend)
        try:
            import numpy as np
            import torch
            _load = torch.load

            def safe_load(*a, **k):
                k["weights_only"] = True
                return _load(*a, **k)
            torch.load = safe_load
            # 메모리 절약 모드: CPU 가속 라이브러리(oneDNN)를 끄면 길이별 준비 작업·추가 메모리가 없음 (조금 느림)
            torch.backends.mkldnn.enabled = bool(mkldnn)
            # CPU 스레드: 내장 AI 와 동시에 돌 때 서로 느려지지 않도록 EVE 가 나눠 줌 (0=전부)
            torch.set_num_threads(int(threads) if threads else max(1, os.cpu_count() or 2))
            try:
                torch.set_num_interop_threads(1)
            except RuntimeError:
                pass
            import infer.hubert as hub
            hub.HUBERT_MODEL_PATH = (base / "hubert_base").resolve()
            from configs.config import Config
            from infer.vc.modules import VC
            self.cfg = Config()
            self.vc = VC(self.cfg)
            self.vc.get_vc(Path(model).name)
            if self.vc.hubert_model is None:
                from infer.vc.utils import load_hubert
                self.vc.hubert_model = load_hubert(self.cfg)
            self.np = np
            self.index = str(Path(index).resolve()) if index else ""
        finally:
            sys.argv = argv
            os.chdir(cwd)
        # v0.4.1: 앞뒤 여유 구간(기본 1초)을 0.3초로 줄임 — 짧은 문장일수록 변환 시간이 크게 줄고 음질 차이는 측정상 없음
        P = self.vc.pipeline
        P.x_pad = float(pad_s)
        P.t_pad = int(P.sr * P.x_pad)
        P.t_pad_tgt = int(self.vc.tgt_sr * P.x_pad)
        P.t_pad2 = P.t_pad * 2
        # 첫 변환은 느리므로 짧은 음으로 미리 데워 둠
        sr = 16000
        t = self.np.arange(int(sr * 0.6)) / sr
        warm = (0.1 * self.np.sin(2 * self.np.pi * 220 * t)).astype("float32")
        self._convert_array(warm, 0, 0.5, 0.33, 0.25)
        dev = str(self.cfg.device)
        try:
            import torch
            if "cuda" in dev:
                dev += " " + torch.cuda.get_device_name(0)
            elif "privateuse" in dev:
                dev = "DirectML GPU"
        except Exception:  # noqa: BLE001
            pass
        return {"ok": True, "version": self.vc.version, "sr": int(self.vc.tgt_sr), "device": dev,
                "half": bool(self.cfg.is_half), "ms": int((time.time() - t0) * 1000), "rtf": self.bench()}

    def bench(self) -> float:
        """2초 분량 시험 변환의 처리 속도 (변환 시간 / 음성 길이)"""
        np = self.np
        sr = 16000
        t = np.arange(sr * 2) / sr
        x = (0.08 * np.sin(2 * np.pi * 180 * t) * (1 + 0.5 * np.sin(2 * np.pi * 3 * t))
             + 0.02 * np.sin(2 * np.pi * 900 * t)).astype("float32")
        t0 = time.time()
        self._convert_array(x, 0, 0.3, 0.5, 0.25)
        return round((time.time() - t0) / 2.0, 3)

    BUCKET = 8000      # 0.5 초 (16 kHz)

    def _convert_array(self, audio16k, pitch, index_rate, protect, rms_mix):
        """v0.4.1: 입력 길이를 0.5초 단위로 맞춰(뒤에 무음) 변환.
        CPU 연산 라이브러리(oneDNN)가 '처음 보는 길이'마다 계산 방식을 새로 만드느라 2~3배 느려지는 문제를 피함.
        같은 길이 구간은 미리 데워 두므로(warm) 실제 문장은 빠른 경로로 처리됨"""
        np = self.np
        audio = audio16k.astype("float32")
        m = np.abs(audio).max() / 0.95 if len(audio) else 0
        if m > 1:
            audio = audio / m
        L = len(audio)
        B = int(np.ceil(max(L, 1) / self.BUCKET) * self.BUCKET)
        if B > L:
            audio = np.pad(audio, (0, B - L))
        times = [0, 0, 0]
        opt = self.vc.pipeline.pipeline(
            self.vc.hubert_model, self.vc.net_g, 0, audio, times, int(pitch), "rmvpe",
            self.index if index_rate > 0 else "", float(index_rate), self.vc.if_f0, self.vc.tgt_sr,
            0, float(rms_mix), self.vc.version, float(protect))
        keep = int(round(L * self.vc.tgt_sr / 16000))
        _trim_heap()
        return opt[:keep]

    def warm(self, secs: float) -> dict:
        """해당 길이 구간을 미리 한 번 변환해 둠 (이후 같은 길이 문장은 빠름)"""
        np = self.np
        n = int(secs * 16000)
        t = np.arange(n) / 16000
        x = (0.08 * np.sin(2 * np.pi * 190 * t) * (1 + 0.5 * np.sin(2 * np.pi * 2.5 * t))).astype("float32")
        t0 = time.time()
        self._convert_array(x, 0, 0.3, 0.5, 0.25)
        return {"ok": True, "secs": secs, "ms": int((time.time() - t0) * 1000)}

    def _f0(self, audio16k):
        """RMVPE 로 피치(Hz, 10ms 간격). 무성 구간은 0"""
        P = self.vc.pipeline
        if not hasattr(P, "model_rmvpe"):
            from infer.rmvpe import RMVPE
            P.model_rmvpe = RMVPE("%s/rmvpe.pt" % os.environ["rmvpe_root"], is_half=P.is_half, device=P.device)
        return P.model_rmvpe.infer_from_audio(audio16k.astype("float32"), thred=0.03)

    def verify(self, src, pitch=0, index_rate=0.6, protect=0.33, rms_mix=0.25) -> dict:
        """v0.15 실제 변환 점검 — 기본 음성(실제 문장) 하나를 지금 장치·설정으로 변환해서
        ① 소리가 있고 수치가 깨지지 않았나 ② 억양(피치 곡선)이 원래 문장을 따라가나 ③ 음색이 실제로 바뀌었나 를 잰다.
        GPU(DirectML 등)에서 피치 추출이 잘못되면 '다른 목소리'처럼 들릴 수 있어 이 값으로 장치를 고른다."""
        import soundfile as sf
        import librosa
        np = self.np
        t0 = time.time()
        audio, sr = sf.read(src, dtype="float32", always_2d=False)
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        if sr != 16000:
            audio = librosa.resample(audio, orig_sr=sr, target_sr=16000)
        out = self._convert_array(audio, pitch, index_rate, protect, rms_mix)
        conv_ms = int((time.time() - t0) * 1000)
        outf = out.astype("float32") / (32768.0 if out.dtype.kind == "i" else 1.0)   # RVC 출력은 int16
        o16 = librosa.resample(outf, orig_sr=int(self.vc.tgt_sr), target_sr=16000)
        finite = bool(np.isfinite(outf).all())
        rms_in = float(np.sqrt(np.mean(audio ** 2)) + 1e-9)
        rms_out = float(np.sqrt(np.mean(o16 ** 2)) + 1e-9) if finite else 0.0
        fi, fo = self._f0(audio), self._f0(o16)
        n = min(len(fi), len(fo))
        fi, fo = fi[:n], fo[:n]
        v = (fi > 50) & (fo > 50)
        corr = float(np.corrcoef(np.log2(fi[v]), np.log2(fo[v]))[0, 1]) if v.sum() > 20 else 0.0
        ratio = float(np.median(fo[v] / fi[v])) if v.sum() > 20 else 0.0
        voiced_kept = float(v.sum() / max(1, (fi > 50).sum()))
        # 음색 변화: 켑스트럼(MFCC 2~13) 평균 거리 — 같은 문장이므로 거리가 크면 음색이 바뀐 것
        # 소리가 큰 구간만 비교 (무음 구간의 미세한 잡음 차이가 거리를 키우지 않게)
        Mi = librosa.feature.mfcc(y=audio, sr=16000, n_mfcc=13)[1:]
        Mo = librosa.feature.mfcc(y=o16[:len(audio)], sr=16000, n_mfcc=13)[1:]
        e = librosa.feature.rms(y=audio)[0]
        k = min(Mi.shape[1], Mo.shape[1], len(e))
        sel = e[:k] > e.max() * 0.1
        timbre = float(np.linalg.norm(Mi[:, :k][:, sel].mean(1) - Mo[:, :k][:, sel].mean(1))) if sel.sum() > 5 else 0.0
        want = 2 ** (int(pitch) / 12)
        checks = {"finite": finite, "audible": rms_out > 0.1 * rms_in, "pitch_follows": corr >= 0.8,
                  "pitch_level": abs(np.log2(max(ratio, 1e-3) / want)) < 0.15, "voiced": voiced_kept >= 0.7,
                  "timbre_changed": timbre >= 8.0}
        checks = {k: bool(v) for k, v in checks.items()}
        return {"ok": True, "pass": all(checks.values()), "checks": checks, "f0_corr": round(corr, 3),
                "f0_ratio": round(ratio, 3), "voiced_kept": round(voiced_kept, 3), "timbre_dist": round(timbre, 1),
                "level_ratio": round(rms_out / rms_in, 2), "ms": conv_ms, "secs": round(len(audio) / 16000, 2)}

    def convert(self, src, dst, pitch=0, index_rate=0.6, protect=0.33, rms_mix=0.25):
        import soundfile as sf
        t0 = time.time()
        audio, sr = sf.read(src, dtype="float32", always_2d=False)
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        if sr != 16000:
            import librosa
            audio = librosa.resample(audio, orig_sr=sr, target_sr=16000)
        try:
            opt = self._convert_array(audio, pitch, index_rate, protect, rms_mix)
        except RuntimeError as e:
            # v0.17 GPU 메모리 부족(내장 AI 와 함께 쓰는 8GB GPU 등) — 캐시를 비우고 한 번 더, 그래도 안 되면 알림(클라이언트가 CPU 로 옮김)
            low = str(e).lower()
            if not any(k in low for k in ("out of memory", "could not allocate", "failed to allocate", "887a0005", "887a0006")):
                raise
            try:
                import torch
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
                import gc
                gc.collect()
                opt = self._convert_array(audio, pitch, index_rate, protect, rms_mix)
            except RuntimeError as e2:
                return {"ok": False, "error": f"gpu_oom: {str(e2)[:120]}"}
        sf.write(dst, opt, self.vc.tgt_sr, subtype="PCM_16")
        return {"ok": True, "ms": int((time.time() - t0) * 1000), "sr": int(self.vc.tgt_sr)}


def main() -> int:
    eng = Engine()
    out({"ok": True, "hello": "eve-rvc-worker"})
    # 표준입력을 바이트로 읽어 UTF-8 로 해석 (Windows 콘솔 없는 실행 파일은 기본이 cp949 라 한글 경로가 깨졌음)
    for raw in sys.stdin.buffer:
        try:
            job = json.loads(raw.decode("utf-8"))
            op = job.get("op")
            if op == "load":
                out(eng.load(job["model"], job.get("index", ""), job.get("device", "auto"), job.get("threads", 0),
                             job.get("pad_s", 0.3), job.get("mkldnn", True)))
            elif op == "convert":
                if eng.vc is None:
                    out({"ok": False, "error": "모델이 로드되지 않음"})
                    continue
                out(eng.convert(job["in"], job["out"], job.get("pitch", 0), job.get("index_rate", 0.6),
                                job.get("protect", 0.33), job.get("rms_mix", 0.25)))
            elif op == "warm":
                out(eng.warm(float(job.get("secs", 1.0))))
            elif op == "verify":
                out(eng.verify(job["in"], job.get("pitch", 0), job.get("index_rate", 0.6), job.get("protect", 0.33),
                               job.get("rms_mix", 0.25)))
            elif op == "selftest":   # 설치판 점검용: 음성 모델 없이 hubert·rmvpe·torch 로딩만 확인
                t0 = time.time()
                import torch
                base = _models_dir() / "rvcbase"
                sys.path.insert(0, str(_vendor_dir()))
                import infer.hubert as hub
                hub.HUBERT_MODEL_PATH = (base / "hubert_base").resolve()
                m = hub.load_hubert_model("cpu", False)
                from infer.rmvpe import RMVPE
                RMVPE(str(base / "rmvpe.pt"), is_half=False, device="cpu")
                out({"ok": True, "torch": torch.__version__, "cuda": torch.cuda.is_available(),
                     "hubert": type(m).__name__, "ms": int((time.time() - t0) * 1000)})
            elif op == "echo":       # 경로 전달 점검용 (한글 경로가 깨지지 않는지)
                out({"ok": True, "v": job.get("v"), "exists": os.path.exists(job.get("v", ""))})
            elif op == "ping":
                out({"ok": True})
            elif op == "quit":
                break
        except Exception as e:  # noqa: BLE001
            out({"ok": False, "error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-1500:]})
    return 0


if __name__ == "__main__":
    sys.exit(main())
