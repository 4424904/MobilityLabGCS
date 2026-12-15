"""음성 관리자: 설정된 우선순위대로 TTS/STT 엔진을 고르고, 실패하면 다음 엔진으로 넘깁니다."""
from __future__ import annotations

import logging

from .pronounce import normalize
from .stt.engines import STT_ENGINES
from .tts.engines import TTS_ENGINES
from .tts.rvc import RVCPost

log = logging.getLogger("eve.voice")


class VoiceManager:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.tts = [TTS_ENGINES[n](cfg) for n in cfg.get("tts_order", []) if n in TTS_ENGINES]
        if not any(e.name == "browser" for e in self.tts):
            self.tts.append(TTS_ENGINES["browser"](cfg))
        self.stt = [STT_ENGINES[n](cfg) for n in cfg.get("stt_order", []) if n in STT_ENGINES]
        self.rvc = RVCPost(cfg.get("rvc", {}))

    def tts_status(self):
        return [{"name": e.name, "label": e.label, "offline": e.offline,
                 "ok": (s := e.available())[0], "detail": s[1]} for e in self.tts]

    def stt_status(self):
        return [{"name": e.name, "label": e.label, "offline": e.offline,
                 "ok": (s := e.available())[0], "detail": s[1]} for e in self.stt]

    def active_tts(self) -> str:
        for e in self.tts:
            if e.available()[0]:
                return e.label
        return "-"

    def active_stt(self) -> str:
        for e in self.stt:
            if e.available()[0]:
                return e.label
        return "-"

    def server_stt(self):
        """서버에서 처리하는 STT 엔진 (없으면 None → 창에서 인식)."""
        for e in self.stt:
            if e.name != "browser" and e.available()[0]:
                return e
        return None

    async def synth(self, text: str) -> dict:
        """반환: {engine, speech, audio(bytes|None), mime, rvc}  audio 가 None 이면 창이 직접 읽음."""
        speech = normalize(text)
        for e in self.tts:
            ok, _ = e.available()
            if not ok:
                continue
            if e.name == "browser":
                return {"engine": e.name, "speech": speech, "audio": None, "mime": None, "rvc": False}
            try:
                audio, mime = await e.synth(speech)
            except Exception as ex:  # noqa: BLE001
                log.warning("TTS %s 실패: %s", e.name, ex)
                e.mark_down(str(ex))
                continue
            used_rvc = False
            if self.rvc.enabled and self.rvc.status()[0]:
                try:
                    audio, mime, used_rvc = await self.rvc.convert(audio, mime), "audio/wav", True
                except Exception as ex:  # noqa: BLE001
                    log.warning("RVC 변환 실패, 기본 음성 사용: %s", ex)
            return {"engine": e.name, "speech": speech, "audio": audio, "mime": mime, "rvc": used_rvc}
        return {"engine": "none", "speech": speech, "audio": None, "mime": None, "rvc": False}

    def close(self):
        self.rvc.close()
