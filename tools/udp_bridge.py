#!/usr/bin/env python3
"""CI only (ci_multifield.sh wifi2): one Wi-Fi telemetry bridge carrying several aircraft.

    udp_bridge.py <listen port for the aircraft> <bridge port toward the GCS>

Every aircraft sends to <listen port>; the bridge forwards it all to the GCS (127.0.0.1:14550) from ONE address
(127.0.0.1:<bridge port>) — like one Wi-Fi modem that two aircraft are paired to. What the GCS sends back goes to
every aircraft the bridge has heard (MAVLink addressing picks the right one).
"""
import select
import socket
import sys

listen, bridge = int(sys.argv[1]), int(sys.argv[2])
gcs = ("127.0.0.1", 14550)
air = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
air.bind(("127.0.0.1", listen))
ground = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
ground.bind(("127.0.0.1", bridge))
peers = set()
n_up = n_down = 0
while True:
    ready, _, _ = select.select([air, ground], [], [], 5.0)
    if air in ready:
        data, addr = air.recvfrom(65535)
        if addr not in peers:
            peers.add(addr)
            print("aircraft side:", addr, flush=True)
        ground.sendto(data, gcs)
        n_up += 1
    if ground in ready:
        data, _ = ground.recvfrom(65535)
        for p in peers:
            air.sendto(data, p)
        n_down += 1
    if not ready:
        print(f"up {n_up} down {n_down} peers {sorted(peers)}", flush=True)
