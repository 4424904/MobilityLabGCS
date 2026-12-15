"""능동 관제 안내 — 묻지 않아도 이브가 먼저 알리는 이벤트.

기체 연결/재연결, 비행 준비 상태, 시동, 비행 모드 변경, 비행 종료 브리핑.
(배터리·통신·GPS·EKF 이상은 규칙 엔진(rules.yaml)이 경고로 처리)
같은 안내가 반복되지 않도록 기체별 상태를 기억합니다.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from .telemetry.model import haversine_m


@dataclass
class _Track:
    seen: bool = False
    stale: bool = False
    armed: bool | None = None
    mode: str | None = None
    ready: bool | None = None
    connected_at: float = 0.0
    flight: dict = field(default_factory=dict)
    last_pos: tuple | None = None
    mode_said_at: float = 0.0


def readiness_issues(v: dict) -> list[str]:
    out = []
    if v.get("gps_fix") is not None and v["gps_fix"] < 3:
        out.append("GPS 3D 고정 안 됨")
    elif v.get("satellites") is not None and v["satellites"] < 8:
        out.append(f"GPS 위성 {v['satellites']}개로 부족")
    if v.get("ekf_ok") is False:
        out.append("EKF 상태 불량")
    if v.get("battery_pct") is not None and v["battery_pct"] < 40:
        out.append(f"배터리 {v['battery_pct']:.0f}%")
    if v.get("link_pct") is not None and v["link_pct"] < 50:
        out.append("통신 품질 낮음")
    return out


class EventMonitor:
    def __init__(self, announce):
        """announce(text, level, origin, cache=False)"""
        self.announce = announce
        self.tracks: dict[int, _Track] = {}

    def reset(self):
        self.tracks.clear()

    def process(self, snap: dict, now: float | None = None):
        now = now or time.time()
        for v in snap.get("vehicles", []):
            t = self.tracks.setdefault(v["vid"], _Track())
            name, org = v["name"], v.get("origin")
            # 연결 / 재연결
            if not t.seen and not v.get("stale"):
                t.seen, t.connected_at = True, now
                t.armed, t.mode = v.get("armed"), v.get("mode")
                self.announce(f"{name} 연결되었습니다.", "info", org, True)
                continue
            if v.get("stale") and not t.stale:
                t.stale = True                       # 끊김 경고는 규칙 엔진(data_stale)이 담당
                continue
            if t.stale and not v.get("stale"):
                t.stale, t.connected_at = False, now
                self.announce(f"{name} 데이터 수신이 복구되었습니다.", "info", org, True)
            if v.get("stale"):
                continue
            # 비행 준비 상태 (시동 전, 연결 3초 후부터)
            if not v.get("armed") and now - t.connected_at > 3:
                issues = readiness_issues(v)
                ready = not issues
                if t.ready is None or ready != t.ready:
                    if ready:
                        self.announce(f"{name} 비행 준비 완료.", "info", org, True)
                    else:
                        self.announce(f"{name} 비행 준비 미흡. {', '.join(issues)}.", "caution", org, False)
                    t.ready = ready
            # 시동
            if v.get("armed") and t.armed is False:
                self.announce(f"{name} 시동.", "info", org, True)
                t.flight = {"start": now, "max_alt": 0.0, "min_batt": v.get("battery_pct"), "dist": 0.0}
                t.last_pos = None
            # 비행 중 기록
            if v.get("armed") and t.flight:
                f = t.flight
                f["max_alt"] = max(f["max_alt"], v.get("alt_m") or 0.0)
                if v.get("battery_pct") is not None:
                    f["min_batt"] = min(f["min_batt"] if f["min_batt"] is not None else 100, v["battery_pct"])
                if v.get("lat") is not None:
                    p = (v["lat"], v["lon"])
                    if t.last_pos:
                        f["dist"] += haversine_m(*t.last_pos, *p)
                    t.last_pos = p
            # 비행 종료 브리핑
            if v.get("armed") is False and t.armed and t.flight:
                f = t.flight
                dur = int(now - f["start"])
                mm, ss = divmod(dur, 60)
                dur_s = f"{mm}분 {ss}초" if mm else f"{ss}초"
                b = f" 최저 배터리 {f['min_batt']:.0f}%." if f.get("min_batt") is not None else ""
                self.announce(f"{name} 비행 종료. 비행 시간 {dur_s}, 최대 고도 {f['max_alt']:.0f} m, "
                              f"이동 거리 {f['dist']:.0f} m.{b}", "info", org, False)
                t.flight = {}
                t.ready = None
            # 비행 모드 변경
            if v.get("mode") and t.mode and v["mode"] != t.mode and now - t.connected_at > 2:
                if now - t.mode_said_at > 1.5:
                    self.announce(f"{name} 비행 모드 {v['mode']}.", "info", org, False)
                    t.mode_said_at = now
            t.armed = v.get("armed") if v.get("armed") is not None else t.armed
            t.mode = v.get("mode") or t.mode
