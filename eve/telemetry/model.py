"""텔레메트리 데이터 모델.

모든 데이터에는 출처(origin)가 붙습니다.
  SIM  : EVE 내장 가상 텔레메트리 (시험 모드)
  LIVE : 실제 기체/GCS에서 받은 데이터
EVE는 SIM 데이터로 답할 때 반드시 '가상 데이터'라고 밝힙니다.
"""
from __future__ import annotations

import math
import time
from dataclasses import asdict, dataclass, field
from typing import Optional

SIM = "SIM"
LIVE = "LIVE"

GPS_FIX_NAMES = {0: "없음", 1: "없음", 2: "2D", 3: "3D", 4: "DGPS", 5: "RTK Float", 6: "RTK Fixed"}


@dataclass
class VehicleState:
    vid: int                       # 기체 번호 (MAVLink system id 와 같게 사용)
    origin: str = SIM              # SIM | LIVE
    name: str = ""
    updated: float = 0.0           # 마지막 수신 시각 (time.time)
    armed: Optional[bool] = None   # 시동 여부
    mode: Optional[str] = None     # 비행 모드 이름
    lat: Optional[float] = None
    lon: Optional[float] = None
    alt_m: Optional[float] = None          # 이륙 지점 기준 상대고도
    groundspeed: Optional[float] = None    # m/s
    climb: Optional[float] = None          # m/s
    heading: Optional[float] = None        # deg
    roll: Optional[float] = None           # deg
    pitch: Optional[float] = None          # deg
    battery_pct: Optional[float] = None
    battery_v: Optional[float] = None
    gps_fix: Optional[int] = None
    satellites: Optional[int] = None
    hdop: Optional[float] = None
    link_pct: Optional[float] = None       # 통신 품질 (0~100)
    wind_ms: Optional[float] = None
    wind_dir: Optional[float] = None
    home_lat: Optional[float] = None
    home_lon: Optional[float] = None
    status_text: Optional[str] = None      # 기체가 보낸 최근 상태 문구
    ekf_ok: Optional[bool] = None          # 자세·속도·위치 추정(EKF) 정상 여부
    extra: dict = field(default_factory=dict)

    def age(self, now: float | None = None) -> float:
        return (now or time.time()) - self.updated if self.updated else float("inf")

    def home_distance_m(self) -> Optional[float]:
        if None in (self.lat, self.lon, self.home_lat, self.home_lon):
            return None
        return haversine_m(self.lat, self.lon, self.home_lat, self.home_lon)

    def to_dict(self, stale_after: float = 3.0) -> dict:
        d = asdict(self)
        d["age_s"] = round(self.age(), 2) if self.updated else None
        d["stale"] = self.age() > stale_after
        d["gps_fix_name"] = GPS_FIX_NAMES.get(self.gps_fix, "-") if self.gps_fix is not None else None
        hd = self.home_distance_m()
        d["home_dist_m"] = round(hd, 1) if hd is not None else None
        return d


def haversine_m(lat1, lon1, lat2, lon2) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))
