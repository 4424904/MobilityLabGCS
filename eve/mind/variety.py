"""v0.15 기계적인 말버릇 줄이기 — 문장을 '써 넣는' 것이 아니라, 최근 대화 흐름을 보고 빼기만 함.

- 매 답을 질문으로 끝내기: 최근 이브 답 2개가 모두 되묻기로 끝났으면, 이번 답 끝의 '일반적인 되묻기'는 뺌
  (사용자가 결정해야 하는 확인 질문·후속 질문처럼 내용이 있는 질문은 유지)
- AI 라는 설명 반복: 사용자가 묻지 않았는데 'AI 라서/저는 AI 이니까'를 최근에 이미 말했다면 뺌
- 밋밋한 맞장구로 시작: '좋은 질문이에요', '그렇군요' 같은 머리말 (본문이 있을 때만)
"""
from __future__ import annotations

import re

GENERIC_Q = re.compile(
    r"(더\s*(궁금|필요|도와)\S*|다른\s*(건|것|질문|궁금)\S*|도와\s*드릴\s*(게|일)\S*|어떠세요|어떠신가요|어떻게\s*생각하세요|"
    r"말씀해\s*주시겠어요|알려\s*주시겠어요|있으신가요|있으세요|필요하신가요|필요하세요|해\s*드릴까요|드릴까요|볼까요|할까요)\s*\?$")
CONTENT_Q = re.compile(r"(\d|월|일|시|분|어떻게\s*됐|잘\s*끝났|진행|결과|확정|맞아요|맞나요|괜찮으세요|승인|허용|보낼까요|실행할까요)")
AI_SELF = re.compile(r"(저는|제가|이브는)\s*(AI|인공지능|에이아이|프로그램|언어\s*모델)(라서|이라서|이니까|이기\s*때문에|로서|라|이라|이에요|예요|입니다)")
ASK_AI = re.compile(r"(AI|인공지능|에이아이|로봇|기계|사람이야|감정|느끼|의식|살아\s*있)", re.I)
BLAND_HEAD = re.compile(r"^(좋은\s*질문이에요|좋은\s*질문입니다|그렇군요|아\s*그렇군요|네,?\s*알겠습니다|물론이죠|물론입니다|흥미롭네요)[.!,]?\s+")


def _sents(t: str) -> list[str]:
    return [x for x in re.split(r"(?<=[.!?])\s+", t.strip()) if x]


def recent_question_endings(prev_replies: list[str]) -> int:
    n = 0
    for r in reversed(prev_replies):
        if r.strip().endswith("?"):
            n += 1
        else:
            break
    return n


def tidy(ans: str, user_q: str, prev_replies: list[str], urgent: bool = False) -> tuple[str, list[str]]:
    """반환: (다듬은 답, 적용한 규칙 이름들). 답의 뜻을 바꾸지 않고 덜어내기만 함 — 남는 게 없으면 원래 답"""
    if not ans or urgent:
        return ans, []
    notes = []
    s = _sents(ans)
    # 1) 질문 끝맺음 피로
    if len(s) >= 2 and recent_question_endings(prev_replies) >= 2:
        last = s[-1]
        if GENERIC_Q.search(last) and not CONTENT_Q.search(last):
            s = s[:-1]
            notes.append("q_fatigue")
    # 2) AI 라는 설명 반복
    if not ASK_AI.search(user_q):
        recent_ai = any(AI_SELF.search(r) for r in prev_replies[-4:])
        if recent_ai and len(s) >= 2:
            keep = [x for x in s if not AI_SELF.search(x)]
            if keep and len(keep) < len(s):
                s = keep
                notes.append("ai_self_repeat")
    # 3) 밋밋한 머리말
    if s:
        m = BLAND_HEAD.match(s[0])
        if m and len(s[0]) - m.end() >= 6:
            s[0] = s[0][m.end():]
            notes.append("bland_head")
        elif len(s) >= 2 and BLAND_HEAD.match(s[0] + " ") and len(s[0]) - BLAND_HEAD.match(s[0] + " ").end() < 1:
            s = s[1:]
            notes.append("bland_head")
    # 4) v0.18 같은 첫마디 반복("알겠어요." "네," "좋아요."가 연달아) — 최근 두 답과 같은 첫마디면 덜어냄(뒤에 할 말이 있을 때만)
    if s and prev_replies:
        head = OPENER.match(s[0])
        if head:
            w = re.sub(r"\W", "", head.group(1))
            same = sum(1 for r in prev_replies[-2:] if re.sub(r"\W", "", (OPENER.match(r.strip()) or [None, ""])[1] or "") == w)
            if same >= 1 and len(s[0]) - head.end() >= 4:
                s[0] = s[0][head.end():].lstrip(" ,")
                notes.append("same_opener")
            elif same >= 1 and len(s) >= 2 and len(s[0]) - head.end() < 2:
                s = s[1:]
                notes.append("same_opener")
    out = " ".join(s).strip()
    return (out or ans), notes


OPENER = re.compile(r"^((알겠어요|알겠습니다|네|넵|좋아요|그렇죠|그럼요|맞아요|오케이|알았어|응|좋아)[.!,~]?)\s*")
