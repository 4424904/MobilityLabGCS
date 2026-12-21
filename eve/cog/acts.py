"""v0.18 누가 무엇을 말했는지 — 말한 사람·행동한 사람·전해 들은 말·이브가 했다는 말을 구분.

v0.17 실측: "김 대리가 그러는데 2번 GPS가 자꾸 튄대" → 2번 GPS 수치만 읽음(전언을 확인하지 않음),
"내가 아니라 김 대리가 2번 모드 바꿨어" → 모드만 읽음(누가 했는지 놓침),
"아까 네가 바람 괜찮다고 했잖아" → 지금 풍속만 읽음(이브가 정말 그렇게 말했는지 확인하지 않음),
"점검 끝나고 나서 보고서 쓰고, 그 다음에 회의 들어갈 거야" → 기체 상태를 읽음(사용자의 계획 진술).
여기서는 말의 행위(전언·타인 행동·이브 발언 확인·계획 진술)만 읽고, 무엇을 할지는 brain 이 정함.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

_WHO = r"([가-힣A-Za-z]{1,6}\s*(?:대리|과장|차장|부장|팀장|이사|주임|사원|교수|선배|씨)?\s*님?)"
HEARSAY_LEAD = re.compile(_WHO + r"\s*(?:(?:가|이|께서|님이)\s*(?:그러는데|그러던데|그랬는데|말하길|말하는데|하는\s*말이|그래서\s*그러는데|얘기하길)|"
                          r"(?:의)?\s*(?:말로는|말에\s*따르면|얘기로는|말을\s*들어\s*보면))\s*,?\s*")
HEARSAY_TAIL = re.compile(r"(?:(?:다|이)?(?:고\s*하더라|고\s*하던데|더라고|던데)|대|래|(?:이)?라던데|다던데|다더라|라더라)\s*[.!~]?\s*$")
OTHER_ACT = re.compile(r"(?:(?:내|제)가\s*아니(?:라|고)|(?:나|저)\s*(?:말고|아니고|아니라))\s*,?\s*" + _WHO + r"\s*(?:가|이|께서)\s+(.+)")
EVE_SAID = re.compile(r"(?:아까|방금|어제|전에|좀\s*전에|저번에)?\s*(?:네가|너가|니가|이브가|당신이|너\s+(?:아까|방금|어제|전에|저번에))\s+(.+?)(?:라고|다고|자고|냐고|라며|다며)\s*(?:했|그랬|말했|하지\s*않았|안\s*했)")
PLAN_STMT = re.compile(r"(?:[가-힣]+(?:ㄹ|을|할|갈|볼|쓸|들어갈|올|만날|끝낼|낼|칠|할)\s*(?:거야|거예요|겁니다|계획이야|예정이야|예정)|하려고(?:\s*해)?|하기로\s*했어|할\s*생각이야)\s*[.!~]?$")
SEQ = re.compile(r"(끝나고\s*나서|끝나면|하고\s*나서|한\s*다음에?|그\s*다음에?|그러고\s*나서|이후에|먼저|마지막으로)")


@dataclass
class Act:
    kind: str            # hearsay | other_act | eve_said | plan | none
    who: str = ""
    content: str = ""


def read_act(q: str) -> Act:
    t = q.strip()
    m = EVE_SAID.search(t)
    if m:
        return Act("eve_said", "이브", m.group(1).strip())
    m = OTHER_ACT.search(t)
    if m:
        return Act("other_act", m.group(1).strip(), m.group(2).strip())
    m = HEARSAY_LEAD.search(t)
    if m:
        who = m.group(1).strip()
        if who not in ("내", "제", "나", "저", "너", "네", "이브"):
            return Act("hearsay", who, t[m.end():].strip())
    mm = re.search(r"([가-힣])래\s*[.!~]?\s*$", t)
    if mm and (ord(mm.group(1)) - 0xAC00) % 28 == 8:
        return _plan_or_none(t)              # '띄울래·갈래'(하고 싶다)는 전언 '-래'가 아님 (H6 실측)
    if HEARSAY_TAIL.search(t) and not re.search(r"(\?|해\s*줘|알려)", t) and len(t) > 8:
        if re.search(r"(대|래|던데|더라)\s*[.!~]?\s*$", t) and not re.search(r"(그런대|괜찮대\?|어땠대)", t):
            wm = re.match(r"^\s*([가-힣]{1,4}\s*(?:대리|과장|차장|부장|팀장|이사|주임|교수|선배)\s*님?|[가-힣]{2,4}\s*씨)\s*(?:이|가|께서)?\s+", t)
            return Act("hearsay", wm.group(1).strip() if wm else "", t[wm.end():] if wm else t)
    return _plan_or_none(t)


def _plan_or_none(t: str) -> Act:
    if PLAN_STMT.search(t) and "?" not in t and not re.search(r"(줘|주세요|해\s*둬|기억해)", t):
        return Act("plan", "", t)
    return Act("none")


def claim_from_hearsay(content: str) -> str:
    """'2번 기체 GPS가 자꾸 튄대' → '2번 기체 GPS가 자꾸 튄다'"""
    c = re.sub(r"(는|은)?\s*(대|래|다던데|라던데|다더라|라더라|다고\s*하더라|다고\s*하던데|더라고|던데)\s*[.!~]?\s*$", "다", content.strip())
    return c


def topic_words(text: str) -> list[str]:
    ws = re.findall(r"[가-힣A-Za-z]{2,}", text)
    stop = {"괜찮", "괜찮다", "괜찮다고", "아까", "그거", "그건", "했잖아", "말했", "네가", "너가", "이브"}
    out = []
    for w in ws:
        w2 = re.sub(r"(이|가|은|는|을|를|도|만|에|에서|으로|로|랑|하고|이랑)$", "", w)
        if len(w2) >= 2 and w2 not in stop:
            out.append(w2)
    return out
