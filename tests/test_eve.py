"""EVE v0.1 자동 시험. 실행: python -m pytest -q"""
import asyncio
import socket
import time
from pathlib import Path

import pytest

from eve.config import load_config
from eve.dialog.brain import Brain
from eve.rules.engine import RuleEngine
from eve.telemetry.hub import TelemetryHub
from eve.telemetry.simulator import SCENARIOS, SimulatedSource
from eve.voice.pronounce import normalize

ROOT = Path(__file__).resolve().parent.parent
RULES = ROOT / "config" / "rules.yaml"


def run_sim(scenario, t_end, step=0.5):
    hub = TelemetryHub()
    sim = SimulatedSource(hub, scenario, 2, seed=1)
    rules = RuleEngine.from_file(RULES)
    seen = set()
    base = time.time()
    t = 0.0
    while t <= t_end:
        sim.step(t)
        act, new, _ = rules.evaluate(hub.snapshot(), now=base + t)
        seen |= {a.rule_id for a in act}
        t += step
    return hub, rules, seen


@pytest.mark.parametrize("sc,expect", [
    ("low_battery", {"battery_low", "battery_critical"}),
    ("gps_degraded", {"gps_poor"}),
    ("high_wind", {"wind_high"}),
    ("multi", {"separation"}),
])
def test_scenarios_raise_expected_alerts(sc, expect):
    _, _, seen = run_sim(sc, 70)
    assert expect <= seen, seen


def test_normal_has_no_warnings():
    _, _, seen = run_sim("normal", 60)
    assert not seen, seen


def test_stale_detection():
    hub = TelemetryHub(stale_after_s=3)
    hub.update(1, "SIM", battery_pct=80, armed=True)
    hub.vehicles[1].updated -= 10  # 10초 전 데이터
    rules = RuleEngine.from_file(RULES)
    act, _, _ = rules.evaluate(hub.snapshot())
    assert [a.rule_id for a in act] == ["data_stale"]


def test_all_scenarios_known():
    assert set(SCENARIOS) == {"normal", "low_battery", "gps_degraded", "link_loss", "high_wind", "multi",
                              "flight_cycle"}


@pytest.mark.parametrize("src,dst", [
    ("1번 기체 배터리 18%", "일번 기체 배터리 십팔 퍼센트"),
    ("위성 5개", "위성 다섯 개"),
    ("풍속 11.5 m/s", "풍속 초속 십일 점 오 미터"),
    ("ACACT", "에이씨에이씨티"),
    ("GPS 3D", "지피에스 쓰리디"),
    ("고도 120 m", "고도 백이십 미터"),
    ("기체 2대", "기체 두 대"),
])
def test_pronounce(src, dst):
    assert normalize(src) == dst


def _fake_eve(hub, rules, sim, tmp=None):
    import tempfile
    from types import SimpleNamespace
    from eve.memory import MemoryStore
    from eve.permissions import PermissionManager
    from eve.settings import Settings
    from eve.situation import SituationTracker
    d = Path(tmp or tempfile.mkdtemp())
    st = Settings(d / "s.json")
    e = SimpleNamespace(hub=hub, rules=rules, sim=sim, settings=st, memory=MemoryStore(d / "m.db"),
                        situation=SituationTracker(), perms=PermissionManager(st, d / "audit.jsonl"),
                        engine_names=lambda: {}, _error=lambda *a: None, on_permission_decided=lambda r: None,
                        started=time.time())
    e.set_scenario = lambda sc: (sim.set_scenario(sc), sc)[1]
    return e


def _brain(scenario="normal", t=30):
    hub = TelemetryHub()
    sim = SimulatedSource(hub, scenario, 2, seed=1)
    sim.step(t)
    rules = RuleEngine.from_file(RULES)
    rules.evaluate(hub.snapshot())
    return Brain(_fake_eve(hub, rules, sim)), hub


@pytest.mark.parametrize("q", ["이륙시켜", "1번 기체 착륙해줘", "고도 올려", "복귀시켜 줘", "모드 바꿔", "시동 걸어"])
def test_control_requests_refused(q):
    b, _ = _brain()
    r = asyncio.run(b.ask(q))
    assert r.engine == "guard"


@pytest.mark.parametrize("q,intent", [("배터리 어때?", "battery"), ("전체 상태 알려줘", "status"),
                                      ("2번 GPS 상태", "gps"), ("경고 있어?", "alerts"),
                                      ("착륙했어?", "mode"), ("복귀 판단 정보 알려줘", "return")])
def test_rule_dialog(q, intent):
    b, _ = _brain()
    r = asyncio.run(b.ask(q))
    assert r.intent == intent and r.engine == "rules"
    if intent not in ("alerts",):
        assert r.text.startswith("가상 데이터 기준으로")


def test_scenario_change_by_voice():
    b, hub = _brain()
    r = asyncio.run(b.ask("강풍 시나리오로 바꿔줘"))
    assert r.actions == [{"scenario": "high_wind"}] and hub.scenario == "high_wind"


def test_no_data_answer():
    hub = TelemetryHub()
    b = Brain(_fake_eve(hub, RuleEngine.from_file(RULES), None))
    r = asyncio.run(b.ask("배터리 어때"))
    assert "수신 중인 기체가 없어요" in r.text


def test_mavlink_receive_only():
    pytest.importorskip("pymavlink")
    from pymavlink import mavutil

    from eve.telemetry.mavlink_source import MavlinkSource

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    async def go():
        hub = TelemetryHub()
        src = MavlinkSource(hub, f"udpin:127.0.0.1:{port}")
        await src.start()
        await asyncio.sleep(0.5)
        tx = mavutil.mavlink_connection(f"udpout:127.0.0.1:{port}", source_system=3, source_component=1)
        m = tx.mav
        for _ in range(3):
            m.heartbeat_send(2, 12, 128 | 1, 4, 4)  # 쿼드, PX4, 시동
            m.global_position_int_send(0, int(37.2 * 1e7), int(126.8 * 1e7), 50000, 25000, 300, 400, 0, 9000)
            m.sys_status_send(0, 0, 0, 500, 22800, 1000, 42, 0, 0, 0, 0, 0, 0)
            m.gps_raw_int_send(0, 3, 0, 0, 0, 90, 65535, 65535, 65535, 14)
            await asyncio.sleep(0.2)
        await asyncio.sleep(0.5)
        await src.stop()
        return hub

    hub = asyncio.run(go())
    v = hub.vehicles[3]
    assert v.origin == "LIVE" and v.armed is True
    assert abs(v.alt_m - 25.0) < 0.01 and v.battery_pct == 42 and v.satellites == 14 and v.gps_fix == 3
    assert v.groundspeed == 5.0


def test_server_api_and_gcs_ingest(tmp_path, monkeypatch):
    monkeypatch.setenv("EVE_USER_DIR", str(tmp_path))
    from fastapi.testclient import TestClient

    from eve.server.app import create_app
    from eve.settings import Settings
    cfg = load_config(ROOT / "config" / "eve.yaml")
    cfg["telemetry"]["source"] = "gcs"
    st = Settings(tmp_path / "settings.json")
    st.update({"voice": {"tts_order": ["browser"], "rvc_enabled": False}, "mic": {"mode": "off"}})
    with TestClient(create_app(cfg, st, greet=False)) as c:
        st = c.get("/api/status").json()
        assert st["control_authority"] is False and st["telemetry"]["source"] == "gcs"
        r = c.post("/api/gcs/telemetry", json={"vehicles": [{"vid": 1, "armed": True, "battery_pct": 15,
                                                             "alt_m": 40, "name": "1번 기체"}]}).json()
        assert r["updated"] == 1
        snap = c.get("/api/telemetry").json()
        assert snap["origin"] == "LIVE"
        a = c.post("/api/ask", json={"text": "배터리 어때", "speak": False}).json()
        assert "15%" in a["text"] and not a["text"].startswith("가상")
        assert c.post("/api/sim/scenario", json={"scenario": "normal"}).status_code == 409
        # 기체 명령용 API 는 존재하지 않아야 함
        segs = {seg for r in c.app.routes for seg in r.path.split("/")}
        assert not segs & {"command", "arm", "disarm", "mission", "param", "takeoff", "land", "mode"}


def test_events_flight_cycle():
    from eve.events import EventMonitor
    said = []
    hub = TelemetryHub()
    sim = SimulatedSource(hub, "flight_cycle", 1, seed=1)
    mon = EventMonitor(lambda text, level, org, c: said.append(text))
    base = time.time()
    t = 0.0
    while t <= 60:
        sim.step(t)
        for v in hub.vehicles.values():
            v.updated = base + t
        snap = hub.snapshot()
        for v in snap["vehicles"]:
            v["stale"] = False
        mon.process(snap, now=base + t)
        t += 0.5
    joined = " / ".join(said)
    for k in ("연결되었습니다", "비행 준비 완료", "시동", "비행 모드 복귀", "비행 종료. 비행 시간"):
        assert k in joined, joined
    assert sum("시동." in x for x in said) == 1


def test_wake_word_and_sentences():
    from eve.server.app import WAKE_RE
    from eve.voice.manager import split_sentences
    for s in ("이브야, 배터리 어때", "이브 야 배터리", "이브야. 상태"):
        assert WAKE_RE.match(s)
    assert not WAKE_RE.match("배터리 어때")
    assert split_sentences("주의. 1번 기체 배터리 부족. 복귀 계획을 확인하세요.") == [
        "주의. 1번 기체 배터리 부족.", "복귀 계획을 확인하세요."]


def test_settings_persist(tmp_path):
    from eve.settings import Settings
    s = Settings(tmp_path / "s.json")
    s.update({"mic": {"mode": "auto"}, "general": {"user_name": "신승환", "honorific": "프로님"}})
    s2 = Settings(tmp_path / "s.json")
    assert s2.get("mic", "mode") == "auto" and s2.address() == "신승환 프로님"
    assert s2.get("voice", "volume") == 0.9   # 새 기본값은 병합됨


def test_voice_consistency_rules(tmp_path, monkeypatch):
    """엄격 모드: 일반 음성은 변환 실패 시 소리 대신 오류, 경고는 반드시 소리(기본 음성→경보음)"""
    monkeypatch.setenv("EVE_USER_DIR", str(tmp_path))
    import io as _io
    import numpy as np
    import soundfile as sf
    from eve.settings import Settings
    from eve.voice.manager import VoiceManager, beep
    from eve.voice.tts import engines as E
    (tmp_path / "voices").mkdir(exist_ok=True)
    (tmp_path / "voices" / "dummy.pth").write_bytes(b"x")
    buf = _io.BytesIO()
    sf.write(buf, (0.2 * np.sin(np.arange(16000) / 5)).astype("float32"), 16000, format="WAV")
    state = {"up": True}

    class Stub(E.EdgeTTS):
        def available(self):
            return (True, "stub") if state["up"] else (False, "down")

        async def synth(self, text, pitch=0, timeout=8):
            return buf.getvalue(), "audio/wav"
    monkeypatch.setitem(E.TTS_ENGINES, "edge", Stub)
    vm = VoiceManager(Settings(tmp_path / "s.json"))
    assert vm.strict()
    vm.rvc.state, vm.rvc.detail = "error", "강제 오류"
    r = asyncio.run(vm.synth_sentence("일반 답변입니다."))
    assert r["pcm"] is None and "강제 오류" in r["error"]          # 기본 음성으로 바꾸지 않음
    r = asyncio.run(vm.synth_sentence("경고. 1번 기체 배터리 위험.", urgent=True, level="warning"))
    assert r["voice"] == "base" and r["pcm"] is not None              # 경고는 누락 없음
    state["up"] = False
    r = asyncio.run(vm.synth_sentence("경고. 새 문장.", urgent=True, level="warning"))
    assert r["voice"] == "beep" and len(r["pcm"]) > 1000               # 음성 엔진 전부 실패 → 경보음
    assert len(beep()[0]) > 0


# ---------------- v0.3: 기억·성격·판단·권한 ----------------
def test_memory_dialog_flow(tmp_path):
    hub = TelemetryHub()
    sim = SimulatedSource(hub, "normal", 2, seed=1)
    sim.step(30)
    rules = RuleEngine.from_file(RULES)
    b = Brain(_fake_eve(hub, rules, sim, tmp_path))
    ask = lambda q: asyncio.run(b.ask(q))
    assert "김성택" in ask("내 이름은 김성택이야").text
    assert "프로님" in ask("나를 프로님이라고 불러줘").text
    assert b.address() == "김성택 프로님"
    ask("배터리는 30% 남으면 복귀하는 게 우리 원칙이라고 기억해줘")
    assert b.memory.count() >= 3
    r = ask("내 이름 뭐야?")
    assert "김성택" in r.text
    # 기억 삭제는 승인 필요 → 음성 '응'으로 승인
    r = ask("복귀 원칙 잊어줘")
    assert r.intent == "memory_forget" and b.perms.pending_list()
    n = b.memory.count()
    r = ask("응")
    assert r.intent == "approve" and b.memory.count() == n - 1
    # 리마인더
    r = ask("10분 뒤에 배터리 확인하라고 알려줘")
    assert r.intent == "reminder" and b.memory.reminders()
    # 같은 인사도 표현이 바뀜
    g = {b.greeting() for _ in range(6)}
    assert len(g) >= 2


def test_assessment_disagrees_when_unsafe():
    b, hub = _brain("low_battery", 70)
    r = asyncio.run(b.ask("지금 1번 기체 계속 비행해도 돼?"))
    assert r.intent == "assess" and "권하지 않습니다" in r.text
    b2, _ = _brain("normal", 30)
    r2 = asyncio.run(b2.ask("지금 비행해도 될까?"))
    assert r2.intent == "assess" and "괜찮아 보여요" in r2.text


def test_situation_prediction_and_compare():
    from eve.situation import SituationTracker
    hub = TelemetryHub()
    sim = SimulatedSource(hub, "low_battery", 1, seed=1)
    tr = SituationTracker()
    base = time.time()
    for i in range(0, 40):
        sim.step(10 + i)
        for v in hub.vehicles.values():
            v.updated = base + i
        tr.record(hub.snapshot(), now=base + i)
    an = tr.analyze(hub.snapshot(), now=base + 39)
    a = an["vehicles"][1]
    assert 20 < a["drain_pct_min"] < 35 and "min_to_20" in a
    assert tr.compare(hub.snapshot()) is None


def test_control_still_refused_and_logged(tmp_path):
    hub = TelemetryHub()
    b = Brain(_fake_eve(hub, RuleEngine.from_file(RULES), None, tmp_path))
    r = asyncio.run(b.ask("1번 기체 착륙시켜"))
    assert r.engine == "guard"
    assert b.perms.audit()[0]["capability"] == "vehicle.command" and b.perms.audit()[0]["event"] == "denied"
    import pytest as _p
    with _p.raises(PermissionError):
        b.perms.set_policy("vehicle.command", "allow")


def test_llm_path_with_memory_and_tags(tmp_path):
    """가짜 OpenAI 호환 서버로 AI 경로 검증: 관련 기억이 프롬프트에 들어가고, [[기억:]]·[[알림:]] 태그가 처리됨"""
    from eve.llm.providers import OpenAICompatible
    seen = {}

    class Fake(OpenAICompatible):
        async def available(self):
            return True, "fake"

        async def chat(self, system, messages):
            if "JSON 배열" in system:
                return "[]"
            seen["system"], seen["messages"] = system, messages
            return "1번 기체는 괜찮아요. 원칙대로 30%에서 복귀하시죠. [[기억: 화성 시험은 목요일]] [[알림: 5분 | 배터리 확인]]"
    hub = TelemetryHub()
    sim = SimulatedSource(hub, "normal", 1, seed=1)
    sim.step(30)
    b = Brain(_fake_eve(hub, RuleEngine.from_file(RULES), sim, tmp_path), Fake({}))
    b.memory.add("fact", "배터리는 30% 남으면 복귀하는 게 우리 원칙", 0.9, "user")
    asyncio.run(b.refresh_llm())
    r = asyncio.run(b.ask("배터리 몇 퍼센트에서 복귀하기로 했지?"))
    assert r.engine.startswith("llm") and "[[" not in r.text
    assert "30% 남으면 복귀" in seen["system"] and "EVE" in seen["system"]
    assert any("화성 시험은 목요일" in m["text"] for m in b.memory.list())
    assert b.memory.reminders()
