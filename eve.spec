# PyInstaller 설정 — MOBILITY LAB EVE (실행 파일 하나: 엔진 + 창 + RVC 작업자 '--rvc-worker')
import sys
from PyInstaller.utils.hooks import collect_all, collect_submodules

datas = [("eve/web", "eve/web"), ("rvc_vendor", "rvc_vendor"), ("eve/voice/assets", "eve/voice/assets")]
binaries, hidden = [], ["uvicorn.logging", "uvicorn.loops.auto", "uvicorn.protocols.http.auto",
                        "uvicorn.protocols.websockets.auto", "uvicorn.lifespan.on",
                        "pymavlink.dialects.v20.ardupilotmega", "pymavlink.dialects.v20.common"]
for pkg in ("faster_whisper", "ctranslate2", "webview", "edge_tts", "miniaudio", "sounddevice", "_sounddevice_data",
            "librosa", "parselmouth", "faiss", "torchfcpe", "local_attention", "hyper_connections", "einops",
            "transformers", "soundfile", "webrtcvad", "torch_directml", "keyring",
            "docx", "openpyxl", "pypdf", "lxml"):          # v0.8 문서 (python-docx 기본 서식 파일 포함)
    try:
        d, b, h = collect_all(pkg)
        datas += d; binaries += b; hidden += h
    except Exception:
        pass
if sys.platform == "win32":
    hidden += ["pyttsx3.drivers", "pyttsx3.drivers.sapi5", "comtypes", "clr", "keyring.backends.Windows", "win32ctypes"]
# 작업자가 동적으로 불러오는 RVC 모듈(rvc_vendor)이 쓰는 라이브러리
hidden += ["scipy.signal", "sklearn", "torchaudio", "av", "ffmpeg", "numba", "psutil", "sqlite3",
           "keyring.backends.SecretService", "keyring.backends.fail"]

a = Analysis(["run_eve.py"], pathex=["."], datas=datas, binaries=binaries, hiddenimports=hidden,
             excludes=["tkinter", "matplotlib", "pytest", "IPython", "gradio", "tensorboard"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="EVE", console=False,
          icon="installer/eve.ico" if sys.platform == "win32" else None)
coll = COLLECT(exe, a.binaries, a.datas, name="EVE")
