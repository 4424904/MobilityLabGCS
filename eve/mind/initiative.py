"""v0.14 능동적 대화(사교 계층) — 이브가 먼저 말을 거는 '사람다운' 경우와 그 절제.

v0.8~v0.13 의 능동 발화(eve/proactive.py)는 안전·업무 위주였다(경고 재알림·브리핑·마감·PC 이상).
여기서는 동료가 먼저 건네는 말을 다룬다.

  plan_followup  알려 준 일정·계획의 날짜가 지났는데 결과를 못 들음 → "화요일 시험은 어떻게 됐어요?" (계획당 한 번)
  issue_recheck  하루 이상 지난 '기술 문제'가 해결됐다는 말이 없음 → 한 번 확인
  greeting       오랜만(4시간 이상)에 돌아왔거나 그날 첫 대화 — 시간대에 맞는 인사에 한 가지(위 두 가지 중 하나)를 얹음
  topic          한가할 때(높음 단계만) 최근 대화의 갈래나 농담 기억을 이어 가볍게 한마디

절제 (모두 설정 > 능동 대화에서 조절)
  - proactive.social(켜기/끄기), proactive.social_daily(하루 최대 횟수, 기본 3), 단계(level) off/low 이면 사교 발화 없음
  - 경고·비행·회의/발표·방해 금지·사용자가 말하는 중·방금(90초 안) 대화한 직후·밤(22~7시)에는 하지 않음
  - 같은 종류는 최소 45분 간격, 같은 내용은 다시 말하지 않음
  - 반응 학습: 먼저 건넨 말에 사용자가 이어 답하면 +1, "나중에/바빠/조용히" 같은 말이면 -2, 10분 동안 답이 없으면 -1.
    종류별 점수가 -3 이하로 떨어지면 그 종류는 사흘 동안 쉬고, 하루 최대 횟수도 점수에 따라 줄어든다.
  - 대화 중에 얹는 경우(사용자가 먼저 말을 걸었을 때)에도 같은 기록·한도를 쓴다.
기록: memory.db meta 'initiative' (재시작 후에도 유지).
"""
from __future__ import annotations

import json
import re
import time

DISMISS = re.compile(r"(나중에|바빠|바쁘|조용히|그만|됐어|됐고|말\s*걸지|귀찮|지금\s*말고|이따가|묻지\s*마|신경\s*꺼)")
KINDS = ("plan_followup", "issue_recheck", "greeting", "topic")


class Initiative:
    def __init__(self, memory, settings):
        self.memory = memory
        self.settings = settings
        try:
            self.st = json.loads(memory.meta_get("initiative", "{}") or "{}")
        except ValueError:
            self.st = {}
        self.st.setdefault("score", {})
        self.st.setdefault("last", {})
        self.st.setdefault("day", {"d": "", "n": 0})
        self.st.setdefault("said", {})
        self.st.setdefault("rest", {})
        self.pending: dict | None = None        # 방금 먼저 건넨 말 (반응 판정 대기)

    def _save(self):
        try:
            now = time.time()
            self.st["said"] = {k: v for k, v in self.st["said"].items() if now - v < 30 * 86400}
            self.memory.meta_set("initiative", json.dumps(self.st, ensure_ascii=False))
        except Exception:  # noqa: BLE001
            pass

    @property
    def conf(self) -> dict:
        return self.settings.get("proactive") or {}

    def enabled(self) -> bool:
        lv = {"off": 0, "low": 1, "normal": 2, "high": 3}.get(self.conf.get("level", "normal"), 2)
        return bool(self.conf.get("social", True)) and lv >= 2

    def daily_cap(self) -> int:
        cap = int(self.conf.get("social_daily", 3) or 0)
        tot = sum(self.st["score"].values())
        if tot <= -4:
            cap = min(cap, 1)
        elif tot <= -2:
            cap = max(0, cap - 1)
        return cap

    def _today(self) -> str:
        return time.strftime("%Y%m%d")

    def allowed(self, kind: str, now: float | None = None, busy: str = "", in_reply: bool = False) -> tuple[bool, str]:
        """in_reply: 사용자가 먼저 말을 건 대화 안에 얹는 경우 (그때는 밤 시간 제한을 두지 않음 — 이미 대화 중)"""
        now = now or time.time()
        if not self.enabled():
            return False, "설정에서 꺼짐(또는 단계 낮음)"
        if busy:
            return False, busy
        h = time.localtime(now).tm_hour
        if (h >= 22 or h < 7) and not in_reply:
            return False, "밤 시간"
        if now < self.st["rest"].get(kind, 0):
            return False, "반응이 좋지 않아 쉬는 중"
        d = self.st["day"]
        if d["d"] != self._today():
            self.st["day"] = d = {"d": self._today(), "n": 0}
        # v0.15 하루 한도·간격은 '먼저 말 걸기'용 — 사용자가 먼저 건 인사에 한 번 얹는 계획 후속 질문은 세지 않음
        # (계획마다 한 번만 묻는 규칙은 그대로. 최종 CI 실측: 전날 가벼운 한마디로 한도를 채워 다음 날 인사에서 결과를 묻지 못함)
        if d["n"] >= self.daily_cap() and not in_reply:
            return False, "오늘 한도"
        if now - self.st["last"].get(kind, 0) < 45 * 60 and not in_reply:
            return False, "간격"
        if self.pending:
            return False, "앞서 건넨 말에 대한 반응 대기 중"
        return True, ""

    def mark(self, kind: str, key: str, text: str, now: float | None = None):
        now = now or time.time()
        self.st["last"][kind] = now
        self.st["said"][key] = now
        self.st["day"]["n"] = self.st["day"].get("n", 0) + 1
        self.pending = {"kind": kind, "key": key, "t": now, "text": text}
        self._save()

    def was_said(self, key: str) -> bool:
        return key in self.st["said"]

    def _bump(self, kind: str, d: int, now: float):
        s = max(-6, min(6, self.st["score"].get(kind, 0) + d))
        self.st["score"][kind] = s
        if s <= -3:
            self.st["rest"][kind] = now + 3 * 86400
            self.st["score"][kind] = -1          # 쉬고 난 뒤엔 조심스럽게 다시
        self._save()

    def on_user(self, text: str, now: float | None = None) -> str:
        """사용자 말이 들어올 때 — 방금 먼저 건넨 말에 대한 반응을 판정. 'dismissed'/'engaged'/''"""
        now = now or time.time()
        p = self.pending
        if not p:
            return ""
        self.pending = None
        if now - p["t"] > 600:
            self._bump(p["kind"], -1, now)
            return "ignored"
        if DISMISS.search(text):
            self._bump(p["kind"], -2, now)
            return "dismissed"
        self._bump(p["kind"], +1, now)
        return "engaged"

    def tick(self, now: float | None = None):
        """답 없이 10분이 지나면 '무시됨'으로 기록"""
        now = now or time.time()
        if self.pending and now - self.pending["t"] > 600:
            k = self.pending["kind"]
            self.pending = None
            self._bump(k, -1, now)

    def stats(self) -> dict:
        return {"score": dict(self.st["score"]), "today": self.st["day"].get("n", 0), "cap": self.daily_cap(),
                "rest": {k: v for k, v in self.st["rest"].items() if v > time.time()}, "enabled": self.enabled()}

    # ---------- 거리 찾기 ----------
    def open_issues(self, now: float | None = None) -> list[dict]:
        now = now or time.time()
        out = []
        try:
            for m in self.memory.list(kind="episode", limit=60):
                if not m["text"].startswith("[기술 문제") or "→ 결과" in m["text"] or "해결" in m["text"]:
                    continue
                age = now - (m.get("created") or now)
                if 86400 <= age <= 7 * 86400:
                    out.append(m)
        except Exception:  # noqa: BLE001
            pass
        return out

    @staticmethod
    def greeting_word(now: float | None = None) -> str:
        h = time.localtime(now or time.time()).tm_hour
        return ("좋은 아침이에요" if 7 <= h < 11 else "점심은 드셨어요?" if 11 <= h < 14 else
                "오후도 반 지났네요" if 14 <= h < 18 else "늦게까지 계시네요")
