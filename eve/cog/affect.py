"""감정 상태 모델 (Emotional State Engine) — '느낀다'고 주장하지 않는, 말투를 고르기 위한 내부 상태.

설계
- 12개 차원을 0~1 값으로 동시에 관리: 평온·즐거움·호기심·집중·걱정·긴장·만족감·당황·답답함·친밀감·경계·진지함
- 단어 하나에 반응하지 않고 '평가(appraisal)' 신호를 모아 움직임: 대화 흐름(말의 종류·분위기 추정), 업무 결과(작업 성공·실패),
  비행 상황(경고·비행 단계), 사용자 반응(정정·칭찬·답답함), 이전 경험(최근 실수 여부)
- 한 번에 크게 바뀌지 않음: 사건 하나가 움직일 수 있는 폭을 제한(최대 0.25)하고 관성(이전 값 70% 유지)을 둠
- 시간이 지나면 기준값으로 돌아감: 차원별 반감기(긴장·당황 2~3분, 친밀감 수일)
- 재시작 후에도 이어짐(memory.db meta) — 꺼져 있던 시간만큼 기준값 쪽으로 감쇠한 상태로 시작
- 출력은 '표현 방식'뿐: 말투 지시 한 줄, 답 길이 보정, 음성 속도·문장 사이 쉼, 에너지 코어의 미세한 움직임
- 안전 규칙: 경고·비행 중에는 진지함·경계가 우선하고 유머·장난은 꺼짐. 감정 상태는 수치 판단·안전 판단에 쓰이지 않음
"""
from __future__ import annotations

import json
import math
import time

DIMS = {  # 이름, 기준값, 반감기(초)
    "calm": ("평온함", 0.62, 300), "joy": ("즐거움", 0.18, 240), "curiosity": ("호기심", 0.28, 400),
    "focus": ("집중", 0.30, 300), "worry": ("걱정", 0.05, 240), "tension": ("긴장", 0.05, 150),
    "satisfaction": ("만족감", 0.20, 600), "embarrass": ("당황", 0.0, 150), "frustration": ("답답함", 0.0, 200),
    "warmth": ("친밀감", 0.25, 5 * 86400), "vigilance": ("경계", 0.12, 180), "serious": ("진지함", 0.30, 240),
}
MAX_STEP = 0.25
INERTIA = 0.3          # 새 자극이 반영되는 비율 (0.3 = 한 번에 30% 쪽으로만 이동)


class Affect:
    def __init__(self, memory=None):
        self.memory = memory
        self.v = {k: d[1] for k, d in DIMS.items()}
        self.t = time.time()
        self.events: list[dict] = []          # 최근 변화 이유 (확인용)
        self._load()

    # ---------- 저장 ----------
    def _load(self):
        if not self.memory:
            return
        try:
            s = json.loads(self.memory.meta_get("cog.affect", "{}") or "{}")
        except ValueError:
            s = {}
        for k in DIMS:
            if k in s.get("v", {}):
                self.v[k] = float(s["v"][k])
        self.t = float(s.get("t", time.time()))
        self.events = s.get("events", [])[-12:]
        self.decay()                           # 꺼져 있던 시간만큼 안정 상태로

    def save(self):
        if self.memory:
            self.memory.meta_set("cog.affect", json.dumps({"v": {k: round(x, 4) for k, x in self.v.items()}, "t": self.t,
                                                          "events": self.events[-12:]}, ensure_ascii=False))

    def reset(self):
        self.v = {k: d[1] for k, d in DIMS.items()}
        self.events = []
        self.save()

    # ---------- 동역학 ----------
    def decay(self, now: float | None = None):
        now = now or time.time()
        dt = max(0.0, now - self.t)
        if dt <= 0:
            return
        for k, (_, base, half) in DIMS.items():
            f = math.exp(-math.log(2) * dt / half)
            self.v[k] = base + (self.v[k] - base) * f
        self.t = now

    def push(self, why: str, **targets: float):
        """targets: 차원 → 목표값(0~1). 관성·최대 변화 폭을 적용해 그쪽으로 조금 이동"""
        self.decay()
        moved = {}
        for k, goal in targets.items():
            if k not in self.v:
                continue
            cur = self.v[k]
            step = max(-MAX_STEP, min(MAX_STEP, (max(0.0, min(1.0, goal)) - cur) * INERTIA))
            if abs(step) >= 0.01:
                self.v[k] = cur + step
                moved[k] = round(step, 2)
        if moved:
            self.events.append({"t": time.time(), "why": why, "d": moved})
            self.events = self.events[-12:]

    # ---------- 평가 (appraisal) ----------
    def appraise_turn(self, read, situation: str, alerts: int, corrected: bool, praised: bool, repeat_q: bool):
        """사용자 발화 한 턴 + 현재 상황을 종합"""
        if situation == "emergency":
            self.push("경고 상황", serious=0.95, vigilance=0.9, tension=0.7, focus=0.9, joy=0.0, calm=0.35)
        elif situation == "flight":
            self.push("비행 중", focus=0.8, vigilance=0.6, serious=0.65, joy=min(self.v["joy"], 0.15))
        if corrected:
            self.push("내 답을 사용자가 바로잡음", embarrass=0.55, serious=0.6, satisfaction=0.1, calm=0.45)
        if praised:
            self.push("칭찬·감사", joy=0.55, satisfaction=0.6, warmth=self.v["warmth"] + 0.08)
        if repeat_q:
            self.push("같은 질문을 다시 받음(내 답이 부족했을 수 있음)", frustration=0.3, focus=0.7)
        m, act = getattr(read, "mood", "neutral"), getattr(read, "act", "question")
        if m == "urgent":
            self.push("사용자가 급함", focus=0.85, serious=0.75, tension=0.45, joy=0.05)
        elif m == "frustrated":
            self.push("사용자가 답답해함", serious=0.6, focus=0.75, joy=0.05, frustration=0.25)
        elif m == "worried":
            self.push("사용자가 걱정함", serious=0.6, worry=0.35, calm=0.55)
        elif m == "tired":
            self.push("사용자가 지쳐 보임", calm=0.75, warmth=self.v["warmth"] + 0.03, joy=0.15)
        elif m == "playful" and situation == "idle":
            self.push("가벼운 분위기", joy=0.55, calm=0.7, serious=0.15)
        elif m == "positive":
            self.push("좋은 분위기", joy=0.4, satisfaction=0.35)
        if act in ("question", "data_question") and situation == "idle" and m == "neutral":
            self.push("질문", curiosity=0.45, focus=0.5)
        if act == "about_eve":
            self.push("나에 대한 질문", curiosity=0.55)
        if act == "greeting":
            self.push("인사", warmth=self.v["warmth"] + 0.02, calm=0.7)
        if alerts == 0 and situation == "idle":
            self.push("평상시", vigilance=0.12)
        self.save()

    def appraise_job(self, status: str):
        if status == "done":
            self.push("작업 완료", satisfaction=0.65, joy=0.3, tension=0.0)
        elif status == "failed":
            self.push("작업 실패", frustration=0.35, embarrass=0.25, serious=0.6)
        elif status == "cancelled":
            self.push("작업 취소", calm=0.6)
        self.save()

    def appraise_alert(self, level: str):
        if level == "warning":
            self.push("경고 발생", vigilance=0.9, tension=0.65, serious=0.9, joy=0.0)
        elif level == "caution":
            self.push("주의 발생", vigilance=0.6, worry=0.3, serious=0.65)
        self.save()

    def bump_warmth(self, amount: float):
        self.push("함께한 대화", warmth=min(0.85, self.v["warmth"] + amount))

    # ---------- 표현 ----------
    def dominant(self, n: int = 3) -> list[tuple[str, float]]:
        self.decay()
        dev = {k: self.v[k] - DIMS[k][1] for k in DIMS if k != "warmth"}
        top = sorted(dev.items(), key=lambda x: -x[1])
        return [(k, round(self.v[k], 2)) for k, d in top[:n] if d > 0.08]

    def label(self) -> str:
        d = self.dominant(2)
        return "평온" if not d else "·".join(DIMS[k][0] for k, _ in d)

    def expression(self, situation: str) -> dict:
        """말투·길이·음성 표현 (판단 내용은 바꾸지 않음)"""
        self.decay()
        v = self.v
        tone = []
        if situation == "emergency" or v["serious"] > 0.8:
            tone.append("냉정하고 단호하게, 감정 표현 없이")
        elif v["tension"] > 0.4 or v["vigilance"] > 0.6:
            tone.append("차분하지만 긴장을 놓지 않은 말투")
        if v["embarrass"] > 0.3:
            tone.append("방금 실수를 짧게 인정하고 바로 바로잡는 태도(변명·과한 사과 없이)")
        if v["frustration"] > 0.25 and situation == "idle":
            tone.append("설명이 잘 전달되지 않았을 수 있으니 다른 방식으로 더 명확하게")
        if v["joy"] > 0.4 and situation == "idle" and v["serious"] < 0.5:
            tone.append("여유 있고 가벼운 말투, 재치 한 번 정도 괜찮음")
        if v["curiosity"] > 0.45 and situation == "idle":
            tone.append("흥미를 보이며, 필요하면 되묻기")
        if v["satisfaction"] > 0.5 and situation == "idle":
            tone.append("담백한 자신감")
        if v["worry"] > 0.3:
            tone.append("우려되는 점은 숨기지 말고 근거와 함께")
        if v["calm"] > 0.7 and not tone:
            tone.append("평온하고 부드럽게")
        humor_ok = situation == "idle" and v["serious"] < 0.55 and v["tension"] < 0.35 and v["embarrass"] < 0.3
        brevity = 0
        if situation != "idle" or v["tension"] > 0.4 or v["focus"] > 0.75:
            brevity = -1
        # 음성: 아주 작은 폭만 (부자연스러운 피치 변경은 하지 않음 — 속도·문장 사이 쉼만)
        rate = 0
        if situation == "emergency" or v["tension"] > 0.5:
            rate = 6
        elif v["calm"] > 0.72 and v["focus"] < 0.6:
            rate = -4
        pause = 1.0
        if situation == "emergency":
            pause = 0.7
        elif v["serious"] > 0.6 or v["worry"] > 0.3:
            pause = 1.15
        elif v["joy"] > 0.45:
            pause = 0.9
        # 에너지 코어: 움직임 세기·숨 쉬는 속도를 아주 조금 (경고 색은 규칙 엔진이 결정)
        energy = round(0.5 + 0.35 * (v["joy"] + v["curiosity"]) / 2 + 0.3 * v["tension"] - 0.2 * (v["calm"] - 0.6), 3)
        return {"tone": tone, "humor_ok": humor_ok, "brevity": brevity, "rate": rate, "pause": pause,
                "core": {"energy": max(0.3, min(1.0, energy)), "warm": round(v["warmth"], 2), "tension": round(v["tension"], 2)},
                "label": self.label()}

    def snapshot(self) -> dict:
        self.decay()
        return {"values": {k: round(x, 3) for k, x in self.v.items()}, "names": {k: d[0] for k, d in DIMS.items()},
                "base": {k: d[1] for k, d in DIMS.items()}, "label": self.label(), "events": self.events[-8:]}
