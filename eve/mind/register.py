"""대화의 '결' 읽기 (v0.13) — 이 말이 농담인지, 장난인지, 반어인지, 과장인지, 헛소리인지, 진지한 질문·업무 지시·감정인지.

mood.read_turn 은 '말의 종류' 하나만 골랐습니다(첫 번째로 걸린 규칙). 그래서 "ㅋㅋ 보고서 써줘"는 농담,
"나 오늘부터 우주비행사야"는 사실 진술로 읽혔고, 기억에도 사실처럼 저장될 수 있었습니다.

이 모듈은 여러 신호를 함께 보고 다음을 정합니다.
  kind     말의 결 (urgent·instruction·emotional·joke·tease·irony·exaggeration·nonsense·banter_reply·fact·question·small_talk …)
  literal  문자 그대로 받아들일 말인가 — 농담·장난·반어·헛소리는 False (기억에 사실로 저장하지 않음)
  memory   fact(사실로 기억 가능) | banter(농담으로만 기억 — 나중에 맞장구 소재) | skip(기억하지 않음)
  tone     playful | warm | serious | urgent | neutral — 답의 말투와 음성 억양
  length   one(한 마디) | short | normal | long — 답 길이
  humor_ok 이브가 받아치거나 먼저 장난을 걸어도 되는가 (경고·비행·업무 지시·힘든 감정이면 False)

규칙 기반 '추정'이며, AI 가 있으면 이 추정을 '참고'로 넘겨 AI 가 문맥을 보고 최종 판단하게 합니다(정답처럼 강요하지 않음).
안전·권한 판단에는 쓰이지 않습니다(그건 guard·권한 관리자).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

LAUGH = re.compile(r"(ㅋ{2,}|ㅎ{2,}|하하|크크|키키|ㅋ\s*$|lol|\bkk\b|😂|🤣|😆)", re.I)
JOKE_META = re.compile(r"(농담|장난(이|친|치|임|으로)|뻥(이|임|치)|구라|아무\s*말|드립|웃자고|헛소리|개그|진담\s*아니|낚였|속았지)")
RETRACT = re.compile(r"^\s*(아\s*)?(농담|장난|뻥|구라)(이야|이에요|입니다|임|이지|이었어|이었어요|친\s*거|친\s*거야)?\s*[.!~ㅋㅎ]*\s*$"
                     r"|(방금|아까)\s*(건|거|말은)\s*(농담|장난|뻥)"
                     r"|^\s*(아니\s*)?(그냥|괜히)\s*(해\s*본|한|던져\s*본|떠\s*본)\s*(말|소리)(이야|이에요|임|이지)?\s*[.!~ㅋㅎ]*\s*$")
EXAGGERATION = re.compile(r"(백\s*번|천\s*번|만\s*번|백만\s*(번|개)|평생|죽겠|죽을\s*것\s*같|죽는\s*줄|미치겠|돌아\s*버리|세상에서\s*제일|우주\s*최강|"
                          r"역대급|산더미|지구\s*끝|영원히|천\s*년|백\s*년|숨\s*넘어|머리\s*터지|눈\s*빠지)")
# 이브를 놀리는 말
TEASE = re.compile(r"(이브|너|넌|니가|네가).{0,12}(바보|멍청|허당|고장\s*났|또\s*틀|맨날\s*틀|ai\s*맞|기계라서|로봇이라서|"
                   r"월급|삐졌|질투|연애|여자\s*친구|남자\s*친구|애인|잠\s*좀|졸지|배고프|밥\s*먹|커피\s*마시|퇴근\s*안|야근)", re.I)
# 사람만 하는 일을 사물이 했다는 말, 불가능한 자기 주장 → 헛소리(농담) 추정
ABSURD_THING = re.compile(r"(드론|기체|배터리|프로펠러|프롭|gps|지피에스|모터|노트북|프린터|커피\s*머신|에어컨|컴퓨터|조종기|짐벌)"
                          r"\S{0,3}\s*.{0,14}(고백|결혼|삐졌|파업|출근|퇴근|월급|휴가|연애|사랑|화났|화내|울었|울어|노래|춤|사표|이혼|투정|질투)", re.I)
ABSURD_SELF = re.compile(r"(나|내가|난|저|제가)\s*(사실|오늘부터|이제부터|원래)?\s*.{0,10}"
                         r"(외계인|우주\s*비행사|대통령|재벌|로봇이|뱀파이어|마법사|슈퍼맨|아이언맨|화성에서|투명\s*인간|신이|천재\s*해커|억만장자)")
IRONY_WORD = re.compile(r"(끝내줬|끝내주네|끝내주더라|알차더라|알찼|대단했|훌륭했|생산적이었|유익했|참\s*잘|아주\s*잘|자알|잘~|자~알|퍽이나|퍽도|어련하|대단하시|훌륭하시|고오맙|고~맙|역시나|그럼\s*그렇지|아주\s*좋|"
                        r"참\s*좋|정말\s*잘\s*하는\s*짓|잘\s*하는\s*짓|기가\s*막히|환상적이네|완벽하네|최고다\s*최고)")
NEG_EVENT = re.compile(r"(아무것도\s*안|하나도\s*안|결정된\s*게\s*(없|하나도)|정해진\s*게\s*없|안\s*정해|또|역시|틀|망|고장|늦|안\s*돼|안\s*되|실수|떨어|끊|날아갔|날렸|꺼졌|추락|사고|야근|비\s*온|박살|버그|에러|오류|지연|취소)")
EMOTION_NEG = re.compile(r"(힘들|지쳐|지친|속상|우울|짜증|서운|외로|불안|무서|화나|화가|억울|슬프|울고\s*싶|때려\s*치|그만두고\s*싶|"
                         r"스트레스|막막|답답|자괴감|멘붕|번아웃|미안해\s*죽)")
EMOTION_POS = re.compile(r"(신나|행복|뿌듯|설레|기쁘|좋아\s*죽|최고의\s*날|다행이|살았다|드디어)")
URGENT = re.compile(r"(위험해|위험하|비상|추락|불\s*(났|이야)|화재(?!\s*(감시|탐지|예방|대응|경보|드론|사업|프로젝트|진압\s*드론))|연기\s*(나|가)|다쳤|사고\s*(났|나)|급해|살려|큰일|어떡해|긴급)")
INSTRUCTION = re.compile(r"((해|써|만들어|찾아|정리해|보내|추가해|알려|바꿔|켜|꺼|열어|저장해|기억해|지워|띄워|보여|읽어|확인해|비교해|요약해|불러|"
                         r"봐|맞춰|넣어|잡아|적어|기록해|체크해|살펴|점검해|계산해|예약해|등록해|설정해)\s*(줘|주세요|줄래|줄래요|봐|주라|줄\s*수\s*있어)"
                         r"|해\s*(놔|둬)|(을|를|좀)\s*부탁(해|할게|드려))")
FACT_STATEMENT = re.compile(r"(하기로|결정|확정|정했|까지야|까지예요|마감|납품|일정|맡게|담당|바꿨|교체했|옮겼|이사|입사|출장|회의|미팅|"
                            r"\d+\s*월\s*\d+\s*일|\d{1,2}/\d{1,2})")
EXPLAIN = re.compile(r"(설명해|원리|어떻게\s*(돼|되는|작동|동작)|왜\s*그런|자세히|차이(가|는|점)|비교해|정리해|알려\s*줘.*(방법|절차)|장단점)")
SMALL = re.compile(r"(점심|저녁|아침|커피|날씨|주말|퇴근|출근|회식|운동|영화|음악|드라마|게임|여행|잠|졸려|배고|간식|휴가)")
WORK_TOPIC = re.compile(r"(기체|비행|카메라|열화상|센서|사양|해상도|배터리|gps|통신|링크|모터|프롭|보고서|문서|파일|시험|일정|마감|과제|프로젝트|코드|빌드|파라미터|로그|정산|계약|회의)", re.I)
# v0.14 갑작스러운 신분 변화 주장 + 웃음 → 장난일 가능성 높음 ("나 오늘부로 회사 대표 됐어 ㅋㅋ")
SELF_PROMO = re.compile(r"(나|내가|난|저)\s*(오늘부로|오늘부터|이제부터|내일부터|지금부터|방금)\s*.{1,14}(됐|이야|야|임|된다|될\s*거)")
JOKE_THEN = re.compile(r"^(ㅋ+|ㅎ+|\s)*(농담이고|농담이었고|장난이고|장난이었고|농담은\s*그렇고|장난은\s*그렇고|농담\s*빼고)\s*[,.]?\s*")
# v0.14 문맥을 봐야 하는 결
EXPERIENCE = re.compile(r"((했어|했다|했음|했네|했지|끝냈|끝났|마쳤|미뤘|미뤄졌|연기했|취소했|취소됐|다녀왔|갔다\s*왔|성공했|실패했|망했|통과했|떨어졌|붙었|해\s*냈|해냈|날렸|띄웠|돌렸|"
                        r"하고\s*왔|보고\s*왔|만나고\s*왔)(어|다|음|네|지|어요)?\s*[.!~ㅋㅎ]*\s*(진짜|정말|완전)?\s*[.!~ㅋㅎ]*$|"
                        r"(었|았|였|렸|했|됐|왔|갔)(고|는데|거든|어서)\s*[.!~ㅋㅎ]*$)")
ACTIVITY = re.compile(r"(시험|비행|발표|회의|미팅|출장|납품|점검|정비|세팅|교육|촬영|보고|제출|실증|테스트|인터뷰|면접|정산|코딩|디버깅|용접|조립|"
                      r"배터리|기체|드론|프로펠러|모터|부품|장비|현장)")
MOOD_WORD = re.compile(r"(기분|컨디션|멘탈|하루)\S*\s*.{0,6}(별로|꿀꿀|최악|꽝|엉망|안\s*좋|나쁘|구려|그저\s*그래|좋|최고|째지|날아갈)|"
                       r"(오늘|요즘|이번\s*주)\s*(은|는)?\s*(진짜|정말|완전|너무|좀)?\s*(최악|망했|꽝|엉망|우울|꿀꿀|지친다|힘들다)|"
                       r"(다|전부|모든\s*게)\s*꼬였")
FEEDBACK_EVE = re.compile(r"(너|넌|니가|네가|이브)\S*\s*.{0,12}(이상(하|한|해)|왜\s*그래|왜\s*이래|평소랑|평소와|달라졌|맛이\s*갔|정신\s*(없|차려)|"
                          r"고장\s*났|오락가락|횡설수설|딴소리|엉뚱한\s*소리|답답하|말귀|말이\s*(좀\s*)?(많아|늘었|줄었|없어)|수다\S*\s*(늘|떨|스러)|"
                          r"건방|까칠해|시크해|친절해졌|똑똑해졌|멍청해졌|둔해졌|변했)")
CHALLENGE = re.compile(r"((그렇게|그리|그렇게나)\s*(대단|잘났|똑똑|잘\s*알|잘하)\S*\s*(면|하면|다면)|"
                       r"(네가|니가|너가|이브가)\s*.{0,14}(하면\s*되겠|해\s*보든가|해\s*봐라|하시든가|하든가|하던가|하지\s*그래|해라\s*그럼))")
BOAST = re.compile(r"(나|내가|난|저|제가)\s*(오늘\s*)?(좀\s*|진짜\s*|완전\s*)?(천재|대단|최고|짱|똑똑|잘생|예쁘|미쳤|레전드|능력자|멋있|멋졌|잘했|잘\s*한\s*듯)\S*\s*"
                   r"(인\s*것\s*같|인\s*듯|던\s*듯|었던\s*듯|던\s*거\s*같|잖아|지|아냐|아니냐|아님|아니야|인가|다|야|임|$)")
ABOUT_US = re.compile(r"(나|저)(하고|랑|와|이랑)\s*(일하는|같이\s*일하는|지내는|얘기하는|대화하는)\s*(거|게|건)\s*.{0,8}(어때|어떠|좋아|힘들|재밌|피곤|지루|귀찮|싫)|"
                      r"(너|넌|이브)\S*\s*.{0,6}(나한테|나에게|저한테)\s*.{0,6}(서운|불만|화났|삐졌|섭섭)|(나|저)\s*없으면\s*.{0,8}(심심|외롭|허전|어떡)|"
                      r"(우리|나랑\s*너)\s*(사이|케미|호흡|팀워크)|(나|저)\s*(어떤\s*사람|어때\s*보여)")
LIGHT_CHOICE = re.compile(r"(\S+)\s*(이랑|랑|하고|vs|VS|아니면|or)\s*(\S+)\s*(중에?|중\s*에)?\s*(뭐|어느|어떤)\s*(먹|마시|골라|할까|가|게\s*나|나아|좋)|"
                          r"(뭐\s*먹지|뭐\s*먹을까|뭐\s*마실까|골라\s*줘|정해\s*줘|추천\s*좀|뭐가\s*나아|(메뉴|간식|야식|음료)\S*\s*(하나\s*)?(추천|골라|정해))|"
                          r"^\S+\s+(마실까|먹을까|할까|갈까|볼까)\s+\S+\s+(마실까|먹을까|할까|갈까|볼까)|"
                          r"\S+파(야|냐|예요|에요)\s*\S+파(야|냐|예요|에요)")
QUESTION = re.compile(r"(\?|까\s*$|니\s*$|나요|어\s*\?|야\s*\?|뭐|어떻|왜|언제|어디|누가|몇|무슨|어느)")


@dataclass
class Register:
    kind: str = "statement"
    literal: bool = True
    tone: str = "neutral"
    memory: str = "fact"
    length: str = "short"
    humor_ok: bool = True
    retract: bool = False          # "농담이야" — 바로 앞 말을 사실로 받지 말 것
    confidence: float = 0.5
    signals: list = field(default_factory=list)

    def label(self) -> str:
        return {"urgent": "급한 상황", "instruction": "업무 지시", "emotional": "감정 표현", "joke": "농담",
                "tease": "이브를 놀리는 장난", "irony": "반어(비꼼)", "exaggeration": "과장", "nonsense": "일부러 하는 엉뚱한 장난",
                "banter_reply": "이브 농담에 대한 반응", "fact": "사실 전달", "question": "질문", "explain": "설명 요청",
                "small_talk": "가벼운 일상 대화", "statement": "일반 진술", "retract": "앞 말이 농담이었다고 밝힘",
                "experience": "한 일을 들려줌(경험 보고)", "feedback_eve": "이브의 말·상태에 대한 지적", "challenge": "도발·비꼼(진짜 지시 아님)",
                "boast": "가벼운 자기 자랑", "about_us": "이브와의 관계에 대한 질문", "light_choice": "가벼운 선택 고민",
                "joke_request": "농담을 청함", "monologue": "혼잣말"}.get(self.kind, self.kind)


def analyze(text: str, *, last_eve: str = "", eve_joked: bool = False, alerts: int = 0, flight: bool = False,
            eve_slipped: bool = False, laugh_rate: float = 0.0, prev_kind: str = "") -> Register:
    """last_eve: 이브의 바로 앞 답, eve_joked: 그 답이 '실제로' 농담이었는가(지시받았는지가 아니라 — v0.14),
    alerts: 지금 경고 수, flight: 비행 중,
    v0.14 문맥: eve_slipped = 최근 이브 답이 걸러지거나 정정받음(그러면 "너 이상하다"는 진짜 지적일 가능성↑),
    laugh_rate = 이 사용자가 평소 웃음 표시를 쓰는 비율(높으면 웃음 표시만으로는 장난 신호가 약함), prev_kind = 바로 앞 사용자 말의 결"""
    t = (text or "").strip()
    low = t.lower()
    r = Register()
    sig = r.signals
    laugh = bool(LAUGH.search(t))
    for name, pat in (("laugh", LAUGH), ("joke_meta", JOKE_META), ("exaggeration", EXAGGERATION), ("tease", TEASE),
                      ("absurd", ABSURD_THING), ("absurd_self", ABSURD_SELF), ("irony_word", IRONY_WORD), ("neg_event", NEG_EVENT),
                      ("emotion_neg", EMOTION_NEG), ("emotion_pos", EMOTION_POS), ("mood", MOOD_WORD),
                      ("experience", EXPERIENCE), ("activity", ACTIVITY), ("feedback_eve", FEEDBACK_EVE), ("challenge", CHALLENGE),
                      ("boast", BOAST), ("about_us", ABOUT_US), ("light_choice", LIGHT_CHOICE), ("urgent", URGENT), ("instruction", INSTRUCTION),
                      ("fact", FACT_STATEMENT), ("explain", EXPLAIN), ("small", SMALL), ("work", WORK_TOPIC), ("question", QUESTION)):
        if pat.search(low):
            sig.append(name)
    if re.search(r"(지\s*\?|잖아|맞지|그치|그렇지|안\s*그래|아니야\s*\?|인정\?|최고지|최고잖|당연하지)\s*[?!~ㅋㅎ.]*$", t):
        sig.append("agree_seek")
    has = set(sig)

    # 1) 급한 상황 — 웃음 표시가 있어도 진지하게 (단, '죽겠다' 같은 과장만 있는 건 아님)
    if "urgent" in has and not ("joke_meta" in has) and not (laugh and "urgent" in has and not alerts and re.search(r"(큰일|어떡해)", low)):
        r.kind, r.tone, r.literal, r.memory, r.length, r.humor_ok, r.confidence = "urgent", "urgent", True, "skip", "short", False, 0.8
        return _context(r, alerts, flight)
    # 1-0) v0.17 "농담 하나 해 줘" — 농담을 청함 (30분 연속 대화 실측 E4B: '업무 지시'로 읽혀 "농담은 지금 상황에 맞지 않아요")
    if re.search(r"(농담|개그|아재\s*개그|드립|웃긴\s*(얘기|이야기|거|말)|재밌는\s*(얘기|이야기|거|말))\s*(하나|좀|한\s*번|한번)?\s*(해|들려|말해|던져|쳐|해\s*봐|해\s*줘)", low) \
            and not re.search(r"(농담\s*(말고|아니고|그만))", low):
        r.kind, r.tone, r.literal, r.memory, r.length, r.humor_ok, r.confidence = "joke_request", "playful", True, "skip", "short", not alerts and not flight, 0.85
        return _context(r, alerts, flight)
    # 1-0b) v0.18 혼잣말 — "아 뭐였더라", "어디 뒀지…", "에휴 어쩌지" : 이브에게 묻는 말이 아님. 길게 답하거나 기체 수치를 읽지 않음
    if "?" not in t and len(t) <= 22 and re.search(r"^(아+|어+|음+|흠+|에휴|아이고|하아|하|으음|어디\s*보자|가만)\s*[,.…~]*\s*.*"
                                                   r"(더라|던가|드라|었지|았지|뒀지|놨지|두었지|어쩌지|어떡하지|어떻게\s*하지|뭐더라|하지)\s*[.…~]*\s*$", t) \
            and not re.search(r"(이브|너|네가|니가)", t):
        r.kind, r.tone, r.literal, r.memory, r.length, r.humor_ok, r.confidence = "monologue", "neutral", True, "skip", "one", not alerts, 0.6
        sig.append("monologue")
        return _context(r, alerts, flight)
    # 1-1) "농담 말고", "진지하게" — 장난을 끝내고 진지한 이야기로
    if re.search(r"(농담\s*(말고|아니고|빼고|그만)|장난\s*(말고|그만|아니고)|진지하게|진심으로|진짜\s*궁금)", low):
        r.kind = "explain" if "explain" in has else ("instruction" if "instruction" in has else "question")
        r.literal, r.memory, r.tone, r.humor_ok, r.confidence = True, "skip", "neutral", False, 0.8
        r.length = "long" if r.kind == "explain" else "short"
        sig.append("serious_switch")
        return _context(r, alerts, flight)
    # 2) "농담이야" — 앞 말을 철회
    if RETRACT.search(t):
        r.kind, r.retract, r.literal, r.memory, r.tone, r.length, r.confidence = "retract", True, False, "skip", "playful", "one", 0.9
        return _context(r, alerts, flight)
    # 2-0) v0.14 "ㅋㅋ 농담이고, 다음 주 편대 비행 언제로 잡을까" — 앞 말 철회 + 진짜 질문/말
    jm = JOKE_THEN.match(t)
    if jm and len(t) - jm.end() >= 6:
        rest = analyze(t[jm.end():], last_eve=last_eve, alerts=alerts, flight=flight, eve_slipped=eve_slipped, prev_kind=prev_kind)
        rest.retract = True
        rest.signals.append("retract_then")
        return rest
    if SELF_PROMO.search(t) and laugh and "question" not in has and not ({"absurd", "absurd_self"} & has):
        r.kind, r.literal, r.memory, r.tone, r.length, r.confidence = "joke", False, "banter", "playful", "one", 0.6
        sig.append("self_promo")
        return _context(r, alerts, flight)
    # 2-1) v0.14 문맥형 결 — 특정 낱말 하나가 아니라 '누구에게·무엇에 대한 말인가'로
    if "challenge" in has:
        # "그렇게 대단하면 네가 보고서 쓰면 되겠네" — '보고서 써'가 들어 있어도 지시가 아니라 비꼼·도발
        r.kind, r.literal, r.memory, r.tone, r.length, r.confidence = "challenge", False, "skip", "playful", "one", 0.75
        return _context(r, alerts, flight)
    if "feedback_eve" in has:
        # "너 오늘 좀 이상하다" — 최근에 이브가 헛디뎠으면 진짜 지적, 아니면 가벼운 장난일 수도. 둘 다 '이브 자신을 돌아보기'
        r.kind, r.literal, r.memory, r.length, r.confidence = "feedback_eve", True, "skip", "short", 0.7
        r.tone = "neutral" if (eve_slipped or not laugh) else "playful"
        r.humor_ok = not eve_slipped
        sig.append("eve_slipped" if eve_slipped else "maybe_playful")
        return _context(r, alerts, flight)
    if "mood" in has and (not re.search(r"(기체|배터리|비행기|시스템)", low) or re.search(r"(꼬였|오늘|요즘)", low)) \
            and not re.search(r"(했지|했더라|했었지|기억나|뭐라고|왜\s*그랬)", low):          # "어제 뭐 때문에 기분 안 좋았다고 했지?"는 회상 질문
        pos = bool(re.search(r"(좋|최고|째지|날아갈)", low)) and not re.search(r"(안\s*좋|별로)", low)
        r.kind, r.literal, r.tone, r.length, r.confidence = "emotional", True, "warm", "short", 0.7
        r.memory = "fact" if pos else "skip"
        r.humor_ok = pos or laugh
        return _context(r, alerts, flight)
    if "boast" in has and not ({"emotion_neg"} & has):
        r.kind, r.literal, r.memory, r.tone, r.length, r.confidence = "boast", False, "skip", "playful", "one", 0.65
        return _context(r, alerts, flight)
    if "about_us" in has:
        r.kind, r.literal, r.memory, r.tone, r.length, r.confidence = "about_us", True, "skip", "playful", "short", 0.7
        return _context(r, alerts, flight)
    if "light_choice" in has and "work" not in has and ("instruction" not in has or
                                                         re.search(r"(메뉴|간식|야식|음료|먹|마실)\S*\s*(하나\s*)?(추천|골라|정해)", t)):
        r.kind, r.literal, r.memory, r.tone, r.length, r.confidence = "light_choice", True, "skip", "playful", "one", 0.65
        return _context(r, alerts, flight)
    if "experience" in has and "activity" not in has and "question" not in has and (last_eve or "").rstrip().endswith("?") \
            and not ({"absurd", "absurd_self", "joke_meta"} & has):
        has.add("activity")                 # 이브가 물어본 것에 대한 답으로 한 일을 들려줌 ("바람 세서 다음 주로 미뤘어")
        sig.append("answer_to_eve")
    if "experience" in has and "activity" in has and "question" not in has and not ({"absurd", "absurd_self", "joke_meta"} & has) and \
            not re.search(r"(기로\s*(결정\s*)?했|기로\s*결정|할\s*거|예정|하려고|할게|하자고\s*했|잡았|잡혔)", low):
        # "오늘 비행시험 하루 종일 했어" — 한 일을 들려주는 말(경험). 고생했다는 속뜻이 있을 수 있음
        r.kind, r.literal, r.memory, r.tone, r.length, r.confidence = "experience", True, "fact", "warm", "short", 0.7
        if re.search(r"(하루\s*종일|밤새|늦게까지|새벽까지|아침부터|새벽부터|몇\s*시간|(한|두|세|네|다섯|여섯|\d+)\s*시간|겨우|드디어)", low):
            sig.append("effort")
        if re.search(r"(성공|통과|해\s*냈|해냈|붙었|드디어|잘\s*(됐|끝났|마쳤|했))", low):
            sig.append("good_outcome")
        if re.search(r"(실패|망했|떨어졌|날렸|박살|안\s*됐)", low):
            sig.append("bad_outcome")
            r.humor_ok = False
        return _context(r, alerts, flight)
    # 3) 설명 요청·업무 지시 — 웃음이 섞여도 지시는 지시
    if "explain" in has and not ({"absurd", "absurd_self", "tease"} & has):
        r.kind, r.literal, r.memory, r.tone, r.length, r.humor_ok, r.confidence = "explain", True, "skip", "neutral", "long", False, 0.7
        return _context(r, alerts, flight)
    if "instruction" in has and not ({"absurd", "absurd_self", "tease"} & has):
        r.kind, r.literal, r.memory, r.confidence = "instruction", True, "skip", 0.75
        r.tone = "playful" if laugh else "neutral"
        r.length = "normal"
        r.humor_ok = laugh
        return _context(r, alerts, flight)
    # 4) 힘든 감정 — 웃음이 있어도 가볍게 넘기지 않음(과장이면 공감 + 가벼운 톤 허용)
    if "emotion_neg" in has:
        heavy = bool(re.search(r"(울고\s*싶|그만두고\s*싶|때려\s*치|우울|번아웃|외로|자괴감|무서)", low))
        r.kind, r.literal, r.memory, r.confidence = "emotional", True, "skip", 0.7
        r.tone = "warm"
        r.length = "short"
        r.humor_ok = (laugh or "exaggeration" in has) and not heavy
        if "exaggeration" in has:
            sig.append("exaggerated_feeling")
        return _context(r, alerts, flight)
    # 5) 이브의 농담에 웃거나 받아친 말
    if eve_joked and (laugh or re.search(r"^(아\s*)?(뭐야|뭐래|에이|하하|웃기|재밌|노잼|썰렁|아재)", low)) and "question" not in has:
        r.kind, r.literal, r.memory, r.tone, r.length, r.confidence = "banter_reply", False, "skip", "playful", "one", 0.7
        return _context(r, alerts, flight)
    # 6) 비문자적인 말
    if {"absurd", "absurd_self"} & has:
        r.kind, r.literal, r.memory, r.tone, r.length, r.confidence = "nonsense", False, "banter", "playful", "one", 0.7 if laugh else 0.55
        return _context(r, alerts, flight)
    if "tease" in has:
        r.kind, r.literal, r.tone, r.length, r.confidence = "tease", False, "playful", "one", 0.65
        r.memory = "skip" if "question" in has else "banter"
        return _context(r, alerts, flight)
    if re.search(r"(겨우|고작)\s*\S*\s*(세|네|다섯|여섯|일곱|여덟|아홉|열|스무|\d{1,3})\s*(개|번|건|시간|명|통)\S*\s*(밖에|뿐)", t) and \
            re.search(r"(여유|한가|널널|편하|좋다|좋네|살만|행복)", t):
        # v0.15 '회의 겨우 다섯 개밖에 없네 여유롭다' — 많은 것을 '겨우…밖에'로 말하고 여유롭다고 함 → 반어
        r.kind, r.literal, r.memory, r.tone, r.length, r.confidence = "irony", False, "skip", "dry", "short", 0.6
        r.signals.append("irony_count")
        return _context(r, alerts, flight)
    if "irony_word" in has and ("neg_event" in has or laugh or t.endswith("~")):
        r.kind, r.literal, r.memory, r.tone, r.length, r.confidence = "irony", False, "skip", "dry", "short", 0.6
        return _context(r, alerts, flight)
    if "joke_meta" in has:
        r.kind, r.literal, r.memory, r.tone, r.length, r.confidence = "joke", False, "banter" if len(t) >= 10 else "skip", "playful", "one", 0.6
        return _context(r, alerts, flight)
    if laugh and len(re.sub(r"[ㅋㅎ\s.!?~]", "", t)) == 0:          # 웃음만 ("ㅋㅋㅋ")
        if prev_kind in ("joke", "nonsense", "tease", "challenge", "boast", "banter_reply"):
            r.kind = "banter_reply"                                       # 장난이 여러 턴 이어지는 중
            r.literal, r.memory, r.tone, r.length, r.confidence = False, "skip", "playful", "one", 0.6
            return _context(r, alerts, flight)
        r.kind, r.literal, r.memory, r.tone, r.length, r.confidence = "joke", False, "skip", "playful", "one", 0.5
        return _context(r, alerts, flight)
    # 웃음 표시만으로는 농담이 아님 — "커피 끊었어 ㅋㅋ 이제 차만 마셔"는 사실(실측: E4B 시험에서 선호가 농담으로 분류됨)
    if "exaggeration" in has:
        r.kind, r.literal, r.memory, r.tone, r.length, r.confidence = "exaggeration", True, "skip", "playful" if laugh else "warm", "short", 0.6
        return _context(r, alerts, flight)
    # 7) 문자 그대로의 말
    if "emotion_pos" in has:
        r.kind, r.tone, r.memory, r.length = "emotional", "warm", "fact", "short"     # 좋은 일(합격·통과)은 기억해도 됨
    elif "explain" in has:
        r.kind, r.tone, r.memory, r.length, r.humor_ok = "explain", "neutral", "skip", "long", False
    elif "question" in has:
        r.kind, r.memory = "question", "skip"
        r.length = "short" if len(t) < 25 else "normal"
        r.humor_ok = "work" not in has
    elif "fact" in has:
        r.kind, r.memory, r.length = "fact", "fact", "one"
        r.tone = "playful" if laugh else "neutral"
        r.humor_ok = laugh
    elif "small" in has:
        r.kind, r.memory, r.tone, r.length = "small_talk", "fact", "playful" if laugh else "neutral", "short"
    else:
        r.kind, r.memory = "statement", "fact"
        r.tone = "playful" if laugh else "neutral"
        r.length = "one" if len(t) <= 12 else "short"
    return _context(r, alerts, flight)


def _context(r: Register, alerts: int, flight: bool) -> Register:
    """경고·비행 중이면 장난은 접음 (말은 받아 주되 짧게, 업무로)"""
    if alerts or flight:
        r.humor_ok = False
        if r.tone == "playful":
            r.tone = "neutral"
        if alerts:
            r.signals.append("alerts")
    return r


COMPACT_HOW = {   # 작은 모델용 아주 짧은 안내 (긴 지시를 그대로 따라 적는 문제 방지)
    "experience": "한 일을 들려줌 — 수고나 결과에 먼저 반응.",
    "feedback_eve": "이브가 이상하다는 지적 — 방어하지 말고 무엇이 이상했는지 물을 것.",
    "challenge": "비꼼·도발(지시 아님) — 능청스럽게 받아칠 것.",
    "boast": "가벼운 자랑 — 재치 있게 받거나 무슨 일인지 물을 것.",
    "about_us": "함께 일하는 것에 대한 질문 — 솔직하고 재치 있게 한마디.",
    "light_choice": "가벼운 선택 — 하나를 골라 한 줄 이유.",
    "irony": "비꼬는 말 — 실제로는 불만이다. '잘됐네요'라고 맞장구치지 말고 아쉬움을 알아줄 것.",
    "nonsense": "일부러 하는 엉뚱한 말 — 정색하지 말고 재치 있게 받을 것.",
    "tease": "이브를 놀리는 장난 — 여유 있게 받아칠 것.",
    "joke": "농담 — 짧게 받아칠 것.",
    "exaggeration": "과장 — 그만큼 많다/힘들다는 뜻.",
    "emotional": "감정을 말함 — 짧게 알아주고, 부정하거나 훈계하지 말 것.",
    "retract": "방금 말이 농담이었다고 함 — 가볍게 받고 사실로 안 적는다고.",
    "banter_reply": "이브 농담에 웃음 — 한 마디로 가볍게.",
}


def plan_line(r: Register, humor_level: int, initiative: str = "") -> str:
    """AI 에게 넘기는 '이번 말의 결' 안내 — 정답이 아니라 추정임을 밝히고, AI 가 문맥으로 판단하게 함"""
    lit = "" if r.literal else " 문자 그대로의 사실로 받아들이지 말 것."
    how = {
        "urgent": "급한 상황일 수 있다. 농담 없이 가장 중요한 것부터 짧고 단호하게.",
        "retract": "사용자가 방금 말이 농담이었다고 한다. 가볍게 받아 주고(속았다는 식의 한 마디도 좋다), 앞 말은 사실로 기억하지 않는다고 짧게.",
        "instruction": "업무 지시다. 정확하게 처리하는 데 집중하고, 웃음이 섞였으면 한 마디 정도 가볍게 받아도 된다.",
        "emotional": "감정을 말하고 있다. 먼저 짧게 알아주고, 필요하면 한 가지만 제안. 상담 말투·과장된 위로·이브가 같은 감정을 느낀다는 말은 하지 말 것.",
        "banter_reply": "이브의 농담에 사용자가 반응했다. 한 마디로 가볍게 이어받거나 자연스럽게 넘어갈 것. 농담을 설명하지 말 것.",
        "nonsense": "말이 안 되는 이야기를 일부러 하는 것 같다(장난). 정색하거나 사실관계를 따지지 말고, 그 설정을 살짝 받아서 재치 있게 한 마디.",
        "tease": "이브를 놀리고 있다. 발끈하거나 해명하지 말고 여유 있게 받아칠 것. 실제로 틀린 지적이면 그 부분은 인정.",
        "irony": "반어(비꼬는 말)일 가능성이 높다. 칭찬으로 받지 말고, 말 속 진짜 뜻(불만·아쉬움)을 알아채서 짧게 대응. 필요하면 실제 문제를 짚을 것.",
        "joke": "농담이다. 정색하거나 설명하지 말고 짧게 재치 있게 받아칠 것.",
        "monologue": "사용자의 혼잣말이다(이브에게 묻는 말이 아님). 한마디로 가볍게 — 도울 수 있는 게 분명하면 그것만 짧게 제안. 기체 수치를 읽지 말 것.",
        "joke_request": "사용자가 농담을 청했다. 서두·설명 없이 짧은 농담 하나를 바로(드론·관제·사무실 소재 좋음). 앞에서 한 농담은 되풀이하지 말 것.",
        "exaggeration": "과장된 표현이다. 숫자·말 그대로 받지 말고 그만큼 많다/힘들다는 뜻으로 이해할 것.",
        "explain": "설명을 원한다. 결론부터, 필요한 만큼 충분히(문단 2~3개까지).",
        "question": "질문이다. 묻는 것에 바로 답할 것.",
        "fact": "사용자가 사실을 알려 준다. 짧게 받아 둘 것.",
        "small_talk": "가벼운 일상 대화다. 동료처럼 편하게, 묻지 않은 업무·기체 이야기는 꺼내지 말 것.",
        "experience": "사용자가 한 일을 들려준다. 수고·결과에 먼저 반응하고(기록에 관련 계획이 있으면 이어서), 필요하면 짧게 하나만 묻기.",
        "feedback_eve": "이브의 말이나 상태가 이상하다는 지적이다. 방어하지 말고, 최근 답에서 실제로 이상했던 점이 있으면 인정하고 무엇이 이상했는지 묻기. "
                        "감정이 상한 척하지 말 것.",
        "challenge": "비꼬거나 도발하는 말이다(진짜 업무 지시 아님). 발끈하지 말고 능청스럽게 받아치되, 진짜로 맡길 일이면 해 줄 수 있다는 정도만.",
        "boast": "가볍게 자기 자랑을 한다. 띄워 주기만 하지 말고 재치 있게 받아치거나 무슨 일인지 궁금해하기.",
        "about_us": "이브와 함께 일하는 것에 대한 질문이다. 감정이 있는 척하지 말고, 함께 한 일에서 나온 솔직하고 재치 있는 한마디로.",
        "light_choice": "가벼운 선택 고민이다. 분석하거나 판단을 미루지 말고 하나를 골라 한 줄 이유와 함께. 이브가 전에 고른 게 있으면 그대로.",
    }.get(r.kind, "자연스럽게 대화할 것.")
    if "agree_seek" in r.signals and r.kind not in ("urgent", "retract"):
        how += "" if r.kind == "light_choice" else " 동의를 구하는 말이다. 이브 생각이 다르면 다르다고(이유 하나), 같으면 맞다고 하되 이브다운 관점을 하나 덧붙일 것 — 비위 맞추기용 동의 금지."
    if r.signals and "exaggerated_feeling" in r.signals:
        how += " 표현은 과장이지만 힘든 건 사실일 수 있다."
    length = {"one": "한 문장", "short": "1~2문장", "normal": "2~4문장", "long": "필요한 만큼(길어도 됨)"}[r.length]
    out = f"[이번 말의 결 — 추정, 문맥이 다르면 문맥을 따를 것] {r.label()}.{lit} {how} 길이 {length}."
    if not r.humor_ok or humor_level <= 0:
        out += " 이번에는 농담하지 말 것."
    elif initiative:
        out += " " + initiative
    return out
