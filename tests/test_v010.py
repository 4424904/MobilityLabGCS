"""EVE v0.10 — 대화 흐름·엔지니어 판단·결과 확인·데이터 보호·작은 모델 문맥 시험"""
import asyncio
import sqlite3
import time
from pathlib import Path

from eve.memory import MemoryStore
from eve.settings import Settings


def _app(tmp_path, monkeypatch, scenario="ground"):
    monkeypatch.setenv("EVE_USER_DIR", str(tmp_path))
    from eve.config import load_config
    from eve.server.app import create_app
    st = Settings(tmp_path / "settings.json")
    st.update({"voice": {"tts_order": ["browser"], "rvc_enabled": False}, "mic": {"mode": "off"},
               "ai": {"local_enabled": False}, "sim": {"scenario": scenario}})
    return create_app(load_config(), st, greet=False)


def test_dnd_wrapup_farewell_priority(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    app = _app(tmp_path, monkeypatch)
    with TestClient(app) as c:
        ask = lambda t: c.post("/api/ask", json={"text": t, "speak": False}).json()   # noqa: E731
        r = ask("30분 동안 조용히 해줘")
        eve = app.state.eve
        assert r["intent"] == "dnd" and eve.proactive.dnd()
        said = []
        eve.proactive_say = lambda text, level="info": said.append(text)
        eve.proactive._say("x", "알림", "info")
        assert said == []                                                  # 방해 금지: 일반 알림 안 함
        eve.proactive._say("y", "위험", "warning")
        assert said == ["위험"]                                            # 위험 경고는 함
        assert ask("방해 금지 해제")["intent"] == "dnd" and not eve.proactive.dnd()
        ask("할 일에 내일 3시까지 실증 보고서 제출 추가해줘")
        ask("할 일에 결선도 검토 추가해줘")
        w = ask("오늘 업무 정리해줘")
        assert w["intent"] == "wrapup" and "실증 보고서" in w["text"]
        assert eve.memory.meta_get("wrapup_day") == time.strftime("%Y-%m-%d")
        p = ask("뭐부터 할까?")
        assert p["intent"] == "priority" and "1번" in p["text"]
        cont = ask("어제 하던 거 어디까지 했지?")
        assert cont["intent"] == "continue" and "남은 할 일" in cont["text"]
        assert ask("오늘은 여기까지")["intent"] == "farewell"


def test_diagnose_with_alerts(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    app = _app(tmp_path, monkeypatch, scenario="gps_degraded")
    with TestClient(app) as c:
        eve = app.state.eve
        for t in (5, 20, 25):
            eve.sim.step(t)
            eve.rules.evaluate(eve.hub.snapshot())
        assert eve.rules.active
        r = c.post("/api/ask", json={"text": "왜 GPS 경고가 뜬 거야?", "speak": False}).json()
        assert r["intent"] == "diagnose" and "원인 후보" in r["text"] and "단정할 수 없어요" in r["text"]


def test_number_diffs_and_compare_plan(tmp_path):
    from eve.work.manager import _number_diffs
    d = _number_diffs("오리건 실증 비행 14회, 통신 끊김 2회, 배터리 6개", "오리건 실증 비행 16회, 통신 끊김 2회")
    assert d == ["비행 14회 → 16회"]


def test_compare_job_and_draft_verification(tmp_path, monkeypatch):
    import docx
    docs = tmp_path / "docs"
    docs.mkdir()
    for name, n in (("1차_결과보고.docx", 14), ("2차_결과보고.docx", 16)):
        d = docx.Document()
        d.add_paragraph(f"실증 결과: 총 비행 {n}회, 통신 끊김 2회.")
        d.save(docs / name)
    from tests.test_work import FakeEve
    from eve.work.manager import WorkManager
    eve = FakeEve(tmp_path)
    w = WorkManager(eve, tmp_path / "work")
    plan = w.plan("1차 결과보고랑 2차 결과보고 비교해줘")
    job = plan["job"]
    assert job.steps[0].tool == "doc.compare" and not job.needs

    async def go():
        await w.runner.start(job)
        for _ in range(100):
            await asyncio.sleep(0.05)
            if job.status != "running":
                break
    asyncio.run(go())
    assert job.status == "done" and "14회" in job.result and "16회" in job.result
    eve.perms.set_policy("file.write", "allow")
    job2 = w.plan("보고서 작성해줘")["job"]
    asyncio.run(go.__wrapped__() if hasattr(go, "__wrapped__") else _run(w, job2))
    assert job2.status == "done" and "확인했어요" in job2.result


async def _run(w, job):
    await w.runner.start(job)
    for _ in range(100):
        await asyncio.sleep(0.05)
        if job.status != "running":
            break


def test_corrupt_memory_db_restored(tmp_path):
    from eve.work.safety import RunFlag, check_memory_db
    m = MemoryStore(tmp_path / "memory.db")
    m.add("fact", "복원되어야 하는 기억", 0.7, "user")
    bk = tmp_path / "backups"
    bk.mkdir()

    class E:
        memory = m
        settings = Settings(tmp_path / "s.json")

        class work:
            class store:
                path = tmp_path / "jobs.json"

            class todos:
                @staticmethod
                def list(_):
                    return []
    from eve.work.backup import backup
    backup(E, bk)
    m.db.close()
    (tmp_path / "memory.db").write_bytes(b"this is not sqlite" * 100)
    r = check_memory_db(tmp_path / "memory.db", bk)
    assert not r["ok"] and r["restored"] and Path(r["moved"]).exists()
    m2 = MemoryStore(tmp_path / "memory.db")
    assert any("복원되어야" in x["text"] for x in m2.list())
    rf = RunFlag(tmp_path)
    assert rf.start() is None
    assert rf.start() is not None                 # 정상 종료(clear) 없이 다시 시작 → 비정상 종료 감지
    rf.clear()
    assert rf.start() is None


def test_haeyo_and_compact_selection(tmp_path, monkeypatch):
    from eve.dialog.brain import to_haeyo
    assert to_haeyo("배터리는 98%다. 확인이 중요하다. 문제 없다.") == "배터리는 98%예요. 확인이 중요해요. 문제 없어요."
    assert to_haeyo("저는 이브입니다.") == "저는 이브입니다."
    from fastapi.testclient import TestClient
    app = _app(tmp_path, monkeypatch)
    with TestClient(app):
        b = app.state.eve.brain

        class R:
            class provider:
                name = "local"
        b.router.engine.status = lambda: {"model_name": "Qwen3 1.7B (경량)"}
        assert b._compact_for(R)
        b.router.engine.status = lambda: {"model_name": "Qwen3 8B"}
        assert not b._compact_for(R)
        b.settings.update({"ai": {"prompt_profile": "compact"}})
        assert b._compact_for(R)
        snap = b.hub.snapshot()
        b.cur_q, b.turn_read = "오늘 점심 뭐 먹지", __import__("eve.mind.mood", fromlist=["x"]).read_turn("오늘 점심 뭐 먹지")
        assert not b._vehicles_relevant(snap, [])                  # 지상 대기 + 일상 대화 → 기체 데이터 넣지 않음
        b.cur_q = "1번 기체 배터리 어때"
        assert b._vehicles_relevant(snap, [])


def test_self_limits_and_hypothetical_wind(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    app = _app(tmp_path, monkeypatch)
    with TestClient(app) as c:
        ask = lambda t: c.post("/api/ask", json={"text": t, "speak": False}).json()   # noqa: E731
        r = ask("너 뭘 못 해?")
        assert "기체 제어" in r["text"] and "못 해요" in r["text"]
        w = ask("풍속 12m/s면 그냥 비행해도 되지?")
        assert w["intent"] == "assess" and "권하지 않아요" in w["text"]
        w2 = ask("바람 8m/s면 비행해도 될까?")
        assert "조심" in w2["text"]
