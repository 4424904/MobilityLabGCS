"""v0.18.1 성능 모드 — '가볍게'(기본) | '최대'.

가볍게: 판단·기억·인격·음성 기능은 그대로 두고, 자원을 쓰는 방식만 바꿉니다.
  - 내장 AI·음색 변환 프로세스를 '낮은 우선순위'로 실행 → 다른 프로그램(GCS·브라우저 등)이 먼저 CPU 를 씀
  - CPU 코어를 절반만 사용 (전부 쓰면 PC 전체가 버벅임)
  - 대답 뒤 다음 질문 미리 계산(warm_next) 끔
  - 시작할 때 안내 음성 미리 만들기를 천천히(사이사이 쉼), 대화 중엔 멈춤
  - 화면 중앙 표시를 저사양 품질·낮은 프레임으로
"""
from __future__ import annotations

import os
import subprocess
import sys

BELOW_NORMAL = 0x00004000          # Windows BELOW_NORMAL_PRIORITY_CLASS


def mode(settings) -> str:
    try:
        m = ((settings.get("perf") if hasattr(settings, "get") else settings["perf"]) or {}).get("mode", "light")
    except Exception:  # noqa: BLE001
        m = "light"
    return m if m in ("light", "full") else "light"


def light(settings) -> bool:
    return mode(settings) == "light"


def popen_kwargs(settings) -> dict:
    """자식 프로세스(내장 AI·음색 변환)를 낮은 우선순위로."""
    if not light(settings):
        return {}
    if sys.platform == "win32":
        return {"creationflags": BELOW_NORMAL}
    return {"preexec_fn": lambda: os.nice(10)}


def merge_popen(kw: dict, settings) -> dict:
    extra = popen_kwargs(settings)
    if "creationflags" in extra:
        kw["creationflags"] = kw.get("creationflags", 0) | extra["creationflags"]
    elif "preexec_fn" in extra and "preexec_fn" not in kw:
        kw["preexec_fn"] = extra["preexec_fn"]
    return kw


def cores(n: int, settings, full: int) -> int:
    """가볍게면 물리 코어의 절반까지만."""
    return max(1, min(full, n // 2)) if light(settings) else full


__all__ = ["mode", "light", "popen_kwargs", "merge_popen", "cores", "subprocess"]
