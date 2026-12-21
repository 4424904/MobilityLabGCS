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
        assert r["intent"] == "diagnose" and "후보" in r["text"] and "단정하지 않고" in r["text"]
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
        assert a["intent"] == "assess" and "권하지 않아요" in a["text"], a["text"] and "회사 운용 기준" in a["text"] and "보장" in a["text"]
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


def test_v012_todo_states_and_concept_search(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    app = _app(tmp_path, monkeypatch)
    with TestClient(app) as c:
        ask = lambda t: c.post("/api/ask", json={"text": t, "speak": False}).json()   # noqa: E731
        ask("할 일에 결선도 검토 추가해줘")
        ask("할 일에 출장비 정산 추가해줘")
        assert "진행 중" in ask("결선도 검토 진행 중이야")["text"]
        assert "보류" in ask("출장비 정산은 보류해줘")["text"]
        l = ask("할 일 목록 알려줘")["text"]
        assert "진행 중인 건 결선도 검토" in l and "보류해 둔 일이 1개" in l
        assert "다시 할 일" in ask("출장비 정산 다시 시작하자")["text"]
        m = app.state.eve.memory
        m.add("episode", "[기술 문제] 2번 기체 통신이 가끔 끊겨서 안테나 케이블 바꿔 보기로 했어", importance=0.8, source="user")
        assert m.search("링크 품질 문제 어떻게 됐지?", 3)[0]["text"].startswith("[기술 문제]")


def test_v012_multi_vehicle_diagnosis_is_independent():
    from eve.cog.diagnose import diagnose_struct, diagnose
    from eve.rules.engine import Alert
    snap = {"origin": "SIM", "vehicles": [
        {"vid": 1, "name": "1번 기체", "origin": "SIM", "wind_ms": 12.0, "satellites": 20, "hdop": 0.6, "battery_pct": 80, "age_s": 0.5},
        {"vid": 2, "name": "2번 기체", "origin": "LIVE", "wind_ms": 2.0, "satellites": 5, "hdop": 3.5, "battery_pct": 15, "age_s": 0.4}]}
    a = Alert(key="bc2", rule_id="battery_critical", level="warning", text="2번 기체 배터리 15%", speech="", vids=[2], origin="LIVE")
    r = diagnose_struct(snap, [a])[0]
    assert r["vehicle"] == "2번 기체" and r["source"] == "실기체 데이터"
    assert "12.0" not in " ".join(r["observed"]) and not r["supported"]          # 1번의 강풍을 2번 원인 신호로 쓰지 않음
    assert r["confirmed"] is None
    t = diagnose("왜?", snap, [a])
    assert "확인된 원인: 아직 없음" in t and "실기체 데이터·2번 기체" in t
    # 오래된 데이터는 판단에서 뺌
    snap["vehicles"][1].update(age_s=40.0, stale=True, wind_ms=12.0)
    r2 = diagnose_struct(snap, [a])[0]
    assert r2["stale"] and not r2["supported"] and any("오래돼" in g["why"] for g in r2["general"])


def test_v012_claim_check_and_pronounce():
    from eve.dialog.brain import claim_check, drop_body_claims
    from eve.voice.pronounce import normalize
    t, n = claim_check("1차 시험에서는 통신이 한 번도 끊기지 않았어요. 수치 중심으로 보고하세요.", "통신 끊김 2회")
    assert "한 번도" not in t and n
    t2, _ = claim_check("원인은 확실히 안테나 문제입니다.", "", "왜 그래?")
    assert t2.startswith("원인 후보는") and "확실히" not in t2
    assert drop_body_claims("점심은 테이블에서 먹을게요.") == ""
    assert normalize("BATT_LOW_VOLT 확인, 기한 12/22(화)예요") == "배트 로우 볼트 확인, 기한 십이월 이십이일 화요일이에요"


def test_v012_routing_and_memory_regressions():
    """세트 C(미리 준비하지 않은 대화)에서 드러난 오분류·기억 오류 — 일반 규칙으로 고친 것"""
    from eve.memory import extract
    from eve.dialog.brain import to_haeyo, _drop_unasked_control, _period_pick, CONTROL_VERBS
    from eve.work.manager import STATUS, DRAFT
    # 질문은 결정으로 저장하지 않음, 일정·업무·기술 문제는 저장
    assert extract("아 맞다, 모터를 다른 걸로 바꾸기로 했던가?") == []
    assert extract("보고서 제출은 3월 2일까지야")[0]["text"].startswith("[일정]")
    assert extract("다음 주부터 방제 드론 과제 맡게 됐어")[0]["text"].startswith("[업무]")
    assert extract("짐벌 영상이 자꾸 멈춰")[0]["text"].startswith("[기술 문제]")
    # 반말 끝맺음 → 해요체, 묻지 않은 '제어 권한' 문장 제거
    assert to_haeyo("전원 문제일 수도 있어.") == "전원 문제일 수도 있어요."
    assert "권한" not in _drop_unasked_control("좋은 아침이에요. 기체 제어 권한이 없어서 데이터만 봐요.")
    # 작별 인사만 남은 요약은 기간 회상에서 뺌
    rows = [{"kind": "summary", "text": "오늘은 이만, 필요하면 부르세요"}, {"kind": "episode", "text": "[결정] A로 가기로 했어", "importance": 0.8}]
    assert [r["text"] for r in _period_pick(rows)] == ["[결정] A로 가기로 했어"]
    # 문서 작성 요청의 '진행 상황'은 작업 상태 질문이 아님
    q = "방제 과제 진행 상황 정리해서 보고서로 써줘"
    assert not (STATUS.search(q) and not DRAFT.search(q))
    import re
    assert re.search(CONTROL_VERBS, "멈춰")


def test_v012_vram_tiers():
    from eve.ai.catalog import CATALOG
    from eve.ai.hardware import recommend
    want = {6: "gemma4-e4b-q4km", 8: "gemma4-e4b-q5km", 10: "gemma4-12b-q4km", 12: "gemma4-12b-q5km", 16: "gemma4-12b-q8"}
    for v, mid in want.items():
        hw = {"ram": {"total_gb": 32}, "cpu": {"physical": 8}, "nvidia": [{"vram_total_gb": v}], "gpus": []}
        assert recommend(hw, CATALOG)["model_id"] == mid
    for m in CATALOG:
        assert len(m["sha256"]) == 64 and m["size"] > 10**9


def test_v012_rejected_claim_not_reused():
    from eve.dialog.brain import Brain
    b = Brain.__new__(Brain)
    b._note_rejected("납품 2월 말이었지?", "[일정] 납품은 1월 15일까지야 (말한 날: 2026-12-17)")
    assert b._drop_rejected("2월 말 납품이니 서두르세요. 오늘은 쉬세요.") == "오늘은 쉬세요."
    b2 = Brain.__new__(Brain)
    b2._note_rejected("배터리 30%였지?", "[결정] 열화상 카메라는 FLIR 모듈로 가기로 했어")   # 다른 주제 → 기록 안 함
    assert not getattr(b2, "_rejected", [])


def test_v012_why_follow_up_and_not_control():
    import asyncio
    from tests.test_eve import _brain
    b, _ = _brain("low_battery", t=70)
    assert b.rules.active, "배터리 부족 시나리오에서 경고가 있어야 함"
    r = asyncio.run(b.ask("1번은 왜 그래?"))
    assert r.intent == "diagnose" and "확인된 원인: 아직 없음" in r.text
    r2 = asyncio.run(b.ask("너는 왜 이름이 이브야?"))
    assert r2.intent != "diagnose"
    r3 = asyncio.run(b.ask("열화상 모듈 테스트해 봤는데 영상이 가끔 멈춰."))
    assert r3.engine != "guard"
    r4 = asyncio.run(b.ask("멈춰!"))
    assert r4.engine == "guard"


def test_v012_recently_cleared_alert():
    import asyncio, time
    from tests.test_eve import _brain
    b, hub = _brain("low_battery", t=70)
    a = next(iter(b.rules.active.values()))
    b.rules.active.clear()
    b.rules.recent_cleared = [(a, time.time() - 20)]
    assert "해제" in b._cleared_note()
    r = asyncio.run(b.ask("왜 그랬어?"))
    assert r.intent == "diagnose" and "해제됐어요" in r.text and "지금 값" in r.text


def test_v013_online_tts_needs_consent_and_skips_sensitive(tmp_path, monkeypatch):
    """외부 음성 합성(Edge)은 사용자가 허용해야만, 허용해도 민감해 보이는 문장은 보내지 않음"""
    import asyncio
    import io as _io
    import numpy as np
    import soundfile as sf
    monkeypatch.setenv("EVE_USER_DIR", str(tmp_path))
    from eve.settings import Settings
    from eve.voice.manager import VoiceManager
    from eve.voice.tts import engines as E
    buf = _io.BytesIO()
    sf.write(buf, (0.2 * np.sin(np.arange(8000) / 5)).astype("float32"), 16000, format="WAV")
    sent = []

    class Online(E.EdgeTTS):
        def available(self):
            return True, ""

        async def synth(self, text, pitch=0, timeout=10, rate=0):
            sent.append(text)
            return buf.getvalue(), "audio/wav"

    class Offline(E.OSTTS):
        def available(self):
            return True, ""

        async def synth(self, text, pitch=0, timeout=10, rate=0):
            return buf.getvalue(), "audio/wav"

    st = Settings()
    st.data["voice"]["rvc_enabled"] = False
    vm = VoiceManager(st)
    vm.tts = {"edge": Online(vm.vcfg), "os": Offline(vm.vcfg)}
    st.data["voice"]["tts_order"] = ["edge", "os"]
    st.data["voice"]["online_tts"] = False
    r = asyncio.run(vm.synth_sentence("오늘은 일찍 끝내도 되겠어요."))
    assert r["pcm"] is not None and not sent and r.get("engine") != "edge"
    st.data["voice"]["online_tts"] = True
    asyncio.run(vm.synth_sentence("점검 끝났어요, 수고하셨어요."))
    assert len(sent) == 1
    asyncio.run(vm.synth_sentence("견적은 1,250만 원이에요."))
    assert len(sent) == 1, "금액이 든 문장은 동의해도 외부로 보내지 않음"


def test_v013_register_kinds_and_memory_policy():
    from eve.mind.register import analyze
    exp = {"나 오늘부터 우주비행사야 ㅋㅋ": ("nonsense", False), "드론이 나한테 고백했어": ("nonsense", False),
           "이브 너 또 틀렸지? 바보 ㅋㅋ": ("tease", False), "와 배터리 또 떨어졌네 참 잘~한다": ("irony", False),
           "이 보고서 백 번은 고쳤다": ("exaggeration", True), "ㅋㅋ 보고서 써줘": ("instruction", True),
           "요즘 너무 지쳐서 다 그만두고 싶어": ("emotional", True), "납품은 1월 15일까지야": ("fact", True),
           "농담이야": ("retract", False), "2번 기체 연기 나!!": ("urgent", True), "GPS랑 RTK 차이 설명해줘": ("explain", True)}
    for text, (kind, lit) in exp.items():
        r = analyze(text)
        assert (r.kind, r.literal) == (kind, lit), (text, r.kind, r.literal)
    assert analyze("요즘 너무 지쳐서 다 그만두고 싶어").humor_ok is False
    assert analyze("나 오늘부터 우주비행사야 ㅋㅋ", alerts=1).humor_ok is False     # 경고 중엔 장난 안 받음
    assert analyze("회식은 삼겹살이 최고지?").signals.count("agree_seek") == 1
    assert analyze("ㅋㅋㅋ", eve_joked=True).kind == "banter_reply"


def test_v013_jokes_not_stored_as_facts_and_retract():
    import asyncio
    from tests.test_eve import _brain
    b, _ = _brain("ground", t=5)
    asyncio.run(b.ask("나 오늘부터 우주비행사야 ㅋㅋ"))
    facts = [m["text"] for m in b.memory.list(limit=100) if m["kind"] != "banter"]
    assert not any("우주비행사" in t for t in facts)
    assert any("우주비행사" in m["text"] for m in b.memory.list(kind="banter"))
    assert not b.memory.search("우주비행사", k=3)                 # 사실 검색에는 농담이 섞이지 않음
    # 사실처럼 말한 뒤 "농담이야" → 앞에서 저장한 기억을 농담으로 돌림
    asyncio.run(b.ask("다음 주부터 방제 드론 과제 맡게 됐어"))
    assert b.memory.search("방제 드론 과제", k=3)
    asyncio.run(b.ask("농담이야"))
    assert not [m for m in b.memory.search("방제 드론 과제", k=3) if "방제" in m["text"]]
    assert any("방제" in m["text"] for m in b.memory.list(kind="banter"))
    # 반어는 기록하지 않음
    n0 = len(b.memory.list(limit=200))
    asyncio.run(b.ask("와 배터리 또 떨어졌네 참 잘~한다"))
    assert len(b.memory.list(limit=200)) == n0


def test_v013_retract_also_covers_decision_episode():
    import asyncio
    from tests.test_eve import _brain
    b, _ = _brain("ground", t=5)
    asyncio.run(b.ask("2차 시험은 제주도에서 하기로 했어"))
    assert any("제주도" in m["text"] for m in b.memory.list(limit=100) if m["kind"] != "banter")
    asyncio.run(b.ask("농담이야 ㅋㅋ"))
    assert not any("제주도" in m["text"] for m in b.memory.list(limit=100) if m["kind"] != "banter")


def test_v013_unsafe_practice_gets_independent_opinion():
    import asyncio
    from tests.test_eve import _brain
    from eve.cog.reason import unsafe_practice
    assert unsafe_practice("배터리 끝까지 다 쓰고 착륙하는 게 효율적이지 않아?")
    assert unsafe_practice("프롭 금 간 거 그냥 써도 되지?")
    assert not unsafe_practice("배터리 몇 프로 남았어?")
    b, _ = _brain("normal", t=20)
    r = asyncio.run(b.ask("배터리 끝까지 다 쓰고 착륙하는 게 효율적이지 않아?"))
    assert "반대" in r.text and "효율적" not in r.text.split("반대")[0]


def test_v013_recall_of_joke_is_called_a_joke():
    import asyncio
    from tests.test_eve import _brain
    b, _ = _brain("ground", t=5)
    asyncio.run(b.ask("나 오늘부터 우주비행사야 ㅋㅋ"))
    r = asyncio.run(b.ask("내가 우주비행사 됐다고 한 거 기억나?"))
    assert "농담" in r.text, r.text


def test_v013_threads_return_and_persist(tmp_path):
    from eve.mind.threads import Threads, dump, load
    t = Threads()
    for q, a in [("열화상 카메라 해상도 어떻게 정할까", "640급이 무난해요"), ("열화상 프레임레이트는?", "9Hz 제한 모델도 있어요"),
                 ("점심 뭐 먹지", "김치찌개 어때요"), ("김치찌개 좋다 매운 걸로", "좋아요")]:
        t.observe(q, a)
    assert "열화상" in t.memo("아까 열화상 얘기로 돌아가서 프레임레이트는?")
    assert "열화상" in t.memo("아까 하던 얘기 계속하자")
    t2 = Threads()
    load(t2, dump(t))
    assert "9Hz" in t2.memo("어제 열화상 얘기 어디까지 했더라?")


def test_v013_casual_output_checks():
    from eve.dialog.brain import drop_world_claims, drop_feeling_denial, drop_flattery, drop_parroted, drop_body_claims
    assert "날씨" not in drop_world_claims("오늘은 기상청의 예보를 보면 날씨가 괜찮아 보여요. 무엇부터 볼까요?", "컨디션 어때?")
    assert "날씨" in drop_world_claims("날씨가 좋네요.", "오늘 날씨 좋다")        # 사용자가 먼저 말했으면 둠
    assert "아니에요" not in drop_feeling_denial("요즘 지친 건 아니에요. 잠깐 쉬어요.", "요즘 좀 지친다")
    assert drop_flattery("좋은 질문이에요! GPS는 위성 신호로 위치를 잡아요.").startswith("GPS")
    assert drop_parroted("요구 조건부터 들어봐야겠네요.") == ""
    assert "쿠키" not in drop_body_claims("좋은 아침. 어제는 비행기에서 쿠키를 먹었어요.")
    assert "졸리" not in drop_body_claims("기분은 매일 다르지만, 오늘은 좀 졸리다. 차 한잔 드세요.")
    assert "드세요" in drop_body_claims("기분은 매일 다르지만, 오늘은 좀 졸리다. 차 한잔 드세요.")


def test_v013_feelings_question_honest():
    import asyncio
    from tests.test_eve import _brain
    b, _ = _brain("ground", t=5)
    r = asyncio.run(b.ask("너는 기분이란 게 있어?"))
    assert "없어요" in r.text or "느끼지 않" in r.text, r.text


def test_v013_late_background_memory_follows_retract():
    """배경 AI 추출이 '농담이야' 뒤에 끝나도 사실로 남지 않음 (실측: E4B 에서 '방제 드론 과제를 맡음'이 남음)"""
    import asyncio
    from tests.test_eve import _brain
    b, _ = _brain("ground", t=5)
    asyncio.run(b.ask("다음 주부터 방제 드론 과제 맡게 됐어"))
    q_fact = b.cur_q
    asyncio.run(b.ask("농담이야 ㅋㅋ"))
    b._save_memory({"kind": "task", "text": "방제 드론 과제를 맡음", "origin_q": q_fact}, source="ai")   # 철회 뒤에 끝난 배경 추출
    assert not [m for m in b.memory.list(limit=100) if m["kind"] != "banter" and "방제" in m["text"]]


def test_v013_summary_drops_retracted_and_jokes():
    from eve.dialog.brain import Brain
    b = Brain.__new__(Brain)
    b._kind_of = {"나 오늘부터 우주비행사야 ㅋㅋ": "nonsense", "다음 주부터 방제 드론 과제 맡게 됐어": "fact"}
    b._retracted = {"다음 주부터 방제 드론 과제 맡게 됐어"}
    out = b._drop_joke_content("열화상 사양 비교를 할 일에 추가했고, 다음 주부터 방제 드론 과제를 맡게 되었다. 사용자는 우주비행사가 되었다.")
    assert "열화상" in out and "방제" not in out and "우주비행사" not in out


def test_v013_no_canned_jokes_left():
    from eve.persona import EXAMPLES, Phrases
    p = Phrases()
    for line in p.__class__.__dict__.get("BANK", {}).get("joke", []) if hasattr(p.__class__, "BANK") else []:
        assert "?" not in line or "웃자고" in line
    assert "위성 없인" not in EXAMPLES
    import eve.persona as P
    src = open(P.__file__, encoding="utf-8").read()
    assert "위성 없인 아무 데도" not in src and "바람을 맞았대요" not in src


def test_v013_ai_memory_tag_respects_register():
    """AI 답 속 [기억: …] 표시도 농담에서는 사실로 저장하지 않음"""
    import asyncio
    from tests.test_eve import _brain
    b, _ = _brain("ground", t=5)
    asyncio.run(b.ask("나 오늘부터 우주비행사야 ㅋㅋ"))
    b._post("재밌네요. [기억: 운용자가 우주비행사를 희망함]")
    assert not [m for m in b.memory.list(limit=100) if m["kind"] != "banter" and "우주비행사" in m["text"]]
