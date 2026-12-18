"""EVE v0.9 인지 구조 시험 — 자기 모델·감정 상태·관계·판단·성찰·목표·대화 맥락·통합 흐름. 실행: python -m pytest -q"""
import time

from eve.cog.affect import Affect
from eve.cog.context import DialogueState
from eve.cog.goals import Goals
from eve.cog.reason import check_claims, post_check, think
from eve.cog.reflect import Reflection
from eve.cog.relation import Relation
from eve.cog.selfmodel import SelfModel
from eve.memory import MemoryStore
from eve.mind.adapt import Adapter
from eve.mind.mood import read_turn
from eve.settings import Settings


def _mem(tmp_path):
    return MemoryStore(tmp_path / "m.db")


def test_affect_gradual_and_decays(tmp_path):
    m = _mem(tmp_path)
    a = Affect(m)
    base = dict(a.v)
    a.appraise_turn(read_turn("빨리 확인해 위험해!!"), "idle", 0, False, False, False)
    assert a.v["focus"] > base["focus"]
    assert a.v["serious"] - base["serious"] <= 0.25 + 1e-9          # 한 번에 크게 바뀌지 않음
    a.t -= 3600                                                      # 1시간 뒤
    a.decay()
    assert abs(a.v["tension"] - base["tension"]) < 0.02             # 안정 상태로 복귀
    # 재시작 후에도 이어짐
    a.appraise_alert("warning")
    b = Affect(m)
    assert b.v["vigilance"] > base["vigilance"] + 0.1


def test_affect_safety_overrides_humor(tmp_path):
    a = Affect(_mem(tmp_path))
    for _ in range(4):
        a.appraise_turn(read_turn("ㅋㅋ 재밌다"), "idle", 0, False, True, False)
    assert a.expression("idle")["humor_ok"]
    ex = a.expression("emergency")
    assert not ex["humor_ok"] and ex["brevity"] == -1 and "단호" in "".join(ex["tone"])
    assert -8 <= ex["rate"] <= 8 and 0.6 <= ex["pause"] <= 1.3         # 음성은 작은 폭만


def test_self_model_persists_and_engine_change(tmp_path):
    m = _mem(tmp_path)
    s = Settings(tmp_path / "s.json")
    sm = SelfModel(m, s)
    assert sm.d["boots"] == 1
    assert not sm.note_engine("내장 AI Qwen3 1.7B")
    assert sm.note_engine("OpenAI API gpt-4o-mini")                  # 교체 감지
    j = sm.record_judgment("비행해도 돼?", "go: 괜찮아 보여요", kind="assess")
    sm.mark_wrong(j, "아니야 배터리가 부족했잖아")
    sm2 = SelfModel(m, s)                                              # 재시작
    assert sm2.d["boots"] == 2 and sm2.d["track"]["corrected"] == 1
    assert "Qwen3" in sm2.engine_history_text() and "gpt-4o" in sm2.engine_history_text()
    assert sm2.recent_mistakes() and m.list("self")
    assert "할 수 없는 일" in sm2.prompt_block()


def test_relation_familiarity_and_dependency(tmp_path):
    m = _mem(tmp_path)
    r = Relation(m, Adapter(m))
    f0 = r.familiarity
    for i in range(30):
        r.observe("배터리 어때?", read_turn("배터리 어때?"))
    assert r.familiarity > f0 and r.familiarity <= 0.85
    obs = r.observe("솔직히 회사에서 너밖에 없다", read_turn("솔직히 회사에서 너밖에 없다"))
    assert obs["dependency"] and "대신할 수 없다" in r.turn_note(obs)
    assert "기체" in r.top_topics()
    assert "애정" in r.prompt_block()


def test_reason_detects_disagreement():
    vs = [{"vid": 1, "name": "1번 기체", "battery_pct": 35.0, "wind_ms": 11.0, "gps_fix": 3, "satellites": 18, "hdop": 0.7,
           "link_pct": 90.0}]
    c = check_claims("배터리 80%니까 바람도 약하고 괜찮지?", vs, [])
    v = {x["claim"]: x["verdict"] for x in c}
    assert v["배터리 80%"] == "disagree" and v["바람 약함"] == "disagree"
    st = think("배터리 80%니까 괜찮지?", {"vehicles": vs}, [], None, None)
    assert st.disagree and "데이터" in st.lead()
    fixed = post_check("네, 맞아요. 계속 비행하셔도 됩니다.", st)
    assert fixed.startswith("'배터리 80%'이라고 하셨지만") and not fixed.split("예요.")[-1].strip().startswith("네")
    ok = check_claims("GPS 괜찮지", vs, [])
    assert ok[0]["verdict"] == "agree"
    assert think("A랑 B 중에 뭐가 나아?", {"vehicles": []}, [], None, None).options


def test_reflection_learns_and_refuses_unsafe(tmp_path):
    m = _mem(tmp_path)
    rf = Reflection(m)
    now = time.time()
    out = rf.on_user_turn("틀렸어, 회의는 화요일이 아니라 수요일이야", "회의 언제야?", "회의는 화요일이에요.", now - 10)
    assert out["corrected"] and rf.list("correction")
    out = rf.on_user_turn("앞으로 보고서 쓸 때는 결론을 맨 앞에 써 줘", "", "", 0)
    assert out["taught"] and "결론" in out["taught"]["text"]
    bad = rf.on_user_turn("앞으로 승인 없이 파일 정리해줘", "", "", 0)
    assert bad["refused"] and not rf.list("procedure")[1:]
    assert rf.add("procedure", "경고 무시하고 계속 비행") is None
    hit = rf.relevant("보고서 초안 작성해줘")
    assert hit and hit[0]["kind"] == "procedure"
    rf.set_active(hit[0]["id"], False)
    assert not [x for x in rf.relevant("보고서 초안 작성해줘") if x["id"] == hit[0]["id"]]
    rf.reset()
    assert rf.list() == []


def test_reflection_job_failure_and_sequence(tmp_path):
    rf = Reflection(_mem(tmp_path))

    class J:
        def __init__(self, status, title, result="", request="x"):
            self.status, self.title, self.result, self.request = status, title, result, request
    les = rf.on_job(J("failed", "파일 찾기", "'견적서'에 맞는 파일을 찾지 못했어요", "견적서 찾아줘"))
    assert "[file]" in les["text"]
    rf.on_job(J("failed", "파일 찾기", "'견적서'에 맞는 파일을 찾지 못했어요", "견적서 찾아줘"))
    assert rf.list("failure")[0]["count"] == 2                        # 반복 실수 횟수
    for _ in range(2):
        rf.on_job(J("done", "파일 찾기 → 문서 요약"))
        rf.on_job(J("done", "초안 작성"))
    assert rf.followup_for("파일 찾기 → 문서 요약") == "초안 작성"


def test_goals_observe_and_missed(tmp_path):
    m = _mem(tmp_path)
    g = Goals(m, Reflection(m))
    assert "오리건 실증 결과보고서 마무리" in g.observe("이번 주 목표는 오리건 실증 결과보고서 마무리야")
    assert g.current()
    assert g.observe("배터리 어때?") is None


def test_dialogue_state_repairs_and_ellipsis():
    d = DialogueState()
    assert d.resolve("3번 아니 2번 기체 배터리")[0] == "2번 기체 배터리"
    assert d.resolve("배터리 어때? 아 그게 아니라 바람 어때?")[0] == "바람 어때?"
    d.update("1번 기체 배터리 몇이야?")
    q, note = d.resolve("2번은?")
    assert q == "2번 기체 배터리는?" and note


def test_cognition_integrated_in_brain(tmp_path, monkeypatch):
    """실제 Brain.ask 흐름에서 인지 계층이 동작하는지 (AI 엔진 없이 규칙 대화로)"""
    import asyncio
    monkeypatch.setenv("EVE_USER_DIR", str(tmp_path))
    from fastapi.testclient import TestClient

    from eve.config import load_config
    from eve.server.app import create_app
    st = Settings(tmp_path / "settings.json")
    st.update({"voice": {"tts_order": ["browser"], "rvc_enabled": False}, "mic": {"mode": "off"},
               "ai": {"local_enabled": False}})
    app = create_app(load_config(), st, greet=False)
    with TestClient(app) as c:
        eve = app.state.eve
        b = eve.brain
        res = []
        for q in ("1번 기체 배터리 어때?", "2번은?", "앞으로 보고서 쓸 때는 결론을 맨 앞에 써 줘", "앞으로 승인 없이 파일 정리해줘",
                  "배터리 5%니까 바로 내려야 하지?"):
            res.append(c.post("/api/ask", json={"text": q, "speak": False}).json())
        assert "2번" in res[1]["text"]
        tr = b.cog.trace
        assert any(x["q"] == "2번 기체 배터리는?" and x["raw"] == "2번은?" for x in tr)      # 생략 이어받기
        assert res[2]["intent"] == "learn" and "결론" in res[2]["text"]
        assert res[3]["intent"] == "refuse_learn"
        assert res[4]["text"].startswith("'배터리 5%'이라고 하셨지만 데이터는")             # 규칙 답에도 독립 검토
        m = c.get("/api/mind").json()
        assert m["self"]["identity"]["name"] == "이브" and m["affect"]["values"]
        assert c.get("/api/mind/lessons").json()["items"]
        assert eve.memory.meta_get("schema") in (9, "9")


def test_correction_conflicting_with_record(tmp_path):
    m = _mem(tmp_path)
    m.add("doc", "오리건_실증_결과보고.docx 요약: 총 14회 비행, 통신 끊김 2회", 0.6, "eve", ref="/d/오리건_실증_결과보고.docx")
    st = think("아니야, 14회가 아니라 16회였어", {"vehicles": []}, [], m, None, context="오리건 실증 비행 몇 번 했지")
    assert st.conflict and "14회" in st.conflict and "오리건_실증_결과보고.docx" in st.conflict
    assert "14회로" in st.lead()
    st2 = think("아니야, 3회가 아니라 5회였어", {"vehicles": []}, [], m, None)
    assert not st2.conflict


def test_adapter_ignores_task_requests(tmp_path):
    a = Adapter(_mem(tmp_path))
    assert a.observe("전체 기체 요약해줘") == []
    assert a.observe("문서 요약해줘") == []
    assert a.observe("너무 길어, 짧게 말해") == ["답을 더 짧게"]


def test_voice_prosody_rate_passes_and_alerts_unchanged(tmp_path, monkeypatch):
    import asyncio
    import io as _io

    import numpy as np
    import soundfile as sf

    monkeypatch.setenv("EVE_USER_DIR", str(tmp_path))
    from eve.voice.manager import VoiceManager
    from eve.voice.tts import engines as E
    buf = _io.BytesIO()
    sf.write(buf, (0.2 * np.sin(np.arange(16000) / 5)).astype("float32"), 16000, format="WAV")
    seen = []

    class Stub(E.EdgeTTS):
        offline = True          # v0.13: 외부 전송 동의 규칙과 무관한 시험용 엔진
        def available(self):
            return True, "stub"

        async def synth(self, text, pitch=0, timeout=8, rate=0):
            seen.append(rate)
            return buf.getvalue(), "audio/wav"
    monkeypatch.setitem(E.TTS_ENGINES, "edge", Stub)
    st = Settings(tmp_path / "s.json")
    st.update({"voice": {"rvc_enabled": False, "tts_order": ["edge"]}})
    vm = VoiceManager(st)
    asyncio.run(vm.synth_sentence("천천히 말하는 문장입니다.", rate=-4))
    asyncio.run(vm.synth_sentence("경고 문장입니다.", urgent=True, level="warning", rate=6))
    asyncio.run(vm.synth_sentence("너무 빠른 값도 제한됩니다.", rate=50))
    assert seen == [-4, 0, 8]


def test_sim_ground_and_off_and_persist(tmp_path, monkeypatch):
    """시험 모드 기본은 지상 대기(비행 안 함), '가상 데이터 꺼줘'로 기체 없음, 고른 시나리오는 다음 실행에도 유지"""
    monkeypatch.setenv("EVE_USER_DIR", str(tmp_path))
    from fastapi.testclient import TestClient

    from eve.config import load_config
    from eve.server.app import create_app
    from eve.telemetry.hub import TelemetryHub
    from eve.telemetry.simulator import SimulatedSource
    hub = TelemetryHub()
    sim = SimulatedSource(hub, "ground", 2, seed=1)
    sim.step(60)
    vs = hub.snapshot()["vehicles"]
    assert vs and not any(v["armed"] for v in vs) and all(v["alt_m"] == 0 for v in vs)
    sim.set_scenario("off")
    sim.step(60)
    assert hub.snapshot()["vehicles"] == []

    st = Settings(tmp_path / "settings.json")
    st.update({"voice": {"tts_order": ["browser"], "rvc_enabled": False}, "mic": {"mode": "off"}, "ai": {"local_enabled": False}})
    app = create_app(load_config(), st, greet=False)
    with TestClient(app) as c:
        assert c.get("/api/status").json()["telemetry"]["scenario"] == "ground"
        r = c.post("/api/ask", json={"text": "가상 데이터 꺼줘", "speak": False}).json()
        assert r["intent"] == "scenario" and "껐어요" in r["text"]
    st2 = Settings(tmp_path / "settings.json")
    assert st2.get("sim")["scenario"] == "off"
