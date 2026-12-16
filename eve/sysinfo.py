"""시스템 인식 — EVE 가 실행 중인 컴퓨터·연결 장치·사용 가능한 기능의 상태."""
from __future__ import annotations

import os
import platform
import socket
import time

_net = {"t": 0.0, "ok": None}


def online(cache_s: float = 30) -> bool:
    """인터넷 연결 여부 (30초 캐시, 1초 시도)"""
    if time.time() - _net["t"] < cache_s and _net["ok"] is not None:
        return _net["ok"]
    ok = False
    for host in (("speech.platform.bing.com", 443), ("1.1.1.1", 443)):
        try:
            with socket.create_connection(host, timeout=1.0):
                ok = True
                break
        except OSError:
            continue
    _net.update(t=time.time(), ok=ok)
    return ok


def machine() -> dict:
    d = {"os": f"{platform.system()} {platform.release()}", "python": platform.python_version(),
         "cpu_count": os.cpu_count()}
    try:
        import psutil
        vm = psutil.virtual_memory()
        d.update(cpu_pct=psutil.cpu_percent(interval=None), ram_total_gb=round(vm.total / 1e9, 1),
                 ram_used_pct=vm.percent, proc_ram_mb=round(psutil.Process().memory_info().rss / 1e6))
        from .paths import user_dir
        du = psutil.disk_usage(str(user_dir()))
        d["disk_free_gb"] = round(du.free / 1e9, 1)
    except Exception:  # noqa: BLE001
        pass
    return d


def worker_ram_mb(pid: int | None) -> int | None:
    if not pid:
        return None
    try:
        import psutil
        return round(psutil.Process(pid).memory_info().rss / 1e6)
    except Exception:  # noqa: BLE001
        return None


def describe(eve) -> dict:
    """EVE 자기 인식용 시스템 상태 묶음"""
    m = machine()
    st = eve.status()
    rv = st["rvc"]
    return {
        "machine": m,
        "online": online(),
        "telemetry": st["telemetry"],
        "vehicles": [v["name"] for v in eve.hub.snapshot()["vehicles"]],
        "voice": {"tts": next((t["label"] for t in st["tts"] if t["ok"] and t["name"] != "browser"), "없음"),
                  "rvc": rv["state"], "rvc_detail": rv["detail"],
                  "rvc_ram_mb": worker_ram_mb(eve.voice.rvc.proc.pid if eve.voice.rvc.proc else None)},
        "stt": next((s["detail"] for s in st["stt"] if s["ok"]), "없음"),
        "audio": st["audio"], "mic_mode": st["mic_mode"],
        "llm": st["llm"], "memory_count": eve.memory.count(),
        "gcs": "연동 안 됨 (v0.3 은 독립 실행)" if eve.hub.source_kind != "gcs" else "GCS 데이터 수신",
        "control_authority": False,
    }


def spoken_summary(d: dict) -> str:
    m = d["machine"]
    parts = [f"이 컴퓨터는 {m.get('os')}, CPU {m.get('cpu_count')}개"]
    if m.get("ram_total_gb"):
        parts.append(f"메모리 {m['ram_total_gb']}GB 중 {m['ram_used_pct']:.0f}% 사용")
    parts.append("인터넷 연결됨" if d["online"] else "인터넷 연결 안 됨")
    v = d["voice"]
    rv = {"ready": "음색 변환 준비됨", "loading": "음색 변환 준비 중", "error": "음색 변환 오류", "off": "음색 변환 꺼짐"}.get(v["rvc"], v["rvc"])
    if "모델(.pth) 없음" in (v.get("rvc_detail") or ""):
        rv = "음색 모델 미설정"
    parts.append(f"기본 음성 {v['tts']}, {rv}")
    parts.append(f"음성 인식 {d['stt'].split('·')[0].strip()}")
    parts.append(f"대화 엔진 {d['llm']['label'] if d['llm']['ok'] else '내장 규칙 대화'}")
    vs = d["vehicles"]
    parts.append(f"연결된 기체 {len(vs)}대" if vs else "연결된 기체 없음")
    parts.append(f"기억 {d['memory_count']}개")
    return ", ".join(parts) + "입니다. 기체 제어 권한은 없습니다."
