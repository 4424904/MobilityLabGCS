#!/usr/bin/env bash
# Multi-vehicle connection diagnostic (v1.3.15).
#   usage: ci_twolink.sh <MobilityLabGCS*.AppImage | build-dir> <output-dir> <px4-sitl-dir> [phases]
#
# Field setup: two X500, each with its own telemetry radio pair → two links into the GCS.
# The CI ACACT cases only cover ONE link carrying two vehicles with different SYSIDs. This script runs
# two PX4 SIH quadcopters in four phases (fresh GCS each time):
#   2link-diff   two links (udp 14550 / 14551), SYSID 1 and 2           — expected: 2 vehicles
#   2link-same   two links, both SYSID 1 (factory default)              — the likely field case
#   1link-same   one link, both SYSID 1 (two air radios, same NETID)
#   1link-diff   one link, SYSID 1 and 2 (what CI already covers)       — baseline
# The second link is a saved UDP link (port 14551, auto-connect); PX4 instance 1's packets to 14550 are
# redirected there with an iptables DNAT rule, so each PX4 has its own link like a radio pair.
set -u
APP_IN="$1"; OUT="$2"; PX4="$3"; PHASES="${4:-1link-diff 1link-same 2link-diff 2link-same}"
HERE="$(cd "$(dirname "$0")" && pwd)"
WORK="$(mktemp -d)"
mkdir -p "$OUT"
if [[ -f "$APP_IN" ]]; then
    chmod +x "$APP_IN"; (cd "$WORK" && "$APP_IN" --appimage-extract > /dev/null); BIN="$WORK/squashfs-root/AppRun"
else
    BIN="$(find "$APP_IN" -maxdepth 3 -type f -name MobilityLabGCS -perm -u+x | head -n1)"
fi
# PX4 SITL forces MAV_SYS_ID = instance + 1 in its start script: let PX4_SYSID override it (same-SYSID phases)
sed -i 's/^param set MAV_SYS_ID \$((px4_instance+1))$/param set MAV_SYS_ID ${PX4_SYSID:-$((px4_instance+1))}/' "$PX4/etc/init.d-posix/rcS"
grep -n "MAV_SYS_ID" "$PX4/etc/init.d-posix/rcS"
python3 -m pip install --quiet pillow 2>/dev/null || python3 -m pip install --quiet --break-system-packages pillow
shot () { python3 -c "from PIL import ImageGrab; ImageGrab.grab(xdisplay='$1').save('$2')" || true; }

seed () {   # $1 = 1 → add the second UDP link (port 14551)
    rm -rf "$HOME/.config/MobilityLab"; mkdir -p "$HOME/.config/MobilityLab"
    for f in MobilityLabGCS.ini MobilityLabGCS.conf; do
        printf '[FlightMap]\nmapProvider=Esri\nmapType=World Satellite\n' > "$HOME/.config/MobilityLab/$f"
        if [[ "$1" == 1 ]]; then
            printf '[LinkConfigurations]\ncount=1\nLink0\\name=Radio 2 (udp 14551)\nLink0\\type=1\nLink0\\auto=true\nLink0\\high_latency=false\nLink0\\port=14551\nLink0\\hostCount=0\n' >> "$HOME/.config/MobilityLab/$f"
        fi
    done
}

nat () {    # nat add|del : PX4 instance 1 (udp 18571) → GCS port 14551
    local op=-A; [[ "$1" == del ]] && op=-D
    sudo iptables -t nat $op OUTPUT -o lo -p udp --sport 18571 --dport 14550 -j DNAT --to-destination 127.0.0.1:14551 2>/dev/null
    sudo conntrack -D -p udp > /dev/null 2>&1 || true      # no stale redirect into the next phase
}

start_px4 () {  # start_px4 <instance> <sysid> <lon> <tag>
    local i="$1" id="$2" lon="$3" tag="$4"
    rm -rf "$PX4/rootfs$i"; mkdir -p "$PX4/rootfs$i"
    (cd "$PX4/rootfs$i" && env PX4_SIM_MODEL=sihsim_quadx PX4_SYSID="$id" PX4_PARAM_COM_RC_IN_MODE=4 \
        PX4_PARAM_NAV_RCL_ACT=0 PX4_PARAM_NAV_DLL_ACT=0 PX4_PARAM_SIH_LOC_LAT0=37.2100856 PX4_PARAM_SIH_LOC_LON0="$lon" \
        ../bin/px4 -i "$i" -d ../etc) > "$OUT/$tag-px4-$i.log" 2>&1 &
}

for ph in $PHASES; do
    disp=":$((80 + RANDOM % 9))"
    echo "=================== $ph on $disp"
    two=0; [[ "$ph" == 2link-* ]] && two=1
    id1=2; [[ "$ph" == *-same ]] && id1=1
    Xvfb "$disp" -screen 0 1920x1080x24 -nolisten tcp & xv=$!
    sleep 2
    seed "$two"
    [[ "$two" == 1 ]] && nat add
    DISPLAY="$disp" QT_QPA_PLATFORM=xcb LIBGL_ALWAYS_SOFTWARE=1 MLGCS_NO_ONBOARDING=1 \
        QT_LOGGING_RULES="Vehicle.MultiVehicleManager.debug=true;Vehicle.VehicleLinkManager.debug=true;Comms.LinkManager.debug=true" \
        nice -n 10 "$BIN" > "$OUT/$ph-app.log" 2>&1 & app=$!
    sleep 12
    DISPLAY="$disp" xdotool search --onlyvisible --name ".*" 2>/dev/null | while read -r w; do
        DISPLAY="$disp" xdotool windowmove "$w" 0 0 windowsize "$w" 100% 100% || true; done
    start_px4 0 1 126.8307462 "$ph"
    sleep 1
    start_px4 1 "$id1" 126.8309154 "$ph"
    for t in 20 45 90 120; do
        sleep $(( t - ${prev:-0} )); prev=$t
        shot "$disp" "$OUT/$ph-$t.png"
    done
    unset prev
    pkill -f "bin/px4"; sleep 3
    shot "$disp" "$OUT/$ph-after-px4-stop.png"
    kill "$app" 2>/dev/null; sleep 2; kill -9 "$app" 2>/dev/null
    [[ "$two" == 1 ]] && nat del
    kill "$xv" 2>/dev/null
    echo "--- $ph: PX4 SYSIDs"; grep -h "MAV_SYS_ID" "$OUT/$ph-px4-"*.log | head -n 4
    echo "--- $ph: vehicles / links (voice + MLDUP)"
    grep -haE "MLVOICE say|MLDUP|MLLINK" "$OUT/$ph-app.log" | cut -c1-200 | head -n 40
    echo "--- $ph: warnings (count by text, top 40)"
    grep -haE "Warning|Critical|qml:|TypeError|ReferenceError" "$OUT/$ph-app.log" | sed -E 's/^ *[0-9.]+ //; s/0x[0-9a-f]+/0x…/g; s/[0-9]+(\.[0-9]+)?/N/g' \
        | sort | uniq -c | sort -rn | head -n 40
    echo
done
