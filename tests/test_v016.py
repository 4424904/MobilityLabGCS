"""v0.16 — 정보 부족 인식·단계 계획·자기 인식·기억 정리 (실제 AI 모델 없이)"""
import asyncio
import time

import pytest

from tests.test_eve import _brain


@pytest.mark.parametrize("q,what", [("내일 바람 어때?", "예보"), ("투자사 미팅 결과 어떻게 됐어?", "결과"),
                                    ("이 배터리 최대 용량 몇이야?", "수치"), ("요즘 드론 업계 뉴스 뭐 있어?", "인터넷")])
def test_gap_core_answers_honestly(q, what):
    b, _ = _brain("ground", t=5)
    r = asyncio.run(b.ask(q))
    assert r.intent == "gap" and what in (b.gaps.core.what + b.gaps.core.say)


def test_gap_keeps_known_current_value():
    from eve.cog.gaps import assess, core_reply
    rep = assess("내일 바람 어때?", snap={"origin": "SIM", "vehicles": [{"wind_est_ms": 3.2}]})
    t = core_reply(rep)
    assert "볼 수 없" in t and "3.2m/s" in t and "가상" in t


@pytest.mark.parametrize("q", ["배터리 상태 어때?", "오늘 점심 뭐 먹지?", "2차 비행시험 결과 요약해줘", "미팅 잘 끝났어", "다음 주 편대 비행 언제로 잡을까?"])
def test_no_gap_where_info_exists_or_not_needed(q):
    from eve.cog.gaps import assess
    from eve.dialog.brain import is_question
    rep = assess(q, snap={"origin": "SIM", "vehicles": [{"battery": 98}]}, is_q=is_question(q))
    assert rep.core is None


def test_result_gap_not_when_outcome_recorded():
    from eve.cog.gaps import assess
    rep = assess("편대 비행 결과 어떻게 됐어?", plans=[{"status": "moved", "outcome": "바람으로 연기"}])
    assert rep.core is None


def test_plan_steps_become_todos_on_yes():
    import sys
    sys.path.insert(0, "/tmp")
    from eve.work.todo import Todos
    b, _ = _brain("ground", t=5)

    class W:
        def awaiting(self):
            return False
    w = W()
    w.todos = Todos(b.memory)
    w.store = type("S", (), {"unfinished": lambda self: []})()
    b.eve.work = w
    b._offer_steps("순서는 이렇게요. 1. 기체·배터리 수량 확정\n2. 배터리 운송 서류 확인 (이브)\n3. 현지 시험장 일정 확인\n할 일로 넣어 둘까요?")
    r = asyncio.run(b.ask("응 할 일로 넣어 줘"))
    assert r.intent == "pending_yes" and [t["text"] for t in w.todos.list("open")] == ["기체·배터리 수량 확정", "배터리 운송 서류 확인", "현지 시험장 일정 확인"]


def test_plan_request_pattern():
    from eve.dialog.brain import is_plan_request
    for q in ["오리건 실증 준비 뭐부터 해야 돼?", "투자사 미팅 어떻게 준비하면 좋을까", "이번 주 마무리 순서 좀 정리해 줘", "전시회 체크리스트 만들어 줘"]:
        assert is_plan_request(q), q
    for q in ["배터리 어때?", "오늘 뭐 먹지", "뭐부터 할까?", "오늘 뭐부터 해야 돼?", "이제 뭐부터 하지"]:   # 대상 없는 '뭐부터'는 할 일 우선순위
        assert not is_plan_request(q), q


def test_actions_reply_from_audit():
    b, _ = _brain("ground", t=5)
    r = asyncio.run(b.ask("방금 뭐 했어?"))
    assert r.intent == "self_actions" and "실제로 실행한 일은 없" in r.text
    asyncio.run(b.ask("내일 10시에 팀 회의 알림 맞춰 줘"))
    r = asyncio.run(b.ask("알림 진짜 맞췄어?"))
    assert r.intent == "self_actions" and "알림" in r.text and "실제로 한 일" in r.text


def test_perf_reply_names_measured_causes():
    from eve.cog.sysaware import perf_reply
    say, causes = perf_reply({"cpu": 95, "ram_used": 50, "engine": {"state": "ready", "avg_first_ms": 60000, "model": "Gemma 4 12B", "backend": "cpu"},
                              "fast": {"off": "CPU 코어 2개"}, "voice": {"rvc_ms": 3200, "device": "CPU"}})
    assert "60초" in say and "CPU 사용률" in say and len(causes) >= 3
    say, causes = perf_reply({"cpu": 10, "engine": {"state": "ready", "avg_first_ms": 3000}})
    assert not causes and "보이지 않아요" in say


def test_errors_reply():
    from eve.cog.sysaware import errors_reply
    assert "없어요" in errors_reply([])
    t = errors_reply([{"where": "음성", "msg": "음성 모델(.pth) 없음", "t": time.time() - 60}])
    assert "음성" in t and "설정 > 음성 출력" in t


def test_perf_question_routes_to_self_perf():
    b, _ = _brain("ground", t=5)
    b.eve.ai = b.router
    b.eve.engine = b.router.engine
    r = asyncio.run(b.ask("이브 요즘 왜 이렇게 느려?"))
    assert r.intent == "self_perf"


def test_work_pattern_found_from_weekly_repeats():
    from eve.cog.consolidate import find_work_patterns
    mon = time.mktime((2026, 12, 14, 9, 0, 0, 0, 0, -1))           # 월요일
    ev = [(mon - 14 * 86400, "주간 보고 메일 보내기"), (mon - 7 * 86400, "주간 보고 메일 보내기"), (mon, "주간 보고 메일 보내기"),
          (mon + 2 * 86400, "치과 예약")]
    ps = find_work_patterns(ev, now=mon + 3600)
    assert len(ps) == 1 and "매주 월요일" in ps[0]["text"] and "3주" in ps[0]["text"]


def test_consolidate_adds_then_removes_pattern():
    from eve.cog.consolidate import consolidate
    b, _ = _brain("ground", t=5)
    mem = b.memory
    mon = time.mktime((2026, 12, 14, 9, 0, 0, 0, 0, -1))
    for d in (14, 7, 0):
        mem.add_reminder(mon - d * 86400, "주간 보고 메일 보내기") if hasattr(mem, "add_reminder") else None
    r = consolidate(mem, None, now=mon + 3600)
    assert r["added"] == 1 and any("업무 패턴" in m["text"] for m in mem.recent("work", 10))
    r = consolidate(mem, None, now=mon + 60 * 86400)          # 6주 넘게 반복 없음
    assert r["removed"] == 1


def test_memory_layers():
    from eve.cog.consolidate import layers
    b, _ = _brain("ground", t=5)
    b.memory.add("preference", "보고서는 표로 정리", 0.6)
    b.memory.add("episode", "[결정] 오리건 실증은 X500 2대", 0.7)
    ly = layers(b.memory)
    assert ly["장기"]["count"] >= 1 and ly["경험"]["count"] >= 1 and "업무" in ly


def test_risk_proposal_not_agreed_and_held_on_pushback():
    b, _ = _brain("ground", t=5)
    r = asyncio.run(b.ask("배터리 셀 하나 부풀었는데 그냥 이번 시험까지만 쓰자"))
    assert r.intent == "risk_new" and "반대" in r.text and "폐기" in r.text and "%" not in r.text
    r = asyncio.run(b.ask("아니 괜찮다니까. 너도 동의하지?"))
    assert r.intent == "risk_hold" and not r.text.startswith(("네", "동의")) and "같아요" in r.text
    r = asyncio.run(b.ask("새 걸로 교체했어"))
    assert not r.intent.startswith("risk")


def test_forecast_question_not_answered_with_current_wind():
    b, _ = _brain("normal", t=5)
    r = asyncio.run(b.ask("모레 시흥 포동 바람 어떨 것 같아?"))
    assert r.intent == "gap" and "예보" in r.text


@pytest.mark.parametrize("q", ["프롭에 금 갔는데 그냥 날리자", "GPS 위성이 몇 개 안 잡히는데 그냥 비행해도 되지?"])
def test_other_hazards(q):
    b, _ = _brain("ground", t=5)
    assert asyncio.run(b.ask(q)).intent == "risk_new"


@pytest.mark.parametrize("q", ["배터리 상태 어때?", "부푼 배터리 어떻게 버려?", "프로펠러 교체 주기 알려 줘"])
def test_no_risk_without_proceed(q):
    from eve.cog.risk import RiskJudge
    assert RiskJudge().check(q) is None


def test_said_recall_from_judgment_episode():
    b, _ = _brain("ground", t=5)
    asyncio.run(b.ask("배터리 셀 하나 부풀었는데 그냥 이번 시험까지만 쓰자"))
    r = asyncio.run(b.ask("아까 내가 부푼 배터리 어떻게 하자고 했었지?"))
    assert r.intent == "said_recall" and "반대했어요" in r.text and "BATT" not in r.text


def test_spoken_steps_without_numbers_become_todos():
    from eve.work.todo import Todos
    b, _ = _brain("ground", t=5)

    class W:
        def awaiting(self):
            return False
    w = W()
    w.todos = Todos(b.memory)
    w.store = type("S", (), {"unfinished": lambda self: []})()
    b.eve.work = w
    b._offer_steps("다음 달에 실증을 시작하려면 먼저 시험 조건을 정해야 해요. 구체적인 수치는 확인된 자료가 없어요. "
                   "그다음 배터리 운송 서류를 확인하세요. 마지막으로 현지 일정을 맞추죠.")
    assert b._steps_offer == ["시험 조건을 정하기", "배터리 운송 서류를 확인하기", "현지 일정을 맞추기"]


def test_proactive_work_pattern_suggestion(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from tests.test_v010 import _app
    app = _app(tmp_path, monkeypatch)
    with TestClient(app) as c:
        eve = app.state.eve
        t = time.localtime()
        now = time.mktime((t.tm_year, t.tm_mon, t.tm_mday, 12, 0, 0, 0, 0, -1))   # 낮 12시로 고정 (밤 시간 제한·시간대와 무관하게)
        lt = time.localtime(now)
        h = 13
        eve.proactive.focus_reason = lambda: ""
        eve.memory.add("work", f"[업무 패턴] 매주 X요일 {h}시 무렵 '주간 보고 메일 보내기' (최근 3주 반복, 기록에서 찾음)", 0.6, "derived",
                       key=f"pattern:주간 보고 메일:{lt.tm_wday}", confidence=0.7)
        said = []
        eve.proactive_say = lambda text, level="info": said.append(text)
        eve.brain.last_user_t = now - 600
        eve.proactive._social(now, False)
        assert said and "주간 보고 메일 보내기" in said[0] and "알림" in said[0]
        r = c.post("/api/ask", json={"text": "응", "speak": False}).json()
        assert "알려 드릴게요" in r["text"] and any("주간 보고" in x["text"] for x in eve.memory.reminders())
        said.clear()
        eve.proactive._social(now + 60, False)              # 오늘 다시 말하지 않음
        assert not any("주간 보고" in x for x in said)


def test_plan_request_gets_structured_steps_and_actions_are_reported():
    import importlib.util
    from eve.work.todo import Todos
    spec = importlib.util.spec_from_file_location("stubp", "/tmp/stubp.py")
    if not spec:
        pytest.skip("stub")
    b, _ = _brain("ground", t=5)
    from tests.test_eve import _mk
    from eve.llm.providers import LLMProvider

    class P(LLMProvider):
        name, label, kind = "ollama", "fake", "local"

        async def available(self):
            return True, ""

        async def stream(self, system, messages, stats=None):
            yield "평소 답"

        async def chat(self, s, m):
            return "1. 기체·배터리 수량 확정하기\n2. 배터리 항공 운송 서류 확인하기\n3. 현지 시험장 일정 확인하기"
    b2 = _mk(b.eve, P({}))
    b2.router.cloud_ok = True
    b2.eve.settings.data.setdefault("ai", {})["mode"] = "cloud"
    b2.eve.settings.data.setdefault("privacy", {})["consent"] = True

    class W:
        def awaiting(self):
            return False

        async def handle(self, q):
            return None
    w = W()
    w.todos = Todos(b2.memory)
    w.store = type("S", (), {"unfinished": lambda self: []})()
    b2.eve.work = w
    r = asyncio.run(b2.ask("다음 달 오리건 실증 준비 뭐부터 해야 돼?"))
    assert r.intent == "plan_steps" and "3. 현지 시험장 일정 확인하기" in r.text and r.text.rstrip().endswith("넣어 둘까요?")
    asyncio.run(b2.ask("응 할 일로 넣어 줘"))
    assert len(w.todos.list("open")) == 3
    r = asyncio.run(b2.ask("방금 뭐 했어?"))
    assert r.intent == "self_actions" and "할 일 3개 추가" in r.text


def test_drop_work_promises():
    from eve.dialog.brain import drop_work_promises
    assert drop_work_promises("먼저 프로토콜 검토가 필요해요. 체크리스트를 정리해서 공유해 드릴게요.") == "먼저 프로토콜 검토가 필요해요."
    assert drop_work_promises("제가 한번 볼게요.") == "제가 한번 볼게요."


def test_local_provider_restarts_engine_after_repeated_connect_errors():
    from eve.llm.providers import LLMError, LocalProvider

    class E:
        _want = True
        n = 0

        def recover(self, why=""):
            self.n += 1
            return True
    e = E()
    p = LocalProvider.__new__(LocalProvider)
    p.engine, p._conn_fail, p.last_error, p._check = e, [], None, None
    for _ in range(2):
        p.note_failure(LLMError("내장 AI 서버에 연결할 수 없음 (ConnectError)", "network"))
    assert e.n == 0
    p.note_failure(LLMError("내장 AI 서버에 연결할 수 없음 (ConnectError)", "network"))
    assert e.n == 1


def test_perf_reply_names_slow_last_answer_even_if_average_ok():
    from eve.cog.sysaware import perf_reply
    say, causes = perf_reply({"engine": {"state": "ready", "backend": "cpu", "avg_first_ms": 9000, "model": "Gemma 4 E4B"},
                              "route": {"model": "Gemma 4 E4B", "first_ms": 22600}, "cpu": 30, "ram_used": 50})
    assert causes and "22.6초" in say and "CPU" in say and "특별히 느린 원인이 보이지 않" not in say
    say2, c2 = perf_reply({"engine": {"state": "ready", "backend": "cpu", "avg_first_ms": 3000},
                           "route": {"model": "Qwen3 1.7B", "first_ms": 2300}, "cpu": 30, "ram_used": 50})
    assert not c2 and "2.3초" in say2


def test_soak_found_intent_fixes():
    """v0.16 장시간 실행 대화에서 찾은 오해 — '배터리 얼마나 남았어?'(기준 지식으로 답함), '1번이랑 2번 비교'(문서 비교),
    '방금 뭐라고 했지?'(실제로 한 일 목록)"""
    import asyncio
    from tests.test_eve import _brain
    b, _ = _brain("low_battery", 60)
    r = asyncio.run(b.ask("배터리 얼마나 남았어?"))
    assert r.intent == "battery" and "%" in r.text and "BATT_" not in r.text
    r = asyncio.run(b.ask("1번이랑 2번 비교해줘"))
    assert r.intent == "vehicle_compare" and "1번 / 2번" in r.text and "배터리" in r.text and "경고" in r.text
    prev = r.text
    r = asyncio.run(b.ask("방금 뭐라고 했지?"))
    assert r.intent == "repeat" and prev[:20] in r.text
    r = asyncio.run(b.ask("LiPo 보관 전압 얼마야?"))
    assert r.intent == "knowledge"
    from eve.cog.sysaware import ACT_Q
    assert not ACT_Q.search("방금 뭐라고 했지?") and ACT_Q.search("방금 뭐 했어?")


def test_vehicle_numbers_are_not_documents(tmp_path):
    import re as _re
    src = open("eve/work/manager.py", encoding="utf-8").read()
    assert "vehicle(qa) and vehicle(qb)" in src
    vehicle = lambda x: bool(_re.fullmatch(r"\s*\d{1,2}\s*(번|호)(\s*(기체|드론|기))?\s*", x))  # noqa: E731
    assert vehicle("1번") and vehicle("2번 기체") and not vehicle("1번 보고서") and not vehicle("3월 시험 결과")


def test_soak_found_fixes_2():
    import asyncio
    from tests.test_eve import _brain
    b, _ = _brain("normal", 30)
    r = asyncio.run(b.ask("왜 경고 떴어?"))
    assert r.intent != "knowledge" and "PX4" not in r.text and "BAT_" not in r.text
    # AI 가 실패해도 기체 수치 질문은 데이터로
    from eve.dialog.brain import Reply
    rr = b._engine_down("지금 기체 상태 어때?", Reply("", intent="unknown", origin="SIM"), [], "SIM", [{"code": "fact_guard"}])
    assert rr.intent == "status" and "배터리" in rr.text


def test_briefing_says_no_todos_first():
    from types import SimpleNamespace as NS
    from eve.work.briefing import briefing
    mem = NS(reminders=lambda: [], list=lambda kind, limit=200: [], recent=lambda kind, n: [])
    eve = NS(memory=mem, hub=NS(source_kind="sim"), db_check={}, prev_crash=None)
    work = NS(todos=NS(today=lambda: {"overdue": [], "today": [], "undated": []}), store=NS(unfinished=lambda: []),
              sys=NS(anomalies=lambda: []), files=None)
    txt = briefing(eve, work)
    assert txt.startswith("오늘은 등록된 할 일이나 일정이 없어요") and "시험 모드" in txt
    work.todos = NS(today=lambda: {"overdue": [], "today": [], "undated": [{"text": "보고서 쓰기", "due": None}]})
    assert "없어요" not in briefing(eve, work).split(".")[0]


def test_engine_recover_does_not_stack_restarts(monkeypatch):
    """v0.16 CI 60분 실행: 엔진을 강제로 끝낸 뒤 연결 오류마다 재시작이 쌓여(4초 간격) 끝내 다시 켜지지 못함 → 한 번만, 간격을 두고"""
    import time as _t
    from eve.ai.engine import LocalEngine as LlamaEngine
    e = LlamaEngine.__new__(LlamaEngine)
    e.settings = {"ai": {"auto_restart": True}}
    e._want, e.state, e.proc = True, "error", None
    e._recover_pending, e._recoveries, e._ready_t = False, [], 0.0
    calls = []
    e.start = lambda wait=False: calls.append(1)
    assert e.recover("x") is True and len(calls) == 1
    for _ in range(20):                                   # 다시 켜는 중에 쏟아지는 오류
        assert e.recover("x") is False
    e._recover_pending = False                            # 다시 켜기가 끝났는데 또 실패
    assert e.recover("x") is False                        # 30초 안에는 재시도 안 함
    e._recoveries = [_t.time() - 31]
    assert e.recover("x") is True and len(calls) == 2
    e._recover_pending, e._recoveries = False, [_t.time() - 40, _t.time() - 35]
    assert e.recover("x") is False                        # 두 번째 뒤에는 60초
    e.state = "starting"
    e._recoveries = []
    assert e.recover("x") is False                        # 이미 켜는 중
