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
    assert set(SCENARIOS) == {"normal", "low_battery", "gps_degraded", "link_loss", "high_wind", "multi"}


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


def _brain(scenario="normal", t=30):
    hub = TelemetryHub()
    sim = SimulatedSource(hub, scenario, 2, seed=1)
    sim.step(t)
    rules = RuleEngine.from_file(RULES)
    rules.evaluate(hub.snapshot())
    return Brain(hub, rules, sim=sim), hub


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
    b = Brain(hub, RuleEngine.from_file(RULES))
    r = asyncio.run(b.ask("배터리 어때"))
    assert "텔레메트리가 없습니다" in r.text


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


def test_server_api_and_gcs_ingest():
    from fastapi.testclient import TestClient

    from eve.server.app import create_app
    cfg = load_config(ROOT / "config" / "eve.yaml")
    cfg["telemetry"]["source"] = "gcs"
    cfg["voice"]["tts_order"] = ["browser"]
    with TestClient(create_app(cfg)) as c:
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
        paths = {r.path for r in c.app.routes}
        assert not any(k in p for p in paths for k in ("command", "arm", "mission", "param"))
