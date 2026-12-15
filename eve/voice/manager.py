"""음성 관리자 v0.2.

말하기 순서
  문장 → 발음 정규화 → (캐시 확인) → 기본 TTS(한국어 원어민) → RVC 음색 변환 → 캐시 저장 → 재생
- 긴 답변은 문장 단위로 나눠, 첫 문장을 먼저 재생하는 동안 다음 문장을 만듭니다 (지연 단축).
- 긴급 경고(urgent)는 RVC 를 기다리지 않습니다: 캐시에 변환본이 있으면 그것, 없으면 기본 음성으로 즉시 재생하고
  변환본은 뒤에서 만들어 다음부터 사용합니다. → 경고가 RVC·AI 지연에 묶이지 않음.
- 자주 쓰는 경고 문구는 시작할 때 미리 변환해 캐시에 넣어 둡니다(사전 캐싱).
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import logging
import re
import time
from pathlib import Path

import numpy as np

from ..paths import cache_dir
from .pronounce import normalize
from .rvc_client import RVCClient
from .stt.engines import STT_ENGINES
from .tts.engines import TTS_ENGINES

log = logging.getLogger("eve.voice")
CACHE_MAX_MB = 400


def decode_audio(data: bytes, mime: str) -> tuple[np.ndarray, int]:
    if "wav" in (mime or ""):
        import soundfile as sf
        a, sr = sf.read(io.BytesIO(data), dtype="float32", always_2d=False)
        return (a.mean(axis=1) if a.ndim > 1 else a), sr
    import miniaudio
    d = miniaudio.decode(data, output_format=miniaudio.SampleFormat.FLOAT32, nchannels=1, sample_rate=24000)
    return np.frombuffer(d.samples, dtype=np.float32).copy(), 24000


def trim_silence(a: np.ndarray, sr: int, keep_ms: int = 60) -> np.ndarray:
    if len(a) == 0:
        return a
    thr = max(1e-3, float(np.abs(a).max()) * 0.02)
    idx = np.where(np.abs(a) > thr)[0]
    if len(idx) == 0:
        return a
    k = int(sr * keep_ms / 1000)
    return a[max(0, idx[0] - k): min(len(a), idx[-1] + k)]


def fade(a: np.ndarray, sr: int, ms: int = 12) -> np.ndarray:
    n = min(len(a) // 2, int(sr * ms / 1000))
    if n > 0:
        a = a.copy()
        a[:n] *= np.linspace(0, 1, n)
        a[-n:] *= np.linspace(1, 0, n)
    return a


def split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?。])\s+|\n+", text.strip())
    out = []
    for p in parts:
        p = p.strip()
        if not p:
            continue
        if out and len(out[-1]) < 12:   # 너무 짧은 문장은 앞과 합침 ("주의." 등)
            out[-1] += " " + p
        else:
            out.append(p)
    return out


class VoiceManager:
    def __init__(self, settings):
        self.settings = settings
        self.vcfg = settings.data["voice"]     # 설정 변경이 바로 반영되도록 같은 dict 참조
        self.tts = {n: c(self.vcfg) for n, c in TTS_ENGINES.items()}
        self.stt = {n: c({"whisper_model": "small"}) for n, c in STT_ENGINES.items()}
        self.rvc = RVCClient(settings)
        self.last_engine = "-"
        self.last_error = ""
        self.stats = {"cache_hit": 0, "synth": 0, "rvc": 0, "rvc_fail": 0}
        self._bg: asyncio.Queue | None = None

    # ---------- 상태 ----------
    def order(self):
        o = [n for n in self.vcfg.get("tts_order", []) if n in self.tts]
        return o + [n for n in self.tts if n not in o]

    def tts_status(self):
        return [{"name": n, "label": self.tts[n].label, "offline": self.tts[n].offline,
                 "ok": (s := self.tts[n].available())[0], "detail": s[1]} for n in self.order()]

    def stt_status(self):
        out = []
        for n, e in self.stt.items():
            ok, d = e.available()
            if n == "browser" and not self.settings.get("mic", "online_stt"):
                ok, d = False, "외부 음성 인식 꺼짐 (설정에서 허용 시 사용)"
            out.append({"name": n, "label": e.label, "offline": e.offline, "ok": ok, "detail": d})
        return out

    def server_stt(self):
        e = self.stt.get("whisper")
        return e if e and e.available()[0] else None

    def status(self):
        return {"tts": self.tts_status(), "stt": self.stt_status(), "rvc": self.rvc.status(),
                "last_engine": self.last_engine, "last_error": self.last_error, "stats": self.stats}

    # ---------- 캐시 ----------
    def _key(self, speech: str, engine: str, rvc: bool) -> str:
        v = self.vcfg
        parts = [speech, engine, v.get("edge_voice"), f"{v.get('speed', 1.0):.2f}", str(v.get("pitch", 0))]
        if rvc and self.rvc.model:
            st = self.rvc.model.stat()
            parts += [self.rvc.model.name, str(int(st.st_mtime)), str(v.get("rvc_index_rate")),
                      str(v.get("rvc_protect")), str(v.get("rvc_rms_mix"))]
        return hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:24]

    def _cache_get(self, key) -> tuple[np.ndarray, int] | None:
        p = cache_dir() / f"{key}.wav"
        if not p.exists():
            return None
        import soundfile as sf
        try:
            a, sr = sf.read(p, dtype="float32")
            p.touch()
            return a, sr
        except Exception:  # noqa: BLE001
            return None

    def _cache_put(self, key, a, sr):
        import soundfile as sf
        sf.write(cache_dir() / f"{key}.wav", a, sr, subtype="PCM_16")

    def trim_cache(self):
        files = sorted(cache_dir().glob("*.wav"), key=lambda p: p.stat().st_mtime)
        total = sum(p.stat().st_size for p in files)
        while files and total > CACHE_MAX_MB * 1e6:
            p = files.pop(0)
            total -= p.stat().st_size
            p.unlink(missing_ok=True)

    def clear_cache(self):
        for p in cache_dir().glob("*.wav"):
            p.unlink(missing_ok=True)

    # ---------- 합성 ----------
    async def _base(self, speech: str, pitch: int, urgent: bool) -> tuple[np.ndarray, int, str] | None:
        order = self.order()
        if urgent:  # 경고: 오프라인·빠른 엔진 먼저
            order = sorted(order, key=lambda n: 0 if n == "os" else 1)
        for n in order:
            e = self.tts[n]
            if n == "browser" or not e.available()[0]:
                continue
            try:
                data, mime = await e.synth(speech, pitch=pitch, timeout=4 if urgent else 8)
                a, sr = decode_audio(data, mime)
                return fade(trim_silence(a, sr), sr), sr, n
            except Exception as ex:  # noqa: BLE001
                log.warning("TTS %s 실패: %s", n, ex)
                msg = str(ex)
                if "connect" in msg.lower() or "timeout" in msg.lower() or isinstance(ex, asyncio.TimeoutError):
                    msg = "인터넷 연결 안 됨 → 다음 음성 엔진 사용"
                self.last_error = f"{e.label}: {msg[:100]}"
                e.mark_down(str(ex), 30)
        return None

    async def synth_sentence(self, sentence: str, urgent: bool = False) -> dict:
        """한 문장 → {pcm, sr, engine, rvc, cached} 또는 {pcm: None, speech} (창 음성으로 대체)"""
        speech = normalize(sentence)
        use_rvc = self.rvc.ready
        pitch = int(self.vcfg.get("pitch") or 0)
        order = [n for n in self.order() if n != "browser" and self.tts[n].available()[0]]
        # 캐시 (변환본 우선)
        for eng in order:
            if use_rvc and (hit := self._cache_get(self._key(speech, eng, True))):
                self.stats["cache_hit"] += 1
                return {"pcm": hit[0], "sr": hit[1], "engine": eng, "rvc": True, "cached": True, "speech": speech}
            if not use_rvc and (hit := self._cache_get(self._key(speech, eng, False))):
                self.stats["cache_hit"] += 1
                return {"pcm": hit[0], "sr": hit[1], "engine": eng, "rvc": False, "cached": True, "speech": speech}
        base = await self._base(speech, 0 if use_rvc else pitch, urgent)
        if base is None:
            return {"pcm": None, "speech": speech, "engine": "browser", "rvc": False, "cached": False}
        a, sr, eng = base
        self.stats["synth"] += 1
        self.last_engine = eng
        if use_rvc and not urgent:
            try:
                ca, csr = await asyncio.to_thread(self.rvc.convert, a, sr)
                ca = fade(trim_silence(ca, csr), csr)
                self._cache_put(self._key(speech, eng, True), ca, csr)
                self.stats["rvc"] += 1
                return {"pcm": ca, "sr": csr, "engine": eng, "rvc": True, "cached": False, "speech": speech}
            except Exception as ex:  # noqa: BLE001
                self.stats["rvc_fail"] += 1
                self.last_error = f"음색 변환 실패 → 기본 음성으로 재생: {str(ex)[:150]}"
                log.warning(self.last_error)
        if urgent and use_rvc:
            self.schedule_prewarm([sentence])   # 다음번엔 변환본 사용
        self._cache_put(self._key(speech, eng, False), a, sr)
        return {"pcm": a, "sr": sr, "engine": eng, "rvc": False, "cached": False, "speech": speech}

    # ---------- 사전 캐싱 ----------
    def schedule_prewarm(self, sentences: list[str]):
        if self._bg is None:
            return
        for s in sentences:
            self._bg.put_nowait(s)

    async def prewarm_loop(self, busy=lambda: False):
        self._bg = asyncio.Queue()
        while True:
            s = await self._bg.get()
            while not self.rvc.ready or busy():
                await asyncio.sleep(1.0)
            speech = normalize(s)
            order = [n for n in self.order() if n != "browser" and self.tts[n].available()[0]]
            if not order or self._cache_get(self._key(speech, order[0], True)):
                continue
            try:
                await self.synth_sentence(s, urgent=False)
            except Exception:  # noqa: BLE001
                pass
            await asyncio.sleep(0.2)

    def close(self):
        self.rvc.close()
