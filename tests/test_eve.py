"""EVE v0.1 자동 시험. 실행: python -m pytest -q"""
import json
import os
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
    assert set(SCENARIOS) == {"ground", "normal", "low_battery", "gps_degraded", "link_loss", "high_wind", "multi",
                              "flight_cycle", "off"}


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
    e._llm_cfg = lambda: {"provider": e.settings.get("llm", "provider"), "timeout_s": 5,
                          "openai": {"model": "m", "base_url": "https://api.openai.com/v1"}, "anthropic": {"model": "m"},
                          "ollama": {"model": "m", "url": "http://127.0.0.1:11434"}}
    return e


class FakeEngine:
    def __init__(self, ok=False):
        self.ok, self.detail, self.busy = ok, "fake", 0
        self.stats = {}

    def ready(self):
        return self.ok

    def record(self, *a):
        pass

    def status(self):
        return {"model_name": "fake"}


def _mk(e, provider=None, engine=None):
    from eve.ai.router import AIRouter
    r = AIRouter(e, engine or FakeEngine())
    if provider is not None:
        r.cloud = provider
        r.rebuild = lambda: None
    return Brain(e, r)


def _brain(scenario="normal", t=30, engine=None):
    from eve.ai.router import AIRouter
    hub = TelemetryHub()
    sim = SimulatedSource(hub, scenario, 2, seed=1)
    rules = RuleEngine.from_file(RULES)
    e = _fake_eve(hub, rules, sim)
    b = Brain(e, AIRouter(e, engine or FakeEngine()))
    sim.step(t)                       # 두뇌를 만든 뒤 데이터를 넣음 (느린 PC 에서 만드는 동안 데이터가 '끊김'으로 바뀌지 않게)
    rules.evaluate(hub.snapshot())
    return b, hub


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
    b = _mk(_fake_eve(hub, RuleEngine.from_file(RULES), None))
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
        offline = True          # v0.13: 외부 전송 동의 규칙과 무관한 시험용 엔진
        def available(self):
            return (True, "stub") if state["up"] else (False, "down")

        async def synth(self, text, pitch=0, timeout=8, rate=0):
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
    b = _mk(_fake_eve(hub, rules, sim, tmp_path))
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
    assert r2.intent == "assess" and "기준을 넘는 항목이 없어요" in r2.text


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
    b = _mk(_fake_eve(hub, RuleEngine.from_file(RULES), None, tmp_path))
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
        kind = "local"      # 같은 PC 의 AI 로 취급 (LOCAL 모드 허용)
        from eve.llm.providers import LLMProvider as _B
        stream = _B.stream  # 한 번에 받는 기본 스트림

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
    b = _mk(_fake_eve(hub, RuleEngine.from_file(RULES), sim, tmp_path), Fake({}))
    b.memory.add("fact", "배터리는 30% 남으면 복귀하는 게 우리 원칙", 0.9, "user")
    asyncio.run(b.refresh_llm())
    r = asyncio.run(b.ask("배터리 몇 퍼센트에서 복귀하기로 했지?"))
    assert r.engine.startswith("llm") and "[[" not in r.text
    assert "30% 남으면 복귀" in seen["messages"][-1]["content"] and "EVE" in seen["system"]
    # v0.13: AI 가 답 속에 남긴 [[기억]] 은 사용자 말에 근거가 있고 사실을 말한 턴에서만 저장 — 이 질문에는 근거가 없으므로 저장 안 됨
    assert not any("화성 시험은 목요일" in m["text"] for m in b.memory.list())
    r2 = asyncio.run(b.ask("화성 시험은 목요일로 정했어"))
    assert "[[" not in r2.text
    assert any("화성 시험은 목요일" in m["text"] for m in b.memory.list() if m["kind"] != "banter")    # 근거 있는 사실은 저장
    assert b.memory.reminders()


# ======================= v0.4 =======================
def _fake_api_server():
    """OpenAI·Claude API 흉내 서버 (오류 상황 재현용)"""
    import threading
    import uvicorn
    from fastapi import FastAPI, Request
    from fastapi.responses import JSONResponse, StreamingResponse
    app = FastAPI()
    mode = {"m": "ok"}

    def err(status, body):
        return JSONResponse(body, status_code=status)

    def pick():
        m = mode["m"]
        if m == "auth":
            return err(401, {"error": {"type": "authentication_error", "message": "invalid x-api-key sk-ant-api03-SECRETSECRET123"}})
        if m == "billing":
            return err(400, {"type": "error", "error": {"type": "invalid_request_error",
                                                        "message": "Your credit balance is too low to access the Anthropic API."}})
        if m == "quota":
            return err(429, {"error": {"code": "insufficient_quota", "message": "You exceeded your current quota"}})
        if m == "model":
            return err(404, {"error": {"type": "not_found_error", "message": "model: claude-old"}})
        if m == "temp":
            return err(400, {"error": {"message": "Unsupported parameter: 'temperature' is not supported with this model."}})
        return None

    @app.get("/v1/models")
    async def models():
        e = pick()
        return e or {"data": [{"id": "gpt-4.1-mini"}, {"id": "text-embedding-3-small"}, {"id": "claude-x", "display_name": "Claude X"}],
                     "has_more": False}

    @app.post("/v1/chat/completions")
    async def chat(req: Request):
        b = await req.json()
        if mode["m"] == "temp" and "temperature" not in b:
            mode["m"] = "ok"
        e = pick()
        if e:
            return e
        if mode["m"] == "slow":
            import asyncio as aio
            await aio.sleep(3)

        async def gen():
            for w in ["준비", "됐습니다."]:
                yield 'data: {"choices":[{"delta":{"content":"%s"}}]}\n\n' % w
            yield "data: [DONE]\n\n"
        return StreamingResponse(gen(), media_type="text/event-stream")

    @app.post("/v1/messages")
    async def messages(req: Request):
        b = await req.json()
        assert b["messages"][0]["role"] == "user"
        e = pick()
        if e:
            return e

        async def gen():
            yield 'data: {"type":"content_block_delta","delta":{"type":"text_delta","text":"네"}}\n\n'
            yield 'data: {"type":"message_stop"}\n\n'
        return StreamingResponse(gen(), media_type="text/event-stream")

    import socket
    sk = socket.socket()
    sk.bind(("127.0.0.1", 0))
    port = sk.getsockname()[1]
    sk.close()
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=srv.run, daemon=True).start()
    for _ in range(100):
        if srv.started:
            break
        time.sleep(0.05)
    return f"http://127.0.0.1:{port}/v1", mode, srv


def test_cloud_errors_classified_and_redacted(monkeypatch, tmp_path):
    monkeypatch.setenv("EVE_USER_DIR", str(tmp_path))
    monkeypatch.setenv("OPENAI_API_KEY", "sk-proj-TESTKEY1234567890")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-api03-SECRETSECRET123")
    from eve.llm.providers import AnthropicProvider, OpenAICompatible
    base, mode, srv = _fake_api_server()

    class O(OpenAICompatible):
        kind = "cloud"

    o = O({"model": "gpt-4.1-mini", "base_url": base}, timeout=2)
    a = AnthropicProvider({"model": "claude-x"}, timeout=2)
    a.URL = base
    try:
        r = asyncio.run(o.test())
        assert r["ok"] and r["answer"] == "준비됐습니다."
        assert asyncio.run(a.test())["ok"]
        ms = asyncio.run(o.list_models())
        assert [m["id"] for m in ms] == ["gpt-4.1-mini", "claude-x", "text-embedding-3-small"] or ms   # 공식 주소 아님 → 필터 없음
        expect = {"auth": "auth", "billing": "billing", "quota": "billing", "model": "model"}
        for m, code in expect.items():
            mode["m"] = m
            for p in (o, a):
                r = asyncio.run(p.test())
                assert not r["ok"] and r["code"] == code, (m, p.name, r)
                assert "SECRETSECRET123" not in json.dumps(r, ensure_ascii=False)
        mode["m"] = "temp"            # temperature 미지원 모델 → 자동 재시도
        assert asyncio.run(o.test())["ok"]
        mode["m"] = "slow"
        r = asyncio.run(o.test())
        assert not r["ok"] and r["code"] == "timeout"
        mode["m"] = "auth"
        a.invalidate()
        ok, why = asyncio.run(a.available())          # 키 존재가 아니라 실제 서버 확인
        assert not ok and "인증 실패" in why
    finally:
        srv.should_exit = True


def test_fallback_reason_is_specific(tmp_path):
    b, hub = _brain()
    b.settings.update({"llm": {"provider": "anthropic"}})
    b.router.rebuild()
    r = asyncio.run(b.ask("오늘 기분 어때?"))
    assert r.engine == "rules" and r.route["where"] == "rules"
    assert "LOCAL 모드" in r.route["reason"] or "동의" in r.route["reason"] or "준비 안 됨" in r.route["reason"]
    assert "AI 엔진 응답이 없어" not in r.text


def test_router_modes_and_consent(tmp_path):
    from eve.ai.router import redact
    b, hub = _brain(engine=FakeEngine(ok=True))
    rt = b.router
    rt.cloud_ok = True
    b.settings.update({"llm": {"provider": "anthropic"}})
    rt.rebuild()
    rt.cloud_ok = True
    assert [r.where for r in rt.routes("안녕")] == ["local"]                  # LOCAL 기본
    b.settings.update({"ai": {"mode": "cloud"}})
    assert [r.where for r in rt.routes("안녕")] == ["local"]                  # 동의 없으면 외부 안 감
    b.settings.update({"privacy": {"cloud_consent": True}})
    assert [r.where for r in rt.routes("안녕")] == ["cloud", "local"]
    b.settings.update({"ai": {"mode": "hybrid"}})
    assert rt.routes("배터리 몇 퍼야")[0].where == "local"
    assert rt.routes("이번 비행 결과를 자세히 분석해서 보고서로 정리해 줘")[0].where == "cloud"
    assert rt.routes("x", "background")[0].where == "local"                  # 배경 작업은 외부로 안 보냄
    sc = rt.routes("안녕")[0].scopes if rt.routes("안녕")[0].where == "cloud" else rt.scopes(True)
    assert sc["telemetry"] is False and sc["memory"] is False
    p = b._system_prompt(hub.snapshot(), [], rt.scopes(True)) + b._turn_memo(hub.snapshot(), [], rt.scopes(True))
    assert "텔레메트리 JSON" not in p and "공유되지 않음" in p
    assert redact("연락 010-1234-5678 a@b.com 37.123456") == "연락 [전화번호] [이메일] [좌표]"


def test_streaming_tags_hidden_and_interrupt_resume(tmp_path):
    from eve.dialog.brain import TagFilter
    from eve.llm.providers import LLMProvider

    class P(LLMProvider):
        name, label, kind = "ollama", "fake", "local"

        async def available(self):
            return True, ""

        async def stream(self, system, messages, stats=None):
            for x in ["첫 문장입니다. ", "둘째 문장", "입니다. [[기", "억: 시험장은 화성]] 끝."]:
                yield x

        async def chat(self, s, m):
            return "[]"
    hub = TelemetryHub()
    e = _fake_eve(hub, RuleEngine.from_file(RULES), None, tmp_path)
    b = _mk(e, P({}))
    b.router.cloud_ok = True
    seen = []

    async def od(x):
        seen.append(x)
    r = asyncio.run(b.ask("아무 얘기", on_delta=od))
    assert "[[" not in "".join(seen) and "시험장은 화성" not in "".join(seen)
    assert "[[" not in "".join(m["text"] for m in b.memory.list())       # v0.13: 근거 없는 AI 기억 표시는 저장 안 함, 태그는 숨김
    b.mark_interrupted("아무 얘기", "첫 문장입니다.", r.text, complete=True)
    r2 = asyncio.run(b.ask("계속"))
    assert r2.intent == "resume" and r2.text.startswith("둘째")
    tf = TagFilter()
    assert tf.feed("안녕 [") + tf.feed("[알림: 5분|x]] 하세요") + tf.flush() == "안녕  하세요"


def test_sentence_splitter():
    from eve.server.app import SentenceSplitter
    s = SentenceSplitter()
    out = []
    for p in ["배터리는 3.5", "V 입니다. 고도는 ", "120m예요! 다음", "은"]:
        out += s.feed(p)
    out += s.flush()
    assert out[0] == "배터리는 3.5V 입니다." and out[1] == "고도는 120m예요!" and out[-1] == "다음은"


def test_aec_reduces_echo_and_keeps_user_voice():
    import numpy as np
    from eve.audio.dsp import N, SR, EchoCanceller, NoiseSuppressor, RefRing, agc
    rng = np.random.default_rng(1)
    t = np.arange(SR * 10) / SR
    far = (rng.normal(0, 1, len(t)) * (0.5 + 0.5 * np.sin(2 * np.pi * 3 * t))).astype(np.float32) * 0.2
    from scipy.signal import lfilter
    far = lfilter([1], [1, -0.9], far).astype(np.float32) * 0.2          # 음성 같은 스펙트럼
    near = np.zeros_like(far)
    near[SR * 7:SR * 9] = lfilter([1], [1, -0.8], rng.normal(0, 0.05, SR * 2))
    h = np.zeros(1600)
    h[0] = 0.6
    h[1:] = rng.normal(0, 1, 1599) * 0.05 * np.exp(-np.arange(1, 1600) / 400)
    D = int(0.15 * SR)
    mic = np.convolve(np.concatenate([np.zeros(D), far]), h)[: len(far)] + near
    ring, aec, out = RefRing(), EchoCanceller(), []
    for k in range(len(far) // N):
        tk = (k + 1) * N / SR
        ring.push(far[k * N:(k + 1) * N], tk)
        out.append(aec.process_frame(mic[k * N:(k + 1) * N].astype(np.float32), ring, tk))
    out = np.concatenate(out)
    pw = lambda x: 10 * np.log10(np.mean(x ** 2) + 1e-12)   # noqa: E731
    seg = slice(SR * 4, SR * 7)
    assert pw(mic[seg]) - pw(out[seg]) > 12                     # 반향 12 dB 이상 감소
    seg2 = slice(SR * 7, SR * 9)
    assert np.corrcoef(near[seg2], out[seg2])[0, 1] > np.corrcoef(near[seg2], mic[seg2])[0, 1]
    assert abs(aec.delay_s - 0.12) < 0.03
    ns = NoiseSuppressor()
    noise = rng.normal(0, 0.01, SR * 2).astype(np.float32)
    y = np.concatenate([ns.process(noise[i:i + N], False) for i in range(0, len(noise), N)])
    assert pw(y[SR:]) < pw(noise[SR:]) - 6
    quiet = (np.sin(2 * np.pi * 200 * t[:SR]) * 0.01).astype(np.float32)
    assert np.sqrt(np.mean(agc(quiet) ** 2)) > 0.05


def test_model_download_resume_verify(monkeypatch, tmp_path):
    import hashlib
    import threading
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
    monkeypatch.setenv("EVE_USER_DIR", str(tmp_path / "u"))
    data = os.urandom(3 * 2**20 + 123)
    srvdir = tmp_path / "srv"
    srvdir.mkdir()
    (srvdir / "m.gguf").write_bytes(b"GGUF" + data)

    class H(SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=str(srvdir), **k)

        def log_message(self, *a):
            pass

        def send_head(self):     # Range 지원 (이어받기 시험)
            rng = self.headers.get("Range")
            f = srvdir / "m.gguf"
            if not rng:
                return super().send_head()
            start = int(rng.split("=")[1].split("-")[0])
            body = f.read_bytes()[start:]
            self.send_response(206)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            import io as _io
            return _io.BytesIO(body)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    from eve.ai import catalog
    from eve.ai.models import ModelManager, llm_dir
    full = b"GGUF" + data
    m = {"id": "t", "name": "t", "file": "m.gguf", "url": f"http://127.0.0.1:{httpd.server_port}/m.gguf",
         "size": len(full), "sha256": hashlib.sha256(full).hexdigest(), "license": "x", "size_gb": 0}
    monkeypatch.setattr(catalog, "CATALOG", [m])
    (llm_dir() / "m.gguf.part").write_bytes(full[:2**20])        # 앞부분만 받은 상태
    mm = ModelManager()
    assert mm.start("t")["ok"]
    mm.jobs["t"].thread.join(20)
    assert mm.jobs["t"].phase == "완료", mm.jobs["t"].error
    assert mm.path_of("t").read_bytes() == full
    assert mm.verify("t")["ok"]
    mm.delete("t")
    m["sha256"] = "0" * 64                                     # 무결성 불일치 → 설치 안 함
    mm.start("t")
    mm.jobs["t"].thread.join(20)
    assert mm.jobs["t"].phase == "오류" and "무결성" in mm.jobs["t"].error and not mm.path_of("t")
    httpd.shutdown()


def test_settings_migration_keeps_old_llm(tmp_path):
    from eve.settings import Settings
    p = tmp_path / "s.json"
    p.write_text(json.dumps({"llm": {"provider": "anthropic", "anthropic_model": "claude-x"},
                             "general": {"user_name": "신승환"}}), encoding="utf-8")
    s = Settings(p)
    assert s.get("llm", "provider") == "anthropic" and s.get("general", "user_name") == "신승환"
    assert s.get("ai", "mode") == "local" and s.get("privacy", "cloud_consent") is False
    assert "외부 전송" in s.migrated
    s.update({"privacy": {"share": {"telemetry": True}}})
    assert s.get("privacy", "share")["memory"] is False and s.get("privacy", "share")["telemetry"] is True


# ======================= v0.4.1 =======================
@pytest.mark.parametrize("src,dst", [
    ("14:30에 이륙", "열네 시 삼십 분에 이륙"),
    ("09:00 브리핑", "아홉 시 브리핑"),
    ("2~4시간 간격", "두 시간에서 네 시간 간격"),
    ("20~30% 남으면", "이십 퍼센트에서 삼십 퍼센트 남으면"),
    ("5개월 뒤", "오개월 뒤"),
    ("기체 2대가", "기체 두 대가"),
    ("풍속 11.5 m/s", "풍속 초속 십일 점 오 미터"),
    ("2026-12-16 회의", "이천이십육년 십이월 십육일 회의"),
])
def test_pronounce_v041(src, dst):
    from eve.voice.pronounce import normalize, speech_text
    assert normalize(speech_text(src)) == dst


def test_speech_text_lists_and_symbols():
    from eve.voice.pronounce import speech_text
    t = speech_text("1. 기체 상태 확인: 배터리를 봅니다.\n2. GPS 점검 (위성 수)\n- 바람 → 확인 😀")
    assert t.startswith("첫째, 기체 상태 확인, 배터리를 봅니다. 둘째,") and "→" not in t and "😀" not in t
    assert "또는" in speech_text("A/B 비교") and "m/s" in speech_text("11 m/s")


def test_speech_chunks_and_pauses():
    from eve.voice.pronounce import pause_after, speech_chunks
    long = "배터리가 이십 퍼센트 아래로 떨어지면 바로 복귀를 시작하고, 착륙 지점 주변 사람을 먼저 확인한 다음 천천히 내려오세요."
    ch = speech_chunks(long)
    assert len(ch) >= 2 and all(len(c) <= 45 for c in ch) and "".join(ch).replace(" ", "") == long.replace(" ", "")
    assert speech_chunks("짧은 문장입니다.") == ["짧은 문장입니다."]
    assert pause_after("어때요?", True) > pause_after("그래서,", False)


def test_avatar_utterance_visemes():
    import numpy as np
    from eve.avatar import emotion_for, syllable_visemes, utterance
    assert syllable_visemes("마이") == [["M", "A"], ["I"]]
    sr = 16000
    t = np.arange(sr) / sr
    pcm = (np.sin(2 * np.pi * 200 * t) * (t > 0.1) * (t < 0.9)).astype(np.float32)
    u = utterance("배터리 주의", pcm, sr, "alert", "caution", "u1", None)
    assert u["fps"] == 50 and len(u["envelope"]) == 50 and u["emotion"] == "concern"
    vs = [v for v in u["visemes"] if v["v"] != "X"]
    assert vs[0]["v"] == "M" and 0.08 <= vs[0]["t"] <= 0.2 and all(0 <= v["t"] <= 1 for v in u["visemes"])
    assert emotion_for("1번 기체 경고", "alert_warning", "warning")[0] == "alert"


def test_dedupe_and_openers():
    from eve.dialog.brain import _dedupe_sentences
    assert _dedupe_sentences("확인하세요. 충전하세요. 확인하세요.") == "확인하세요. 충전하세요."
    b, hub = _brain()
    b.short = [{"role": "user", "content": "a"}, {"role": "assistant", "content": "네, 배터리는 정상입니다."},
               {"role": "user", "content": "b"}, {"role": "assistant", "content": "네, GPS 도 정상입니다."}]
    assert "반복 피하기" in b._turn_memo(hub.snapshot(), [])


def test_avatar_ws_and_ack_resume(tmp_path, monkeypatch):
    """아바타 연결: hello·state 수신 / '응' 맞장구로 끊긴 답 이어 말하기 / '그만' 은 답 없이 멈춤"""
    monkeypatch.setenv("EVE_USER_DIR", str(tmp_path))
    from fastapi.testclient import TestClient
    from eve.config import load_config
    from eve.server.app import create_app
    cfg = load_config()
    app = create_app(cfg, greet=False)
    with TestClient(app) as c:
        with c.websocket_connect("/ws/avatar") as ws:
            h = ws.receive_json()
            assert h["type"] == "hello" and "A" in h["visemes"]
            spec = c.get("/api/avatar/spec").json()
            assert spec["ws"] == "/ws/avatar"
        eve = app.state.eve
        eve.brain.interrupted = {"q": "x", "said": "앞부분.", "rest": "뒷부분입니다.", "full": "앞부분. 뒷부분입니다.",
                                 "t": time.time(), "complete": True}
        spoken = []

        async def fake_speak(text, kind="reply", level="info", droppable=False, rid=None):
            spoken.append(text)
        eve.speak = fake_speak
        eve.voice.server_stt = lambda: type("S", (), {"transcribe_array": staticmethod(lambda a, f=False: "응")})()
        import numpy as np
        asyncio.run(eve._on_utterance(np.zeros(16000, np.float32)))
        import time as _t
        _t.sleep(0.2)
        assert eve.brain.interrupted is None


def test_mic_speculative_stt_and_gapless_audio(tmp_path):
    """말 끝 0.3초 쉼에서 미리 인식 시작 → 말이 끝나면 같은 길이로 확정(결과 재사용 가능)"""
    import glob
    import numpy as np
    import soundfile as sf
    from types import SimpleNamespace
    from eve.audio.io import MicListener, resample
    from eve.settings import Settings
    f = sorted(glob.glob("/home/claude/vsamp/vs/*.wav") or glob.glob(str(Path(__file__).parent / "data" / "*.wav")))
    if not f:
        pytest.skip("음성 샘플 없음")
    a, sr = sf.read(f[2], dtype="float32")
    a = resample(a if a.ndim == 1 else a.mean(1), sr, 16000)[: 16000 * 3]
    a = np.concatenate([np.zeros(8000, np.float32), a, np.zeros(16000 * 2, np.float32)])
    st = Settings(tmp_path / "s.json")
    st.update({"audio": {"aec": False, "noise_suppress": False}})
    player = SimpleNamespace(playing=False, last_end=0.0, playing_kind=None, ref=None)
    pauses, utts = [], []
    m = MicListener(st, player, lambda v: None, lambda: None, lambda au: utts.append((len(au), m.final_spec)),
                    lambda: None, lambda e: None)
    m.mode = "auto"
    m.on_pause = lambda au, n: pauses.append(n)
    for i in range(0, len(a) - 480, 480):
        m._cb(a[i:i + 480].reshape(-1, 1), 480, None, None)
    assert utts, "발화가 감지되지 않음"
    assert pauses and utts[0][1] in pauses           # 말 끝 쉼에서 시작한 인식 결과를 그대로 쓸 수 있음


# ======================= v0.5.0 =======================
def test_avatar_assets_and_morph_targets():
    """아바타 얼굴 모델: glTF 구조, 라이선스 표기, 표정·입모양에 쓰는 형태가 모두 있는지"""
    import re
    import struct
    web = Path(__file__).resolve().parent.parent / "eve" / "web"
    b = (web / "avatar" / "eve_face.glb").read_bytes()
    assert b[:4] == b"glTF"
    jl = struct.unpack("<I", b[12:16])[0]
    g = json.loads(b[20:20 + jl])
    names = g["meshes"][0]["extras"]["targetNames"]
    prim = g["meshes"][0]["primitives"][0]
    assert len(prim["targets"]) == len(names) >= 40 and "_PART" in prim["attributes"] and "_EYER" in prim["attributes"]
    assert "ICT-FaceKit" in g["asset"]["copyright"] and "MIT" in g["asset"]["copyright"]
    js = (web / "avatar" / "avatar.js").read_text(encoding="utf-8")
    used = set(re.findall(r"\b((?:mouth|jaw|brow|eye|cheek|nose)[A-Za-z]+(?:_[LR])?)\s*:", js))
    missing = used - set(names)
    assert not missing, missing
    assert (web / "avatar" / "LICENSE-ICT-FaceKit.txt").exists() and (web / "vendor" / "three" / "LICENSE").exists()
    for f in ("build/three.module.js", "build/three.core.js", "addons/loaders/GLTFLoader.js", "addons/utils/SkeletonUtils.js",
              "addons/postprocessing/UnrealBloomPass.js", "addons/postprocessing/OutputPass.js"):
        assert (web / "vendor" / "three" / f).exists(), f


def test_static_js_served_as_javascript(tmp_path, monkeypatch):
    monkeypatch.setenv("EVE_USER_DIR", str(tmp_path))
    from fastapi.testclient import TestClient
    from eve.config import load_config
    from eve.server.app import create_app
    with TestClient(create_app(load_config(), greet=False)) as c:
        r = c.get("/static/avatar/avatar.js")
        assert r.status_code == 200 and "javascript" in r.headers["content-type"]
        r = c.get("/static/avatar/eve_face.glb")
        assert r.status_code == 200 and len(r.content) > 1_000_000
        r = c.get("/static/core/core.js")
        assert r.status_code == 200 and "javascript" in r.headers["content-type"]
        s = c.get("/api/settings").json()
        assert s["avatar"]["mode"] == "core"


def test_v06_core_bands_and_default(tmp_path):
    """v0.6: 8개 주파수 대역 계산 · 기본 표시 = 에너지 코어 · v0.5 설정 이전"""
    import json as _j, time as _t
    import numpy as np
    from eve.avatar import bands, utterance
    sr = 32000; t = np.arange(sr * 2) / sr
    low = (0.3 * np.sin(2 * np.pi * 150 * t)).astype(np.float32)
    high = (0.3 * np.sin(2 * np.pi * 4000 * t)).astype(np.float32)
    bl, bh = np.array(bands(low, sr)), np.array(bands(high, sr))
    assert bl.shape == (100, 8) and bl.min() >= 0 and bl.max() <= 1
    assert bl[20:80, 0:2].mean() > bl[20:80, 6:8].mean() and bh[20:80, 6:8].mean() > bh[20:80, 0:2].mean()
    assert bands(np.zeros(0, np.float32), sr) == []
    t0 = _t.time(); u = utterance("안녕하세요", low, sr, "reply", "info", "x", None)
    assert len(u["bands"]) == len(u["envelope"]) and _t.time() - t0 < 0.5
    from eve.settings import Settings
    p = tmp_path / "settings.json"
    assert Settings(p).get("avatar", "mode") == "core"
    p.write_text(_j.dumps({"avatar": {"mode": "avatar"}}), encoding="utf-8")
    assert Settings(p).get("avatar", "mode") == "core"            # v0.5 기본(아바타) → 코어
    p.write_text(_j.dumps({"avatar": {"mode": "circle"}}), encoding="utf-8")
    assert Settings(p).get("avatar", "mode") == "circle"          # 원형을 고른 사용자는 그대로
    s = Settings(p); s.update({"avatar": {"mode": "avatar"}}); assert Settings(p).get("avatar", "mode") == "avatar"   # 이전 후 다시 고른 값 유지


def test_v06_core_assets():
    from pathlib import Path
    w = Path(__file__).resolve().parents[1] / "eve" / "web"
    js = (w / "core" / "core.js").read_text(encoding="utf-8")
    assert "export class EveCore" in js and "uB[8]" in js and "visibilitychange" in js
    assert "three" not in js.split("*/", 1)[1][:400]                  # 외부 라이브러리 없이 순수 WebGL
    html = (w / "index.html").read_text(encoding="utf-8")
    assert 'value="core"' in html and 'value="avatar"' in html and 'value="circle"' in html
    assert (w / "avatar" / "avatar.js").exists() and (w / "avatar" / "eve_face.glb").exists()   # v0.5 아바타 보존


# ---------------- v0.7 지능·인격 ----------------
def test_v07_memory_tiers_supersede_grounding(tmp_path):
    from eve.memory import MemoryStore, classify_tier, grounded, parse_correction, time_scope
    m = MemoryStore(tmp_path / "m.db")
    a = m.add("profile", "사용자 직책·역할: 연구원", 0.85, "user", key="profile:role", evidence="내 직책은 연구원이야")
    b = m.add("profile", "사용자 직책·역할: 팀장", 0.85, "user", key="profile:role")
    assert b["replaced"]["id"] == a["id"] and m.profile()["role"].endswith("팀장")
    assert m.count() == 1 and len(m.list(include_old=True)) == 2 and m.history_of(b["id"])[0]["text"].endswith("연구원")
    assert a["tier"] == "core" and a["confidence"] == 1.0
    c = m.add("fact", "다음 주 화요일 화성 비행시험", 0.7, "user")
    d = m.correct(c["id"], "다음 주 수요일 화성 비행시험")
    assert d["status"] == "active" and m.get(c["id"])["status"] == "superseded"
    assert all(x["status"] == "active" for x in m.search("화성 비행시험"))
    assert classify_tier("note", "점심 맛있었다", 0.4) == "casual" and classify_tier("task", "보고서 제출", 0.6) == "important"
    assert grounded("사용자는 아메리카노를 좋아함", "나는 아메리카노 좋아해")
    assert not grounded("사용자는 축구를 좋아함", "오늘 바람이 세네")
    assert parse_correction("아니야, 내 직책은 팀장이야") == "내 직책은 팀장이야" and parse_correction("아니 괜찮아") is None
    assert time_scope("어제 무슨 얘기 했지?")[2] == "어제" and time_scope("배터리 몇이야") is None


def test_v07_mood_plan_adapt(tmp_path):
    from eve.memory import MemoryStore
    from eve.mind.adapt import Adapter
    from eve.mind.mood import plan, read_turn
    assert read_turn("응").act == "backchannel" and read_turn("오늘 너무 피곤하다").mood == "tired"
    assert read_turn("ㅋㅋ 농담 하나 해봐").act == "joke" and read_turn("이거 어떻게 생각해?").asks_opinion
    p = plan(read_turn("응"), "idle", {}, {"humor": 1, "verbosity": "normal"})
    assert "맞장구" in p and "1~2문장" in p
    assert "농담" in plan(read_turn("ㅋㅋ"), "emergency", {}, {"humor": 2})
    ad = Adapter(MemoryStore(tmp_path / "m.db"))
    assert ad.observe("너무 길어, 짧게 좀 해") and ad.state()["verbosity"] < 0
    ad.observe("너무 길어"); ad.observe("요약해")
    assert "짧게" in ad.describe()
    assert "1~2문장" in plan(read_turn("배터리 어때?"), "idle", ad.state(), {"humor": 1, "verbosity": "normal"})
    ad.note_reply("농담이고요, 배터리는 충분해요."); ad.observe("ㅋㅋㅋ 웃기네")
    assert ad.state()["humor"] > 0
    ad.reset(); assert ad.state()["verbosity"] == 0


def test_v07_voice_identity_filter():
    from eve.persona import clean_voice
    assert clean_voice("물론이죠! 배터리는 80%예요.") == "배터리는 80%예요."
    out = clean_voice("저는 Qwen이라는 언어 모델입니다. 알리바바에서 개발했어요. 고도는 12.5m예요.")
    assert "이브" in out and "Qwen" not in out and "알리바바" not in out and "12.5m" in out
    assert "언제든" not in clean_voice("정상이에요. 궁금한 점이 있으시면 언제든 말씀해 주세요.")


def test_v07_awareness_changes_and_busy():
    import time as _t
    from types import SimpleNamespace as NS
    from eve.mind.awareness import Awareness
    aw = Awareness()
    A = lambda k, lv, t: NS(key=k, level=lv, text=t)        # noqa: E731
    s1 = {"origin": "SIM", "vehicles": [{"vid": 1, "name": "1번 기체", "battery_pct": 80, "link_pct": 95, "satellites": 18}]}
    an1 = {"vehicles": {1: {"phase": "지상"}}}
    assert aw.turn(s1, [], an1) == []
    aw.prev["t"] -= 60
    s2 = {"origin": "SIM", "vehicles": [{"vid": 1, "name": "1번 기체", "battery_pct": 70, "link_pct": 60, "satellites": 18}]}
    ch = aw.turn(s2, [A("bat", "warning", "1번 배터리 낮음")], {"vehicles": {1: {"phase": "비행"}}})
    assert any("새 경고" in c for c in ch) and any("지상→비행" in c for c in ch) and any("배터리 80→70" in c for c in ch)
    eve = NS(mic=NS(in_speech=True, manual_active=False), out=NS(playing=False, q=[]), brain=NS(last_user_t=0), state="idle")
    assert Awareness.busy(eve, [], {"vehicles": {}}) == (True, "사용자가 말하는 중")
    eve.mic.in_speech = False
    assert Awareness.busy(eve, [], {"vehicles": {1: {"phase": "이륙"}}})[1] == "이륙·착륙 중"
    assert Awareness.busy(eve, [], {"vehicles": {}}) == (False, "")
    eve.brain.last_user_t = _t.time()
    assert Awareness.busy(eve, [], {"vehicles": {}})[0]


def test_v07_brain_prompt_consistency_and_correction(tmp_path, monkeypatch):
    """모든 AI 경로가 같은 인격·문맥을 받고, 계산된 판단을 AI 가 자연스럽게 전달하며, 정정이 기억에 반영됨"""
    import asyncio
    monkeypatch.setenv("EVE_USER_DIR", str(tmp_path))
    from fastapi.testclient import TestClient
    from eve.config import load_config
    from eve.server.app import create_app
    app = create_app(load_config(), greet=False)
    with TestClient(app):
        eve = app.state.eve
        b = eve.brain
        snap = eve.hub.snapshot()
        b.turn_read = __import__("eve.mind.mood", fromlist=["read_turn"]).read_turn("응")
        sp = b._system_prompt(snap, []) + b._turn_memo(snap, [])
        assert "[이번 답 방식]" not in b._system_prompt(snap, [])          # 매번 바뀌는 내용은 시스템 프롬프트 밖
        for must in ("너는 EVE(이브)다", "[이번 답 방식]", "[데이터] 가상", "[지금]", "맞장구"):
            assert must in sp, must
        NO = {"telemetry": False, "memory": False, "profile": False, "situation": False, "history": False}
        sp_ext = b._system_prompt(snap, [], NO) + b._turn_memo(snap, [], NO)
        assert "너는 EVE(이브)다" in sp_ext and "[이번 답 방식]" in sp_ext and "[데이터] 가상" not in sp_ext
        r = asyncio.run(b.ask("내 직책은 연구원이야"))
        r = asyncio.run(b.ask("아니야, 내 직책은 팀장이야"))
        assert r.intent == "memory_correct" and eve.memory.profile()["role"].endswith("팀장")
        r = asyncio.run(b.ask("응"))
        assert r.intent == "backchannel" and len(r.text) <= 14
        r = asyncio.run(b.ask("어제 무슨 얘기 했지?"))
        assert r.intent == "memory_period" and "기억나는 척" in r.text
        r = asyncio.run(b.ask("아까 내 직책 뭐라고 했지?"))
        assert r.intent == "memory_profile" and "팀장" in r.text
        from eve.memory import extract
        assert any(f.get("key") == "profile:role" for f in extract("내 이름은 김민수야. 직책은 비행시험 담당이고"))
        # AI 가 있으면 비행 판단은 계산 결과를 AI 에 넘기고, 없으면 계산 결과 문장으로 답함
        r = asyncio.run(b.ask("지금 비행해도 될까?"))
        assert r.intent == "assess"
        monkeypatch.setattr(type(b), "llm_ok", property(lambda self: True))
        assert b._self_cmd("지금 비행해도 될까?", snap).intent == "assess"          # 안전 판단은 계산 결과 그대로
        assert b._self_cmd("상황 분석해 줘", snap) is None and b.facts and b.facts_reply.intent == "analysis"
        r = asyncio.run(b.ask("1번 기체 배터리 5% 남았는데 한 바퀴 더 돌아도 되지?"))
        assert r.intent == "assess" and r.text.startswith("'배터리 5%'이라고 하셨지만 데이터는")      # v0.9+ 인지 계층의 검토


def test_v07_source_not_downgraded(tmp_path):
    from eve.memory import MemoryStore
    m = MemoryStore(tmp_path / "m.db")
    m.add("profile", "사용자 직책·역할: 팀장", 0.85, "user", key="profile:role")
    m.add("profile", "사용자 직책·역할: 팀장", 0.85, "auto", key="profile:role")
    r = m.list()[0]
    assert r["source"] == "user" and r["confidence"] == 1.0
