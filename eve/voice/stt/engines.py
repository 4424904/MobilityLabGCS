"""음성 인식(STT) 엔진 — 교체 가능 구조.

    available() -> (bool, 이유)
    transcribe(audio_bytes) -> str
'browser' 는 서버가 아니라 EVE 창의 Web Speech API 로 인식합니다 (Chrome/Edge, 인터넷 필요).
"""
from __future__ import annotations

import asyncio
import importlib.util
import tempfile
import threading
from pathlib import Path

# 관제 용어를 미리 알려 주면 인식률이 좋아집니다
DOMAIN_PROMPT = ("이브, 일번 기체, 이번 기체, 배터리, 고도, 속도, 지피에스, 위성, 통신, 풍속, 경고, "
                 "복귀, 착륙, 이륙, 시나리오, 에이씨에이씨티, 모빌리티랩")


class STTEngine:
    name, label, offline = "base", "-", True

    def __init__(self, cfg: dict):
        self.cfg = cfg

    def available(self):
        return False, "미구현"

    async def transcribe(self, audio: bytes) -> str:  # pragma: no cover
        raise NotImplementedError


class WhisperSTT(STTEngine):
    """faster-whisper (오프라인). 모델은 첫 사용 시 내려받거나 whisper_model 에 로컬 폴더 지정."""
    name, label = "whisper", "Whisper 음성 인식 (오프라인)"
    _model = None
    _lock = threading.Lock()

    def model_path(self):
        from ...paths import models_dir
        p = models_dir() / "whisper-small"
        return str(p) if (p / "model.bin").exists() else None

    def available(self):
        if importlib.util.find_spec("faster_whisper") is None:
            return False, "faster-whisper 미설치"
        if not self.model_path():
            return False, "내장 음성 인식 모델(whisper-small) 없음"
        st = "준비됨" if WhisperSTT._model else "첫 사용 시 로딩"
        return True, f"Whisper small · 오프라인 · {st}"

    def _load(self):
        with self._lock:
            if WhisperSTT._model is None:
                from faster_whisper import WhisperModel
                import os
                WhisperSTT._model = WhisperModel(self.model_path(), device="cpu", compute_type="int8",
                                                 cpu_threads=max(1, min(4, (os.cpu_count() or 2) - 1)))
        return WhisperSTT._model

    def preload(self):
        self._load()

    def transcribe_array(self, audio, fast: bool = False) -> str:
        m = self._load()
        segs, _ = m.transcribe(audio, language="ko", vad_filter=not fast, beam_size=1 if fast else 4,
                               initial_prompt=DOMAIN_PROMPT, condition_on_previous_text=False,
                               without_timestamps=True)
        return " ".join(s.text.strip() for s in segs).strip()

    async def transcribe(self, audio):
        def run():
            m = self._load()
            with tempfile.TemporaryDirectory() as d:
                p = Path(d) / "in.wav"
                p.write_bytes(audio)
                segs, _ = m.transcribe(str(p), language="ko", vad_filter=True, beam_size=5,
                                       initial_prompt=DOMAIN_PROMPT)
                return " ".join(s.text.strip() for s in segs).strip()
        return await asyncio.to_thread(run)


class BrowserSTT(STTEngine):
    name, label, offline = "browser", "EVE 창 음성 인식 (Chrome/Edge, 온라인)", False

    def available(self):
        return True, "창에서 Web Speech API 사용 (지원 브라우저·인터넷 필요)"


STT_ENGINES = {c.name: c for c in (WhisperSTT, BrowserSTT)}
