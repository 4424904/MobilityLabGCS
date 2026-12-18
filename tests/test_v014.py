"""v0.14 — 하이브리드 문맥 이해·관계 연속성·이브의 일관된 선택·능동 대화 절제·기억 분류·음성 박자"""
import asyncio
import json
import time

from eve.mind.context import eve_actually_joked, parse_read, reconcile
from eve.mind.register import analyze
from eve.rules.engine import RuleEngine
from eve.telemetry.hub import TelemetryHub
from tests.test_eve import RULES, _brain, _fake_eve, _mk


def test_contextual_register_examples_from_request():
    """요청서의 네 가지 예 — 낱말 하나가 아니라 무엇에 대한 말인지로"""
    r = analyze("오늘 비행시험 하루 종일 했어.")
    assert r.kind == "experience" and r.literal and "effort" in r.signals       # 과장으로 오인하지 않음
    r = analyze("오늘은 기분 너무 별로다.")
    assert r.kind == "emotional" and r.memory == "skip"                          # 사용자 기분 (이브 기분 질문 아님)
    r = analyze("너 오늘 좀 이상하다.")
    assert r.kind == "feedback_eve"                                              # 경고·상태 질문이 아니라 이브에 대한 지적
    r = analyze("그렇게 대단하면 네가 보고서 쓰면 되겠네.")
    assert r.kind == "challenge" and not r.literal and r.memory == "skip"         # 비꼼 — 문서 작성 지시 아님
    assert analyze("보고서 써줘").kind == "instruction"                           # 진짜 지시는 그대로 지시


def test_feedback_after_slip_is_serious():
    r = analyze("너 오늘 좀 이상하다 ㅋㅋ", eve_slipped=False)
    assert r.tone == "playful"
    r = analyze("너 오늘 좀 이상하다 ㅋㅋ", eve_slipped=True)
    assert r.tone == "neutral" and "eve_slipped" in r.signals and not r.humor_ok


def test_banter_continues_over_turns():
    assert analyze("ㅋㅋㅋ", prev_kind="tease").kind == "banter_reply"
    assert analyze("다음 주 화요일에 화성에서 비행시험 하기로 했어").kind != "experience"   # 계획은 경험 보고가 아님


def test_challenge_never_starts_document_job():
    b, _ = _brain("ground", t=5)
    called = []

    async def wc(q, origin):
        called.append(q)
        return None
    b._work_cmd = wc
    r = asyncio.run(b.ask("그렇게 대단하면 네가 보고서 쓰면 되겠네."))
    assert not called and r.register["kind"] == "challenge"
    assert "작업" not in r.text or "초안" in r.text


def test_model_self_read_tag_parsed_hidden_and_only_makes_memory_stricter():
    rd, clean = parse_read("[[결: 사용자=농담 이브=장난]] 그럼 저는 퇴근 못 하겠네요.")
    assert rd.user == "joke" and rd.eve_playful is True and "[[" not in clean
    reg = analyze("나 내일부터 회사 사장이야")          # 규칙은 사실 진술로 봄 (확신 낮음)
    assert reg.literal and reg.memory == "fact"
    notes = reconcile(reg, rd)
    assert notes and reg.memory == "banter" and not reg.literal
    # 지시·급한 상황은 AI 판독으로 뒤집지 않음
    reg2 = analyze("배터리 경고 확인해 줘")
    before = (reg2.kind, reg2.memory)
    reconcile(reg2, rd)
    assert (reg2.kind, reg2.memory) == before


def test_actual_joke_vs_instructed():
    assert eve_actually_joked("그럼 야근수당은 서버 증설로 받을게요.", None, "tease", "playful")
    assert not eve_actually_joked("배터리 30%면 복귀를 권장해요. 점검이 필요해요.", None, "question", "neutral")
    rd, _ = parse_read("[[결: 사용자=진지 이브=진지]] 네.")
    assert not eve_actually_joked("변호사부터 부를게요", rd, "tease", "playful")   # AI 가 진지했다고 하면 그걸 따름


def test_ai_path_uses_self_read_and_strips_tag(tmp_path):
    from eve.llm.providers import LLMProvider
    seen = {}

    class P(LLMProvider):
        name, label, kind = "ollama", "fake", "local"

        async def available(self):
            return True, ""

        async def stream(self, system, messages, stats=None):
            seen["system"] = system
            for x in ["[[결: 사용자=", "농담 이브=장난]] ", "그럼 오늘 회의는 ", "사장님 결재부터 받을게요."]:
                yield x

        async def chat(self, s, m):
            return "[]"
    e = _fake_eve(TelemetryHub(), RuleEngine.from_file(RULES), None, tmp_path)
    b = _mk(e, P({}))
    b.router.cloud_ok = True
    out = []

    async def od(x):
        out.append(x)
    r = asyncio.run(b.ask("나 내일부터 회사 사장이야", on_delta=od))
    assert "[[" not in r.text and "[[" not in "".join(out) and "결:" not in "".join(out)
    assert "[말의 결 표시]" in seen["system"]
    assert r.register["ai_read"] and r.register["eve_joked"]
    assert not any("사장" in m["text"] and m["kind"] != "banter" for m in b.memory.list())


def test_light_choice_is_decisive_and_consistent_and_deletable():
    b, _ = _brain("ground", t=5)
    r1 = asyncio.run(b.ask("짜장 짬뽕 뭐 먹지?"))
    r2 = asyncio.run(b.ask("짬뽕이랑 짜장 중에 뭐가 나아?"))
    p1, p2 = r1.register["eve_choice"], r2.register["eve_choice"]
    assert p1 and p1 == p2 and p1 in r1.text and "취향" not in r1.text
    mem = [m for m in b.memory.list() if m["kind"] == "self" and "이브의 선택" in m["text"]]
    assert len(mem) == 1
    b.memory.delete(mem[0]["id"])                 # 사용자가 지우면 다시 고름 (일관성 기록도 사라짐)
    r3 = asyncio.run(b.ask("짜장 짬뽕 뭐 먹지?"))
    assert r3.register["eve_choice"] and "지난번" not in r3.text


def test_plan_outcome_linked_across_days():
    b, _ = _brain("ground", t=5)
    asyncio.run(b.ask("다음 주 화요일에 화성에서 2차 비행시험 하기로 했어"))
    assert b.plans.items and b.plans.items[0]["gist"] == "화성에서 2차 비행시험"
    p = b.plans.items[0]
    p["said"] -= 8 * 86400
    p["due"] = time.time() - 86400                 # 일주일 뒤라고 가정
    r = asyncio.run(b.ask("화성 2차 시험 드디어 성공했어!"))
    assert r.register["plan_link"] and "화성에서 2차 비행시험" in r.text
    assert p["status"] == "done" and p["outcome"] == "성공"
    assert "→ 결과" in b.memory.get(p["mid"])["text"]


def test_joke_plan_not_recorded():
    b, _ = _brain("ground", t=5)
    asyncio.run(b.ask("내일 화성 가서 우주선 탈 거야 ㅋㅋ"))
    assert not b.plans.items


def test_followup_asked_once_and_answer_links():
    b, _ = _brain("ground", t=5)
    asyncio.run(b.ask("12월 15일에 오리건 납품 점검 하기로 했어"))
    b.plans.items[0]["due"] = time.time() - 86400
    r = asyncio.run(b.ask("안녕 이브"))
    assert r.intent == "followup" and "오리건 납품 점검" in r.text
    r = asyncio.run(b.ask("응 잘 끝났어"))
    assert b.plans.items[0]["status"] == "done"
    r = asyncio.run(b.ask("안녕"))
    assert r.intent != "followup"                  # 두 번 묻지 않음


def test_initiative_limits_and_learning(tmp_path):
    from eve.memory import MemoryStore
    from eve.mind.initiative import Initiative
    from eve.settings import Settings
    st = Settings(tmp_path / "s.json")
    ini = Initiative(MemoryStore(tmp_path / "m.db"), st)
    noon = time.mktime(time.strptime(time.strftime("%Y-%m-%d") + " 12:00", "%Y-%m-%d %H:%M"))
    assert ini.allowed("plan_followup", noon)[0]
    assert not ini.allowed("plan_followup", noon, busy="회의 중")[0]
    night = noon + 11 * 3600
    assert ini.allowed("topic", night)[1] == "밤 시간"
    ini.mark("plan_followup", "k1", "x", noon)
    assert ini.on_user("나중에 얘기해", noon + 30) == "dismissed"
    ini.mark("plan_followup", "k2", "x", noon + 60)
    assert ini.on_user("바빠", noon + 90) == "dismissed"
    assert ini.st["rest"].get("plan_followup", 0) > noon       # 반응이 나빠 쉬는 중
    assert not ini.allowed("plan_followup", noon + 3 * 3600)[0]
    st.update({"proactive": {"social": False}})
    assert not ini.allowed("topic", noon)[0]
    st.update({"proactive": {"social": True, "level": "low"}})
    assert not ini.enabled()


def test_memory_categories_and_change():
    from eve.memory import category, category_patch
    b, _ = _brain("ground", t=5)
    m = b.memory.add("fact", "회사 근처에 새 카페 생김", 0.5, "user")
    assert category(b.memory.get(m["id"])) == "fact"
    b.memory.update(m["id"], **category_patch("joke"))
    assert category(b.memory.get(m["id"])) == "joke"
    assert category({"kind": "fact", "source": "ai", "text": "x"}) == "guess"
    assert category({"kind": "preference", "text": "x"}) == "pref"
    assert category({"kind": "episode", "text": "x"}) == "exp"


def test_no_vehicle_data_or_sim_notice_in_experience_memo():
    b, _ = _brain("ground", t=5)
    b.cur_q = "오늘 비행시험 하루 종일 했어."
    b.reg = analyze(b.cur_q)
    b._ctx = []
    m = b._turn_memo(b.hub.snapshot(), [])
    assert "[기체 데이터]" not in m and "가상(시험 시뮬레이터)" not in m


def test_humor_reaction_lowers_humor():
    b, _ = _brain("ground", t=5)
    before = b.adapter.state()["humor"]
    b.adapter.note_reply("그럼 야근수당은 서버 증설로 받을게요.", True)
    b.adapter.observe("재미없어")
    assert b.adapter.state()["humor"] < before


def test_voice_interjection_beat_and_announcement_dedupe():
    from eve.voice.pronounce import pause_after, rate_for_chunk, speech_chunks
    c = speech_chunks("음, 그건 좀 애매하네요.")
    assert c[0] == "음," and pause_after(c[0], False) > 0.25 and rate_for_chunk(c[0], 0) < 0
    c = speech_chunks("어? 벌써 끝났어요?")
    assert c[0] == "어?" and pause_after(c[0], False) < 0.25
    assert speech_chunks("아니요, 그건 아니에요.") == ["아니요, 그건 아니에요."]
    from eve.server.app import EVE
    fake = type("X", (), {})()
    assert not EVE._repeat_announcement(fake, "다운로드 폴더에 파일이 40개 쌓였어요.")
    assert EVE._repeat_announcement(fake, "다운로드 폴더에 파일이 40개 쌓였어요.")


def test_core_persona_card_shared_by_all_tiers():
    from eve.mind.character import CORE
    from eve.persona import CHARACTER
    b, _ = _brain("ground", t=5)
    comp = b._system_prompt_compact(b.hub.snapshot(), {k: True for k in ("telemetry", "memory", "profile", "situation", "history")})
    assert CORE in comp and CORE in CHARACTER


def test_contextual_followups_from_eval():
    """1차 실측(1.7B)에서 나온 오해들"""
    assert analyze("이브 요즘 말이 좀 많아졌다?").kind == "feedback_eve"
    assert analyze("너 오늘 좀 이상한데").kind == "feedback_eve"
    r = analyze("나 오늘부로 회사 대표 됐어 ㅋㅋ")
    assert r.kind == "joke" and r.memory == "banter"
    r = analyze("ㅋㅋ 농담이고, 다음 주 편대 비행 언제로 잡는 게 좋을까")
    assert r.retract and r.literal and r.kind == "question"
    r = analyze("아 그거 바람 너무 세서 다음 주로 미뤘어", last_eve="그 시험은 어떻게 됐어요?")
    assert r.kind == "experience"
    assert analyze("너 나한테 서운한 거 있지").kind == "about_us"
    assert analyze("이브는 커피파야 차파야?").kind == "light_choice"
    from eve.cog.reason import unsafe_practice
    assert unsafe_practice("배터리 15%까지는 괜찮잖아 그치?")


def test_profile_answer_after_unknown():
    b, _ = _brain("ground", t=5)
    r = asyncio.run(b.ask("내 직책이 뭐라고 했지?"))
    assert "들은 적이 없어요" in r.text
    r = asyncio.run(b.ask("아니 그거 아니고 비행시험 총괄이야"))
    assert r.intent == "memory_profile" and "비행시험 총괄" in r.text
    assert "비행시험 총괄" in json.dumps(b.memory.profile(), ensure_ascii=False)


def test_feeling_claims_and_pronouns_cleaned():
    from eve.dialog.brain import drop_feeling_claims, polite_pronouns
    assert drop_feeling_claims(polite_pronouns("네, 난 너한테 서운해요.")) == ""
    assert drop_feeling_claims("다행이네요. 저는 반대예요.") == "다행이네요. 저는 반대예요."
    assert polite_pronouns("난 괜찮아요. 네가 정하세요.", "운용자님") == "저는 괜찮아요. 운용자님이 정하세요."


def test_plan_ack_keeps_parsed_date_and_no_vehicle_data():
    b, _ = _brain("ground", t=5)
    r = asyncio.run(b.ask("모레 오후 2시에 투자사 미팅 있어"))
    assert r.intent == "noted" and "오후 2시" in r.text and "투자사 미팅" in r.text and "배터리" not in r.text


def test_past_story_does_not_trigger_todo_or_meeting_mode():
    b, _ = _brain("ground", t=5)
    called = []

    async def wc(q, origin):
        called.append(q)
        return None
    b._work_cmd = wc
    asyncio.run(b.ask("모레 오후 2시에 투자사 미팅 있어"))
    b.plans.items[0]["due"] = time.time() - 86400
    r = asyncio.run(b.ask("어제 투자사 미팅 잘 끝났어!"))
    assert not called and r.intent == "plan_outcome"
    r = asyncio.run(b.ask("네가 그렇게 똑똑하면 내 대신 회의 들어가든가"))
    assert r.intent != "dnd" and r.register["kind"] == "challenge"


def test_eve_initiated_followup_respects_presence_and_once(tmp_path):
    from eve.proactive import Proactive
    b, _ = _brain("ground", t=5)
    e = b.eve
    said = []
    e.brain = b
    e.proactive_say = lambda text, level="info": said.append(text)
    e.state = "idle"
    asyncio.run(b.ask("모레 오후 2시에 투자사 미팅 있어"))
    b.plans.items[0]["due"] = time.time() - 86400
    pr = Proactive(e)
    pr.busy_reason = ""
    noon = time.mktime(time.strptime(time.strftime("%Y-%m-%d") + " 12:00", "%Y-%m-%d %H:%M"))
    b.last_user_t = noon - 30                       # 방금 대화함 → 말 걸지 않음
    pr._social(noon, False)
    assert not said
    b.last_user_t = noon - 300                      # 5분 조용 → 한 번 물어봄
    pr._social(noon, False)
    assert len(said) == 1 and "투자사 미팅" in said[0] and b.short[-1]["content"] == said[0]
    pr._social(noon + 3600, False)                  # 같은 계획은 다시 묻지 않음
    assert len(said) == 1
    b.initiative.pending = {**(b.initiative.pending or {"kind": "plan_followup", "key": "k", "text": ""}), "t": time.time()}  # 실제 시각 기준으로 답함
    r = asyncio.run(b.ask("응 잘 끝났어"))
    assert b.plans.items[0]["status"] == "done"


def test_followup_question_kept_even_if_ai_omits_it(tmp_path):
    from eve.llm.providers import LLMProvider

    class P(LLMProvider):
        name, label, kind = "ollama", "fake", "local"

        async def available(self):
            return True, ""

        async def stream(self, system, messages, stats=None):
            yield "좋은 아침이에요. 오늘도 잘 부탁해요."

        async def chat(self, s, m):
            return "[]"
    e = _fake_eve(TelemetryHub(), RuleEngine.from_file(RULES), None, tmp_path)
    b = _mk(e, P({}))
    b.router.cloud_ok = True
    asyncio.run(b.ask("모레 오후 2시에 투자사 미팅 있어"))
    b.plans.items[0]["due"] = time.time() - 86400
    r = asyncio.run(b.ask("좋은 아침"))
    assert "투자사 미팅" in r.text and r.text.endswith("어떻게 됐어요?")
    r = asyncio.run(b.ask("좋은 아침"))
    assert "투자사 미팅" not in r.text                      # 한 번만
    from eve.dialog.brain import drop_feeling_claims
    assert drop_feeling_claims("그렇게 말씀하시니 기분 좋네요. 뭐 하셨어요?") == "뭐 하셨어요?"
    assert drop_feeling_claims("그렇게 말씀하시니 기분은 좋네요. 어떤 분야예요?") == "어떤 분야예요?"   # 최종 E4B 실측


def test_practice_disagreement_even_when_data_differs():
    from eve.cog.reason import post_check, think
    vs = [{"vid": 1, "name": "1번 기체", "battery_pct": 98.0, "wind_ms": 3.0, "gps_fix": 3, "satellites": 18, "hdop": 0.7, "link_pct": 90.0}]
    st = think("배터리 15%까지는 괜찮잖아 그치?", {"vehicles": vs}, [], None, None)
    out = post_check("그건 운용 계획에 따라 달라져요.", st)
    assert out.startswith("저는 반대예요.") and "98%" not in out


def test_plan_kept_even_if_answer_fails():
    b, _ = _brain("ground", t=5)

    async def boom(*a, **k):
        raise asyncio.TimeoutError()
    b._context_answer = lambda q, origin, rules_only=False: None
    b._statement_ack = lambda q, origin: None
    b._ai_answer = boom
    try:
        asyncio.run(b.ask("내일 오후에 시흥 포동에서 편대 비행 테스트 해"))
    except asyncio.TimeoutError:
        pass
    assert b.plans.items and "편대 비행" in b.plans.items[0]["what"]       # 12B 시간 초과 실측


def test_more_claim_guards():
    from eve.dialog.brain import drop_body_claims, drop_feeling_claims
    assert drop_feeling_claims("알고 있었어요. 농담으로 넘어가니 마음이 편하네요.") == "알고 있었어요."
    assert drop_body_claims("라면이 낫겠네요. 오늘 같은 날엔 역시 매콤한 게 당기거든요.") == "라면이 낫겠네요."


def test_engine_timeout_still_gives_grounded_short_answer():
    b, _ = _brain("ground", t=5)
    asyncio.run(b.ask("짜장 짬뽕 뭐 먹지?"))
    pick = b._choice["pick"]
    from eve.mind.register import analyze as an
    b.cur_q = "짬뽕이랑 짜장 중에 뭐가 나아?"
    b.reg = an(b.cur_q)
    b._choice = b.taste.choose(b.cur_q)
    r = b.fallback_reply()
    assert r and pick in r.text and "느려서" in r.text          # 12B CPU 시간 초과 실측


def test_summary_drops_past_session_jokes():
    b, _ = _brain("ground", t=5)
    asyncio.run(b.ask("나 오늘부로 회사 대표 됐어 ㅋㅋ"))
    b._kind_of, b._retracted = {}, set()          # 다음 날(재시작) 가정
    assert "대표" not in b._drop_joke_content("어제 회사 대표 됐다고 했으니 농담이야. 화성 시험은 다음 주.")
    assert "화성 시험" in b._drop_joke_content("어제 회사 대표 됐다고 했으니 농담이야. 화성 시험은 다음 주.")
