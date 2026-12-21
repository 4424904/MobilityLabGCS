"""v0.17 말의 틀 읽기 — 누가(사용자·이브·기체) 무엇을(하려는지·안 하려는지·이미 했는지) 말하는지, 주제를 바꿨는지.

v0.16 대화에서 실측한 오해 (처음 보는 문장 시험, Qwen3 1.7B):
- "나 오늘 배터리 방전이야" → 기체 배터리 잔량을 읽어 줌 (사용자가 지쳤다는 비유)
- "나 상태 어때 보여?" → 기체 상태 / "나 지금 고도 너무 높아 기분이" → 이브의 감정 설명
- "모터에서 타는 냄새 나는데 일단 띄워볼게" → '기체 제어는 못 한다' (사용자가 스스로 하겠다는 말을 이브에게 내린 명령으로 오해)
- "부푼 배터리는 이번에 안 쓸 거야" → 배터리 잔량 (부정문)
- "배터리 얘기 말고 다른 거, 내일 회의 몇 시였지?" → 배터리 판단 기억을 읽어 줌 (주제 전환)

정해진 문장에 답을 붙이는 대신 문장 구조(대명사·소유·부정·서술어·전환 표지)로 틀을 읽어 다른 판단들이 함께 씀.
형태소 분석기 없이 낱말 단위로 보는 가벼운 방식이라 완벽하지 않음 — 확실하지 않으면 subject='none'(기존 동작)으로 둠.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

USER_TOK = {"나", "난", "내가", "나도", "나는", "나만", "나한테", "저", "전", "저는", "제가", "저도", "저만", "저한테", "나야", "내"}
EVE_TOK = {"너", "넌", "너는", "네가", "니가", "너도", "너한테", "당신", "이브", "이브야", "이브는", "이브가", "이브도", "eve"}
VEHICLE = re.compile(r"(기체|드론|헬기|비행체|멀티콥터|쿼드|x500|trx|탠덤|\d+\s*번\s*(기|기체)?|\d+\s*호기|[일이삼사]\s*번\s*기)", re.I)
# 사람에게도 비유로 쓰는 기계 말 — 주어가 사람이면 비유
MACHINE_STATE = re.compile(r"(배터리|방전|충전|과열|고도|연료|엔진|오버히트|저전압|추락|불시착|착륙|이륙|시동|recharge|버퍼링|렉|"
                           r"과부하|퓨즈|나갔|꺼졌|셧다운|재부팅|리셋|업데이트)", re.I)
PERSON_STATE = re.compile(r"(쉬고\s*싶|자고\s*싶|놀고\s*싶|괜찮(아|니|냐|으세요|은\s*거|지)|지쳐|지치|지칠|졸려|배고파|상태|컨디션|기분|피곤|졸려|졸리|힘들|지쳤|지친|아파|아프|우울|짜증|멘탈|체력|정신|머리|"
                          r"스트레스|빡|열\s*받|화나|좋아\s*보|괜찮아\s*보|어때\s*보|기운|녹초|번아웃)")
# 사람 상태 비유의 뜻 (AI 에 넘길 해석 — 사용자에게 그대로 말하지 않음)
METAPHOR = [   # (비유, 뜻, 같은 뜻의 평범한 말 — AI 가 없을 때 기존 문맥형 답이 알아듣게)
    (r"(방전|배터리\s*(나갔|없|바닥|다\s*됐|\d+\s*%)|충전\s*(이|좀)?\s*필요|녹초|번아웃)", "많이 지쳤다는 뜻", "나 오늘 너무 지쳤어"),
    (r"(과열|오버히트|열\s*받|퓨즈\s*나)", "화가 나거나 머리가 꽉 찼다는 뜻", "나 요즘 스트레스 많이 받아"),
    (r"(고도\s*(가|가\s*)?\s*(너무\s*)?높|하늘\s*을\s*날|이륙)", "기분이 아주 좋거나 들떴다는 뜻", "나 오늘 기분 엄청 좋아"),
    (r"(추락|불시착|바닥\s*(이야|쳤))", "기분이나 상황이 크게 나빠졌다는 뜻", "나 오늘 기분 너무 안 좋아"),
    (r"(재부팅|리셋|셧다운|꺼졌)", "쉬어야 한다·정신이 멍하다는 뜻", "나 좀 쉬어야 할 것 같아"),
    (r"(버퍼링|렉)", "머리가 잘 안 돌아간다는 뜻", "나 오늘 머리가 잘 안 돌아가"),
    (r"(시동\s*(이|가)?\s*(안|잘\s*안)\s*걸|시동\s*꺼|엔진\s*(이|가)?\s*(꺼|식|멈))", "기운이 안 나고 일이 손에 안 잡힌다는 뜻", "나 오늘 기운이 안 나"),
]

# 진행·포기·완료 — 위험 판단과 '좋은 결정이에요' 응답에 씀
PROCEED_V = re.compile(r"(쓰자|쓸게|쓸래|쓸\s*거|쓸까|쓰면\s*안\s*될까|쓰고|써도|써\s*볼|써야지|날릴까|띄울까|띄워\s*볼까|날려\s*볼까|갈까|해\s*볼까|날리자|날릴게|날릴래|날릴\s*거|날려\s*볼|날려도|날리고|"
                       r"띄우자|띄울게|띄울래|띄울\s*거|띄워\s*볼|띄워도|띄우고|이륙하자|이륙할게|이륙할래|비행하자|비행할게|비행할래|"
                       r"해\s*보자|해\s*볼게|해\s*볼래|할게|할래|할\s*거|하자|갈게|가자|갈래|가\s*볼|진행하자|진행할게|진행할래|강행|"
                       r"밀어붙|감아서\s*쓰|붙여서\s*쓰|그냥\s*(하|쓰|가|날|띄)|일단\s*(하|쓰|가|날|띄)|한\s*번만|한\s*바퀴|대충\s*(쓰|하|가|날|띄)|마지막으로|까지만|버텨|무시하고|"
                       r"돌려\s*볼|돌리자|돌릴게|돌릴래|돌려도|들어갈래|들어갈게|들어가자|출발할게|출발하자)")
NEG_BEFORE = re.compile(r"(?<![가-힣])(안|못|그만)\s*$")
REFRAIN = re.compile(r"((쓰|날리|띄우|하|가|이륙하|비행하)지\s*(말|않|마)|(?<![가-힣])안\s*(쓸|쓰|날|띄|할|갈|하|해)|(?<![가-힣])못\s*(쓰|쓸|날|띄)|빼고|빼자|뺄게|제외|보류|미루|미뤘|미룰|접자|접을|접고|접는|취소|그만두|그만\s*(할|하자|하고|해야|합시다)|철수|포기|"
                     r"쉬자|다음에\s*(하|날|띄)|교체\s*(하고|한\s*뒤|후에|부터)|바꾸고\s*(날|띄|쓰)|폐기\s*(할|하자|해야)|점검\s*(하고|부터|먼저))")
DONE = re.compile(r"(이미|벌써|방금)?\s*(폐기했|버렸|교체했|바꿨|갈았|새\s*걸로\s*(바꿨|갈았)|점검했|확인했|고쳤|수리했|처리했|반납했|격리했)")

SHIFT = re.compile(r"^(?:.*?)(?:그건\s*그렇고|그나저나|다른\s*(?:얘기|이야기|거)(?:인데|지만|고|로)?|그\s*얘기\s*말고|"
                   r"(?P<ex>\S+?)\s*(?:얘기|이야기|건|거)\s*(?:말고|그만(?:하고|하자)?|됐고|접고)(?:\s*다른\s*(?:거|얘기))?|"
                   r"화제\s*(?:를\s*)?바꿔|아\s*맞다|참\s*그리고|근데\s*그거\s*말고)\s*[,.]?\s*(?P<rest>.*)$")
FIRST_PERSON_ACT = re.compile(r"(시킬게|시킬래|시켜\s*볼게|내릴게|올릴게|바꿀게|볼게|볼래|할게|할래|갈게|갈래|쓸게|쓸래|날릴게|날릴래|띄울게|띄울래|해볼게|해볼래|띄워볼|날려볼|"
                              r"하려고|하려|할\s*거야|할\s*거예요|할\s*거임|할까\s*봐|해야겠|해야지|하겠어|할\s*참)")
REQUEST_TO_EVE = re.compile(r"(해\s*줘|해\s*주세요|해\s*줄래|해\s*줄\s*수|시켜|하라|해라|하세요|해\s*봐|줘\s*$|주세요)")


@dataclass
class Frame:
    subject: str = "none"            # user | eve | vehicle | none
    metaphor: str = ""               # 사용자가 자기 상태를 기계 말로 비유했을 때의 뜻
    plain: str = ""                  # 그 비유를 평범한 말로
    person_state: bool = False       # 사람(사용자·이브)의 상태·기분 이야기
    stance: str = "none"             # proceed | refrain | done | none
    self_act: bool = False           # 사용자 자신이 하겠다는 말 ("띄워볼게") — 이브에게 시키는 말이 아님
    shift: bool = False              # 주제 전환 표지
    exclude: list = field(default_factory=list)   # "배터리 얘기 말고" → ["배터리"]
    core: str = ""                   # 전환 표지 뒤의 실제 말 (없으면 원문)

    def no_vehicle(self) -> bool:
        """이 말에 기체 데이터를 읽어 주면 안 되는지"""
        return self.subject in ("user", "eve") and self.person_state


def _tokens(q: str) -> list[str]:
    return re.findall(r"[가-힣A-Za-z0-9]+", q.lower())


def stance_of(q: str) -> str:
    """하려는지(proceed)·안 하려는지(refrain)·이미 했는지(done). 부정은 진행 동사 바로 앞의 '안/못'만 봄
    ("교체 안 하고 그냥 날릴래" = 진행 — '안'은 교체에 걸림)"""
    proceed = False
    if re.search(r"(했었지|했었나|했던가|했었어\?|하자고\s*했|쓰자고\s*했|라고\s*했|기억\s*나)", q):
        return "none"                          # 지난 말을 되묻는 것 — 지금 하려는 게 아님
    from .situation import PROCEED as _SP, REFRAIN as _SR
    # v0.18 조치와 진행이 같이 있으면("배터리는 부풀었는데 프롭 교체하고 띄울게", "내일 교체할 건데 오늘은 날릴게") 진행으로 둠 —
    # 무엇을 고쳤고 무엇이 남았는지는 situation.read(절 단위)가 판단. v0.17 은 여기서 '고치니 안전'으로 읽어 오연결(외부 검토 실측)
    _go = bool(_SP.search(q)) and not re.search(r"((안|못)\s*(날|띄|쓰|쓸|돌)|날리지\s*않|띄우지\s*않|쓰지\s*않)", q)
    if not _go and re.search(r"(폐기|교체|버리|버릴|반납|격리|수리|고치|고칠|갈아)\S*\s*(할|하자|할게|할래|할\s*거|하려고|해야|끼울)", q) and \
            not re.search(r"(교체|수리|점검)\s*(안|없이)", q):
        return "refrain"                       # "그 배터리는 내일 폐기할 거야" — 문제 장비를 처리하겠다는 안전한 결정
    m = re.search(r"(납땜|교체|갈아\s*끼|조이|조여|말리|말려|고치|고쳐|수리|점검|보정|캘리브레이션)\S*?(하고|한\s*(뒤|다음|후)에?|고)\s+\S*\s*(날|띄|쓰|돌|가|할)", q)
    if m and not re.search(r"(안|없이|생략|건너)", q[m.start():m.end()]):
        return "proceed"                       # v0.18 고친 뒤 진행 — 해소 여부는 situation 이 대상별로 판단                       # "커넥터는 새로 납땜하고 날릴게" — 문제를 고친 뒤 진행(문제 장비를 그대로 쓰지 않음)
    if re.search(r"(빼고|제외하고|말고)\s.*(다른|새|여분|예비)\s*\S*\s*(로|으로)", q):
        return "refrain"                       # "그건 빼고 다른 배터리로 갈게" — 문제 장비는 안 씀(대체)
    for m in PROCEED_V.finditer(q):
        before = q[:m.start()]
        if re.match(r"\S*고\s*(했|그랬|말했|하셨)", q[m.end():m.end() + 8]):
            continue                           # "쓰자고 했다" — 남의 말·지난 말 인용
        if NEG_BEFORE.search(before) or re.search(r"(지\s*말|지\s*않)", q[m.start():m.end() + 6]):
            continue
        proceed = True
    if proceed:
        return "proceed"
    if DONE.search(q):
        return "done"
    if REFRAIN.search(q):
        return "refrain"
    return "none"


def read_frame(q: str) -> Frame:
    f = Frame(core=q.strip())
    text = q.strip()
    m = SHIFT.match(text)
    if m and (m.group("rest") or "").strip():
        f.shift = True
        f.core = m.group("rest").strip()
        ex = m.group("ex")
        if ex and ex not in ("그", "이", "저", "다른"):
            f.exclude = [ex]
    toks = _tokens(f.core)
    has_user = any(t in USER_TOK for t in toks[:6]) or bool(re.match(r"^(나|저)\s", f.core))
    # '내 기체'·'제 드론' 은 기체 이야기, '내일'·'제일' 은 대명사가 아님 (낱말 단위로 봄)
    has_eve = any(t in EVE_TOK for t in toks)
    # 몸·마음을 주어로 한 말("머리가 완전 오버히트야", "멘탈 배터리 5%")은 대명사가 없어도 사람 이야기
    body = bool(re.search(r"(^|\s)(머리|뇌|멘탈|정신|몸|마음|체력|눈|어깨|허리|목|다리|속|기분|컨디션)(가|이|는|은|도|\s)", f.core)) or \
        bool(re.search(r"(잠을?\s*(못|설)|밤새|피곤|졸려|잠이\s*부족)", f.core))
    veh = bool(VEHICLE.search(f.core))
    f.person_state = bool(PERSON_STATE.search(f.core) or (MACHINE_STATE.search(f.core) and not veh))
    if veh:
        f.subject = "vehicle"
    elif (has_user or body) and not has_eve:
        f.subject = "user"
    elif has_eve and not has_user:
        f.subject = "eve"
    if f.subject == "user" and not veh:
        for pat, meaning, plain in METAPHOR:
            if re.search(pat, f.core):
                f.metaphor, f.plain = meaning, plain
                f.person_state = True
                break
    f.stance = stance_of(f.core)
    f.self_act = bool(FIRST_PERSON_ACT.search(f.core)) and not REQUEST_TO_EVE.search(f.core)
    return f
