"""텔레메트리 허브: 소스(가상/MAVLink/GCS)에서 들어온 데이터를 한곳에 모읍니다.

EVE는 이 허브를 '읽기'만 합니다. 기체로 명령을 보내는 경로는 없습니다.
"""
from __future__ import annotations

import time
from typing import Callable

from .model import VehicleState


class TelemetryHub:
    def __init__(self, stale_after_s: float = 3.0):
        self.vehicles: dict[int, VehicleState] = {}
        self.stale_after_s = stale_after_s
        self.source_kind = "none"      # sim | mavlink | gcs | none
        self.source_detail = ""
        self.scenario: str | None = None
        self._listeners: list[Callable[[VehicleState], None]] = []

    def on_update(self, fn: Callable[[VehicleState], None]) -> None:
        self._listeners.append(fn)

    def get(self, vid: int, origin: str) -> VehicleState:
        v = self.vehicles.get(vid)
        if v is None:
            v = VehicleState(vid=vid, origin=origin, name=f"{vid}번 기체")
            self.vehicles[vid] = v
        return v

    def update(self, vid: int, origin: str, **fields) -> VehicleState:
        v = self.get(vid, origin)
        v.origin = origin
        for k, val in fields.items():
            if hasattr(v, k):
                setattr(v, k, val)
            else:
                v.extra[k] = val
        v.updated = time.time()
        for fn in self._listeners:
            fn(v)
        return v

    def clear(self) -> None:
        self.vehicles.clear()

    def origin(self) -> str:
        """현재 데이터의 출처. 섞여 있으면 MIXED."""
        kinds = {v.origin for v in self.vehicles.values()}
        if not kinds:
            return "NONE"
        return kinds.pop() if len(kinds) == 1 else "MIXED"

    def snapshot(self) -> dict:
        return {
            "source": self.source_kind,
            "source_detail": self.source_detail,
            "origin": self.origin(),
            "scenario": self.scenario,
            "time": time.time(),
            "vehicles": [v.to_dict(self.stale_after_s) for v in sorted(self.vehicles.values(), key=lambda x: x.vid)],
        }
