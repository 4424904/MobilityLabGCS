"""v0.15 복합 의도 — 한 번에 한 말 안의 여러 의도를 각각 다룸.

v0.14 까지는 말 하나에 결(Register)이 하나였다. 그래서
  "ㅋㅋ 농담이고, 다음 주 편대 비행 언제로 잡는 게 좋을까?"  → 철회만 처리하고 질문을 놓침(1.7B 실측: "알아요, 진지하게 안 들었어요")
  "아 짜증나, 아무튼 1번 기체 배터리 좀 봐줘"                → 감정 아니면 지시 중 하나만
  "할 일에 보고서 추가하고 내일 9시에 회의 알림 맞춰 줘"      → 앞의 것 하나만
같은 일이 생겼다. 여기서는 말을 의미 단위(구)로 나누고 각 구의 결을 따로 읽은 뒤 역할을 정한다.

  retract   앞 말 철회("농담이고", "그건 장난이었고")  → 부수 처리(기억 되돌리기)만 하고 나머지를 본 질문으로
  primary   가장 다뤄야 할 구(급함 > 지시 > 질문·설명 > 지적·비꼼 등 > 감정 > 진술 > 장난)
  aside     함께 있는 다른 의도(감정·장난·진술) → 이번 답에서 한마디로만 짚을 것(메모)
  commands  두 개 이상의 실행형 지시 → 각각 실행하고 결과를 함께 알림

나누는 기준은 문장 끝·연결어("그리고", "근데", "아무튼", "농담이고", "그건 그렇고")와 '~하고 ~해 줘'의 지시 연결.
결 판단 자체는 register.analyze(규칙+문맥)를 구마다 다시 씀 — 별도의 정해진 답 문장은 없음.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .register import Register, analyze

RETRACT_HEAD = re.compile(r"^(ㅋ+|ㅎ+|\s)*((아까|방금|그|그거|그건|앞에|앞|어제)\s*(건|거|말|말은|얘기는?|한\s*말은?)?\s*)?"
                          r"(농담|장난|그냥\s*해\s*본\s*말)(이고|이었고|였고|이었구|은\s*그렇고|\s*빼고|이었어|이야|였어)\s*[,.]?\s*")
TOPIC_SHIFT = re.compile(r"\s*(?:[,.]\s*|\s)(아무튼|암튼|그건\s*그렇고|그나저나|근데|그런데|아\s*그리고|그리고|참,|참\s)\s*")
SENT_END = re.compile(r"(?<=[.!?？！])\s+|\n+")
# '~하고 ~해 줘' 같은 지시 연결 — 앞 구가 지시처럼 끝날 때만 자름
CMD_JOIN = re.compile(r"(추가하고|넣고|만들고|맞춰\s*주고|맞추고|알려\s*주고|정리하고|열고|찾고|보내고|기록하고|적고|저장하고|켜고|끄고)\s*,?\s+")
PRIORITY = {"urgent": 0, "instruction": 1, "explain": 2, "question": 2, "feedback_eve": 3, "challenge": 3, "about_us": 3,
            "light_choice": 3, "experience": 4, "emotional": 4, "boast": 5, "statement": 6, "small_talk": 6,
            "exaggeration": 7, "tease": 7, "irony": 7, "joke": 8, "nonsense": 8, "banter_reply": 8, "retract": 9}


@dataclass
class Part:
    text: str
    reg: Register
    role: str = "aside"          # primary | aside | retract | command


@dataclass
class Intents:
    parts: list[Part] = field(default_factory=list)
    retract: bool = False         # 맨 앞에서 앞 말을 철회함
    primary: Part | None = None
    commands: list[Part] = field(default_factory=list)

    @property
    def multi(self) -> bool:
        return len([p for p in self.parts if p.role != "retract"]) > 1 or self.retract

    def main_text(self, whole: str) -> str:
        """본 질문으로 다룰 글 — 철회 머리말을 뗀 나머지"""
        rest = [p.text for p in self.parts if p.role != "retract"]
        return " ".join(rest).strip() or whole

    def asides(self) -> list[Part]:
        return [p for p in self.parts if p.role == "aside"]

    def memo(self) -> str:
        """AI 에게 줄 한 줄(이브만 봄) — 본 의도에 답하면서 다른 의도도 놓치지 않게"""
        out = []
        if self.retract:
            out.append("사용자가 바로 앞 말을 농담이라고 거둬들였다(그 내용은 사실로 쓰지 않음) — 그 얘기는 짧게 넘기고 지금 질문에 답할 것")
        a = [p for p in self.asides() if p.reg.kind in ("emotional", "experience", "boast", "tease", "joke", "irony", "challenge")]
        if a and self.primary:
            kinds = {"emotional": "감정", "experience": "한 일 이야기", "boast": "자랑", "tease": "장난", "joke": "농담",
                     "irony": "반어", "challenge": "비꼼"}
            out.append("이 말에는 " + ", ".join(f"{kinds.get(p.reg.kind, p.reg.kind)}('{p.text[:30]}')" for p in a) +
                       "도 섞여 있다 — 한마디로 짚고 본 요청에 답할 것")
        if len(self.commands) > 1:
            out.append(f"요청이 {len(self.commands)}개다 — 각각 처리 결과를 빠짐없이 말할 것")
        return " / ".join(out)


def _clauses(text: str) -> list[str]:
    t = text.strip()
    parts = [x for x in SENT_END.split(t) if x and x.strip()]
    out: list[str] = []
    for p in parts:
        bits = TOPIC_SHIFT.split(p)
        # split 은 구분어도 돌려주므로 구분어는 버림
        bits = [b for b in bits if b and b.strip() and not TOPIC_SHIFT.fullmatch(" " + b + " ")
                and not re.fullmatch(r"(아무튼|암튼|그건\s*그렇고|그나저나|근데|그런데|아\s*그리고|그리고|참,?)", b.strip())]
        for b in bits:
            cm = list(CMD_JOIN.finditer(b))
            if cm:
                last = 0
                for m in cm:
                    out.append(b[last:m.end(1)].strip())
                    last = m.end()
                out.append(b[last:].strip())
            else:
                out.append(b.strip())
    return [x for x in out if len(re.sub(r"[\s.,!?~ㅋㅎ]", "", x)) >= 1]


def split(text: str, **ctx) -> Intents:
    """말 → 의도 묶음. ctx 는 register.analyze 의 문맥 인자(last_eve, eve_joked, alerts, flight, ...)"""
    it = Intents()
    t = text.strip()
    m = RETRACT_HEAD.match(t)
    if m and len(t) - m.end() >= 4:
        it.retract = True
        it.parts.append(Part(t[:m.end()].strip(), Register(kind="retract", literal=False, memory="skip"), "retract"))
        t = t[m.end():]
    clauses = _clauses(t) if len(t) > 8 else [t]
    if len(clauses) > 4:                      # 아주 긴 말은 나누지 않음(문단 받아쓰기 등)
        clauses = [t]
    for c in clauses:
        c = re.sub(r"^(근데|그런데|그리고|아무튼|암튼|그나저나|아\s*그리고|참)\s*[,.]?\s*", "", c).strip() or c
        r = analyze(c, **ctx)
        if CMD_JOIN.search(c + " ") and r.kind in ("statement", "fact", "small_talk"):
            # '할 일에 보고서 추가하고' — 뒤에 이어지는 지시와 같은 실행형 지시
            r.kind, r.literal, r.memory = "instruction", True, "skip"
        it.parts.append(Part(c, r))
    body = [p for p in it.parts if p.role != "retract"]
    if body:
        best = min(body, key=lambda p: (PRIORITY.get(p.reg.kind, 6), -len(p.text)))
        best.role = "primary"
        it.primary = best
        cmds = [p for p in body if p.reg.kind == "instruction"]
        if len(cmds) > 1:
            for p in cmds:
                p.role = "command"
            it.commands = cmds
    return it


# ---------------- v0.18 독립된 요청 여러 개 ----------------
# "1번 배터리 몇 퍼야? 그리고 내일 10시에 점검 알림도 맞춰 줘" — v0.17 은 알림 하나로 보고 질문까지 알림 내용에 넣었음.
# 질문과 지시(또는 서로 다른 질문)가 문장 끝·'그리고' 로 나뉘어 있으면 각각 따로 처리하고 답을 이어 붙임.
# 조건("X면 Y")·이유("X라서 Y")·순서("X하고 나서 Y")로 이어진 말은 하나의 요청이라 나누지 않음.
_TOP_SPLIT = re.compile(r"(?<=[?？])\s+|(?<=[.!])\s+(?=\S)|\s*[,.]?\s*(?:그리고|그리고요|아\s*그리고|또|그리구)\s+")
_REQ_KINDS = ("question", "instruction", "explain", "urgent")


def independent_requests(text: str, **ctx) -> list[str]:
    t = text.strip()
    if len(t) < 12 or "\n" in t:
        return [t]
    bits = [b.strip(" ,") for b in _TOP_SPLIT.split(t) if b and b.strip(" ,")]
    # v0.18 생략된 뒤 조각("…몇 퍼야? 그리고 2번은?")은 앞 조각의 물음을 대상만 바꿔 이어 받음 (5차 실측: E4B 가 '2번은?'만 받아 답을 빠뜨림)
    for i in range(1, len(bits)):
        m = re.fullmatch(r"(?:그리고\s*|그럼\s*)?(\d+\s*번(?:\s*기체)?)\s*(?:은|는|도)\s*[?？]?", bits[i])
        if m and re.search(r"\d+\s*번", bits[i - 1]):
            bits[i] = re.sub(r"\d+\s*번(?:\s*기체)?", m.group(1), bits[i - 1], count=1)
    if not (2 <= len(bits) <= 3) or any(len(b) < 4 for b in bits):
        return [t]
    kinds = []
    for b in bits:
        r = analyze(b, **ctx)
        k = r.kind
        if re.search(r"(\?|까\s*$|니\s*$|나\s*$|어\s*$|야\s*$|지\s*$)", b) and re.search(r"(몇|뭐|어때|어떻|언제|어디|누구|왜|있어|괜찮|됐|했|나와|얼마)", b):
            k = "question"
        if re.search(r"(줘|주세요|줄래|해\s*둬|해\s*놔|맞춰|추가해|기억해)\s*[.!?]?$", b):
            k = "instruction"
        kinds.append(k)
    if sum(1 for k in kinds if k in _REQ_KINDS) < 2 or not any(k in ("question", "explain") for k in kinds):
        return [t]
    # 뒤 조각이 앞 조각을 가리키기만 하면(그거·그럼 …) 한 요청
    if any(re.match(r"^(그거|그건|그럼|그러면|그래서|그걸|그것|거기)", b) for b in bits[1:]):
        return [t]
    return bits
