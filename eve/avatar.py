"""아바타 연동 정보 (v0.4.1) — 향후 3D 홀로그램 아바타의 립싱크·표정 구동용.

EVE 는 아바타를 그리지 않습니다. 대신 실제로 재생되는 음성과 AI 상태를 표준 형식으로 내보내고,
아바타 프로그램(Unity·Unreal·Three.js 등)은 ws://127.0.0.1:<포트>/ws/avatar 에 접속해 받아 쓰면 됩니다.
자세한 형식: docs/AVATAR_API.md

- 표정(emotion): neutral · focused · thinking · listening · positive · concern · alert · curious
- 입모양(viseme): 한국어 모음 기준 6종 — A(아) E(에·애) I(이) O(오) U(우·으) M(입술 닫힘: ㅁ·ㅂ·ㅍ) + X(쉼)
- 음량 포락선(envelope): 50 fps, 0~1 — 입 벌림 크기·빛 세기 등에 직접 사용
"""
from __future__ import annotations

import re

import numpy as np

AVATAR_API_VERSION = "1.1"   # 1.1: utterance 에 8개 주파수 대역(bands) 추가
FPS = 50
EMOTIONS = ("neutral", "focused", "thinking", "listening", "positive", "concern", "alert", "curious")
VISEMES = {"A": "아 — 크게 벌림", "E": "에 — 옆으로 벌림", "I": "이 — 좁게 옆으로", "O": "오 — 둥글게",
           "U": "우·으 — 작게 오므림", "M": "ㅁ·ㅂ·ㅍ — 입술 닫힘", "X": "쉼 — 다문 입"}

# 중성(모음) 21자 → 입모양
_JUNG = "ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ"
_V = {"ㅏ": "A", "ㅑ": "A", "ㅘ": "A", "ㅓ": "A", "ㅕ": "A", "ㅝ": "A",
      "ㅐ": "E", "ㅒ": "E", "ㅔ": "E", "ㅖ": "E", "ㅙ": "E", "ㅞ": "E",
      "ㅣ": "I", "ㅢ": "I", "ㅟ": "I",
      "ㅗ": "O", "ㅛ": "O", "ㅚ": "O",
      "ㅜ": "U", "ㅠ": "U", "ㅡ": "U"}
_BILABIAL_CHO = {6, 7, 8, 17}      # ㅁ ㅂ ㅃ ㅍ (초성 번호)


def syllable_visemes(text: str) -> list[list[str]]:
    """음절마다 [초성 입술 닫힘?(M), 모음 입모양] 목록. 한글 외 문자는 무시, 문장 부호는 쉼(X)"""
    out = []
    for ch in text:
        code = ord(ch) - 0xAC00
        if 0 <= code < 11172:
            cho, jung = code // 588, (code % 588) // 28
            seq = (["M"] if cho in _BILABIAL_CHO else []) + [_V.get(_JUNG[jung], "A")]
            out.append(seq)
        elif ch in ",.!?…":
            out.append(["X"])
    return out


def envelope(pcm: np.ndarray, sr: int, fps: int = FPS) -> list[float]:
    """재생 음성의 크기(0~1) — 50 fps"""
    if pcm is None or len(pcm) == 0:
        return []
    hop = max(1, int(sr / fps))
    n = len(pcm) // hop
    if n == 0:
        return []
    fr = pcm[: n * hop].reshape(n, hop)
    rms = np.sqrt(np.mean(fr ** 2, axis=1))
    peak = float(np.percentile(rms, 95)) or 1.0
    return [round(float(x), 3) for x in np.clip(rms / peak, 0, 1)]


BAND_EDGES = np.geomspace(90, 7500, 9)      # 8개 대역 경계 (Hz, 로그 간격: 저음 → 고음)


def bands(pcm: np.ndarray, sr: int, fps: int = FPS) -> list[list[float]]:
    """재생 음성의 8개 주파수 대역 세기(0~1) — 50 fps. 에너지 코어의 파동에 사용.
    한 번의 행렬 FFT 로 계산 (4초 음성 기준 수 ms) — 음성 합성·재생 속도에 영향 없음"""
    if pcm is None or len(pcm) == 0:
        return []
    x = np.asarray(pcm, dtype=np.float32)
    if x.ndim > 1:
        x = x.mean(1)
    hop = max(1, int(sr / fps)); n = len(x) // hop
    if n == 0:
        return []
    win = 1024 if sr <= 24000 else 2048
    pad = np.pad(x, (win // 2, win // 2))
    idx = np.arange(n)[:, None] * hop + hop // 2 + np.arange(win)[None, :]
    fr = pad[np.clip(idx, 0, len(pad) - 1)] * np.hanning(win).astype(np.float32)
    sp = np.abs(np.fft.rfft(fr, axis=1)) ** 2
    f = np.fft.rfftfreq(win, 1 / sr)
    rms = np.sqrt(np.mean(x[: n * hop].reshape(n, hop) ** 2, axis=1) + 1e-12)
    gate = np.clip((20 * np.log10(rms + 1e-9) + 48) / 36 * 2.5, 0, 1)
    out = np.zeros((n, 8), np.float32)
    for k in range(8):
        m = (f >= BAND_EDGES[k]) & (f < BAND_EDGES[k + 1])
        e = sp[:, m].mean(1) + 1e-12
        out[:, k] = np.clip((10 * np.log10(e) + 24 + 3.0 * k) / 40, 0, 1) * gate
    return np.round(out, 2).tolist()


def viseme_track(text: str, env: list[float], fps: int = FPS) -> list[dict]:
    """음절 입모양을 실제 소리가 나는 구간(포락선)에 맞춰 시간 배치 → [{t, v, w}]  (t: 초, w: 세기 0~1)"""
    sy = syllable_visemes(text)
    if not env or not sy:
        return []
    e = np.asarray(env)
    voiced = e > 0.12
    idx = np.flatnonzero(voiced)
    if len(idx) == 0:
        return []
    # 소리 나는 프레임만 이어 붙인 시간축에 음절(쉼 제외)을 고르게 배치
    sounds = [s for s in sy if s != ["X"]]
    if not sounds:
        return []
    per = len(idx) / len(sounds)
    track = []
    for i, seq in enumerate(sounds):
        f0 = idx[min(len(idx) - 1, int(i * per))]
        f1 = idx[min(len(idx) - 1, int((i + 1) * per) - 1)]
        span = max(1, f1 - f0 + 1)
        if seq[0] == "M":
            track.append({"t": round(f0 / fps, 3), "v": "M", "w": 1.0})
            f0 = f0 + max(1, span // 4)
        w = float(np.clip(e[f0:f1 + 1].mean() if f1 >= f0 else e[f0], 0, 1))
        track.append({"t": round(f0 / fps, 3), "v": seq[-1], "w": round(w, 2)})
    # 소리가 끊기는 구간은 쉼
    out, prev = [], True
    for f, v in enumerate(voiced):
        if prev and not v:
            out.append({"t": round(f / fps, 3), "v": "X", "w": 0.0})
        prev = v
    track += out
    track.sort(key=lambda x: x["t"])
    return track


POS = re.compile(r"(좋아|괜찮|정상|완료|안전|문제\s*없|반가|고마|잘\s*됐|성공)")
NEG = re.compile(r"(권하지\s*않|위험|주의|경고|부족|끊|두절|실패|오류|중단|낮아|떨어)")


def emotion_for(text: str, kind: str = "reply", level: str = "info") -> tuple[str, float]:
    """발화 내용·종류로 표정과 강도(0~1) 결정"""
    if kind == "alert_warning" or level == "warning":
        return "alert", 1.0
    if kind == "alert" or level == "caution":
        return "concern", 0.7
    if NEG.search(text):
        return "concern", 0.5
    if text.rstrip().endswith("?"):
        return "curious", 0.4
    if POS.search(text):
        return "positive", 0.5
    return "neutral", 0.3


STATE_EMOTION = {"idle": ("neutral", 0.2), "listening": ("listening", 0.5), "analyzing": ("thinking", 0.6),
                 "speaking": ("neutral", 0.3), "alert": ("alert", 0.9)}


def utterance(text: str, pcm, sr: int, kind: str, level: str, uid: str, rid: str | None) -> dict:
    env = envelope(pcm, sr)
    emo, inten = emotion_for(text, kind, level)
    return {"type": "utterance", "id": uid, "reply_id": rid, "text": text, "kind": kind,
            "duration": round(len(pcm) / sr, 3) if pcm is not None else 0, "fps": FPS, "envelope": env,
            "visemes": viseme_track(text, env), "bands": bands(pcm, sr), "emotion": emo, "intensity": inten}
