"""음성 관리자 v0.2.2 — '하나의 목소리' 원칙.

음색 일관성 규칙 (Winter 등 RVC 모델이 설정되어 있을 때 = 엄격 모드)
  1. 일반 대화·시작/종료 안내·능동 안내는 **반드시 변환 음성**으로만 재생합니다.
     - 모델을 불러오는 중이면 끝날 때까지 기다립니다 (최대 3분).
     - 변환이 실패하면 기본 음성으로 바꿔 말하지 않고, 소리 없이 화면에 오류 원인을 표시합니다.
  2. 긴급 경고는 누락되면 안 되므로:
     ① 미리 만들어 둔 변환 음성(사전 생성) → ② 즉석 변환(최대 alert_wait_s 초) →
     ③ 기본 음성(표시: '기본 음성 대체') → ④ 경보음 + 화면 표시   순서로 반드시 소리를 냅니다.
     ③·④가 쓰이면 뒤에서 변환본을 만들어 다음부터는 변환 음성이 나옵니다.
  3. 캐시 분리: voice_cache/base/ (기본 음성) 와 voice_cache/rvc/<모델 지문>/ (변환 음성).
     모델 파일·인덱스·음색 설정이 바뀌면 지문이 바뀌어 새 캐시를 쓰고, 이전 모델 캐시는 지웁니다.
  4. 캐시 형식이 바뀐 버전으로 업데이트하면 기존 캐시를 모두 지우고 다시 만듭니다.
RVC 를 끄거나 모델이 없으면 기본 음성으로 말합니다 (사용자 선택이므로 엄격 모드 아님).
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import logging
import re
import shutil
import time
from pathlib import Path

import numpy as np

from ..paths import cache_dir
from .pronounce import normalize, speech_text
from .rvc_client import RVCClient, resolve_model
from .stt.engines import STT_ENGINES
from .tts.engines import TTS_ENGINES

log = logging.getLogger("eve.voice")
CACHE_SCHEMA = "3"
CACHE_MAX_MB = 600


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


def speech_db(a: np.ndarray) -> float:
    """말소리 부분의 크기(dBFS) — 쉼 구간은 빼고 잼"""
    if a is None or len(a) == 0:
        return -90.0
    v = a[np.abs(a) > 0.01]
    if len(v) < 200:
        v = a
    return float(20 * np.log10(np.sqrt(np.mean(v.astype(np.float64) ** 2)) + 1e-9))


class LevelMatcher:
    """v0.17 한 답 안의 문장(조각)별 소리 크기를 맞춤 — 음색 변환은 조각마다 따로라 문장마다 크기가 들쭉날쭉했음.
    목표는 지금 Winter 출력 평균(약 -16 dBFS, 개발 PC 측정)으로 두고 조각마다 이득을 ±4 dB 안에서만 조정(속삭임·강조 같은 차이는 남김), 클리핑 방지"""
    def __init__(self, target_db: float = -16.0, max_gain_db: float = 4.0):
        self.target, self.max_gain = target_db, max_gain_db

    def apply(self, a: np.ndarray, sr: int = 0) -> np.ndarray:
        if a is None or len(a) == 0:
            return a
        g_db = max(-self.max_gain, min(self.max_gain, self.target - speech_db(a)))
        out = a.astype(np.float32) * float(10 ** (g_db / 20))
        peak = float(np.abs(out).max()) if len(out) else 0.0
        if peak > 0.98:
            out *= 0.98 / peak
        return out


def beep(level: str = "warning") -> tuple[np.ndarray, int]:
    """모든 음성 경로가 실패했을 때의 최후 경보음 (경고 누락 방지)"""
    sr = 24000
    tones = ([(880, 0.16), (0, 0.08), (880, 0.16), (0, 0.08), (660, 0.3)] if level == "warning"
             else [(740, 0.2), (0, 0.1), (740, 0.2)])
    out = []
    for f, d in tones:
        t = np.arange(int(sr * d)) / sr
        out.append(fade((0.35 * np.sin(2 * np.pi * f * t)).astype(np.float32), sr, 8) if f
                   else np.zeros(len(t), np.float32))
    return np.concatenate(out), sr


def split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?。])\s+|\n+", text.strip())
    out = []
    for p in parts:
        p = p.strip()
        if not p:
            continue
        if out and len(out[-1]) < 12:   # "주의." 같은 짧은 문장은 다음과 합침
            out[-1] += " " + p
        else:
            out.append(p)
    return out


# 외부 음성 합성으로 보내지 않을 문장 — 연락처·금액·계좌·좌표·긴 숫자·계약·급여·비밀번호 등
SENSITIVE_SPEECH = re.compile(r"(\d{4,}|\d+\s*(만\s*)?원|@|계좌|비밀번호|암호|주민|사업자\s*등록|연락처|전화번호|주소|계약|급여|연봉|"
                              r"투자|매출|견적|좌표|위도|경도|토큰|api\s*키|키\s*값)", re.I)


class VoiceManager:
    def __init__(self, settings):
        self.settings = settings
        self.vcfg = settings.data["voice"]
        self.tts = {n: c(self.vcfg) for n, c in TTS_ENGINES.items()}
        self.stt = {n: c({"whisper_model": "small"}) for n, c in STT_ENGINES.items()}
        self.rvc = RVCClient(settings)
        self.last_engine = "-"
        self.last_error = ""
        self.stats = {"winter": 0, "winter_cached": 0, "base": 0, "alert_fallback": 0, "beep": 0,
                      "error": 0, "rvc_fail": 0, "cache_hit": 0, "rvc": 0}
        self.prewarm = {"total": 0, "done": 0, "failed": 0, "running": False}
        self._bg: asyncio.PriorityQueue | None = None
        self._early: list = []
        self._pending: set = set()
        self._sensitive: set = set()          # v0.13 원문 기준 민감 문장(읽기용으로 바뀐 형태) — 외부 음성 합성에 보내지 않음
        self._init_cache()

    # ---------- 캐시 ----------
    def _init_cache(self):
        root = cache_dir()
        mark = root / "SCHEMA"
        if not mark.exists() or mark.read_text().strip() != CACHE_SCHEMA:
            for p in root.iterdir():
                if p.is_dir():
                    shutil.rmtree(p, ignore_errors=True)
                else:
                    p.unlink(missing_ok=True)
            mark.write_text(CACHE_SCHEMA)
            log.info("음성 캐시 초기화 (형식 %s)", CACHE_SCHEMA)
        (root / "base").mkdir(exist_ok=True)
        (root / "rvc").mkdir(exist_ok=True)

    def fingerprint(self) -> str | None:
        """모델·인덱스 파일과 음색 설정의 지문 — 바뀌면 새 캐시 폴더"""
        m = resolve_model(self.vcfg.get("rvc_model") or "")
        if not m:
            return None
        from .rvc_client import resolve_index
        i = resolve_index(m, self.vcfg.get("rvc_index") or "")
        v = self.vcfg
        parts = [m.name, m.stat().st_size, int(m.stat().st_mtime)]
        if i:
            parts += [i.name, i.stat().st_size, int(i.stat().st_mtime)]
        parts += [v.get("rvc_index_rate"), v.get("rvc_protect"), v.get("rvc_rms_mix"), v.get("pitch")]
        return hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:12]

    def rvc_cache_dir(self) -> Path | None:
        fp = self.fingerprint()
        if not fp:
            return None
        d = cache_dir() / "rvc" / fp
        d.mkdir(parents=True, exist_ok=True)
        return d

    def drop_old_rvc_caches(self):
        cur = self.fingerprint()
        for d in (cache_dir() / "rvc").iterdir():
            if d.is_dir() and d.name != cur:
                shutil.rmtree(d, ignore_errors=True)

    def _key(self, speech: str, engine: str) -> str:
        v = self.vcfg
        raw = "|".join(map(str, [speech, engine, v.get("edge_voice"), f"{float(v.get('speed', 1.0)):.2f}"]))
        return hashlib.sha1(raw.encode()).hexdigest()[:24]

    @staticmethod
    def _get(path: Path):
        if not path.exists():
            return None
        import soundfile as sf
        try:
            a, sr = sf.read(path, dtype="float32")
            path.touch()
            return a, sr
        except Exception:  # noqa: BLE001
            path.unlink(missing_ok=True)
            return None

    @staticmethod
    def _put(path: Path, a, sr):
        import soundfile as sf
        tmp = path.with_name(path.stem + ".tmp.wav")
        sf.write(tmp, a, sr, subtype="PCM_16")
        tmp.replace(path)

    def _rate_cached(self, speech: str, rate: int):
        d = self.rvc_cache_dir()
        if not d:
            return None
        for n in self.order():
            hit = self._get(d / f"{self._key(speech, n)}_r{rate:+d}.wav")
            if hit:
                return hit[0], hit[1], n
        return self.rvc_cached(speech) if abs(rate) <= 4 else None     # 아주 작은 차이면 이미 있는 음성 재사용 (지연 없이)

    def rvc_cached(self, speech: str):
        d = self.rvc_cache_dir()
        if not d:
            return None
        for eng in self.order():   # 엔진 사용 가능 여부와 무관 → 오프라인에서도 저장된 변환 음성 사용
            hit = self._get(d / f"{self._key(speech, eng)}.wav")
            if hit:
                return hit[0], hit[1], eng
        return None

    def trim_cache(self):
        files = sorted(cache_dir().rglob("*.wav"), key=lambda p: p.stat().st_mtime)
        total = sum(p.stat().st_size for p in files)
        while files and total > CACHE_MAX_MB * 1e6:
            p = files.pop(0)
            total -= p.stat().st_size
            p.unlink(missing_ok=True)

    def clear_cache(self):
        for sub in ("base", "rvc"):
            shutil.rmtree(cache_dir() / sub, ignore_errors=True)
            (cache_dir() / sub).mkdir(exist_ok=True)

    def cache_count(self) -> int:
        d = self.rvc_cache_dir()
        return len(list(d.glob("*.wav"))) if d else 0

    def has_ready(self, sentence: str) -> bool:
        """지연 없이 같은 목소리로 바로 낼 수 있는 문장인지 (맞장구용)"""
        speech = normalize(speech_text(sentence))
        if self.strict():
            return self.rvc_cached(speech) is not None
        return any((cache_dir() / "base" / f"{self._key(speech, n)}.wav").exists() for n in self.order())

    # ---------- 상태 ----------
    def order(self):
        o = [n for n in self.vcfg.get("tts_order", []) if n in self.tts]
        return o + [n for n in self.tts if n not in o]

    def strict(self) -> bool:
        """RVC 가 켜져 있고 모델이 있으면 '항상 같은 목소리' 모드"""
        return bool(self.vcfg.get("rvc_enabled")) and resolve_model(self.vcfg.get("rvc_model") or "") is not None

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
        return {"tts": self.tts_status(), "stt": self.stt_status(), "rvc": self.rvc.status(), "strict": self.strict(),
                "last_engine": self.last_engine, "last_error": self.last_error, "stats": self.stats, "timings": getattr(self, "timings", {}),
                "prewarm": {**self.prewarm, "cached": self.cache_count()}}

    # ---------- 기본 음성 ----------
    def online_ok(self, speech: str) -> bool:
        """v0.13 외부 음성 합성으로 이 문장을 보내도 되는가 — 사용자가 허용했고, 민감해 보이는 문장이 아닐 때만"""
        return bool(self.vcfg.get("online_tts")) and not SENSITIVE_SPEECH.search(speech or "") and speech not in self._sensitive

    async def _base(self, speech: str, pitch: int, timeout: float, rate: int = 0) -> tuple[np.ndarray, int, str] | None:
        for n in self.order():
            e = self.tts[n]
            if n == "browser":
                continue
            key = self._key(speech, n) + (f"_r{rate:+d}" if rate else "")
            path = cache_dir() / "base" / f"{key}.wav"
            hit = self._get(path) if pitch == 0 else None
            if hit:
                return hit[0], hit[1], n          # 이미 만들어 둔 음성 — 다시 보내지 않음
            if not e.offline and not self.online_ok(speech):
                self.stats["online_blocked"] = self.stats.get("online_blocked", 0) + 1
                continue                          # 동의 없음 또는 민감 문장 → 외부 전송 안 함, 오프라인 엔진으로
            if not e.available()[0]:
                continue
            try:
                data, mime = await e.synth(speech, pitch=pitch, timeout=timeout, rate=rate)
                a, sr = decode_audio(data, mime)
                a = fade(trim_silence(a, sr), sr)
                if pitch == 0:
                    self._put(path, a, sr)
                self.last_engine = n
                return a, sr, n
            except Exception as ex:  # noqa: BLE001
                msg = str(ex)
                if "connect" in msg.lower() or isinstance(ex, (asyncio.TimeoutError, TimeoutError)):
                    msg = "인터넷 연결 안 됨"
                self.last_error = f"{e.label}: {msg[:100]}"
                log.warning("TTS %s 실패: %s", n, ex)
                e.mark_down(msg, 30)
        return None

    async def _convert(self, speech: str, a, sr, eng, prio: int = 1, rate: int = 0, order: float | None = None):
        ca, csr = await asyncio.to_thread(self.rvc.convert, a, sr, 90, prio, order)
        ca = fade(trim_silence(ca, csr), csr)
        d = self.rvc_cache_dir()
        if d:
            self._put(d / f"{self._key(speech, eng)}{f'_r{rate:+d}' if rate else ''}.wav", ca, csr)
        self.stats["rvc"] += 1
        return ca, csr

    # ---------- 한 문장 ----------
    async def synth_sentence(self, sentence: str, urgent: bool = False, level: str = "info", prio: int = 1,
                             rate: int = 0, order: float | None = None) -> dict:
        """rate: 인격 상태에 따른 말 속도 보정(%, ±6 이내). 0 이면 기존 캐시·사전 생성 음성을 그대로 씀"""
        rate = max(-8, min(8, int(rate or 0)))
        """반환: pcm, sr, voice('winter'|'base'|'beep'|'window'|None), why, error"""
        speech = normalize(speech_text(sentence))
        if SENSITIVE_SPEECH.search(sentence or ""):      # 숫자를 한글로 읽기 전 원문으로 판단
            self._sensitive.add(speech)
        r = {"speech": speech, "text": sentence, "pcm": None, "sr": None, "voice": None, "why": "", "error": None,
             "engine": None}
        if not self.strict():
            base = await self._base(speech, int(self.vcfg.get("pitch") or 0), 8, 0 if urgent else rate)
            if base:
                self.stats["base"] += 1
                return {**r, "pcm": base[0], "sr": base[1], "voice": "base", "engine": base[2],
                        "why": "음색 변환 꺼짐" if not self.vcfg.get("rvc_enabled") else "음성 모델 없음"}
            if urgent:
                a, s = beep(level)
                self.stats["beep"] += 1
                return {**r, "pcm": a, "sr": s, "voice": "beep", "why": "기본 음성 엔진 없음 → 경보음"}
            return {**r, "voice": "window", "why": "기본 음성 엔진 없음 → 창 음성"}

        # ---- 엄격 모드: 항상 변환 음성 ----
        hit = self.rvc_cached(speech) if not rate else self._rate_cached(speech, rate)
        if hit:
            self.stats["winter_cached"] += 1
            self.stats["cache_hit"] += 1
            return {**r, "pcm": hit[0], "sr": hit[1], "voice": "winter", "engine": hit[2],
                    "why": "사전 생성·저장된 변환 음성"}

        if urgent:   # 긴급 경고: 반드시 소리를 냄
            if self.rvc.ready:
                base = await self._base(speech, 0, 3)
                if base:
                    a, sr, eng = base
                    task = asyncio.ensure_future(self._convert(speech, a, sr, eng, prio=0))
                    try:
                        ca, csr = await asyncio.wait_for(asyncio.shield(task),
                                                         timeout=float(self.vcfg.get("alert_wait_s", 2.5)))
                        self.stats["winter"] += 1
                        return {**r, "pcm": ca, "sr": csr, "voice": "winter", "engine": eng, "why": "즉석 변환"}
                    except asyncio.TimeoutError:
                        task.add_done_callback(lambda t: t.exception())   # 뒤에서 완료되면 캐시에 저장
                        why = "변환 대기 시간 초과"
                    except Exception as ex:  # noqa: BLE001
                        why = f"변환 실패: {str(ex)[:60]}"
                        self.stats["rvc_fail"] += 1
                    self.stats["alert_fallback"] += 1
                    return {**r, "pcm": a, "sr": sr, "voice": "base", "engine": eng,
                            "why": f"긴급 경고 — 기본 음성 대체 ({why}), 다음부터 변환 음성"}
            else:
                base = await self._base(speech, 0, 3)
                self.schedule_prewarm([sentence], front=True)
                if base:
                    self.stats["alert_fallback"] += 1
                    return {**r, "pcm": base[0], "sr": base[1], "voice": "base", "engine": base[2],
                            "why": f"긴급 경고 — 기본 음성 대체 (음색 변환 {self.rvc.state})"}
            a, s = beep(level)
            self.stats["beep"] += 1
            return {**r, "pcm": a, "sr": s, "voice": "beep", "why": "긴급 경고 — 음성 엔진 모두 실패 → 경보음"}

        # 일반 음성: 변환 음성만. 실패 시 기본 음성으로 바꾸지 않고 오류 표시
        t0 = time.time()
        while self.rvc.state == "loading" and time.time() - t0 < 180:
            await asyncio.sleep(0.25)
        if not self.rvc.ready:
            self.stats["error"] += 1
            return {**r, "error": f"음색 변환 사용 불가 — {self.rvc.detail}"}
        base = await self._base(speech, 0, 8, rate)
        if not base:
            self.stats["error"] += 1
            return {**r, "error": f"기본 음성 생성 실패 — {self.last_error or '사용 가능한 한국어 음성 엔진 없음'}"}
        a, sr, eng = base
        t_base = time.time()
        try:
            ca, csr = await self._convert(speech, a, sr, eng, prio=prio, rate=rate, order=order)
        except Exception as ex:  # noqa: BLE001
            self.stats["rvc_fail"] += 1
            self.stats["error"] += 1
            self.last_error = f"음색 변환 실패: {str(ex)[:150]}"
            return {**r, "error": self.last_error}
        self.stats["winter"] += 1
        self.timing(tts_ms=(t_base - t0) * 1000, rvc_ms=(time.time() - t_base) * 1000, secs=len(ca) / csr)
        return {**r, "pcm": ca, "sr": csr, "voice": "winter", "engine": eng, "why": "변환",
                "tts_ms": int((t_base - t0) * 1000), "rvc_ms": int((time.time() - t_base) * 1000)}

    def timing(self, **kw):
        """v0.15 음성 처리 시간 기록 (최근 값 + 이동 평균) — 설정 화면·검증 보고서에 그대로 표시"""
        tm = self.__dict__.setdefault("timings", {})
        for k, v in kw.items():
            if v is None:
                continue
            v = float(v)
            tm["last_" + k] = round(v, 2)
            tm["avg_" + k] = round(v if ("avg_" + k) not in tm else tm["avg_" + k] * 0.7 + v * 0.3, 2)
            tm["n_" + k] = tm.get("n_" + k, 0) + 1

    # ---------- 사전 생성 ----------
    def schedule_prewarm(self, sentences: list[str], front: bool = False):
        if self._bg is None:
            self._early += list(sentences)
            return
        for s in sentences:
            if s not in self._pending:
                self._pending.add(s)
                self.prewarm["total"] += 1
                self._bg.put_nowait((0 if front else 1, time.time(), s))

    def restart_prewarm(self, sentences: list[str]):
        """모델·설정 변경 시: 이전 캐시 정리 + 경고 문구 다시 생성"""
        self.drop_old_rvc_caches()
        self.prewarm.update({"total": len(self._pending), "done": 0, "failed": 0})
        self.schedule_prewarm(sentences)

    async def prewarm_loop(self):
        self._bg = asyncio.PriorityQueue()
        if self._early:
            early, self._early = self._early, []
            self.schedule_prewarm(early)
        while True:
            _, _, s = await self._bg.get()
            self.prewarm["running"] = True
            while self.rvc.state == "loading":
                await asyncio.sleep(1.0)
            speech = normalize(speech_text(s))
            try:
                if self.strict() and self.rvc.ready and not self.rvc_cached(speech):
                    base = await self._base(speech, 0, 10)
                    if base is None:
                        raise RuntimeError("기본 음성 없음 (인터넷 연결 확인)")
                    await self._convert(speech, *base, prio=3)
                self.prewarm["done"] += 1
            except Exception as ex:  # noqa: BLE001
                self.prewarm["failed"] += 1
                log.warning("사전 생성 실패 '%s': %s", s, ex)
            self._pending.discard(s)
            self.prewarm["running"] = not self._bg.empty()
            from .. import perf
            if perf.light(self.settings):
                await asyncio.sleep(1.5)          # v0.18.1 가볍게: 미리 만들기 사이사이 쉬어 시작 직후 PC 가 버벅이지 않게

    def close(self):
        self.rvc.close()
