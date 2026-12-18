"""사용자 발화 읽기 — 말의 종류(대화 행위)와 분위기를 추정해 이번 답의 방식을 정합니다.

AI 엔진 없이도 동작하는 가벼운 규칙 추정이며, 결과는 '추정'으로만 쓰입니다
(사용자 감정을 단정하지 않고, 답의 길이·말투·유머 여부를 고르는 데만 사용).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

ACTS = {
    "backchannel": r"^(응+|어+|네+|예+|그래+|그렇구나|그렇군|아하|오+|음+|ㅇㅇ|웅|좋아|오케이|ok|알겠어|알았어|그치|맞아)[.!~?\s]*$",
    "greeting": r"(안녕|하이|좋은\s*(아침|저녁|오후)|반가워|왔어|나\s*왔|출근|퇴근)",
    "thanks": r"(고마워|고맙|감사|땡큐|수고했|수고해)",
    "praise": r"(잘했|최고|똑똑|대단|멋지|훌륭|기특)",
    "joke": r"(ㅋㅋ|ㅎㅎ|농담|웃기|장난|재밌는\s*얘기|개그)",
    "feeling_share": r"(피곤|힘들|지쳐|졸려|짜증|스트레스|우울|걱정|불안|속상|신나|기분\s*좋|행복|배고파)",
    "about_eve": r"(너는|넌|너\s*(누구|뭐|이름)|이브는|너의|네가|니가).{0,12}(누구|뭐|어때|생각|좋아|싫어|할\s*수|느껴|기분)",
    "opinion": r"(어떻게\s*생각|네\s*생각|의견|추천|뭐가\s*나을|어느\s*게|괜찮을까|해도\s*될까|맞아\?|맞지\?)",
    "data_question": r"(배터리|고도|속도|gps|지피에스|위성|통신|링크|바람|풍속|경고|상태|위치|모드|기체|시동|비행|착륙|복귀)",
    "command": r"(해\s*줘|해\s*주세요|알려\s*줘|켜|꺼|바꿔|저장|기억해|지워|보여\s*줘)",
}
MOODS = {
    "urgent": r"(빨리|급해|지금\s*당장|위험|큰일|어떡해|어떻게\s*해|비상|!!)",
    "frustrated": r"(왜\s*(이래|안\s*돼|자꾸)|짜증|답답|아\s*진짜|또\s*그래|틀렸|이상해|엉망|말이\s*돼)",
    "tired": r"(피곤|지쳐|졸려|힘들|녹초|야근|밤새)",
    "playful": r"(ㅋㅋ|ㅎㅎ|농담|장난|재밌|웃기|하하)",
    "positive": r"(좋아|고마워|최고|잘했|기분\s*좋|신나|다행)",
    "worried": r"(걱정|불안|괜찮을까|무서|위험하지|문제\s*없을까)",
}


@dataclass
class TurnRead:
    act: str = "question"
    mood: str = "neutral"
    urgency: float = 0.0
    short_input: bool = False
    asks_opinion: bool = False
    signals: list = field(default_factory=list)


def read_turn(q: str) -> TurnRead:
    t = q.strip()
    low = t.lower()
    r = TurnRead(short_input=len(t) <= 10)
    for act, pat in ACTS.items():
        if re.search(pat, low):
            r.act = act
            r.signals.append(act)
            break
    else:
        r.act = "question" if re.search(r"(\?|까|니|나요|어\?|야\?|뭐|어떻|왜|언제|어디|누가|몇)", t) else "statement"
    if re.search(ACTS["opinion"], low):
        r.asks_opinion = True
    for mood, pat in MOODS.items():
        if re.search(pat, low):
            r.mood = mood
            break
    if r.mood == "urgent" or t.count("!") >= 2:
        r.urgency = 0.8
    return r


def humor_level(adapt: dict, persona: dict) -> int:
    """설정한 유머 정도(0~2) + 사용자 반응으로 배운 조정"""
    return int(persona.get("humor", 1)) + (1 if adapt.get("humor", 0) > 0.3 else -1 if adapt.get("humor", 0) < -0.3 else 0)


def plan(read: TurnRead, situation: str, adapt: dict, persona: dict, reg=None) -> str:
    """이번 답의 방식 한 줄 (AI 에 전달). situation: idle | flight | emergency
    v0.13: reg(말의 결)가 있으면 농담·감정·길이 지시는 register.plan_line 이 맡고, 여기서는 상황·분위기만"""
    humor_level_ = humor_level(adapt, persona)
    verb = persona.get("verbosity", "normal")
    vb = adapt.get("verbosity", 0)
    if vb < -0.3 and verb == "normal":
        verb = "short"
    elif vb > 0.3 and verb == "normal":
        verb = "detailed"
    out = []
    if situation == "emergency":
        return "[이번 답 방식] 경고 상황. 가장 중요한 위험과 권고를 먼저, 단호하고 짧게. 농담·맞장구 금지."
    if reg is not None and reg.kind not in ("question", "statement", "small_talk", "fact"):
        pass                                     # 농담·감정·지시 등은 register.plan_line 이 안내
    elif read.act == "backchannel":
        out.append("사용자가 짧게 맞장구쳤다. 한 문장 이하로 가볍게 받거나, 이어갈 말이 있으면 짧게 이어라. 새 보고를 늘어놓지 마라")
    elif read.act in ("greeting", "thanks", "praise"):
        out.append("가벼운 인사·감사 표현이다. 한두 문장으로 자연스럽게. 기체 보고는 꼭 필요할 때만 한 마디")
    elif read.act == "joke":
        out.append("사용자가 가볍게 농담하고 있다. 센스 있게 한 마디 받아치되 길게 끌지 마라" if situation == "idle"
                   else "사용자가 농담했지만 비행 중이다. 짧게 웃어넘기고 업무로 돌아와라")
    elif read.act == "feeling_share":
        out.append("사용자가 자기 상태를 말했다. 먼저 짧게 공감하고, 도움이 될 한 가지만 제안하라. 과장된 위로나 상담 말투는 쓰지 마라")
    elif read.act == "about_eve":
        out.append("이브 자신에 대한 질문이다. 이브의 성격대로 솔직하게 답하되 사람의 감정·경험이 있다고 주장하지 마라")
    elif read.asks_opinion:
        out.append("의견을 묻고 있다. 결론(내 의견)을 먼저 말하고 근거를 한두 개. 데이터와 다르면 동의하지 마라")
    elif read.act == "data_question":
        out.append("데이터 질문이다. 판단에 필요한 수치만, 결론부터")
    mood_note = {"urgent": "사용자가 급해 보인다(추정). 인사·군더더기 없이 바로 답",
                 "frustrated": "사용자가 답답해하는 것 같다(추정). 변명하지 말고 원인과 해결을 짧게",
                 "tired": "사용자가 지쳐 보인다(추정). 부드럽고 짧게, 필요하면 한 마디 배려",
                 "playful": "분위기가 가볍다. 여유 있으면 위트 한 번",
                 "worried": "사용자가 걱정하고 있다(추정). 근거를 들어 차분하게, 위험하면 위험하다고 분명히",
                 "positive": "분위기가 좋다. 자연스럽게"}.get(read.mood)
    if mood_note:
        out.append(mood_note)
    if situation == "flight":
        out.append("비행 중이므로 위트는 빼고 간결하게")
    elif reg is None and humor_level_ <= 0:
        out.append("농담하지 마라")
    elif reg is None and humor_level_ >= 2 and read.act not in ("data_question",):
        out.append("여유가 있으면 가벼운 위트를 섞어도 좋다")
    if reg is None:
        length = {"short": "1~2문장", "normal": "1~3문장", "detailed": "필요하면 5문장까지"}[verb]
        if read.act in ("backchannel", "greeting", "thanks", "praise", "joke"):
            length = "1~2문장"
        out.append(f"길이 {length}")
    elif verb == "short":
        out.append("사용자는 짧은 답을 좋아한다")
    elif verb == "detailed":
        out.append("사용자는 자세한 답을 좋아한다")
    out = [x for x in out if x]
    return ("[이번 답 방식] " + ". ".join(out) + ".") if out else ""
