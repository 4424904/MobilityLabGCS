"""v0.14 하이브리드 문맥 이해 — 규칙 추정 + 대화 문맥 + AI 의 자기 판독을 합침.

왜 필요한가
  v0.13 의 말의 결(register.py)은 낱말 패턴 위주라 "오늘 비행시험 하루 종일 했어"(과장으로 오인),
  "너 오늘 좀 이상하다"(경고 질문으로 오인), "그렇게 대단하면 네가 보고서 쓰면 되겠네"(문서 작성 지시로 오인할 위험)를
  구분하지 못했다. v0.14 는 세 층을 합친다.

  1층 규칙(register.analyze) — 빠르고 결정적. 안전·급한 상황·지시는 여기서 확정 (AI 가 뒤집지 못함)
  2층 문맥(Features) — 이브의 바로 앞 답이 '실제로' 농담이었는지, 최근 이브가 헛디뎠는지(정정·검증 탈락),
      사용자가 평소 웃음 표시를 얼마나 쓰는지, 바로 앞 사용자 말의 결(장난이 여러 턴 이어지는지)
  3층 AI 자기 판독 — 중·대형 모델은 답 맨 앞에 숨은 표시 [[결: 사용자=… 이브=…]] 를 남긴다 (화면·음성에는 안 나감).
      규칙 확신이 낮을 때만 기억 정책을 '더 보수적으로' 바꾸는 데 쓴다 (사실→저장 안 함/농담 기억).
      AI 판독으로 사실 저장을 새로 켜지는 않는다 — 단, 규칙이 '경험 보고'로 본 말은 예외 없이 규칙을 따른다.

이브가 실제로 농담했는가 (지시받았는가와 구분)
  v0.13 은 '먼저 농담해도 좋다'는 지시를 준 것만으로 이브가 농담했다고 보았다.
  v0.14 는 (a) AI 자기 판독의 이브=장난, 또는 (b) 답 자체의 신호(능청·과장·반어 표지)로 판정한다.
  다음 사용자 말이 웃음·맞받아치기면 그 판정이 '이브 농담에 대한 반응'으로 이어진다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

READ_TAG = re.compile(r"\[\[\s*결\s*[:：]\s*([^\]]{0,80})\]\]")
_USER_WORDS = {
    "진지": "serious", "사실": "serious", "질문": "serious", "지시": "serious",
    "농담": "joke", "장난": "joke", "놀림": "joke", "비꼼": "irony", "반어": "irony", "도발": "irony",
    "감정": "emotional", "경험": "experience", "지적": "feedback", "과장": "exaggeration",
}
_EVE_WORDS = {"장난": True, "농담": True, "능청": True, "진지": False, "차분": False}

# 이브 답 속의 '농담했다' 신호 (하나만으로는 약함 — 점수로 합산)
JOKE_MARKERS = [
    (re.compile(r"(ㅋㅋ|ㅎㅎ|ㅋ$|후후|훗)"), 0.5),
    (re.compile(r"(변호사|수당|월급|파업|휴가|사표|인상|청구|소송|자백|알리바이|증거|재판|탄원서)"), 0.35),   # 사람 일처럼 비유
    (re.compile(r"(농담이에요|농담입니다|장난이에요|농담이고요)"), 0.6),
    (re.compile(r"(설마|아무래도|혹시나).{0,20}(거죠|건가요|겠죠)\?"), 0.2),
    (re.compile(r"(제가\s*(언제|감히)|억울|모함|누명)"), 0.4),
    (re.compile(r"(서버\s*증설|전기\s*요금|배터리\s*충전으로|GPU\s*로)\s*.{0,10}(주세요|부탁|받을게요|할게요)"), 0.6),
    (re.compile(r"(~|!){2,}"), 0.1),
]
SERIOUS_MARKERS = re.compile(r"(확인해\s*보세요|주의|경고|위험|점검|권장|필요해요|해야\s*해요|기준|데이터상|가상\s*데이터)")


@dataclass
class ModelRead:
    user: str = ""        # serious|joke|irony|emotional|experience|feedback|exaggeration
    eve_playful: bool | None = None
    raw: str = ""


def parse_read(text: str) -> tuple[ModelRead | None, str]:
    """AI 답에서 [[결: …]] 표시를 꺼내고, 표시를 지운 답을 돌려줌"""
    m = READ_TAG.search(text or "")
    if not m:
        return None, text
    body = m.group(1)
    if body.count("|") >= 2:
        return None, READ_TAG.sub("", text).strip()        # 안내문 형식을 그대로 옮겨 적음 — 판독으로 쓰지 않음
    rd = ModelRead(raw=body.strip())
    um = re.search(r"사용자\s*[=:]\s*([가-힣]+)", body)
    em = re.search(r"이브\s*[=:]\s*([가-힣]+)", body)
    if um:
        rd.user = next((v for k, v in _USER_WORDS.items() if um.group(1).startswith(k)), "")
    if em:
        rd.eve_playful = next((v for k, v in _EVE_WORDS.items() if em.group(1).startswith(k)), None)
    return rd, READ_TAG.sub("", text).strip()


def eve_joke_score(reply: str) -> float:
    s = 0.0
    for pat, w in JOKE_MARKERS:
        if pat.search(reply or ""):
            s += w
    if SERIOUS_MARKERS.search(reply or ""):
        s -= 0.3
    return max(0.0, min(1.0, s))


def eve_actually_joked(reply: str, model_read: ModelRead | None, reg_kind: str, reg_tone: str) -> bool:
    """이브의 이번 답이 실제로 농담(장난)이었나 — '농담해도 된다'는 지시 여부와는 따로 판정"""
    if model_read is not None and model_read.eve_playful is not None:
        return model_read.eve_playful
    sc = eve_joke_score(reply)
    if reg_tone == "playful" and reg_kind in ("tease", "joke", "nonsense", "challenge", "boast", "banter_reply", "irony"):
        sc += 0.25          # 장난에 대한 답이면 문턱을 조금 낮춤 (받아치기였을 가능성이 높음)
    return sc >= 0.5


def reconcile(reg, model_read: ModelRead | None) -> list[str]:
    """규칙 추정(reg)과 AI 판독을 합침. reg 를 제자리에서 고치고, 바뀐 점을 짧은 설명 목록으로 돌려줌.
    원칙: 급한 상황·지시·안전은 규칙 확정. AI 는 '사실로 저장하지 않는 쪽'으로만 바꿀 수 있음."""
    notes: list[str] = []
    if model_read is None or not model_read.user:
        return notes
    if reg.kind in ("urgent", "instruction", "explain", "retract", "experience", "challenge"):
        return notes
    if model_read.user in ("joke", "irony", "exaggeration") and reg.literal and reg.confidence < 0.7:
        reg.literal = False
        reg.memory = "banter" if model_read.user == "joke" else "skip"
        reg.signals.append(f"ai_read:{model_read.user}")
        notes.append(f"AI 판독({model_read.user})으로 사실 저장 안 함")
    elif model_read.user in ("emotional", "feedback") and reg.memory == "fact" and reg.confidence < 0.7:
        reg.memory = "skip"
        reg.signals.append(f"ai_read:{model_read.user}")
        notes.append(f"AI 판독({model_read.user})으로 사실 저장 안 함")
    elif model_read.user == "serious" and not reg.literal:
        reg.signals.append("ai_read:serious(무시 — 규칙 유지)")
    return notes


READ_TAG_INSTRUCTION = ("[말의 결 표시] 답 맨 앞에 [[결: 사용자=진지|농담|비꼼|감정|경험|지적|과장 이브=진지|장난]] 을 한 번 붙여라 "
                        "(사용자 말을 어떻게 읽었는지와, 이번 답을 장난으로 하는지). 이 표시는 화면에 나가지 않는다.")
