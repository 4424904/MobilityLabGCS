"""MAVLink 수신 전용 소스 (실제 데이터, origin=LIVE).

- 읽기 전용입니다. 이 모듈은 어떤 MAVLink 메시지도 '보내지' 않습니다
  (하트비트, 명령, 파라미터, 미션 모두 송신 안 함).
- 권장 연결: GCS가 받은 MAVLink를 EVE 포트(기본 UDP 14551)로 포워딩.
  GCS가 이미 기체에 데이터 스트림을 요청하므로 EVE는 듣기만 하면 됩니다.
- pymavlink 가 설치되어 있어야 합니다.
"""
from __future__ import annotations

import asyncio
import math
import threading
import time

from .hub import TelemetryHub
from .model import LIVE


class MavlinkSource:
    kind = "mavlink"

    def __init__(self, hub: TelemetryHub, url: str = "udpin:0.0.0.0:14551"):
        self.hub = hub
        self.url = url
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self.messages = 0
        self.error: str | None = None
        hub.source_kind = "mavlink"
        hub.source_detail = f"MAVLink 수신 전용 · {url}"
        hub.scenario = None

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._thread = threading.Thread(target=self._run, name="eve-mavlink", daemon=True)
        self._thread.start()

    async def stop(self) -> None:
        self._stop.set()

    def _push(self, vid: int, **fields) -> None:
        # 허브 갱신은 이벤트 루프 스레드에서 수행
        if self._loop:
            self._loop.call_soon_threadsafe(lambda: self.hub.update(vid, LIVE, **fields))
        else:
            self.hub.update(vid, LIVE, **fields)

    def _run(self) -> None:
        try:
            from pymavlink import mavutil
        except ImportError:
            self.error = "pymavlink 가 설치되지 않았습니다 (pip install pymavlink)"
            self.hub.source_detail = self.error
            return
        try:
            conn = mavutil.mavlink_connection(self.url, source_system=250, autoreconnect=True)
        except Exception as e:  # noqa: BLE001
            self.error = f"MAVLink 연결 실패: {e}"
            self.hub.source_detail = self.error
            return
        while not self._stop.is_set():
            msg = conn.recv_match(blocking=True, timeout=0.5)
            if msg is None:
                continue
            self.messages += 1
            try:
                self.handle(msg)
            except Exception:  # noqa: BLE001 - 잘못된 메시지 하나로 수신이 멈추지 않게
                pass

    def handle(self, msg) -> None:
        t = msg.get_type()
        vid = msg.get_srcSystem()
        if msg.get_srcComponent() not in (1, 0) and t not in ("HEARTBEAT", "RADIO_STATUS"):
            return
        if t == "HEARTBEAT":
            # GCS(6) 하트비트, 비행제어기가 아닌 부품(autopilot=8 INVALID: 카메라·짐벌 등)은 무시
            if msg.type == 6 or msg.autopilot == 8:
                return
            from pymavlink import mavutil
            armed = bool(msg.base_mode & mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED)
            try:
                mode = mavutil.mode_string_v10(msg)
            except Exception:  # noqa: BLE001
                mode = str(msg.custom_mode)
            self._push(vid, armed=armed, mode=mode)
        elif t == "GLOBAL_POSITION_INT":
            gs = math.hypot(msg.vx, msg.vy) / 100.0
            f = dict(lat=msg.lat / 1e7, lon=msg.lon / 1e7, alt_m=msg.relative_alt / 1000.0,
                     groundspeed=round(gs, 1), climb=round(-msg.vz / 100.0, 1))
            if msg.hdg != 65535:
                f["heading"] = msg.hdg / 100.0
            self._push(vid, **f)
        elif t == "ATTITUDE":
            self._push(vid, roll=round(math.degrees(msg.roll), 1), pitch=round(math.degrees(msg.pitch), 1))
        elif t == "SYS_STATUS":
            f = {}
            if msg.battery_remaining >= 0:
                f["battery_pct"] = float(msg.battery_remaining)
            if msg.voltage_battery not in (0, 65535):
                f["battery_v"] = msg.voltage_battery / 1000.0
            if f:
                self._push(vid, **f)
        elif t == "GPS_RAW_INT":
            f = dict(gps_fix=int(msg.fix_type))
            if msg.satellites_visible != 255:
                f["satellites"] = int(msg.satellites_visible)
            if msg.eph != 65535:
                f["hdop"] = msg.eph / 100.0
            self._push(vid, **f)
        elif t == "VFR_HUD":
            self._push(vid, groundspeed=round(msg.groundspeed, 1), climb=round(msg.climb, 1), heading=float(msg.heading))
        elif t == "HOME_POSITION":
            self._push(vid, home_lat=msg.latitude / 1e7, home_lon=msg.longitude / 1e7)
        elif t == "STATUSTEXT":
            self._push(vid, status_text=str(msg.text).strip("\x00"))
        elif t == "WIND":  # ArduPilot
            self._push(vid, wind_ms=round(msg.speed, 1), wind_dir=float(msg.direction))
        elif t == "WIND_COV":  # PX4
            sp = math.hypot(msg.wind_x, msg.wind_y)
            self._push(vid, wind_ms=round(sp, 1), wind_dir=(math.degrees(math.atan2(-msg.wind_y, -msg.wind_x)) + 360) % 360)
        elif t == "EKF_STATUS_REPORT":  # ArduPilot: 자세(1)·수평속도(2)·절대위치(16) 정상, 위치고정모드(128) 아님
            f = int(msg.flags)
            self._push(vid, ekf_ok=bool(f & 1 and f & 2 and f & 16) and not f & 128)
        elif t == "RADIO_STATUS":
            self._push(vid, link_pct=round(msg.rssi / 2.54, 0) if msg.rssi != 255 else None)
