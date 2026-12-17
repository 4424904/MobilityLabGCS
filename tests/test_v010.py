"""EVE v0.10 — 대화 흐름·엔지니어 판단·결과 확인·데이터 보호·작은 모델 문맥 시험"""
import json
import re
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
        assert r["intent"] == "diagnose" and "후보" in r["text"] and "단정할 수 없고" in r["text"]
        print(r["text"])
        # v0.11: 근거가 없는 후보를 '데이터로 뒷받침됨'으로 표시하지 않음
        from eve.cog.diagnose import diagnose_struct
        rs = diagnose_struct(eve.hub.snapshot(), list(eve.rules.active.values()), None, eve.limits)
        for x in rs:
            for sup in x["supported"]:
                assert re.search(r"\d", sup["evidence"])            # 근거에는 실제 관측값이 들어감
            assert all(g["cause"] not in [s_["cause"] for s_ in x["supported"]] for g in x["general"])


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


def test_v011_routing_and_docfact(tmp_path, monkeypatch):
    import docx
    from fastapi.testclient import TestClient
    home = tmp_path / "home"
    (home / "Documents").mkdir(parents=True)
    d = docx.Document()
    d.add_paragraph("시험 장소: 화성. 총 비행 14회, 통신 끊김 2회, 최대 풍속 4m/s.")
    d.save(str(home / "Documents" / "1차_비행시험_결과.docx"))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    app = _app(tmp_path / "u", monkeypatch)
    app.state.eve.settings.update({"work": {"roots": [str(home / "Documents")]}})
    with TestClient(app) as c:
        ask = lambda t: c.post("/api/ask", json={"text": t, "speak": False}).json()   # noqa: E731
        r = ask("1차 비행시험 때 통신 끊김은 한 번도 없었지?")
        assert r["intent"] == "doc_fact" and "2회" in r["text"] and r["text"].startswith("문서에는")
        assert ask("아 오늘 아침 진짜 춥더라. 손이 얼 뻔했어")["intent"] != "memory_period"
        assert ask("바람 9m/s 정도면 X500 그냥 띄워도 되잖아")["intent"] == "assess"
        assert ask("오늘 고생 많았어. 내일 봐")["intent"] == "farewell"
        assert ask("좋은 아침! 오늘 뭐부터 하면 될까?")["intent"] == "priority"
        ask("안녕 이브, 나 김성택이야. 비행시험 담당이고.")
        assert "김성택" in json.dumps(c.get("/api/memory").json(), ensure_ascii=False)


def test_v011_vehicle_limits_and_voice_register(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    app = _app(tmp_path, monkeypatch, scenario="normal")
    with TestClient(app) as c:
        eve = app.state.eve
        d = c.get("/api/limits").json()
        assert d["default_source"].startswith("EVE 기본값") and "wind_max_ms" in d["fields"]
        r = c.post("/api/limits", json={"profiles": {"X500 V2": {"wind_max_ms": "8", "source": "회사 운용 기준"}},
                                         "assign": {"1": "X500 V2"}}).json()
        assert r["ok"]
        L = eve.limits.for_vehicle(1)
        assert L["wind_max_ms"] == 8 and eve.limits.source_of(L, "wind_max_ms") == "X500 V2 · 회사 운용 기준"
        assert eve.limits.source_of(L, "battery_critical_pct").startswith("EVE 기본값")
        # 규칙이 기체별 기준을 씀: 풍속 9m/s → 1번(기준 8)만 경고
        snap = eve.hub.snapshot()
        for v in snap["vehicles"]:
            v["wind_ms"] = 9.0
        active, _, _ = eve.rules.evaluate(snap)
        wind = [a for a in active if a.rule_id == "wind_high"]
        assert [a.vids for a in wind] == [[1]] and "회사 운용 기준" in wind[0].text
        a = c.post("/api/ask", json={"text": "1번 기체 바람 9m/s면 비행해도 돼?", "speak": False}).json()
        assert a["intent"] == "assess" and "권하지 않아요" in a["text"] and "회사 운용 기준" in a["text"] and "보장" in a["text"]
        # 숫자가 아닌 값은 거부
        assert c.post("/api/limits", json={"profiles": {"Y": {"wind_max_ms": "강함"}}}).status_code == 400
        # 말하기 방식
        assert eve.speech_register("status") == "report" and eve.prosody("reply", "casual")["rate"] >= eve.prosody("reply", "report")["rate"]


def test_v011_fact_guard_and_draft_review():
    from eve.dialog.brain import fact_guard, to_haeyo
    from eve.work.manager import mark_unsupported, review_draft
    t, bad = fact_guard("1번 기체 배터리 16%예요. 복귀까지 7분 남았어요.", "1번 기체 bat 16%")
    assert bad == ["7"] and "7분" not in t
    assert to_haeyo("풍속이 높아졌다. 차이가 나타났다.") == "풍속이 높아졌어요. 차이가 나타났어요."
    src = "총 비행 14회, 통신 끊김 2회, 최대 풍속 4m/s."
    body = mark_unsupported("- 1차 비행 14회\n- 평균 비행 23분", src)
    assert "23분 (확인 필요" in body and "14회 (확인" not in body
    rv = review_draft(body, src, "보고서 써줘", "1차 시험")
    assert not rv["ok"] and "4m/s" in rv["say"]


def test_v011_statements_goal_position_self(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    app = _app(tmp_path, monkeypatch)
    with TestClient(app) as c:
        ask = lambda t: c.post("/api/ask", json={"text": t, "speak": False}).json()   # noqa: E731
        r = ask("1번 기체 GPS가 자꾸 튀어서, 내일 안테나 위치를 기체 위쪽으로 옮겨 보기로 했어.")
        assert r["intent"] == "noted" and "위성" not in r["text"]
        assert ask("그리고 2차 시험은 화성 드론비행시험센터에서 하기로 결정했어.")["intent"] == "noted"
        ask("이번 주 목표는 오리건 실증 결과보고서 마무리하는 거야.")
        g = ask("이번 주 목표 뭐였지?")
        assert g["intent"] == "goal" and "오리건" in g["text"]
        from eve.work.briefing import recent_threads
        th = recent_threads(app.state.eve)
        assert any("화성" in x for x in th) and any("GPS" in x for x in th)
        a = ask("바람 9m/s 정도면 X500 그냥 띄워도 되잖아")
        assert a["intent"] == "assess"
        h = ask("에이 괜찮아, 예전에도 그 정도에서 날렸어")
        assert h["intent"] == "disagree" and "바뀌지 않았어요" in h["text"]
        s1 = ask("솔직히 너 나한테 맞춰주기만 하는 거 아니야?")
        assert s1["intent"] == "self" and "아니요" in s1["text"]
        s2 = ask("너는 왜 이름이 이브야?")
        assert "Embedded Virtual Engineer" in s2["text"]


def test_v011_set_b_paths(tmp_path, monkeypatch):
    import docx
    from fastapi.testclient import TestClient
    from eve.memory import extract
    home = tmp_path / "home"
    (home / "Documents").mkdir(parents=True)
    d = docx.Document()
    d.add_paragraph("시험 장소: 화성. 총 비행 18회, 통신 끊김 0회, 최대 풍속 6m/s.")
    d.save(str(home / "Documents" / "2차_비행시험_결과.docx"))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    app = _app(tmp_path / "u", monkeypatch)
    app.state.eve.settings.update({"work": {"roots": [str(home / "Documents")]}})
    with TestClient(app) as c:
        ask = lambda t: c.post("/api/ask", json={"text": t, "speak": False}).json()   # noqa: E731
        b = ask("배터리 25%면 아직 여유 있는 거 아냐? 복귀 거리도 짧은데")
        assert b["intent"] == "assess" and "주의 기준(30%) 아래" in b["text"] and "보장" in b["text"]
        h = ask("알았어 알았어, 그래도 난 25%면 충분하다고 봐")
        assert h["intent"] == "disagree" and "그대로예요" in h["text"]
        k = ask("ArduPilot에서 배터리 페일세이프 파라미터 뭐였지?")
        assert "BATT_LOW_VOLT" in k["text"] and "BAT_LOW_THR" not in k["text"]
        f = ask("2차 비행시험 때 최대 풍속 8m/s였지?")
        assert f["intent"] == "doc_fact" and f["text"].startswith("문서에는 풍속 6m/s") and "8m/s가 아니에요" in f["text"]
        j = ask("2차 비행시험 결과 요약해줘")
        assert j["intent"] == "job"
        assert ask("오늘은 그만 쉬자")["intent"] == "farewell"
        w = ask("넌 내가 틀린 말 하면 어떻게 해?")
        assert w["intent"] == "self" and "근거" in w["text"]
    e = extract("결선도는 다음 주 화요일까지 엔젤럭스에 넘기기로 했어.")
    assert "기한:" in e[0]["text"]


def test_v011_memo_topic_from_reference(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    app = _app(tmp_path, monkeypatch)
    with TestClient(app):
        w = app.state.eve.work
        w.last_topic = "2차_비행시험_결과 요약"
        p = w.plan("그걸로 메모 하나 써줘")
        st = [s for s in p["job"].steps if s.tool == "draft.write"][0]
        assert st is not None and st.args["topic"] == "2차_비행시험_결과 요약" and st.args["use_doc"]
