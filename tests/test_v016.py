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
    from eve.dialog.brain import PLAN_REQ
    for q in ["오리건 실증 준비 뭐부터 해야 돼?", "투자사 미팅 어떻게 준비하면 좋을까", "이번 주 마무리 순서 좀 정리해 줘", "체크리스트 만들어 줘"]:
        assert PLAN_REQ.search(q), q
    for q in ["배터리 어때?", "오늘 뭐 먹지"]:
        assert not PLAN_REQ.search(q)
