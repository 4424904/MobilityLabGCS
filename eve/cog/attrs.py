"""v0.17 속성 기억 — "정기 점검은 매주 수요일 오전이야" 같은 '무엇은 어떻다'를 주제 열쇠로 저장하고, 바뀌면 최신으로 고침.

처음 보는 문장 시험(세트 H, 1.7B)에서:
- "정기 점검은 매주 수요일 오전이야" → 저장 안 됨(AI 가 말만 받음)
- "아 아니다, 정기 점검 목요일 오전으로 바뀌었어" → "수고하셨어요. 어땠어요?" (경험 이야기로 오해)
- "정기 점검 무슨 요일이었지?" → 다른 기억(나침반 점검 판단)을 읽음
주제(정기 점검)를 열쇠로 묶으면 같은 주제의 새 말이 예전 값을 '대체됨'으로 남기고(수정 이력) 새 값이 답이 됨.
출처는 사용자 말(user). 정해진 문장이 아니라 '주어 + 값 + (바뀌었어)' 구조로 읽음.
"""
from __future__ import annotations

import re

VALUE = (r"(매주|매일|매달|매월|격주|주마다|평일|주말|\S*요일|오전|오후|\d{1,2}\s*시|\d+\s*층|"
         r"\S+에서|\S+실|\S+호|\S+팀|\S+님|\S+\s*(대리|과장|차장|부장|이사|팀장|주임|사원|교수|선배|님)|\d+\s*(분|시간|개|대|명|원|%)|\d+\s*번\S*|"
         r"\S*(캐비닛|캐비넷|선반|서랍|창고|박스|상자|책상|사무실|랙|칸|보관함))")
DECL = re.compile(r"^(?:아\s*)?(?P<subj>[가-힣A-Za-z0-9 ]{2,18}?)(?:은|는)\s+(?P<val>.{2,40}?)\s*(?:이야|야|예요|이에요|입니다|이다|이고|임|으로\s*정했어|로\s*정했어|으로\s*하기로\s*했어|로\s*하기로\s*했어)?[.!~ ]*$")
CHANGE2 = re.compile(r"^(?:아\s*)?(?:아니(?:다|야)?\s*[,.]?\s*)(?P<val>.{1,20}?)\s*(?:말고|아니고)\s+(?P<new>.{1,20}?)(?:였다|이었다|였어|이었어|야|이야|예요|이에요)[.!~ ]*$")
ASK = re.compile(r"(?P<subj>[가-힣A-Za-z0-9 ]{2,18}?)(?:은|는|이|가)?\s*(?:무슨|몇|어느|어디|언제|뭐)\s*(?:요일|시|층|날|곳|였|이었|라고|더라|야|지)")
STOP_SUBJ = {"그거", "이거", "저거", "오늘", "내일", "어제", "나", "너", "저", "제", "내", "날씨", "기분", "컨디션", "상태", "바람", "배터리"}


def norm_subj(s: str) -> str:
    s = re.sub(r"^(그리고|근데|아|참|그럼|그)\s+", "", (s or "").strip())
    s = re.sub(r"\s+", " ", s)
    return s.strip(" ,.")


SLOT_NOUN = re.compile(r"(장소|위치|곳|보관함|보관\s*장소|자리|시간|시각|날짜|요일|일정|담당자|번호|주소|회의실|방|층|마감|기한|주기|모델|기종)")
PROFILE_SUBJ = re.compile(r"^((내|제|나의|저의)\s*)?(이름|호칭|직책|직함|직급|역할|담당|나이|생일|소속)$")   # '드론 정비 담당'은 업무 속성, '내 담당'만 프로필


def _valueish(v: str, subj: str = "") -> bool:
    return bool(re.search(VALUE, v or "")) or bool(SLOT_NOUN.search(subj or ""))


def read_decl(q: str) -> dict | None:
    """'정기 점검은 매주 수요일 오전이야' → {subj, value}. 질문·감정·요청·전해 들은 말이면 None"""
    t = q.strip()
    if re.search(r"(대|래|던데|다더라|라더라|대요|래요)\s*[.!~]?\s*$", t) or re.search(r"(말로는|말에\s*따르면|그러는데|그러던데)", t):
        return None              # v0.18 전해 들은 말은 속성으로 저장하지 않음 (H6 실측: '이 과장님 말로는 2번 모터가 좀 뜨겁대' → 속성 저장)
    if "?" in t or re.search(r"(해\s*줘|해\s*주세요|알려|맞춰|할까|하자|싶|좋아|싫어|피곤|힘들|ㅋㅋ|ㅎㅎ|잖아|거든|해야|어야|라서|니까|면\s|지만|는데|던데|결정|하기로|정했)", t):
        return None
    if re.search(r"(ㄹ게|[을를]?\s*(쓸|할|갈|볼|올|낼|줄|칠|놓을|둘)게|래|려고|겠어|거야|어요|아요|았어|었어|했어)[.!~ ]*$", t):
        return None                     # "보고서 초안은 내일 오전에 쓸게" — 앞으로 할 일(계획), 속성 아님
    m = DECL.match(t)
    if not m:
        return None
    subj, val = norm_subj(m.group("subj")), m.group("val").strip()
    if len(val.split()) > 5:
        return None
    if re.search(r"(까지|부터|마감|기한|\d{1,2}\s*월\s*\d{1,2}\s*일|내일|모레|다음\s*주)", val):
        return None                     # 마감·특정 날짜 일정은 계획 기록(plans)이 맡음 — 속성은 반복·고정 사실(요일·층·장소)
    if subj in STOP_SUBJ or len(subj) < 2 or PROFILE_SUBJ.search(subj) or not _valueish(val, subj):
        return None
    return {"subj": subj, "value": clean_value(val)}


CHANGE_TAIL = re.compile(r"^(?P<head>.+?)\s*(?:으로|로)\s*(?:바뀌었|바뀜|바뀐대|변경됐|변경되었|변경|옮겼|바꿨|미뤄졌|당겨졌)\S*[.!~ ]*$")
LEAD = re.compile(r"^(?:아(?!니)\s*)?(?:아니(?:다|야|고)?|아\s*참|정정할게|잘못\s*말했(?:네|어))?\s*[,.]?\s*")


def read_change(q: str, last_subj: str = "") -> dict | None:
    """'아 아니다, 정기 점검 목요일 오전으로 바뀌었어' → {subj: 정기 점검, value: 목요일 오전}.
    '아니 화요일 말고 금요일이었다' → 직전 주제의 새 값"""
    t = q.strip()
    m = CHANGE_TAIL.match(t)
    if m:
        head = LEAD.sub("", m.group("head")).strip()
        head = re.sub(r"(?P<a>\S+?)(?:은|는|이|가)\s", r"\g<a> ", head, count=1)
        old = ""
        mo = re.search(r"\s(\S+)\s*(?:말고|아니고|에서)\s", " " + head + " ")
        if mo:
            old = mo.group(1)
            head = re.sub(r"\s*\S+\s*(?:말고|아니고|에서)\s+", " ", " " + head).strip()
        toks = head.split()
        idx = next((i - 1 for i, w in enumerate(toks) if i > 1 and re.fullmatch(r"(대리|과장|차장|부장|이사|팀장|주임|사원|교수|선배|님)", w)), None) or \
            next((i for i, w in enumerate(toks) if i > 0 and re.search(r"(\d|요일|오전|오후|매주|매일|격주)", w)), None) or \
            next((i for i, w in enumerate(toks) if i > 0 and re.search(VALUE, w)), None)   # 숫자·요일 값을 먼저('보관함 5번 캐비닛' — 보관함은 주제)
        if idx is None and len(toks) >= 2:
            idx = len(toks) - 1
        if idx:
            subj, val = norm_subj(" ".join(toks[:idx])), " ".join(toks[idx:])
            if subj not in STOP_SUBJ and len(subj) >= 2 and _valueish(val, subj):
                return {"subj": subj, "value": val, "old": old}
    m = CHANGE2.match(t)
    if m and last_subj and _valueish(m.group("new"), last_subj):
        return {"subj": last_subj, "value": m.group("new").strip(), "old": m.group("val").strip()}
    return None


def asked_subject(q: str) -> str:
    m = ASK.search(q.strip())
    return norm_subj(m.group("subj")) if m else ""


def key_for(subj: str) -> str:
    return "attr:" + re.sub(r"\s+", "", subj)


def clean_value(v: str) -> str:
    v = re.sub(r"(에|에다)\s*(있어|있다|있음|있어요|있습니다|둬|뒀어|둠|놔뒀어|놨어|보관해|보관\s*중이야|보관하고\s*있어)[.!]*$", "", (v or "").strip())
    return re.sub(r"\s*(이다|이야|입니다|이에요|예요|야)?[.!]*$", "", v.strip()).strip()


def fact_text(subj: str, value: str) -> str:
    j = "은" if ((ord(subj[-1]) - 0xAC00) % 28 if "가" <= subj[-1] <= "힣" else 0) else "는"
    return f"{subj}{j} {value}"


def has_batchim(w: str) -> bool:
    c = (w or " ").strip()[-1:] or " "
    if "가" <= c <= "힣":
        return (ord(c) - 0xAC00) % 28 != 0
    return c.isdigit() and c in "0136789"          # 영·일·삼·육·칠·팔·구 (받침 있음)


def ro(w: str) -> str:
    """(으)로 — ㄹ 받침은 '로'"""
    c = (w or " ").strip()[-1:]
    if "가" <= c <= "힣" and (ord(c) - 0xAC00) % 28 not in (0, 8):
        return w + "으로"
    return w + "로"


def ida(w: str, ending: str = "예요") -> str:
    """서술격: '오전' → '오전이에요', '3시' → '3시예요'"""
    if ending == "예요":
        return w + ("이에요" if has_batchim(w) else "예요")
    if ending == "였죠":
        return w + ("이었죠" if has_batchim(w) else "였죠")
    if ending == "라고":
        return w + ("이라고" if has_batchim(w) else "라고")
    return w + ending
