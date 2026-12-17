"""음성 합성(TTS) 엔진 — 교체 가능 구조.

공통 인터페이스
    available() -> (bool, 이유)       설치·사용 가능 여부
    synth(text) -> (bytes, mime)      한국어 문장 → 오디오
새 엔진은 TTSEngine 을 상속해 TTS_ENGINES 에 등록하면 설정(voice.tts_order)에서 고를 수 있습니다.

'browser' 엔진은 서버에서 소리를 만들지 않고, EVE 창(브라우저)의 내장 음성으로 읽게 합니다.
"""
from __future__ import annotations

import asyncio
import importlib.util
import os
import sys
import tempfile
import threading
import time
from pathlib import Path


class TTSEngine:
    name = "base"
    label = "-"
    offline = True

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.down_until = 0.0     # 실패 후 잠시 건너뛰기
        self.last_error = ""

    def available(self) -> tuple[bool, str]:
        return False, "미구현"

    async def synth(self, text: str, pitch: int = 0, timeout: float = 8, rate: int = 0) -> tuple[bytes, str]:  # pragma: no cover
        raise NotImplementedError

    def speed(self) -> float:
        return max(0.6, min(1.5, float(self.cfg.get("speed", 1.0) or 1.0)))

    def mark_down(self, err: str, secs: float = 60):
        self.last_error = err
        self.down_until = time.time() + secs


def _has(mod: str) -> bool:
    return importlib.util.find_spec(mod) is not None


class EdgeTTS(TTSEngine):
    """Microsoft Edge 신경망 음성. 한국어 원어민 발음(SunHi). 인터넷 필요."""
    name, label, offline = "edge", "Edge 신경망 음성 (온라인)", False

    def available(self):
        if not _has("edge_tts"):
            return False, "edge-tts 미설치 (pip install edge-tts)"
        if time.time() < self.down_until:
            return False, f"최근 연결 실패 — 잠시 후 재시도 ({self.last_error[:60]})"
        return True, self.cfg.get("edge_voice", "ko-KR-SunHiNeural")

    async def synth(self, text, pitch=0, timeout=8, rate=0):
        import edge_tts
        rate_s = f"{int(round((self.speed() - 1) * 100 + rate)):+d}%"
        com = edge_tts.Communicate(text, self.cfg.get("edge_voice", "ko-KR-SunHiNeural"), rate=rate_s,
                                   pitch=f"{int(round(pitch * 12)):+d}Hz")
        buf = bytearray()

        async def run():
            async for ch in com.stream():
                if ch["type"] == "audio":
                    buf.extend(ch["data"])
        await asyncio.wait_for(run(), timeout=timeout)
        if not buf:
            raise RuntimeError("음성 데이터 없음")
        return bytes(buf), "audio/mpeg"


class MeloTTS(TTSEngine):
    """MeloTTS 한국어(KR). 오프라인. 첫 실행 시 모델을 내려받아야 하며 이후 인터넷 불필요."""
    name, label = "melo", "MeloTTS 한국어 (오프라인)"
    _model = None
    _lock = threading.Lock()

    def available(self):
        if not _has("melo"):
            return False, "MeloTTS 미설치 (docs/VOICE.md 참고)"
        if time.time() < self.down_until:
            return False, self.last_error[:80]
        return True, "KR"

    def _load(self):
        with self._lock:
            if MeloTTS._model is None:
                from melo.api import TTS
                MeloTTS._model = TTS(language="KR", device=self.cfg.get("melo_device", "cpu"))
        return MeloTTS._model

    async def synth(self, text, pitch=0, timeout=30, rate=0):
        def run():
            m = self._load()
            spk = m.hps.data.spk2id["KR"]
            with tempfile.TemporaryDirectory() as d:
                out = Path(d) / "o.wav"
                with self._lock:
                    m.tts_to_file(text, spk, str(out), speed=1.05 * self.speed() * (1 + rate / 100), quiet=True)
                return out.read_bytes()
        return await asyncio.to_thread(run), "audio/wav"


class OSTTS(TTSEngine):
    """운영체제 내장 음성 (pyttsx3: Windows SAPI5 / Linux eSpeak). 한국어 음성이 있을 때만 사용."""
    name, label = "os", "운영체제 내장 음성 (오프라인)"
    _lock = threading.Lock()
    _voice_id = None

    def _find_korean(self):
        import pyttsx3
        eng = pyttsx3.init()
        for v in eng.getProperty("voices"):
            blob = f"{v.id} {v.name} {getattr(v, 'languages', '')}".lower()
            if any(k in blob for k in ("korean", "ko-kr", "ko_kr", "heami", "한국어")):
                return v.id
        return None

    def available(self):
        if not _has("pyttsx3"):
            return False, "pyttsx3 미설치"
        if sys.platform.startswith("linux"):
            return False, "Ubuntu eSpeak 한국어는 발음이 부자연스러워 사용하지 않음"
        try:
            with self._lock:
                if OSTTS._voice_id is None:
                    OSTTS._voice_id = self._find_korean() or ""
        except Exception as e:  # noqa: BLE001
            return False, f"OS 음성 초기화 실패: {e}"
        if not OSTTS._voice_id:
            return False, "OS에 한국어 음성이 없음 (Windows 설정 > 시간 및 언어 > 음성에서 한국어 추가)"
        return True, OSTTS._voice_id.split("\\")[-1]

    async def synth(self, text, pitch=0, timeout=10, rate=0):
        def run():
            import pyttsx3
            with self._lock:
                eng = pyttsx3.init()
                eng.setProperty("voice", OSTTS._voice_id)
                eng.setProperty("rate", int(185 * self.speed() * (1 + rate / 100)))
                fd, p = tempfile.mkstemp(suffix=".wav")
                os.close(fd)
                try:
                    eng.save_to_file(text, p)
                    eng.runAndWait()
                    return Path(p).read_bytes()
                finally:
                    os.unlink(p)
        return await asyncio.to_thread(run), "audio/wav"


class BrowserTTS(TTSEngine):
    """EVE 창(브라우저) 내장 음성. 서버는 문장만 보내고, 창이 읽습니다."""
    name, label = "browser", "EVE 창 내장 음성"

    def available(self):
        return True, "창(브라우저)에서 한국어 음성을 찾아 사용"


TTS_ENGINES = {c.name: c for c in (EdgeTTS, MeloTTS, OSTTS, BrowserTTS)}
