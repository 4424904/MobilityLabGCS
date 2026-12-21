"""v0.18 이브가 자기 목소리를 사용자 말로 다시 받아 적은 것인지 — 소리(반향 제거) 다음의 두 번째 안전장치(글자).

반향 제거가 수렴하기 전이거나 스피커 음량이 크면, 마이크가 이브의 말을 받아 음성 인식까지 가는 경우가 있음.
인식된 글이 최근 20초 안에 이브가 소리 낸 문장과 글자 단위로 많이 겹치고, 그 말이 이브가 말하던 중이거나 끝난 직후(2초)에
시작됐으면 이브 자신의 목소리로 봄. 사람 말이 우연히 비슷할 수 있어 겹침 기준을 높게(0.6) 잡고, 짧은 말(4글자 미만)은 판단하지 않음.
"""
from __future__ import annotations

import re


def _grams(t: str) -> set[str]:
    t = re.sub(r"[^가-힣A-Za-z0-9]", "", t)
    return {t[i:i + 2] for i in range(len(t) - 1)}


def overlap(a: str, b: str) -> float:
    ga, gb = _grams(a), _grams(b)
    if not ga or not gb:
        return 0.0
    return len(ga & gb) / len(ga)          # 들린 말의 몇 %가 이브 문장에 있었나


def self_echo(heard: str, spoken: list, now: float, audio_secs: float, thr: float = 0.6) -> bool:
    """spoken: [(재생 끝 예상 시각, 문장)]. 발화 시작 시각 ≈ now - audio_secs"""
    if len(re.sub(r"\W", "", heard)) < 4:
        return False
    start = now - audio_secs - 1.2            # 말 끝 침묵·인식 시간 여유
    for t_end, text in spoken:
        if start <= t_end + 2.0 and overlap(heard, text) >= thr:
            return True
    # 여러 문장에 걸쳐 들린 경우: 최근 문장들을 이어 붙여 비교
    joined = " ".join(t for te, t in spoken if start <= te + 2.0)
    return bool(joined) and overlap(heard, joined) >= max(thr, 0.7)
