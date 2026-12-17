"""대화 맥락 (Dialogue State) — 짧은 말·불완전한 말·말하다 고친 말을 앞 대화에 이어 해석.

- 말하다 고침: "3번 아니 2번 기체 배터리" → "2번 기체 배터리", "내일 아니 모레 3시" → "모레 3시",
  "~ 아 그게 아니라 ~" → 뒤쪽 말만
- 생략 이어받기: 바로 앞에 "1번 기체 배터리 어때?"라고 했으면 "2번은?" → "2번 기체 배터리는?"
  앞이 "배터리 몇이야?"였으면 "바람은?"은 그대로(새 주제), "그럼 2번 기체는?"은 앞 주제를 이어받음
- 해석을 바꿨으면 AI 에 '이렇게 이해했다'를 알려 주고, 화면 기록에는 사용자가 한 말을 그대로 남김
"""
from __future__ import annotations

import re
import time

TOPIC_WORDS = ["배터리", "고도", "속도", "위치", "gps", "위성", "통신", "링크", "바람", "풍속", "상태", "경고", "모드", "전압", "거리"]
SAME_KIND = [r"\d+\s*번", r"(오늘|내일|모레|글피|어제)", r"\d+\s*시", r"\d+\s*(%|퍼)", r"[월화수목금토일]요일"]


class DialogueState:
    def __init__(self):
        self.last_q = ""
        self.last_topic = ""
        self.last_vehicle = ""
        self.last_t = 0.0
        self.last_intent = ""

    def resolve(self, q: str) -> tuple[str, str]:
        """→ (해석한 말, 설명). 바꾼 게 없으면 설명은 빈 문자열"""
        orig = q.strip()
        t = orig
        # 1) 말하다 고침
        m = re.search(r"(?:^|.*?)(?:아\s*)?(?:그게|그거)\s*아니(?:라|고)[,\s]+(.+)$", t)
        if m and len(m.group(1)) >= 2:
            t = m.group(1).strip()
        else:
            for pat in SAME_KIND:
                m = re.search(rf"({pat})\s*(?:,\s*)?아니(?:\s*아니)?[,\s]+({pat})", t)
                if m:
                    after = re.split(r"아니(?:\s*아니)?[,\s]+", m.group(0), maxsplit=1)[-1]
                    t = t.replace(m.group(0), after, 1)
                    break
        # 2) 생략 이어받기 (2분 안의 바로 앞 질문만)
        fresh = time.time() - self.last_t < 120
        if fresh and self.last_topic:
            m = re.fullmatch(r"(?:그럼|그러면|그리고|그래서)?\s*(\d+)\s*번(?:\s*기체)?\s*(은|는|도)?\s*\??", t)
            has_topic = any(w in t.lower() for w in TOPIC_WORDS)
            if m and not has_topic:
                t = f"{m.group(1)}번 기체 {self.last_topic}{'도' if m.group(2) == '도' else '는'}?"
        note = "" if t == orig else f"사용자 말 '{orig}'을(를) '{t}'(으)로 이해함"
        return t, note

    def update(self, q: str, intent: str = ""):
        low = q.lower()
        topic = next((w for w in TOPIC_WORDS if w in low), "")
        if topic:
            self.last_topic = topic
        m = re.search(r"(\d+)\s*번", q)
        if m:
            self.last_vehicle = m.group(1)
        self.last_q, self.last_t, self.last_intent = q, time.time(), intent
