"""RVC 음색 변환 후처리 (선택 기능).

동작: [기본 TTS(한국어 발음)] → wav → [RVC 음색 변환] → wav
- 발음·억양은 기본 TTS 것이 그대로 유지되고 '목소리 색'만 바뀝니다.
  따라서 한국어 발음을 좋게 하려면 기본 TTS를 한국어 원어민 엔진(edge SunHi, MeloTTS KR)으로 두세요.
- RVC는 PyTorch 가 필요해 무겁기 때문에 EVE 본체와 분리된 '작업자 프로세스'로 돌립니다
  (tools/rvc_worker.py, 별도 Python 3.10 가상환경). EVE 본체에는 torch 가 없어도 됩니다.
- 모델 파일(.pth/.index)은 배포본에 포함하지 않습니다. 사용자가 경로를 지정합니다.
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

from ...config import app_root


class RVCPost:
    def __init__(self, cfg: dict):
        self.cfg = cfg or {}
        self.proc: subprocess.Popen | None = None
        self.lock = threading.Lock()
        self.last_error = ""

    @property
    def enabled(self) -> bool:
        return bool(self.cfg.get("enabled"))

    def _python(self) -> str | None:
        p = self.cfg.get("python") or ""
        if p:
            return p if Path(p).exists() else None
        for cand in (app_root() / "rvc-env" / "Scripts" / "python.exe", app_root() / "rvc-env" / "bin" / "python"):
            if cand.exists():
                return str(cand)
        return None

    def status(self) -> tuple[bool, str]:
        if not self.enabled:
            return False, "사용 안 함"
        for k in ("model",):
            if not self.cfg.get(k) or not Path(self.cfg[k]).exists():
                return False, f"모델 파일 없음: {self.cfg.get(k) or '(경로 미지정)'}"
        if not self._python():
            return False, "RVC 실행 환경(rvc-env) 없음 — scripts/install_rvc 실행 필요"
        if shutil.which("ffmpeg") is None:
            return False, "ffmpeg 미설치"
        if self.last_error:
            return False, f"최근 오류: {self.last_error[:80]}"
        return True, Path(self.cfg["model"]).name

    def _ensure(self):
        if self.proc and self.proc.poll() is None:
            return
        worker = app_root() / "tools" / "rvc_worker.py"
        args = [self._python(), "-u", str(worker), "--model", self.cfg["model"],
                "--index", self.cfg.get("index") or "", "--pitch", str(self.cfg.get("pitch", 0)),
                "--index-rate", str(self.cfg.get("index_rate", 0.6)), "--protect", str(self.cfg.get("protect", 0.33)),
                "--f0", self.cfg.get("f0_method", "rmvpe"), "--device", self.cfg.get("device", "cpu"),
                "--version", str(self.cfg.get("version", "auto"))]
        self.proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     text=True, encoding="utf-8",
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        ready = self.proc.stdout.readline()   # 모델 로딩 완료 신호
        if not ready.startswith("{"):
            err = self.proc.stderr.read()[-400:] if self.proc.poll() is not None else ready
            raise RuntimeError(f"RVC 작업자 시작 실패: {err}")
        info = json.loads(ready)
        if not info.get("ok"):
            raise RuntimeError(info.get("error", "RVC 작업자 오류"))

    def convert_sync(self, audio: bytes, mime: str) -> bytes:
        ext = ".mp3" if "mpeg" in mime else ".wav"
        with self.lock, tempfile.TemporaryDirectory() as d:
            src, dst = Path(d) / f"in{ext}", Path(d) / "out.wav"
            src.write_bytes(audio)
            self._ensure()
            self.proc.stdin.write(json.dumps({"in": str(src), "out": str(dst)}) + "\n")
            self.proc.stdin.flush()
            res = json.loads(self.proc.stdout.readline() or "{}")
            if not res.get("ok"):
                raise RuntimeError(res.get("error", "변환 실패"))
            return dst.read_bytes()

    async def convert(self, audio: bytes, mime: str) -> bytes:
        try:
            out = await asyncio.to_thread(self.convert_sync, audio, mime)
            self.last_error = ""
            return out
        except Exception as e:  # noqa: BLE001
            self.last_error = str(e)
            raise

    def close(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()


def env_flag(name: str) -> bool:
    return os.environ.get(name, "").lower() in ("1", "true", "yes")
