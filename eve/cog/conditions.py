"""v0.18 조건이 붙은 말 — "배터리 70% 넘으면 띄울 건데 지금 몇이야?"

v0.17 은 조건 속 숫자(70%)를 사용자의 주장으로 보고 "'배터리 70%'라고 하셨지만 데이터는…"이라고 반박했음.
여기서는 조건(무엇이·얼마·넘으면/아래면)을 읽고, 지금 데이터가 그 조건을 만족하는지 기체별로 계산함.
판단은 계산 결과만 말함(조건을 만족해도 '안전하다'고 하지 않음).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

METRIC = [  # (이름, 말, 데이터 키, 단위)
    ("배터리", r"(배터리|잔량|배터)", "battery_pct", "%"),
    ("전압", r"(전압|볼트)", "voltage", "V"),
    ("위성", r"(위성|gps)", "satellites", "개"),
    ("HDOP", r"(hdop|에이치돕)", "hdop", ""),
    ("통신", r"(통신|링크|rssi|신호)", "link_pct", "%"),
    ("고도", r"(고도|높이)", "alt_m", "m"),
    ("풍속", r"(바람|풍속)", "wind_ms", "m/s"),
]
OPS = [  # (정규식, 연산)
    (r"(넘으면|넘어가면|넘기면|초과하면|넘을\s*때|넘었으면)", ">"),
    (r"(이상이면|이상일\s*때|이상\s*되면|되면|채워지면)", ">="),
    (r"(미만이면|밑이면|안\s*되면|떨어지면|내려가면|(아래|밑)으?로\s*(가|떨어지|내려가|빠지)면)", "<"),
    (r"(이하면|이하일\s*때|아래면|아래일\s*때)", "<="),
]


@dataclass
class Cond:
    name: str
    key: str
    unit: str
    op: str
    value: float
    text: str

    def holds(self, x: float) -> bool:
        return {">": x > self.value, ">=": x >= self.value, "<": x < self.value, "<=": x <= self.value}[self.op]

    def phrase(self) -> str:
        w = {">": "넘음", ">=": "이상", "<": "미만", "<=": "이하"}[self.op]
        return f"{self.name} {self.value:g}{self.unit} {w}"


def read_conditions(q: str) -> list[Cond]:
    out = []
    for name, pat, key, unit in METRIC:
        for m in re.finditer(pat, q, re.I):
            seg = q[m.end(): m.end() + 22]
            n = re.search(r"(\d+(?:\.\d+)?)\s*(%|퍼|V|볼트|개|m/s|미터|m)?\s*(?:(?:을|를|이|가|은|는)(?=\s))?\s*", seg)
            if not n or n.start() > 6:
                continue
            rest = seg[n.end():]
            for opat, op in OPS:
                if re.match(r"\s*" + opat, rest):
                    out.append(Cond(name, key, unit, op, float(n.group(1)), (q[m.start(): m.end() + n.end()] + re.match(r"\s*" + opat, rest).group(0)).strip()))
                    break
    return out


def wants_now(q: str) -> bool:
    return bool(re.search(r"(지금|현재|몇|어때|됐어|됐나|넘었|넘어\?|되나|돼\?|이야\?|야\?|만족|충족|가능|돼|되지)", q))


def evaluate(conds: list[Cond], vehicles: list) -> str | None:
    if not conds or not vehicles:
        return None
    lines = []
    for c in conds[:2]:
        vals = [(v.get("name") or f"{v.get('vid')}번", v.get(c.key)) for v in vehicles]
        known = [(n, x) for n, x in vals if isinstance(x, (int, float))]
        if not known:
            lines.append(f"{c.name} 값이 지금 데이터에 없어서 조건({c.phrase()})을 따질 수 없어요.")
            continue
        ok = [n for n, x in known if c.holds(x)]
        no = [n for n, x in known if not c.holds(x)]
        nums = ", ".join(f"{n} {x:g}{c.unit}" if c.unit != "%" else f"{n} {x:.0f}%" for n, x in known)
        if ok and not no:
            verdict = "모두 조건을 만족해요" if len(known) > 1 else "조건을 만족해요"
        elif no and not ok:
            verdict = "조건에 못 미쳐요" if c.op in (">", ">=") else "조건 밖이에요"
        else:
            verdict = f"{', '.join(ok)}만 조건을 만족해요"
        lines.append(f"지금 {nums}라 말씀하신 조건({c.phrase()})은 {verdict}.")
    return " ".join(lines)
