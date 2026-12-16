"""MOBILITY LAB GCS 연동 기반 (v0.8) — 읽기 전용 분석 계층.

이번 버전의 범위
- GCSLink: 앞으로 MOBILITY LAB GCS 와 붙을 모듈형 인터페이스 (상태·로그 '읽기'만 정의). 제어 메서드는 없음
- 비행 전 점검 · 비행 후 요약 · 다수 기체 요약 · 이상 징후 보고
- 모든 결과에 데이터 출처(LIVE 실측 / SIM 가상)를 붙이고, 안전 판단은 '검증된 실측 + 규칙'만 근거로 함
- 기체 직접 제어 기능은 활성화하지 않음 (permissions 의 vehicle.command·gcs.* 는 잠김)
"""
from __future__ import annotations

import time
from abc import ABC, abstractmethod

# 비행 전 점검 기준 (rules.yaml 의 경고 기준과 같은 쪽으로 보수적으로)
PRE = {"battery_min": 80.0, "sats_min": 10, "hdop_max": 1.5, "link_min": 70.0, "wind_max": 8.0, "fix_min": 3}


class GCSLink(ABC):
    """GCS 연결 인터페이스 — 구현체는 '읽기'만 제공. (예: MAVLink 직접, MOBILITY LAB GCS API, 로그 파일)"""
    name = "base"

    @abstractmethod
    def vehicles(self) -> list[dict]:
        """현재 기체 상태 목록 (VehicleState.to_dict 형식, origin 필수)"""

    def flight_logs(self, vid: int | None = None) -> list[dict]:
        """비행 기록 목록 — GCS 연동 후 구현"""
        return []

    def link_stats(self, vid: int) -> dict:
        return {}

    capabilities = {"read_state": True, "read_logs": False, "control": False}


class HubLink(GCSLink):
    """지금 EVE 안의 텔레메트리 허브(가상 시뮬레이터 또는 MAVLink 수신)를 GCSLink 로 감싼 것"""
    name = "hub"

    def __init__(self, hub):
        self.hub = hub

    def vehicles(self) -> list[dict]:
        return self.hub.snapshot()["vehicles"]


def _src(v: dict) -> str:
    return "실측(LIVE)" if v.get("origin") == "LIVE" else "가상(SIM)"


def preflight(v: dict) -> dict:
    """비행 전 점검 — 항목별 통과/주의/확인 불가. 가상 데이터면 '실제 비행 판단 근거 아님' 명시"""
    items = []

    def add(name, val, ok, unit="", need=""):
        if val is None:
            items.append({"item": name, "state": "unknown", "text": f"{name}: 데이터 없음 — 직접 확인 필요"})
        else:
            items.append({"item": name, "state": "ok" if ok else "warn",
                          "text": f"{name} {val}{unit}" + ("" if ok else f" (기준 {need})")})

    b = v.get("battery_pct")
    add("배터리", None if b is None else round(b), b is not None and b >= PRE["battery_min"], "%", f"{PRE['battery_min']:.0f}% 이상")
    fx = v.get("gps_fix")
    add("GPS 고정", v.get("gps_fix_name") if fx is not None else None, fx is not None and fx >= PRE["fix_min"], "", "3D 이상")
    s = v.get("satellites")
    add("위성 수", s, s is not None and s >= PRE["sats_min"], "개", f"{PRE['sats_min']}개 이상")
    h = v.get("hdop")
    add("HDOP", h, h is not None and h <= PRE["hdop_max"], "", f"{PRE['hdop_max']} 이하")
    lk = v.get("link_pct")
    add("통신 품질", None if lk is None else round(lk), lk is not None and lk >= PRE["link_min"], "%", f"{PRE['link_min']:.0f}% 이상")
    w = v.get("wind_ms")
    add("바람", None if w is None else round(w, 1), w is not None and w <= PRE["wind_max"], "m/s", f"{PRE['wind_max']} m/s 이하")
    e = v.get("ekf_ok")
    add("자세·위치 추정(EKF)", None if e is None else ("정상" if e else "이상"), bool(e))
    if v.get("stale"):
        items.append({"item": "데이터 수신", "state": "warn", "text": f"마지막 수신 {v.get('age_s')}초 전 — 최신 아님"})
    warn = [i for i in items if i["state"] == "warn"]
    unk = [i for i in items if i["state"] == "unknown"]
    sim = v.get("origin") != "LIVE"
    verdict = "주의 항목 있음" if warn else ("확인 필요" if unk else "자동 점검 항목 통과")
    note = ("가상 데이터라 실제 비행 판단 근거로 쓸 수 없어요." if sim else
            "자동 점검은 데이터 항목만 봐요. 프로펠러·기체 외관·비행 허가·공역은 직접 확인해 주세요.")
    return {"vid": v["vid"], "name": v.get("name") or f"{v['vid']}번 기체", "source": _src(v), "sim": sim,
            "items": items, "warn": len(warn), "unknown": len(unk), "verdict": verdict, "note": note}


def preflight_text(vs: list[dict]) -> str:
    if not vs:
        return "점검할 기체 데이터가 없어요. GCS 나 기체 연결부터 확인해 주세요."
    out = []
    for v in vs:
        r = preflight(v)
        bad = [i["text"] for i in r["items"] if i["state"] != "ok"]
        out.append(f"{r['name']}({r['source']})는 {r['verdict']}" + (f": {', '.join(bad[:4])}" if bad else ""))
    sim = any(preflight(v)["sim"] for v in vs)
    return ". ".join(out) + ". " + ("가상 데이터라 실제 비행 판단 근거로 쓸 수 없어요." if sim else
                                    "기체 외관·프로펠러·비행 허가는 직접 확인해 주세요.")


class FlightRecorder:
    """비행 중 기록을 모아 비행 후 요약 (시동 → 해제 구간)"""

    def __init__(self):
        self.cur: dict[int, dict] = {}
        self.done: list[dict] = []

    def feed(self, vs: list[dict]):
        now = time.time()
        for v in vs:
            vid = v["vid"]
            r = self.cur.get(vid)
            if v.get("armed") and not r:
                self.cur[vid] = {"vid": vid, "name": v.get("name") or f"{vid}번 기체", "origin": v.get("origin"), "t0": now,
                                 "bat0": v.get("battery_pct"), "max_alt": 0.0, "max_dist": 0.0, "min_link": 100.0,
                                 "max_wind": 0.0, "min_sats": 99, "alerts": set()}
            elif r and v.get("armed"):
                r["max_alt"] = max(r["max_alt"], v.get("alt_m") or 0)
                r["max_dist"] = max(r["max_dist"], v.get("home_dist_m") or 0)
                r["min_link"] = min(r["min_link"], v.get("link_pct") if v.get("link_pct") is not None else 100)
                r["max_wind"] = max(r["max_wind"], v.get("wind_ms") or 0)
                if v.get("satellites") is not None:
                    r["min_sats"] = min(r["min_sats"], v["satellites"])
                r["bat1"] = v.get("battery_pct")
            elif r and not v.get("armed"):
                r["t1"] = now
                r["bat1"] = v.get("battery_pct", r.get("bat1"))
                self.done.append(r)
                self.done = self.done[-20:]
                del self.cur[vid]

    def note_alert(self, vid: int, text: str):
        if vid in self.cur:
            self.cur[vid]["alerts"].add(text[:40])

    def summary(self, r: dict | None = None) -> str:
        r = r or (self.done[-1] if self.done else None)
        if not r:
            return "아직 끝난 비행 기록이 없어요."
        mins = ((r.get("t1") or time.time()) - r["t0"]) / 60
        used = (r["bat0"] - r["bat1"]) if r.get("bat0") is not None and r.get("bat1") is not None else None
        src = "실측" if r["origin"] == "LIVE" else "가상"
        s = (f"{r['name']} 비행 요약({src} 데이터): {mins:.0f}분 비행, 최고 고도 {r['max_alt']:.0f}m, 이륙 지점에서 최대 {r['max_dist']:.0f}m"
             + (f", 배터리 {used:.0f}% 사용" if used is not None else "")
             + f", 통신 최저 {r['min_link']:.0f}%" + (f", 최대 풍속 {r['max_wind']:.1f}m/s" if r["max_wind"] else ""))
        if r["alerts"]:
            s += ". 비행 중 경고: " + ", ".join(sorted(r["alerts"])[:3])
        return s + "."


def fleet_text(vs: list[dict], alerts: list) -> str:
    """다수 기체 한 번에 요약"""
    if not vs:
        return "연결된 기체가 없어요."
    flying = [v for v in vs if v.get("armed")]
    src = "실측" if all(v.get("origin") == "LIVE" for v in vs) else ("가상" if all(v.get("origin") != "LIVE" for v in vs) else "실측·가상 혼합")
    parts = [f"기체 {len(vs)}대({src} 데이터), 비행 중 {len(flying)}대"]
    for v in vs:
        b = v.get("battery_pct")
        bits = [f"배터리 {b:.0f}%" if b is not None else "배터리 정보 없음"]
        if v.get("link_pct") is not None and v["link_pct"] < 70:
            bits.append(f"통신 {v['link_pct']:.0f}%")
        if v.get("satellites") is not None and v["satellites"] < 10:
            bits.append(f"위성 {v['satellites']}개")
        if v.get("stale"):
            bits.append("수신 끊김")
        parts.append(f"{v.get('name') or str(v['vid']) + '번'} {', '.join(bits)}")
    if alerts:
        parts.append("활성 경고 " + ", ".join((a.get("text") or "")[:30] for a in alerts[:3]))
    return ". ".join(parts) + "."
