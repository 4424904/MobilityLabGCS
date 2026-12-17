"""가상 텔레메트리 (시험 모드).

실제 기체와 무관한 '가상 데이터'입니다. 모든 값에 origin=SIM 이 붙습니다.
시나리오별로 관제 판단 엔진의 경고가 나오는지 시험할 수 있습니다.
"""
from __future__ import annotations

import asyncio
import math
import random
import time

from .hub import TelemetryHub
from .model import SIM

SCENARIOS = {
    "ground": "지상 대기 (비행 안 함)",
    "normal": "정상 비행",
    "low_battery": "배터리 부족",
    "gps_degraded": "GPS 품질 저하",
    "link_loss": "통신 두절",
    "high_wind": "강풍",
    "multi": "기체 간 근접",
    "flight_cycle": "비행 전 과정 (이륙~착륙)",
    "off": "기체 없음 (가상 데이터 끄기)",
}

M_PER_DEG_LAT = 111_320.0


class SimulatedSource:
    kind = "sim"

    def __init__(self, hub: TelemetryHub, scenario: str = "normal", vehicles: int = 2,
                 home=(37.2005, 126.8210), rate_hz: float = 5.0, seed: int | None = None):
        self.hub = hub
        self.n = max(1, min(int(vehicles), 4))
        self.home = tuple(home)
        self.rate = rate_hz
        self.rng = random.Random(seed)
        self._task: asyncio.Task | None = None
        self.set_scenario(scenario)

    # ---- 제어 (시험 모드 전용: 가상 데이터만 바꿈) ----
    def set_scenario(self, scenario: str) -> None:
        if scenario not in SCENARIOS:
            raise ValueError(f"알 수 없는 시나리오: {scenario}")
        self.scenario = scenario
        self.t0 = time.time()
        self.hub.clear()
        self.hub.scenario = scenario
        self.hub.source_kind = "sim"
        self.hub.source_detail = ("시험 모드 · 가상 기체 데이터 꺼짐" if scenario == "off"
                                  else f"가상 텔레메트리 · {SCENARIOS[scenario]}")

    async def start(self) -> None:
        self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()

    async def _run(self) -> None:
        while True:
            self.step(time.time() - self.t0)
            await asyncio.sleep(1.0 / self.rate)

    # ---- 한 시점의 가상 상태 계산 ----
    def step(self, t: float) -> None:
        if self.scenario == "off":          # 가상 기체 데이터 끔 — 기체 이야기 없이 대화·업무 시험
            return
        for i in range(self.n):
            vid = i + 1
            if self.scenario == "link_loss" and vid == min(2, self.n) and 25 <= t < 40:
                continue  # 이 기체는 15초 동안 데이터가 오지 않음 → 데이터 끊김 경고
            self.hub.update(vid, SIM, **self._vehicle(vid, t))

    def _vehicle(self, vid: int, t: float) -> dict:
        sc = self.scenario
        hlat, hlon = self.home
        m_per_deg_lon = M_PER_DEG_LAT * math.cos(math.radians(hlat))
        # 기체별 이륙 지점 (동쪽으로 15 m 간격)
        h_e, h_n = (vid - 1) * 25.0, 0.0
        tt = t - (vid - 1) * 2.0
        armed = tt >= 4 and sc != "ground"
        if tt < 4 or sc == "ground":
            mode, alt, e, n, gs, climb, hdg = "대기", 0.0, h_e, h_n, 0.0, 0.0, 0.0
        elif tt < 10:
            mode, alt, e, n, gs, climb, hdg = "이륙", min(30.0, (tt - 4) * 5.0), h_e, h_n, 0.3, 5.0, 0.0
        elif sc == "flight_cycle" and tt >= 34:
            # 복귀 → 착륙 → 시동 꺼짐 (비행 종료 브리핑 시험)
            if tt < 40:
                mode, alt, climb = "복귀", max(5.0, 30.0 - (tt - 34) * 4.0), -4.0
            elif tt < 46:
                mode, alt, climb = "착륙", max(0.0, 5.0 - (tt - 40)), -1.0
            else:
                mode, alt, climb = "착륙 완료", 0.0, 0.0
            armed = tt < 46
            e, n, gs, hdg = h_e, h_n, 0.5 if tt < 46 else 0.0, 0.0
        else:
            mode = "임무" if not (sc == "flight_cycle" and tt < 20) else "위치 유지"
            alt, climb = 30.0 + 1.5 * math.sin(tt / 7.0), 0.2 * math.cos(tt / 7.0)
            if sc == "multi" and vid <= 2:
                # 두 기체가 같은 직선을 서로 마주보고 왕복 → 주기적으로 가까워짐
                span = 120.0
                ph = ((tt - 10) / 30.0) % 2.0
                x = span * (ph if ph < 1 else 2 - ph) - span / 2
                x = x if vid == 1 else -x
                e, n = x + 30.0, 60.0
                gs = 2 * span / 30.0
                hdg = 90.0 if (ph < 1) == (vid == 1) else 270.0
                alt = 30.0
            else:
                r = 70.0 + 20.0 * vid
                w = 7.0 / r
                ang = (tt - 10) * w + vid * 1.3
                e, n = h_e + r * math.cos(ang) - r * math.cos(vid * 1.3), h_n + r * math.sin(ang) - r * math.sin(vid * 1.3)
                gs = 7.0
                hdg = (90.0 - math.degrees(ang + math.pi / 2)) % 360
        # 배터리
        if sc == "low_battery" and vid == 1:
            batt = max(5.0, 34.0 - max(0.0, tt) * 0.45)
        else:
            batt = 98.0 if sc == "ground" else max(5.0, 98.0 - max(0.0, tt - 4) * 0.08 * (1 + 0.2 * vid))
        volt = 3.3 * 6 + (4.2 - 3.3) * 6 * batt / 100.0
        # GPS
        sats, hdop, fix, ekf = 17 + vid, 0.7, 3, True
        if sc == "gps_degraded" and vid == 1 and tt > 15:
            sats, hdop, fix = 5, 3.8, 2
            ekf = tt < 22
        # 바람
        wind = 3.0 + self.rng.uniform(-0.6, 0.6)
        if sc == "high_wind":
            wind = 11.5 + 2.5 * math.sin(t / 5.0) + self.rng.uniform(-0.8, 0.8)
        roll = (wind - 3.0) * 1.6 * math.sin(t * 1.3 + vid) + self.rng.uniform(-1, 1)
        pitch = -gs * 0.8 + self.rng.uniform(-0.8, 0.8)
        link = 96.0 - vid * 2 + self.rng.uniform(-2, 2)
        return dict(
            name=f"{vid}번 기체", armed=armed, mode=mode,
            lat=hlat + n / M_PER_DEG_LAT, lon=hlon + e / m_per_deg_lon,
            home_lat=hlat + h_n / M_PER_DEG_LAT, home_lon=hlon + h_e / m_per_deg_lon,
            alt_m=round(alt, 1), groundspeed=round(gs, 1), climb=round(climb, 1),
            heading=round(hdg % 360, 0), roll=round(roll, 1), pitch=round(pitch, 1),
            battery_pct=round(batt, 1), battery_v=round(volt, 2),
            gps_fix=fix, satellites=sats, hdop=hdop, link_pct=round(link, 0),
            wind_ms=round(wind, 1), wind_dir=270.0, ekf_ok=ekf,
        )
