"""v0.18 단위가 붙은 수치 읽기 — 풍속을 m/s 로 바꿈.

v0.17 은 '풍속 20 km/h' 를 20m/s 로 읽고(한계 초과로 반대), '30km/h' 는 아예 못 읽었음(외부 검토 실측).
단위가 없으면 짐작하지 않음: m/s 로 보든 km/h 로 보든 결론이 같을 때만 쓰고, 결론이 갈리면 단위를 되물음.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

KMH = 1 / 3.6
KNOT = 0.5144

_NUM = r"(\d+(?:\.\d+)?)"
# 숫자 앞에 오는 단위 낱말(초속·시속)과 뒤에 오는 단위(m/s, km/h, 킬로, 노트…)
_PRE = r"(초속|시속)?\s*"
_POST = (r"\s*(m\s*/\s*s|㎧|ms\b|미터\s*(퍼\s*세크|/\s*초|毎秒)?|m\b|"
         r"km\s*/\s*h|㎞/h|kmh|kph|킬로(미터)?(\s*/\s*h|\s*퍼\s*아워)?|키로|"
         r"노트|knots?|kts?\b|kt\b)?")
_WIND_WORD = r"(바람|풍속|돌풍|강풍|순간\s*풍속|평균\s*풍속|gust|wind)"


@dataclass
class Speed:
    raw: str          # 원문 조각
    value: float      # 원문 숫자
    unit: str         # 'm/s' | 'km/h' | 'kt' | '' (단위 없음)
    ms: float | None  # m/s 로 바꾼 값 (단위 없으면 None)
    gust: bool        # 돌풍·순간풍속

    def as_text(self) -> str:
        if self.unit == "m/s" or not self.unit:
            return f"{self.value:g}{'m/s' if self.unit else ''}"
        return f"{self.value:g}{self.unit}(약 {self.ms:.1f}m/s)"


def _unit_of(pre: str | None, post: str | None) -> str:
    p = (post or "").lower().replace(" ", "")
    if pre == "초속":
        return "m/s"
    if pre == "시속":
        return "kt" if p.startswith(("노트", "knot", "kt")) else "km/h"
    if not p:
        return ""
    if p.startswith(("km", "㎞", "킬로", "키로", "kph")):
        return "km/h"
    if p.startswith(("노트", "knot", "kt")):
        return "kt"
    return "m/s"


def wind_speeds(q: str) -> list[Speed]:
    """'바람/풍속/돌풍' 뒤 가까이(12자 안) 나온 속도들. 범위 '8~10m/s' 는 큰 값"""
    out: list[Speed] = []
    for wm in re.finditer(_WIND_WORD, q, re.I):
        seg = q[wm.end(): wm.end() + 24]
        m = re.search(_PRE + _NUM + r"(?:\s*(?:~|-|에서)\s*" + _NUM + r")?" + _POST, seg)
        if not m or m.start() > 12:
            continue
        v = float(m.group(3) or m.group(2))
        unit = _unit_of(m.group(1), m.group(4))
        ms = v if unit == "m/s" else v * KMH if unit == "km/h" else v * KNOT if unit == "kt" else None
        gust = bool(re.search(r"(돌풍|순간|gust)", wm.group(0) + q[max(0, wm.start() - 6): wm.start()], re.I))
        sp = Speed(m.group(0).strip(), v, unit, ms, gust)
        if not any(abs((o.ms or o.value) - (sp.ms or sp.value)) < 1e-6 and o.unit == sp.unit for o in out):
            out.append(sp)
    return out


def judge_wind(speeds: list[Speed], limit: float, caution: float | None = None) -> dict | None:
    """운용 한계와 비교. 반환 kind: over | caution | ok | ambiguous (단위 없음 + 단위에 따라 결론이 갈림)"""
    if not speeds:
        return None
    caution = caution if caution is not None else round(limit * 0.8, 1)
    worst = None
    for s in speeds:
        if s.ms is None:
            hi, lo = s.value, s.value * KMH          # m/s 로 볼 때 / km/h 로 볼 때
            k_hi = "over" if hi > limit else "caution" if hi >= caution else "ok"
            k_lo = "over" if lo > limit else "caution" if lo >= caution else "ok"
            if k_hi != k_lo:
                return {"kind": "ambiguous", "speed": s, "limit": limit, "caution": caution}
            ms = hi
        else:
            ms = s.ms
        k = "over" if ms > limit else "caution" if ms >= caution else "ok"
        rank = {"ok": 0, "caution": 1, "over": 2}[k]
        if worst is None or rank > worst[0] or (rank == worst[0] and ms > worst[1]):
            worst = (rank, ms, k, s)
    _, ms, k, s = worst
    return {"kind": k, "speed": s, "ms": ms, "limit": limit, "caution": caution}
