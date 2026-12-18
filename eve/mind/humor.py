"""이브가 먼저 건네는 가벼운 장난·재치 (v0.13).

정해진 농담 문장을 넣지 않습니다. 이 모듈은 '지금 이브가 먼저 장난을 걸어도 되는 때인가'와
'소재로 쓸 만한 것(지난 농담·지금 화제)'만 정하고, 실제 말은 AI 가 문맥에 맞게 만듭니다.

먼저 장난을 걸지 않는 때: 경고·비행 중, 업무 지시·설명 요청·데이터 질문, 힘든 감정, 사용자가 답답해할 때,
유머 설정 0, 방금 장난을 건 지 얼마 안 됐을 때(빈도 제한), 사용자가 농담을 반기지 않았을 때(최근 장난에 반응 없음 2번).
"""
from __future__ import annotations

import random
import re
import time

QUIET_KINDS = {"urgent", "instruction", "explain", "emotional", "retract", "irony"}
OPEN_KINDS = {"small_talk", "statement", "fact", "question", "joke", "nonsense", "tease", "banter_reply", "exaggeration"}


class HumorPlanner:
    def __init__(self, memory=None, rng: random.Random | None = None):
        self.memory = memory
        self.rng = rng or random.Random()
        self.turn = 0
        self.last_init_turn = -99
        self.user_laughs: list[int] = []        # 사용자가 웃은(농담한) 턴
        self.flat_after_init = 0                # 이브가 먼저 장난을 건 뒤 반응 없던 횟수
        self.pending_init = False

    def observe(self, reg) -> None:
        """사용자 턴마다 — 웃음·농담 반응 기록"""
        self.turn += 1
        playful = reg.tone == "playful" or reg.kind in ("joke", "nonsense", "tease", "banter_reply")
        if playful:
            self.user_laughs.append(self.turn)
        if self.pending_init:                    # 직전 이브 장난에 대한 반응
            self.flat_after_init = 0 if playful else self.flat_after_init + 1
            self.pending_init = False
        self.user_laughs = [t for t in self.user_laughs if self.turn - t <= 20]

    def plan(self, reg, humor_level: int, mood: str, familiarity: float, q: str) -> str:
        """먼저 장난을 걸어도 되면 AI 에게 줄 한 줄, 아니면 ''"""
        if humor_level <= 0 or not reg.humor_ok or reg.kind in QUIET_KINDS or reg.kind not in OPEN_KINDS:
            return ""
        if mood in ("frustrated", "worried", "tired", "urgent"):
            return ""
        if reg.signals and "work" in reg.signals and reg.kind in ("question", "fact", "statement"):
            return ""                            # 업무 이야기 중에는 먼저 장난 걸지 않음
        if self.flat_after_init >= 2:            # 두 번 연속 반응이 없었으면 한동안 쉼
            if self.turn - self.last_init_turn < 30:
                return ""
            self.flat_after_init = 0
        gap = {1: 7, 2: 4}.get(min(humor_level, 2), 7)
        if reg.kind in ("joke", "nonsense", "tease", "banter_reply"):
            gap = 2                              # 사용자가 먼저 장난치면 받아치는 건 자연스러움 — 간격 짧게
        if self.turn - self.last_init_turn < gap:
            return ""
        warm = familiarity >= 0.15 or len(self.user_laughs) >= 1
        if not warm:
            return ""
        chance = 0.9 if reg.kind in ("joke", "nonsense", "tease", "banter_reply") else (0.3 if humor_level == 1 else 0.5)
        if self.rng.random() > chance:
            return ""
        self.last_init_turn = self.turn
        self.pending_init = True
        topic = self._callback(q)
        line = ("여유가 있으니 이번엔 이브가 먼저 가볍게 한 마디 재치나 장난을 섞어도 된다 — 지금 대화에서 자연스럽게 나올 때만, "
                "억지·말장난 남발·상대를 깎아내리는 농담·이브가 먹고 자는 척하는 농담은 하지 말 것.")
        if topic:
            line += f" 소재로 써도 되는 지난 농담(사용자와 실제로 나눈 것): '{topic}'. 어울리지 않으면 쓰지 말 것."
        return line

    def _callback(self, q: str) -> str:
        """예전에 나눈 농담 중 지금 말과 이어지는 것 (없으면 '')"""
        if not self.memory:
            return ""
        try:
            hits = self.memory.search(q, k=1, kinds=("banter",), min_score=0.2)
        except Exception:  # noqa: BLE001
            return ""
        if not hits:
            return ""
        t = re.sub(r"^\[[^\]]+\]\s*", "", hits[0]["text"])
        return t[:80]

    def snapshot(self) -> dict:
        return {"turn": self.turn, "last_init_turn": self.last_init_turn, "recent_user_laughs": len(self.user_laughs),
                "flat_after_init": self.flat_after_init, "t": time.time()}
