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


def test_barge_in_echo_gate_learns_coupling():
    """반향 제거가 수렴하지 않은 상태: 스피커 소리(참조)가 마이크로 새는 비율을 배운 뒤, 그 정도의 소리로는 끼어들기를 하지 않고
    확실히 큰 사람 목소리에는 끼어들기를 함 (실제 마이크·스피커 없이 신호로 흉내)"""
    import numpy as np
    from eve.audio.io import MicListener
    from eve.audio.dsp import RefRing

    class S:
        def get(self, sec, key=None):
            d = {"mic": {"barge_in": True, "sensitivity": 0.6, "noise_filter": False},
                 "audio": {"aec": False, "noise_suppress": False}}
            return d[sec] if key is None else d[sec].get(key)

    class P:
        playing, playing_kind, last_end = True, "reply", 0.0

        def __init__(self):
            self.ref = RefRing()

    p = P()
    hits = []
    m = MicListener(S(), p, lambda v: None, lambda: None, lambda a: None, lambda: hits.append(1), lambda e: None)
    m.mode, m.vad = "auto", None
    rng = np.random.default_rng(0)
    for i in range(60):                                   # 이브가 말하는 중: 마이크엔 참조의 0.4배가 새어 들어옴
        ref = (0.2 * np.sin(np.arange(480) * 0.3 + i)).astype(np.float32)
        p.ref.push(ref)
        m._cb((0.4 * ref + 0.002 * rng.standard_normal(480)).astype(np.float32)[:, None], 480, None, None)
    assert not hits and m.couple_n >= 15 and m.stats["barge_gated"] > 0
    for i in range(20):                                   # 사람이 크게 끼어듦(참조 대비 훨씬 큼)
        ref = (0.2 * np.sin(np.arange(480) * 0.3 + i)).astype(np.float32)
        p.ref.push(ref)
        m._cb((0.4 * ref + 0.5 * rng.standard_normal(480)).astype(np.float32)[:, None], 480, None, None)
    assert hits
