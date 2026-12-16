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


class Engine:
    def __init__(self):
        self.vc = None
        self.np = None

    def load(self, model: str, index: str, device: str = "auto"):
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
            torch.set_num_threads(max(1, os.cpu_count() or 2))    # CPU 코어 전부 사용 (변환 1개씩 처리)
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
                "half": bool(self.cfg.is_half), "ms": int((time.time() - t0) * 1000)}

    def _convert_array(self, audio16k, pitch, index_rate, protect, rms_mix):
        np = self.np
        audio = audio16k.astype("float32")
        m = np.abs(audio).max() / 0.95
        if m > 1:
            audio = audio / m
        times = [0, 0, 0]
        opt = self.vc.pipeline.pipeline(
            self.vc.hubert_model, self.vc.net_g, 0, audio, times, int(pitch), "rmvpe",
            self.index if index_rate > 0 else "", float(index_rate), self.vc.if_f0, self.vc.tgt_sr,
            0, float(rms_mix), self.vc.version, float(protect))
        return opt

    def convert(self, src, dst, pitch=0, index_rate=0.6, protect=0.33, rms_mix=0.25):
        import soundfile as sf
        t0 = time.time()
        audio, sr = sf.read(src, dtype="float32", always_2d=False)
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        if sr != 16000:
            import librosa
            audio = librosa.resample(audio, orig_sr=sr, target_sr=16000)
        opt = self._convert_array(audio, pitch, index_rate, protect, rms_mix)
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
                out(eng.load(job["model"], job.get("index", ""), job.get("device", "auto")))
            elif op == "convert":
                if eng.vc is None:
                    out({"ok": False, "error": "모델이 로드되지 않음"})
                    continue
                out(eng.convert(job["in"], job["out"], job.get("pitch", 0), job.get("index_rate", 0.6),
                                job.get("protect", 0.33), job.get("rms_mix", 0.25)))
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
