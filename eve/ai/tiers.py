"""모델 크기 등급 (v0.11) — 대화 처리 방식을 모델 능력에 맞춤.

small  (≤2.5B): 짧은 문맥, 판단·수치·기준·정리는 이브가 계산한 문장 그대로 (실측: 작은 모델은 수치·결론을 바꿔 말함)
medium (≤5B)  : 전체 문맥, 말은 AI 가 하고 이브가 검증(근거 없는 수치·안전 보증 표현 차단)
large  (>5B)  : medium 과 같고, 더 긴 대화 기록·자유로운 표현
외부 AI 는 large 로 취급. 크기를 알 수 없으면 medium.
"""
from __future__ import annotations

import re


def params_of(name: str) -> float | None:
    """'Qwen3.5 9B' → 9.0, 'Gemma 4 E4B' → 4.0, 'EXAONE 4.0 1.2B' → 1.2, 'Qwen3-1.7B-Q4_K_M' → 1.7"""
    n = (name or "").lower()
    m = re.search(r"(?<![\d.a-z])e(\d+(?:\.\d+)?)b(?![a-z])", n)          # Gemma 'E4B'(유효 파라미터)
    if m:
        return float(m.group(1))
    found = [float(x) for x in re.findall(r"(?<![\d.])(\d+(?:\.\d+)?)\s*b(?![a-z])", n)]
    return found[-1] if found else None


def tier_of(name: str, local: bool = True) -> str:
    if not local:
        return "large"
    p = params_of(name)
    if p is None:
        return "medium"
    return "small" if p <= 2.5 else ("medium" if p <= 5.5 else "large")
