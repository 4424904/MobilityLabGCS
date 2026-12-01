#!/usr/bin/env python3
"""v1.3.1 field-style SITL driver (tools/ci_sitl.sh field).

  field_sitl.py px4  --conn udpin:0.0.0.0:14540 --out OUT   flight-mode changes on PX4 SIH, as an RC switch would
  field_sitl.py ap   --conn udpin:0.0.0.0:14551 --out OUT   flight-mode changes on ArduCopter SITL

The driver changes modes through MAVLink (the same result as a pilot's RC switch: the FC changes mode and
reports it in its heartbeat) and records every mode the FC actually reported, so the check can compare the
GCS voice log with what the FC said. PX4 gets centred-stick MANUAL_CONTROL so the manual modes are allowed.
Writes field-<fw>-modes.json.
"""
import argparse
import json
import os
import threading
import time

from pymavlink import mavutil

PX4_MAIN = {"MANUAL": 1, "ALTCTL": 2, "POSCTL": 3, "AUTO": 4, "ACRO": 5, "OFFBOARD": 6, "STABILIZED": 7}
PX4_AUTO = {"TAKEOFF": 2, "LOITER": 3, "MISSION": 4, "RTL": 5, "LAND": 6}


def px4_name(custom_mode):
    main = (custom_mode >> 16) & 0xFF
    sub = (custom_mode >> 24) & 0xFF
    for k, v in PX4_MAIN.items():
        if v == main:
            if k == "AUTO":
                for a, b in PX4_AUTO.items():
                    if b == sub:
                        return "AUTO." + a
                return "AUTO.%d" % sub
            return k
    return "?%d.%d" % (main, sub)


class Driver:
    def __init__(self, conn, fw):
        self.fw = fw
        self.m = mavutil.mavlink_connection(conn, source_system=200, source_component=191)
        self.reported = []          # [t, mode] each time the heartbeat mode changed
        self.last = None
        self.stop = False
        self.armed = False
        self.alt = 0.0
        self.t0 = time.time()
        self.lock = threading.Lock()
        self.target = (1, 1)

    def pump(self, seconds):
        end = time.time() + seconds
        while time.time() < end:
            msg = self.m.recv_match(blocking=True, timeout=0.2)
            if msg is None:
                continue
            t = msg.get_type()
            if t == "HEARTBEAT" and msg.get_srcComponent() == 1 and msg.type != mavutil.mavlink.MAV_TYPE_GCS:
                self.target = (msg.get_srcSystem(), 1)
                self.armed = bool(msg.base_mode & mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED)
                name = px4_name(msg.custom_mode) if self.fw == "px4" else mavutil.mode_string_v10(msg)
                if name != self.last:
                    self.reported.append([round(time.time() - self.t0, 1), name])
                    print("FC mode", name, flush=True)
                    self.last = name
            elif t == "GLOBAL_POSITION_INT":
                self.alt = msg.relative_alt / 1000.0

    def wait_heartbeat(self, timeout=180):
        end = time.time() + timeout
        while time.time() < end and self.last is None:
            self.pump(1)
        return self.last is not None

    # PX4 has no RC here: centred sticks over MAVLink (COM_RC_IN_MODE=1) make the manual modes possible
    def sticks(self):
        while not self.stop:
            try:
                with self.lock:
                    self.m.mav.manual_control_send(self.target[0], 0, 0, 500, 0, 0)
            except Exception:
                pass
            time.sleep(0.1)

    def setpoints(self, seconds):
        end = time.time() + seconds
        while time.time() < end:
            with self.lock:
                self.m.mav.set_position_target_local_ned_send(0, self.target[0], self.target[1], mavutil.mavlink.MAV_FRAME_LOCAL_NED,
                                                              0b0000111111111000, 0, 0, -self.alt if self.alt > 1 else -5, 0, 0, 0, 0, 0, 0, 0, 0)
            self.pump(0.1)

    def cmd(self, command, *p):
        p = list(p) + [0] * (7 - len(p))
        with self.lock:
            self.m.mav.command_long_send(self.target[0], self.target[1], command, 0, *p)

    def px4_mode(self, main, sub=0):
        self.cmd(mavutil.mavlink.MAV_CMD_DO_SET_MODE, mavutil.mavlink.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED, main, sub)

    def ap_mode(self, name):
        mapping = self.m.mode_mapping() or {}
        if name in mapping:
            self.cmd(mavutil.mavlink.MAV_CMD_DO_SET_MODE, mavutil.mavlink.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED, mapping[name])


def run_px4(d, out):
    threading.Thread(target=d.sticks, daemon=True).start()
    d.pump(20)                                   # estimator / GPS settle
    seq = [("POSCTL", 3, 0), ("ALTCTL", 2, 0), ("MANUAL", 1, 0), ("STABILIZED", 7, 0), ("AUTO.LOITER", 4, 3),
           ("POSCTL", 3, 0), ("POSCTL", 3, 0)]    # the last one is a repeat: the FC stays in POSCTL
    requested = []
    for name, main, sub in seq:
        requested.append(name)
        d.px4_mode(main, sub)
        d.pump(7)
    # take off (the FC itself switches TAKEOFF → LOITER when done), offboard, return, land
    d.cmd(mavutil.mavlink.MAV_CMD_COMPONENT_ARM_DISARM, 1)
    d.pump(2)
    d.px4_mode(4, 2)
    requested.append("AUTO.TAKEOFF")
    d.pump(25)
    d.setpoints(3)
    d.px4_mode(6)
    requested.append("OFFBOARD")
    d.setpoints(8)
    d.px4_mode(4, 3)
    requested.append("AUTO.LOITER")
    d.pump(6)
    d.px4_mode(4, 5)
    requested.append("AUTO.RTL")
    d.pump(30)
    d.px4_mode(4, 6)
    requested.append("AUTO.LAND")
    d.pump(25)
    d.cmd(mavutil.mavlink.MAV_CMD_COMPONENT_ARM_DISARM, 0)
    d.pump(5)
    # v1.3.2: GPS lost and back (PX4 failure injection, SYS_FAILURE_EN=1) on the ground
    d.gps_events = []
    d.cmd(mavutil.mavlink.MAV_CMD_INJECT_FAILURE, mavutil.mavlink.FAILURE_UNIT_SENSOR_GPS, mavutil.mavlink.FAILURE_TYPE_OFF, 0)
    # SIH: the simulated receiver also follows SIM_GPS_USED (satellites in use; 0 → no fix)
    with d.lock:
        d.m.mav.param_set_send(d.target[0], 1, b"SIM_GPS_USED", 0, mavutil.mavlink.MAV_PARAM_TYPE_INT32)
    d.gps_events.append([round(time.time() - d.t0, 1), "gps off"])
    d.pump(20)
    d.cmd(mavutil.mavlink.MAV_CMD_INJECT_FAILURE, mavutil.mavlink.FAILURE_UNIT_SENSOR_GPS, mavutil.mavlink.FAILURE_TYPE_OK, 0)
    with d.lock:
        d.m.mav.param_set_send(d.target[0], 1, b"SIM_GPS_USED", 10, mavutil.mavlink.MAV_PARAM_TYPE_INT32)
    d.gps_events.append([round(time.time() - d.t0, 1), "gps ok"])
    d.pump(25)
    return requested


def run_ap(d, out):
    d.pump(15)
    requested = []
    for name in ["STABILIZE", "ALT_HOLD", "LOITER", "POSHOLD", "GUIDED", "BRAKE", "AUTO", "LAND", "RTL", "STABILIZE", "STABILIZE"]:
        requested.append(name)
        d.ap_mode(name)
        d.pump(7)
    return requested


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("fw", choices=["px4", "ap"])
    ap.add_argument("--conn", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    d = Driver(a.conn, "px4" if a.fw == "px4" else "ap")
    ok = d.wait_heartbeat()
    requested = []
    if ok:
        requested = run_px4(d, a.out) if a.fw == "px4" else run_ap(d, a.out)
    d.stop = True
    res = {"fw": a.fw, "heartbeat": ok, "requested": requested, "reported": d.reported, "gps_events": getattr(d, "gps_events", [])}
    json.dump(res, open(os.path.join(a.out, "field-%s-modes.json" % a.fw), "w"), indent=1)
    print(json.dumps(res), flush=True)


if __name__ == "__main__":
    main()
