"""한글이 들어간 날짜·시각 문자열 — Windows 의 time.strftime 은 로캘에 따라 한글(월·일·시·분)을 처리하지 못해 오류가 나므로 직접 조립."""
from __future__ import annotations

import time


def kt(fmt: str, t: float | None = None) -> str:
    """kt("%m월 %d일 %H시 %M분", ts) — %Y %m %d %H %M %S 만 지원 (한글은 그대로 둠)"""
    lt = time.localtime(t if t is not None else time.time())
    rep = {"%Y": f"{lt.tm_year:04d}", "%m": f"{lt.tm_mon:02d}", "%d": f"{lt.tm_mday:02d}", "%H": f"{lt.tm_hour:02d}",
           "%M": f"{lt.tm_min:02d}", "%S": f"{lt.tm_sec:02d}"}
    out = fmt
    for k, v in rep.items():
        out = out.replace(k, v)
    return out
