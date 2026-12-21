"""v0.18.1 가볍게·클라우드 두뇌(Claude) — 실제 Claude API 호출은 이 환경에서 못 함(가짜 서버로 확인)"""
import asyncio
import json

import httpx


class S(dict):
    def get(self, sec, key=None):
        d = dict.get(self, sec)
        return d if key is None else (d or {}).get(key)


def test_perf_light_default_and_popen():
    from eve import perf
    assert perf.mode(S()) == "light" and perf.light(S({"perf": {"mode": "light"}}))
    assert not perf.light(S({"perf": {"mode": "full"}}))
    kw = perf.merge_popen({"creationflags": 0}, S())
    assert kw.get("creationflags", 0) & perf.BELOW_NORMAL or "preexec_fn" in kw
    assert perf.merge_popen({}, S({"perf": {"mode": "full"}})) == {}


def test_engine_cloud_brain_uses_small_cpu_model(tmp_path):
    from eve.ai.engine import LocalEngine

    class M:
        def path_of(self, mid):
            return None
        def installed(self):
            return ["gemma4-e4b-q4km"]
    e = LocalEngine(S({"ai": {"mode": "cloud", "cloud_fallback": "small", "local_model": "gemma4-e4b-q4km"}}), M())
    c = e.cfg
    assert c["local_model"] == "qwen3-1.7b-q4km" and c["accel"] == "cpu" and c["gpu_layers"] == 0
    mid, p = e._model_path()
    assert p is None                       # 대기 모델이 없으면 큰 모델(E4B)을 대신 띄우지 않음
    e2 = LocalEngine(S({"ai": {"mode": "local", "local_model": "gemma4-e4b-q4km"}}), M())
    assert e2.cfg["local_model"] == "gemma4-e4b-q4km"


def test_rvc_threads_light():
    from eve.voice.rvc_client import rvc_threads
    import os
    n = os.cpu_count() or 2
    assert rvc_threads(S({"ai": {"local_enabled": False}, "perf": {"mode": "light"}}), False) <= max(2, round(n * 0.6))
    assert rvc_threads(S({"ai": {"local_enabled": False}, "perf": {"mode": "full"}}), False) == n


def test_anthropic_retries_without_temperature(monkeypatch):
    from eve.llm import providers as P
    seen = []

    def handler(req: httpx.Request):
        body = json.loads(req.content)
        seen.append(body)
        if "temperature" in body:
            return httpx.Response(400, json={"type": "error", "error": {"type": "invalid_request_error",
                                                                          "message": "temperature is not supported for this model"}})
        sse = ('event: content_block_delta\ndata: {"type":"content_block_delta","delta":{"type":"text_delta","text":"네, 준비됐어요."}}\n\n'
               'event: message_stop\ndata: {"type":"message_stop"}\n\n')
        return httpx.Response(200, text=sse, headers={"content-type": "text/event-stream"})

    prov = P.AnthropicProvider({"model": "claude-sonnet-5-5"}, timeout=10)
    monkeypatch.setattr(prov, "_key", lambda: "sk-ant-test")
    tr = httpx.MockTransport(handler)
    monkeypatch.setattr(prov, "_conn", lambda: httpx.AsyncClient(transport=tr))

    async def run():
        out = []
        async for p in prov.stream("sys", [{"role": "user", "content": "준비됐어?"}], {}):
            out.append(p)
        return "".join(out)
    assert asyncio.run(run()) == "네, 준비됐어요."
    assert "temperature" in seen[0] and "temperature" not in seen[-1]
    assert seen[-1]["model"] == "claude-sonnet-5-5"


def test_preset_does_not_grant_consent(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from tests.test_v010 import _app
    from eve.ai.models import ModelManager
    monkeypatch.setattr(ModelManager, "start", lambda self, mid: {"ok": True, "started": mid})   # 내려받기는 흉내만
    app = _app(tmp_path, monkeypatch)
    with TestClient(app) as c:
        r = c.post("/api/ai/preset/cloud_claude", json={}).json()
        assert r["ok"] and "consent" in r["need"]                  # 외부 전송 동의는 사용자가 직접
        st = c.get("/api/settings").json()
        assert st["ai"]["mode"] == "cloud" and st["llm"]["provider"] == "anthropic"
        assert st["privacy"]["cloud_consent"] is False
        assert st["perf"]["mode"] == "light"
        r2 = c.post("/api/ai/preset/local", json={}).json()
        assert r2["ok"] and c.get("/api/settings").json()["ai"]["mode"] == "local"


def test_old_default_claude_model_migrates(tmp_path):
    from eve.settings import Settings
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({"llm": {"anthropic_model": "claude-sonnet-4-5"}}), encoding="utf-8")
    assert Settings(p).get("llm", "anthropic_model") == "claude-sonnet-5-5"
    p.write_text(json.dumps({"llm": {"anthropic_model": "claude-opus-4-1"}}), encoding="utf-8")
    assert Settings(p).get("llm", "anthropic_model") == "claude-opus-4-1"     # 사용자가 고른 건 유지


def test_agree_kept_when_ai_blurs(monkeypatch):
    """규칙이 '문제 개체를 빼고 진행'에 동의했는데 AI 가 위험 설명만 하면 동의 문장을 앞에 붙임 (실측: E4B '금 간 구조물은…')"""
    from tests.test_eve import _brain, FakeEngine
    from eve.dialog.brain import Reply
    b, _ = _brain(engine=FakeEngine(ok=True))

    async def fake_ai(q, snap, mem, on_delta=None):
        return Reply("휘어진 랜딩기어는 착지 충격을 못 받아요.", intent="llm", engine="llm")
    monkeypatch.setattr(b, "_ai_answer", fake_ai)
    asyncio.run(b.ask("오늘 보니까 7번 기체 랜딩기어가 휘어 있더라"))
    r = asyncio.run(b.ask("8번 기체로만 오늘 띄울게"))
    assert str(r.engine).startswith("llm") and r.text.startswith("좋아요") and "착지 충격" in r.text
