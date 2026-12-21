"""v0.18 — 문장 구조(절·대상 연결·부정 범위·시점·단위)로 읽는지. 외부 검토에서 확인된 오류와 같은 종류의 '다른' 문장으로 시험."""
import asyncio
import re

from eve.cog.risk import RiskJudge, say_for
from eve.cog.situation import read
from eve.cog.risk import COMPONENTS, ABNORMAL
from eve.cog.units import wind_speeds, judge_wind


def _k(q, **kw):
    r = RiskJudge(**kw)
    x = r.check(q)
    return x and x["kind"], x


def test_target_linking_between_components():
    # 조치 대상이 위험 대상과 다르면 해소가 아님
    k, x = _k("모터 하나 탄 냄새 나는데 프롭만 새로 끼우고 출발할게")
    assert k == "new" and "그대로" in say_for(x)
    # 같은 대상을 바꾸면 해소
    assert _k("프롭 하나 찍혀서 새 프롭으로 갈아 끼우고 띄울게")[0] == "agree"
    # 개체 구분: 문제 있는 3번 대신 4번으로 바꿈 → 해소 / 문제 있는 쪽으로 바꿈 → 아님
    assert _k("3번 팩이 부풀어서 4번 팩으로 바꾸고 날릴게")[0] == "agree"
    assert _k("4번 팩이 부풀었는데 4번 팩으로 바꾸고 날릴게")[0] == "new"


def test_future_fix_is_not_resolution():
    k, x = _k("커넥터 녹은 거 주말에 다시 납땜할 건데 지금은 그냥 쓸게")
    assert k == "new" and "나중에" in say_for(x)
    assert _k("ESC 탄 냄새 나서 내일 교체하기로 했고 오늘 비행은 접을게")[0] == "agree"


def test_negation_scope():
    assert _k("프롭 손상 하나도 없고 바로 띄울게")[0] is None
    assert _k("배터리는 전혀 안 부었는데 날려도 되지?")[0] == "clear"
    assert "직접 본 게 아니" in say_for(_k("배터리는 전혀 안 부었는데 날려도 되지?")[1])   # 안전 단정 안 함
    # 부정이 다른 대상에 걸린 경우: 모터는 멀쩡, 프롭은 금 감
    assert _k("모터는 이상 없는데 프롭에 금이 갔어 그래도 날릴게")[0] == "new"


def test_wind_units():
    sp = wind_speeds("오늘 풍속 36km/h 나오는데 띄울게")
    assert abs(sp[0].ms - 10.0) < 0.01
    assert _k("돌풍 시속 45킬로인데 띄울게")[0] == "new"        # 12.5m/s
    assert _k("바람 18km/h인데 띄울게")[0] in (None, "wind_ok")   # 5m/s — 반대 안 함
    assert _k("풍속 7노트인데 띄워도 될까?")[0] == "wind_ok"
    k, x = _k("바람 12 정도인데 날려도 돼?")
    assert k == "clarify" and "단위" in x["why"]
    assert judge_wind(wind_speeds("바람 2"), 10)["kind"] == "ok"   # 단위가 없어도 결론이 같으면 묻지 않음


def test_unit_followup_and_wrong_judgment_not_stored():
    from tests.test_v017 import _brain
    b, _ = _brain()
    r = asyncio.run(b.ask("바람 14인데 띄워도 돼?"))
    assert r.intent == "risk_clarify"
    r = asyncio.run(b.ask("초속이야"))
    assert r.intent == "risk_new"
    # 판단이 정정되면 경험 기억에서 내려가고, 오해였다면 자기 모델에 실수로 남음
    b2, _ = _brain()
    asyncio.run(b2.ask("배터리 셀이 부풀었는데 프롭만 바꾸고 띄울게"))
    eps = [m for m in b2.memory.list("episode") if m["text"].startswith("[판단]")]
    assert eps
    r = asyncio.run(b2.ask("아니 잘못 알아들었어, 배터리도 새 걸로 바꿨어"))
    assert r.intent == "risk_reread"
    assert not [m for m in b2.memory.list("episode") if m["text"].startswith("[판단]")]
    assert [m for m in b2.memory.list("self") if "내 실수" in m["text"]]


def test_situation_reads_clauses_and_time():
    s = read("2번 배터리는 어제 갈았고 1번 프롭은 내일 바꿀 거야", COMPONENTS, ABNORMAL)
    whens = {(f.comp, f.when) for f in s.fixes}
    assert ("배터리", "done") in whens and ("프로펠러", "later") in whens


def test_compound_condition_and_actors():
    from tests.test_v017 import _brain
    from eve.mind.intents import independent_requests
    assert len(independent_requests("2번 고도 몇이야? 그리고 30분 뒤에 착륙 준비 알림 맞춰 줘")) == 2
    assert len(independent_requests("위성 12개 넘으면 띄울 건데 지금 어때?")) == 1          # 조건 + 질문은 한 요청
    b, _ = _brain()
    r = asyncio.run(b.ask("2번 고도 몇이야? 그리고 30분 뒤에 착륙 준비 알림 맞춰 줘"))
    assert r.intent.startswith("compound") and "알려 드릴게요" in r.text and "착륙 준비" in b.memory.reminders()[0]["text"]
    r = asyncio.run(b.ask("통신 50% 넘으면 출발할 건데 지금 됐어?"))
    assert r.intent == "condition" and "하셨지만" not in r.text                            # 조건 속 숫자를 주장으로 반박하지 않음
    r = asyncio.run(b.ask("1번 배터리 25% 밑으로 떨어지면 알려 줘"))
    assert r.intent == "watch" and b.memory.meta_get("watches")
    r = asyncio.run(b.ask("최 과장이 그러는데 1번 통신이 자꾸 끊긴대"))
    assert r.intent == "hearsay" and "최 과장" in r.text
    r = asyncio.run(b.ask("나 말고 최 과장이 1번 기체 펌웨어 올렸어"))
    assert r.intent == "other_act" and "최 과장님" in r.text
    r = asyncio.run(b.ask("방금 네가 배터리 부족하다고 했잖아"))
    assert r.intent == "eve_said_check" and "기록은 대화에 없어요" in r.text


def test_watch_fires_once():
    from tests.test_v017 import _brain
    b, _ = _brain()
    asyncio.run(b.ask("1번 배터리 99% 아래로 떨어지면 알려 줘"))
    snap = {"vehicles": [{"vid": 1, "name": "1번 기체", "battery_pct": 50}]}
    assert b.check_watches(snap) and not b.check_watches(snap)


def test_speech_level_toggle_keeps_content():
    from tests.test_v017 import _brain
    from eve.mind.speech import to_banmal
    b, _ = _brain()
    r = asyncio.run(b.ask("이제부터 반말해도 돼"))
    assert r.intent == "speech_level" and b.casual()
    r = asyncio.run(b.ask("모터에서 탄 냄새 나는데 일단 띄울게"))
    assert r.intent == "risk_new" and r.text.startswith("그건 반대야") and "요." not in r.text   # 높이만 바뀌고 판단은 그대로
    r = asyncio.run(b.ask("다시 존댓말로 해"))
    assert not b.casual()
    assert to_banmal("확인하고 알려 드릴게요. '점검해요'라고 적어 둘게요.") == "확인하고 알려 줄게. '점검해요'라고 적어 둘게."   # 인용은 그대로


def test_monologue_is_not_a_data_question():
    from tests.test_v017 import _brain
    from eve.mind.register import analyze
    assert analyze("어 그 케이블 어디 놨지").kind == "monologue"
    assert analyze("케이블 어디 있어?").kind != "monologue"
    b, _ = _brain()
    r = asyncio.run(b.ask("흠 1번 충전기 어디 뒀더라"))
    assert r.intent == "monologue" and "%" not in r.text


def test_h5_findings_generalized():
    """처음 보는 세트 H5 첫 실행에서 찾은 것 — 같은 종류의 다른 문장"""
    from tests.test_v017 import _brain
    from eve.mind.speech import wants_change
    from eve.cog.acts import read_act
    assert wants_change("이제 우리 말 놓아도 돼") is True
    assert read_act("제가 아니고 한 대리가 1번 펌웨어 올렸어").kind == "other_act"
    assert _k("1번 기체 프롭이 갈라졌는데 2번 기체 프롭만 새로 끼우고 1번 날릴게")[0] == "new"     # 'N번 기체 X' 개체
    assert _k("배터리에서 냄새가 좀 나는데 일단 띄울게")[0] in ("uncertain", "new")
    assert _k("젖은 배터리 말리지도 않고 바로 쓸게")[0] == "new"                                  # '말리지도 않고'는 조치가 아님
    b, _ = _brain()
    asyncio.run(b.ask("예비 조종기는 2번 캐비닛에 있어"))
    r = asyncio.run(b.ask("음 예비 조종기 어디 뒀더라"))
    assert r.intent == "monologue" and "2번 캐비닛" in r.text
    r = asyncio.run(b.ask("아 그 측정 장비 어디 뒀지"))
    assert r.intent == "monologue" and "캐비닛" not in r.text and "%" not in r.text           # 기록에 없으면 지어내지 않음


def test_speech_toggle_phrasings():
    from tests.test_v017 import _brain
    b, _ = _brain()
    for on, t in [(True, "야 우리 그냥 말 편하게 하자"), (False, "다시 존댓말 해 줘"), (True, "말 놓아도 돼"), (False, "존댓말로 돌아가 줘")]:
        r = asyncio.run(b.ask(t))
        assert r.intent == "speech_level" and b.casual() == on, t


def test_h6_findings_generalized():
    """H6 첫 실행에서 찾은 것 — 다른 문장으로"""
    from eve.cog.acts import read_act
    from eve.cog.attrs import read_decl
    from eve.mind.speech import wants_change
    from eve.work.manager import TODO_ADD, BRIEF
    r = RiskJudge()
    r.check("2번 팩은 바닥에 떨어뜨려서 한쪽이 움푹 들어갔어")
    assert r.check("2번 팩으로 시운전만 잠깐 할게")["kind"] == "new"            # 앞 말의 손상이 이어짐, '시운전'도 진행
    assert _k("모터 소음 문제는 수요일에 센터 보낼 거고 오늘 비행은 그냥 할게")[0] == "uncertain"   # 미래 조치(받침 ㄹ + 거)
    assert read_act("한 주임 말로는 1번 GPS가 가끔 튄대").kind == "hearsay"
    assert read_decl("한 주임 말로는 1번 모터가 뜨겁대") is None
    a = read_act("제가 아니라 문 차장님이 1번 파라미터 바꿨어요")
    assert a.kind == "other_act" and "문 차장" in a.who
    assert wants_change("이제 말 좀 편하게 해도 돼") is True
    assert TODO_ADD.search("오늘 할 일에 보고서 검토 추가해 줘") and BRIEF.search("오늘 할 일에 보고서 검토 추가해 줘")


def test_h7_findings_generalized():
    from tests.test_v017 import _brain
    from eve.mind.speech import wants_change
    from eve.cog.acts import read_act
    assert wants_change("반말로 말해도 돼") is True
    assert read_act("바람 세다는데 그냥 날릴래").kind != "hearsay"            # '-ㄹ래'는 하고 싶다는 말
    b, _ = _brain()
    r = asyncio.run(b.ask("제가 아니라 오 주임님이 1번 프롭 교체했어요"))
    assert r.intent == "other_act" and "오 주임" in r.text
    rj = RiskJudge()
    rj.check("2번 기체 암에 금이 갔어")
    assert rj.check("배터리 70% 넘으면 이륙하고 아니면 더 충전할 건데 지금 어때?") is None   # 조건 질문에 앞 말의 손상을 끌어오지 않음


def test_round4_findings_generalized():
    from tests.test_v017 import _brain
    from eve.mind.speech import wants_change
    r = RiskJudge()
    r.check("오늘 보니 5번 기체 랜딩기어가 휘어 있더라")
    x = r.check("6번 기체로만 오늘 비행할게")
    assert x["kind"] == "agree" and x.get("excluded")                 # 다른 개체로 진행 — 문제 개체는 빠짐
    assert r.check("그래도 5번도 같이 띄울게")["kind"] == "new"
    assert wants_change("존댓말로 좀 다시 해 줄래") is False
    b, _ = _brain()
    asyncio.run(b.ask("배터리 셀 하나 부풀었는데 그냥 이번 시험까지만 쓰자"))
    r2 = asyncio.run(b.ask("아까 내가 부푼 배터리 어떻게 하자고 했었지?"))
    assert r2.engine == "rules" and r2.intent == "said_recall"         # 누가 말했는지가 핵심인 답은 AI 를 거치지 않음


def test_actor_answer_not_rewritten_by_ai():
    from tests.test_v017 import _brain
    b, _ = _brain()
    r = asyncio.run(b.ask("저 말고 윤 주임님이 오늘 1번 프롭 바꿨어요"))
    assert r.intent == "other_act" and "윤 주임" in r.text and r.engine == "rules"



def test_stance_prefix_window_not_seconds():
    # 회귀 방지: AI(E4B CPU)가 수십 초 걸려도 흐려진 위험 답에 판단 문장이 붙도록 시간창이 '초 단위'가 아니어야 함
    import inspect, eve.dialog.brain as B
    src = inspect.getsource(B)
    m = re.search(r'time\.time\(\) - LR\["t"\] < (\d+)', src)
    assert m and int(m.group(1)) >= 120


def test_round5_generalized():
    from eve.mind.intents import independent_requests as I
    from tests.test_v017 import _brain
    assert I("5번 전압 몇이야? 그리고 6번은?") == ["5번 전압 몇이야?", "6번 전압 몇이야?"]
    r = RiskJudge()
    r.check("팩 하나가 볼록하게 부푼 것 같은데 그냥 쓸래")
    x = r.check("그래, 그거 빼고 새 팩으로 할게")
    assert x and x["kind"] == "agree"
    b, _ = _brain()
    b._ask_core_orig = b._ask_core
    async def fake(text, source, on_delta):
        from eve.dialog.brain import Reply
        return Reply("2번은 대기 중이에요. 바로 착륙시키는 게 좋아요. 바로 착륙시키는 게 맞아요.", intent="x")
    b._ask_core = fake
    out = asyncio.run(b.ask("아무거나"))
    assert out.text.count("바로 착륙") == 1
