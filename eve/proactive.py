"""능동 대화 — 묻지 않아도 이브가 먼저 말하는 경우.

빈도 단계 (설정 > 능동 대화)
  off    : 안전 경고만 (규칙 엔진 경고·연결 등 v0.2 안내는 '능동 음성 안내' 설정을 따름)
  low    : + 시작 인사, 리마인더
  normal : + 이전 대화 브리핑, 놓친 경고 재알림, 배터리 예측 경고, 비행 후 기억 제안
  high   : + 비행 중 조용할 때 상황 요약, 상태 변화 알림을 더 자주
같은 내용은 반복하지 않고, 안전 외 능동 발화 사이에는 최소 간격을 둡니다.
"""
from __future__ import annotations

import time

LEVELS = {"off": 0, "low": 1, "normal": 2, "high": 3}
MIN_GAP = {1: 120, 2: 45, 3: 20}


class Proactive:
    def __init__(self, eve):
        self.eve = eve
        self.last_said = 0.0
        self.said_keys: dict[str, float] = {}
        self.flight_was = False
        self.greeted = False

    @property
    def level(self) -> int:
        return LEVELS.get((self.eve.settings.get("proactive") or {}).get("level", "normal"), 2)

    def _can(self, key: str, min_level: int, repeat_s: float) -> bool:
        if self.level < min_level:
            return False
        now = time.time()
        if now - self.said_keys.get(key, 0) < repeat_s:
            return False
        if now - self.last_said < MIN_GAP.get(self.level, 45):
            return False
        return True

    def _say(self, key: str, text: str, level: str = "info"):
        self.said_keys[key] = self.last_said = time.time()
        self.eve.proactive_say(text, level)

    # ---------- 시작 인사 ----------
    def startup_text(self) -> str:
        b = self.eve.brain
        g = b.greeting()
        parts = [g]
        if self.level >= 2:
            s = self.eve.memory.recent("summary", 1)
            if s and time.time() - s[0]["created"] < 14 * 86400:
                parts.append("지난번엔 " + s[0]["text"].rstrip(".") + ".")
            due = self.eve.memory.reminders()
            if due:
                parts.append(f"예정된 알림이 {len(due)}개 있어요.")
        snap = self.eve.hub.snapshot()
        if self.eve.hub.source_kind == "sim":
            parts.append("지금은 시험 모드, 가상 데이터예요.")
        elif snap["vehicles"]:
            parts.append(f"기체 {len(snap['vehicles'])}대 수신 중입니다.")
        return " ".join(parts)

    # ---------- 주기 점검 (관제 루프에서 1초마다) ----------
    def tick(self, snap: dict, alerts: list, an: dict):
        now = time.time()
        # 리마인더 (low 이상, 시간 되면 항상)
        if self.level >= 1:
            for r in self.eve.memory.due_reminders(now):
                self.said_keys["rem"] = self.last_said = now
                self.eve.proactive_say(f"{self.eve.brain.address()}, 말씀하신 알림이에요. {r['text']}.", "info")
        if self.level < 2:
            return
        b = self.eve.brain
        quiet = now - max(b.last_user_t, self.eve.started)
        # 놓친 경고: 경고가 45초 넘게 이어지는데 사용자가 그동안 말이 없었음
        for a in alerts:
            if a.level == "warning" and now - a.since > 45 and b.last_user_t < a.since:
                k = f"missed:{a.key}"
                if self._can(k, 2, 180):
                    self._say(k, f"{a.text}. 이 경고가 {int((now - a.since) // 60) or 1}분째 계속되고 있어요. 확인하셨나요?", "caution")
        # 배터리 예측
        for v in snap.get("vehicles", []):
            a = an["vehicles"].get(v["vid"], {})
            m = a.get("min_to_20")
            if v.get("armed") and m is not None and m < 3 and (v.get("battery_pct") or 100) > 20:
                k = f"pred:{v['vid']}"
                if self._can(k, 2, 600):
                    self._say(k, f"{v['name']} 배터리가 지금 추세면 {'1분 안에' if m < 1 else f'약 {round(m)}분 뒤'} 20%에 닿아요. 복귀 시점을 미리 정해 두시죠.", "caution")
        # 비행 후 기억 제안
        flying = an.get("flying", 0) > 0
        if self.flight_was and not flying and self._can("postflight", 2, 300):
            self.said_keys["postflight"] = self.last_said = now
            summary = self.eve.flight_summary_text()
            if summary:
                def yes(s=summary):
                    self.eve.memory.add("flight", s, 0.6, "eve")
                    return "비행 기록으로 기억해 뒀어요."
                self.eve.brain.ask_user("오늘 비행 결과를 기억해 둘까요?", yes)
                self.eve.proactive_say("비행이 끝났네요. 이번 비행 결과를 기억해 둘까요?", "info")
        self.flight_was = flying
        # 조용한 비행 중 상황 요약 (high)
        if self.level >= 3 and flying and quiet > 300 and not alerts:
            if self._can("quiet", 3, 300):
                self._say("quiet", "조용하니 짧게 보고드릴게요. " + self.eve.situation.summary(snap, alerts))
