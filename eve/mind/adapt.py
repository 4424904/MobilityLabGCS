"""대화 방식 학습 — 사용자의 반응에 따라 답 길이·유머·말투를 조금씩 조정합니다.

- 명시적 피드백: '너무 길어', '짧게', '더 자세히', '농담 그만', '재밌네' 등 → 한 번에 0.25씩
- 암묵적 신호: 이브의 위트 직후 사용자가 웃으면 유머 +0.08, 긴 답 직후 '뭐라고?'·'요약해' 면 길이 −0.1
- 값은 −1~1 사이로 제한, 설정의 성격(말투·위트·길이)을 바꾸지 않고 그 위에 '살짝' 얹히는 보정
- 설정 > 성격·대화에서 확인하고 초기화할 수 있음
"""
from __future__ import annotations

import json
import re
import time

FEEDBACK = [
    # '전체 기체 요약해줘'·'문서 요약해줘' 같은 작업 요청은 말투 피드백이 아님 (v0.9 수정) — 답 자체에 대한 말만
    (r"(너무\s*길|길어|장황|짧게\s*(좀\s*)?(해|말해|대답)|간단히\s*(좀\s*)?(말해|대답)|요약해서\s*말|한\s*줄로\s*(말|요약))", "verbosity", -0.25, "답을 더 짧게"),
    (r"(더\s*자세히|자세하게|길게\s*설명|구체적으로|더\s*설명)", "verbosity", +0.25, "답을 조금 더 자세히"),
    (r"(농담\s*(그만|하지\s*마|빼)|장난\s*(그만|치지\s*마)|진지하게)", "humor", -0.35, "농담을 줄임"),
    (r"(재밌네|웃기네|ㅋㅋㅋ|센스\s*있|농담\s*잘)", "humor", +0.2, "가벼운 위트를 조금 더"),
    (r"(편하게\s*(말해|해)|반말\s*(해도|해)|딱딱하게\s*(말하지|하지)\s*마)", "formality", -0.3, "조금 더 편한 말투"),
    (r"(정중하게|예의\s*있게|격식\s*있게|존댓말\s*(제대로|써))", "formality", +0.3, "조금 더 정중한 말투"),
]


class Adapter:
    def __init__(self, memory):
        self.memory = memory
        self.last_reply = {"text": "", "humor": False, "len": 0, "t": 0.0}

    def state(self) -> dict:
        try:
            s = json.loads(self.memory.meta_get("adapt", "{}") or "{}")
        except ValueError:
            s = {}
        for k in ("verbosity", "humor", "formality"):
            s.setdefault(k, 0.0)
        s.setdefault("log", [])
        return s

    def _save(self, s):
        s["log"] = s["log"][-20:]
        self.memory.meta_set("adapt", json.dumps(s, ensure_ascii=False))

    def reset(self):
        self.memory.meta_set("adapt", "{}")

    def observe(self, q: str) -> list[str]:
        """사용자 발화로 조정. 바뀐 내용 설명 목록 반환"""
        s = self.state()
        changes = []
        low = q.lower()
        for pat, k, d, why in FEEDBACK:
            if re.search(pat, low):
                s[k] = max(-1.0, min(1.0, s[k] + d))
                changes.append(why)
                s["log"].append({"t": time.time(), "k": k, "d": d, "why": why})
        lr = self.last_reply
        recent = time.time() - lr["t"] < 120
        if recent and not changes:
            if lr["humor"] and re.search(r"(ㅋㅋ|ㅎㅎ|하하|웃기)", low):
                s["humor"] = min(1.0, s["humor"] + 0.08)
            elif lr["humor"] and re.search(r"(재미\s*없|썰렁|노잼|안\s*웃겨|하나도\s*안\s*웃|아재\s*개그|그게\s*웃겨\?)", low):
                # v0.14 이브의 농담에 대한 반응 학습 — 시큰둥하면 조금 줄임 (한 번에 크게 바꾸지 않음)
                s["humor"] = max(-1.0, s["humor"] - 0.12)
                s["log"].append({"t": time.time(), "k": "humor", "d": -0.12, "why": "이브 농담에 시큰둥한 반응"})
                changes.append("이브 농담에 시큰둥한 반응 — 위트를 조금 줄임")
            if lr["len"] > 120 and re.search(r"^(뭐라고|응\?|그래서\??|한\s*줄로|핵심만)", low.strip()):
                s["verbosity"] = max(-1.0, s["verbosity"] - 0.1)
        self._save(s)
        return changes

    def note_reply(self, text: str, joked: bool | None = None):
        """joked: v0.14 이브가 실제로 농담했는지(문맥 판정). 없으면 예전처럼 낱말로 추정"""
        humor = joked if joked is not None else bool(re.search(r"(ㅎㅎ|농담|웃|재밌|하하|센스|농담이고|비밀인데)", text))
        self.last_reply = {"text": text, "humor": humor, "len": len(text), "t": time.time()}

    def describe(self) -> str:
        s = self.state()
        out = []
        if s["verbosity"] <= -0.3:
            out.append("짧게 답하는 쪽을 선호")
        elif s["verbosity"] >= 0.3:
            out.append("조금 자세한 설명을 선호")
        if s["humor"] <= -0.3:
            out.append("농담을 반기지 않음")
        elif s["humor"] >= 0.3:
            out.append("가벼운 위트를 반김")
        if s["formality"] <= -0.3:
            out.append("편한 말투 선호")
        elif s["formality"] >= 0.3:
            out.append("정중한 말투 선호")
        return ", ".join(out)
