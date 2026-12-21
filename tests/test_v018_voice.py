"""v0.18 음성 — 자기 목소리 재인식 방지, 진단 보고서(장치 없는 환경에서는 '확인 못 함'으로)"""
import asyncio
import time


def test_self_echo_rules():
    from eve.voice.echo import self_echo
    now = time.time()
    spoken = [(now - 0.3, "바람이 조금 세지고 있어서 복귀 여유를 두세요.")]
    assert self_echo("바람이 조금 세지고 있어서", spoken, now, 1.8)
    assert not self_echo("바람 지금 몇이야", spoken, now, 1.0)            # 사람 말
    assert not self_echo("바람이 조금 세지고 있어서", [(now - 40, "바람이 조금 세지고 있어서")], now, 1.8)   # 오래전 말
    assert not self_echo("응", spoken, now, 0.4)                          # 짧은 말은 판단 안 함


def test_diagnose_endpoint_without_devices(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from tests.test_v010 import _app
    app = _app(tmp_path, monkeypatch)
    with TestClient(app) as c:
        r = c.post("/api/diagnose/voice", json={"play": False, "mic": False}).json()
        names = [i["name"] for i in r["items"]]
        assert "GPU·VRAM" in names and "Winter 음성" in names and "말하기 파이프라인" in names
        assert all(i["status"] in ("ok", "warn", "fail", "skip") for i in r["items"])
        assert "내 PC 진단" in r["markdown"]
        st = c.get("/api/status").json()
        assert "voice_guard" in st
