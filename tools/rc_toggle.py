#!/usr/bin/env python3
"""Stand-in for a radio transmitter: sends MANUAL_CONTROL to one PX4 SITL instance (COM_RC_IN_MODE=1 makes
PX4 treat it as its manual control input, so PX4 reports it exactly like an RC receiver in SYS_STATUS).

    rc_toggle.py <px4 instance> <sysid> <schedule>
    schedule: comma-separated "on:SECONDS" / "off:SECONDS" from now; the last entry repeats forever
    e.g.  on:20,off:15,on:15,off:15,on:15,off:15,on:1
Prints one line per switch ("RC <sysid> ON at 12.3 s") so the test log shows when the transmitter changed.
"""
import socket
import sys
import time

from pymavlink.dialects.v20 import common as mavlink


def main():
    inst, sysid, sched = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
    steps = [(s.split(":")[0], float(s.split(":")[1])) for s in sched.split(",")]
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    dest = ("127.0.0.1", 14580 + inst)             # PX4 SITL onboard/offboard MAVLink port of that instance
    mav = mavlink.MAVLink(None, srcSystem=200 + inst, srcComponent=mavlink.MAV_COMP_ID_MISSIONPLANNER)
    t0 = time.monotonic()
    i = 0
    state, until = steps[0][0], steps[0][1]
    print(f"RC {sysid} {state.upper()} at 0.0 s", flush=True)
    last_hb = 0.0
    while True:
        now = time.monotonic() - t0
        if now >= until and i + 1 < len(steps):
            i += 1
            state = steps[i][0]
            until = now + steps[i][1]
            print(f"RC {sysid} {state.upper()} at {now:.1f} s", flush=True)
        if now - last_hb > 1.0:
            sock.sendto(mav.heartbeat_encode(mavlink.MAV_TYPE_GCS, mavlink.MAV_AUTOPILOT_INVALID, 0, 0, 0).pack(mav), dest)
            last_hb = now
        if state == "on":
            msg = mav.manual_control_encode(sysid, 0, 0, 500, 0, 0)
            sock.sendto(msg.pack(mav), dest)
        time.sleep(0.05)


if __name__ == "__main__":
    main()
