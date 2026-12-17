"""규칙 기반 관제 판단 엔진.

텔레메트리 스냅샷을 받아 활성 경고 목록을 만들고, 새로 생긴 경고/해제된 경고를 알려 줍니다.
판단 결과는 안내용이며 기체 제어와 연결되지 않습니다.
"""
from __future__ import annotations

import itertools
import math
import operator
import time
from dataclasses import dataclass, field
from pathlib import Path

import yaml

OPS = {"<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge,
       "==": operator.eq, "!=": operator.ne}
LEVEL_RANK = {"info": 0, "caution": 1, "warning": 2}
LEVEL_KO = {"info": "정보", "caution": "주의", "warning": "경고"}


class _SafeDict(dict):
    def __missing__(self, key):
        return "-"


def fmt(template: str, values: dict) -> str:
    """'{battery_pct:.0f}' 형식. 값이 비어 있으면 '-' 로 표시."""
    safe = _SafeDict({k: v for k, v in values.items() if v is not None})
    try:
        return template.format_map(safe)
    except (ValueError, TypeError):
        # 형식 지정자와 값이 안 맞을 때(예: '-' 에 :.0f) 형식 지정자를 빼고 다시 시도
        import re
        return re.sub(r"\{(\w+):[^}]*\}", r"{\1}", template).format_map(safe)


@dataclass
class Alert:
    key: str
    rule_id: str
    level: str
    text: str
    speech: str
    vids: list
    origin: str
    since: float = field(default_factory=time.time)
    last_true: float = field(default_factory=time.time)

    def to_dict(self) -> dict:
        return {"key": self.key, "rule": self.rule_id, "level": self.level, "level_ko": LEVEL_KO[self.level],
                "text": self.text, "speech": self.speech, "vids": self.vids, "origin": self.origin,
                "since": self.since}


class RuleEngine:
    def __init__(self, rules: list[dict]):
        self.rules = rules
        self.active: dict[str, Alert] = {}
        self.limits_for = None        # v0.11: vid → 기체별 운용 한계 (규칙 값 "$wind_max_ms" 처럼 참조)

    @classmethod
    def from_file(cls, path: str | Path) -> "RuleEngine":
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        rules = data.get("rules", [])
        for r in rules:
            if r.get("level", "info") not in LEVEL_RANK:
                raise ValueError(f"규칙 {r.get('id')}: level 값이 잘못됨")
        return cls(rules)

    # ---- 조건 판단 ----
    def _lim(self, v: dict) -> dict:
        if self.limits_for:
            try:
                return self.limits_for(v.get("vid"), v.get("name") or "")
            except Exception:  # noqa: BLE001
                pass
        from ..limits import defaults
        return defaults()

    def _cond(self, v: dict, c) -> bool:
        fld, op, val = c
        if isinstance(val, str) and val.startswith("$"):
            val = self._lim(v).get(val[1:])
            if val is None:
                return False
        if fld in ("roll_abs", "pitch_abs"):              # v0.12: 자세각은 절댓값을 기체별 기준과 비교
            x = v.get(fld[:-4])
            x = None if x is None else abs(x)
        else:
            x = v.get(fld)
        if x is None:
            return False
        try:
            return OPS[op](x, val)
        except TypeError:
            return False

    def _match(self, rule: dict, v: dict) -> bool:
        if rule.get("only_armed") and not v.get("armed"):
            return False
        ok = True
        if "all" in rule:
            ok = ok and all(self._cond(v, c) for c in rule["all"])
        if "any" in rule:
            ok = ok and any(self._cond(v, c) for c in rule["any"])
        return ok and ("all" in rule or "any" in rule)

    def evaluate(self, snapshot: dict, now: float | None = None):
        """반환: (활성 경고 목록, 새 경고 목록, 해제된 경고 목록)"""
        now = now or time.time()
        hits: dict[str, Alert] = {}
        vehicles = snapshot.get("vehicles", [])
        for rule in self.rules:
            rid, level = rule["id"], rule.get("level", "info")
            rtype = rule.get("type")
            if rtype == "stale":
                for v in vehicles:
                    if v.get("age_s") is not None and v["age_s"] > rule.get("after_s", 3.0):
                        self._hit(hits, rule, v, [v["vid"]], v.get("origin"))
            elif rtype == "separation":
                fresh = [v for v in vehicles if not v.get("stale") and v.get("lat") is not None and v.get("armed")]
                for a, b in itertools.combinations(fresh, 2):
                    d = _dist(a, b)
                    dalt = abs((a.get("alt_m") or 0) - (b.get("alt_m") or 0))
                    if d < rule.get("min_m", 15) and dalt < rule.get("max_alt_diff_m", 10):
                        vals = {"a": a["name"], "b": b["name"], "dist": d, "dalt": dalt}
                        self._hit(hits, rule, vals, [a["vid"], b["vid"]], a.get("origin"))
            else:
                for v in vehicles:
                    if v.get("stale"):
                        continue  # 끊긴 데이터로 다른 판단을 하지 않음
                    if self._match(rule, v):
                        lim = self._lim(v)
                        vals = {**v, **{f"lim_{k}": val for k, val in lim.items() if not k.startswith("_")}}
                        self._hit(hits, rule, vals, [v["vid"]], v.get("origin"))

        new, cleared = [], []
        for k, a in hits.items():
            if k in self.active:
                cur = self.active[k]
                cur.text, cur.speech, cur.last_true = a.text, a.speech, now
            else:
                a.since = a.last_true = now
                self.active[k] = a
                new.append(a)
        for k in list(self.active):
            if k not in hits:
                rule = next((r for r in self.rules if r["id"] == self.active[k].rule_id), {})
                if now - self.active[k].last_true >= rule.get("clear_after_s", 2.0):
                    cleared.append(self.active.pop(k))
        if cleared:                                # v0.12: 최근 해제된 경고 (10분) — '아까 왜 그랬어?'와 데이터 최신성 안내용
            self.recent_cleared = [(a, t) for a, t in getattr(self, "recent_cleared", []) if now - t < 600] + [(a, now) for a in cleared]
        active = sorted(self.active.values(), key=lambda a: (-LEVEL_RANK[a.level], a.since))
        return active, new, cleared

    @staticmethod
    def _hit(hits, rule, values, vids, origin):
        key = f"{rule['id']}:{'-'.join(map(str, vids))}"
        text = fmt(rule.get("text", rule["id"]), values)
        speech = fmt(rule.get("speech", rule.get("text", "")), values)
        hits[key] = Alert(key, rule["id"], rule.get("level", "info"), text, speech, vids, origin or "?")


def _dist(a: dict, b: dict) -> float:
    r = 6371000.0
    p1, p2 = math.radians(a["lat"]), math.radians(b["lat"])
    dp, dl = p2 - p1, math.radians(b["lon"] - a["lon"])
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))
