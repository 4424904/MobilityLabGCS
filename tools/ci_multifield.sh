#!/usr/bin/env bash
# v1.3.15 multi-vehicle field test — four PX4 SIH quadcopters on INDEPENDENT links, as in the field
# (each aircraft with its own telemetry radio), plus the same-ID cases.
#   usage: ci_multifield.sh <MobilityLabGCS*.AppImage | build-dir> <output-dir> <px4-sitl-dir> [phases]
#
#   field4   UAV 1..4 each on its own UDP link (14550, 14551, 14553, 14554) — like four radio pairs
#            (serial links: a Linux pseudo-terminal rejects the modem ioctls a USB radio accepts, so QGC's serial
#            code keeps reopening it — not representative; the serial path is a real-hardware check, ML-GCS-TC-004)
#            RC (MAVLink manual control as PX4's manual input) on for all; UAV 2's transmitter OFF→ON three times;
#            UAV 1 telemetry cut 20 s; UAV 2 FC restart; command target moved to UAV 3; UAV 4's serial link
#            removed (target must stay on UAV 3); UAV 3's serial link removed (target change announced)
#   dup2     UAV A on UDP 14550 and UAV B on UDP 14551, both SYSID 1
#   dupser   (not in the default list) UAV A on UDP, UAV B on a pseudo-terminal serial port, both SYSID 1
#   dupsync  as dup2, both PX4 started within a second (similar boot clocks: found by position, v1.3.16)
#   dup1     both SYSID 1 on ONE link (two air radios on one NETID)
#   (field4 also runs the guided transmitter check on UAV 4 and reads the parameter comparison, v1.3.16)
#   wifi2    v1.3.17: UAV 1 and 2 through ONE Wi-Fi bridge (tools/udp_bridge.py: both aircraft reach the GCS from one
#            address, as with one Wi-Fi modem both are paired to; ML_TEST_WIFI_NET makes the loopback sender count as
#            Wi-Fi — real Wi-Fi interface detection is a field check). Before they start:
#            a program named QGroundControl is running (another ground-control program) and nothing arrives on UDP.
#            Then the connection info (route, sender per vehicle, FC equipment) and UAV 2's telemetry dropping 3 times.
#   tpl2     v1.3.19: example mission "나란히 직선 왕복" at half size for UAV 1 and 2 (lines 7.5 m apart, altitude
#            step 3 m, so they fly side by side within the spacing warning), checked, sent (read back), started with the panel's start command, flown and landed; status
#            read-out and battery briefing while flying; the spacing warning when their paths cross.
#   form2    v1.3.19: formation example "편대 사각 이동" for UAV 1 and 2 (10 m apart, per-leg speeds): sent, started,
#            both wait at their start points and are released together ([편대 출발]); positions sampled every second — the
#            two must keep about 10 m apart while they fly the square; both land.
# Pass/fail per phase from the GCS log (tools/multifield_check.py). Screens and logs in <output-dir>.
set -u
APP_IN="$1"; OUT="$2"; PX4="$3"; PHASES="${4:-field4 wifi2 tpl2 form2 dup2 dupsync dup1}"
HERE="$(cd "$(dirname "$0")" && pwd)"
WORK="$(mktemp -d)"
mkdir -p "$OUT"
if [[ -f "$APP_IN" ]]; then
    chmod +x "$APP_IN"; (cd "$WORK" && "$APP_IN" --appimage-extract > /dev/null); BIN="$WORK/squashfs-root/AppRun"; KILLPAT="$WORK/squashfs-root"
else
    BIN="$(find "$APP_IN" -maxdepth 3 -type f -name MobilityLabGCS -perm -u+x | head -n1)"; KILLPAT="$BIN"
fi
sudo usermod -a -G dialout "$USER" || true
python3 -m pip install --quiet pymavlink pillow 2>/dev/null || python3 -m pip install --quiet --break-system-packages pymavlink pillow
shot () { python3 -c "from PIL import ImageGrab; ImageGrab.grab(xdisplay='$1').save('$2')" || true; }
# (serial links: PX4's UDP output bridged onto pseudo-terminals with socat, see serbridge)
# PX4 SITL forces MAV_SYS_ID = instance + 1 in its start script: PX4_SYSID overrides it (same-ID phases)
sed -i 's/^param set MAV_SYS_ID \$((px4_instance+1))$/param set MAV_SYS_ID ${PX4_SYSID:-$((px4_instance+1))}/' "$PX4/etc/init.d-posix/rcS"
grep -q 'PX4_SYSID' "$PX4/etc/init.d-posix/rcS" || echo "::warning::rcS MAV_SYS_ID line not patched"

seed () {   # seed "<udp port>..." "<serial path>..."   (real newlines: printf must not see "\name" as an escape)
    rm -rf "$HOME/.config/MobilityLab"; mkdir -p "$HOME/.config/MobilityLab"
    local n=0 lines=()
    for p in $1; do
        lines+=("Link$n\\name=Radio UDP $p" "Link$n\\type=1" "Link$n\\auto=true" "Link$n\\high_latency=false" "Link$n\\port=$p" "Link$n\\hostCount=0"); n=$((n+1)); done
    for s in $2; do
        lines+=("Link$n\\name=Radio $(basename "$s")" "Link$n\\type=0" "Link$n\\auto=true" "Link$n\\high_latency=false" "Link$n\\portName=$s"
                "Link$n\\baud=57600" "Link$n\\dataBits=8" "Link$n\\flowControl=0" "Link$n\\stopBits=1" "Link$n\\parity=0"); n=$((n+1)); done
    for f in MobilityLabGCS.ini MobilityLabGCS.conf; do
        printf '%s\n' "[FlightMap]" "mapProvider=Esri" "mapType=World Satellite" > "$HOME/.config/MobilityLab/$f"
        [[ $n -gt 0 ]] && printf '%s\n' "[LinkConfigurations]" "count=$n" "${lines[@]}" >> "$HOME/.config/MobilityLab/$f"
    done
    echo "--- seeded links"; sed -n '/LinkConfigurations/,$p' "$HOME/.config/MobilityLab/MobilityLabGCS.ini" | grep -E "count|name|port"
}
ipt () { sudo iptables "$@" 2>/dev/null; sudo conntrack -D -p udp > /dev/null 2>&1 || true; }
redirect () { ipt -t nat -"$1" OUTPUT -o lo -p udp --sport $((18570 + $2)) --dport 14550 -j DNAT --to-destination "127.0.0.1:$3"; }
blockudp () { ipt -"$1" INPUT -i lo -p udp --sport $((18570 + $2)) -j DROP; ipt -"$1" INPUT -i lo -p udp --dport $((18570 + $2)) -j DROP; }
serbridge () {   # serbridge <instance> <name>: PX4 instance's GCS MAVLink (udp) → a serial port /tmp/ttyML<name>b
    # PX4 SITL sends its GCS MAVLink from udp 18570+i to 14550; that is redirected to 14560+i, where socat relays
    # it to a pseudo-terminal the GCS opens as a serial port (57600) — a serial byte stream like a USB radio
    local i="$1" port=$((14560 + $1))
    redirect A "$i" "$port"
    # the pty first: it exists at once (the GCS opens it at start-up), socat then waits for PX4's first packet
    socat -d -d "pty,raw,echo=0,link=/tmp/ttyML$2b" "UDP4-LISTEN:$port,reuseaddr" > "$OUT/socat-$2.log" 2>&1 &
    echo $!
}
start_px4 () {  # start_px4 <instance> <sysid> <lon> <tag>
    local i="$1" id="$2" lon="$3" tag="$4"
    rm -rf "$PX4/rootfs$i"; mkdir -p "$PX4/rootfs$i"
    (cd "$PX4/rootfs$i" && env PX4_SIM_MODEL=sihsim_quadx PX4_SYSID="$id" PX4_PARAM_COM_RC_IN_MODE=1 PX4_PARAM_COM_RC_LOSS_T=0.5 \
        PX4_PARAM_NAV_RCL_ACT=0 PX4_PARAM_NAV_DLL_ACT=0 PX4_PARAM_SIH_LOC_LAT0=37.2100856 PX4_PARAM_SIH_LOC_LON0="$lon" \
        ../bin/px4 -i "$i" -d ../etc) > "$OUT/$tag-px4-$i.log" 2>&1 &
}
gcs_start () {  # gcs_start <tag>
    DISP=":$((80 + RANDOM % 9))"
    Xvfb "$DISP" -screen 0 1920x1080x24 -nolisten tcp & XV=$!
    sleep 2
    CMDF="$WORK/cmd-$1.txt"; : > "$CMDF"      # test commands (MLTestCmd.qml): select / close a vehicle
    sg dialout -c "DISPLAY='$DISP' ${GCS_ENV:-} QT_QPA_PLATFORM=xcb LIBGL_ALWAYS_SOFTWARE=1 MLGCS_NO_ONBOARDING=1 ML_TEST_CMDFILE='$CMDF' QML_XHR_ALLOW_FILE_READ=1 nice -n 10 '$BIN' > '$OUT/$1-app.log' 2>&1" & APP=$!
    sleep 12
    DISPLAY="$DISP" xdotool search --onlyvisible --name ".*" 2>/dev/null | while read -r w; do
        DISPLAY="$DISP" xdotool windowmove "$w" 0 0 windowsize "$w" 100% 100% || true; done
    DISPLAY="$DISP" xdotool key Escape 2>/dev/null || true
}
# (only this run's processes: a bare "MobilityLabGCS" pattern would also match this script's own arguments)
gcs_stop () { pkill -f "bin/px4"; pkill -f rc_toggle.py; sleep 2; pkill -f "$KILLPAT"; sleep 2; pkill -9 -f "$KILLPAT"; kill "$XV" 2>/dev/null; pkill socat; sleep 1; }
at () { local t="$1"; local now=$(( $(date +%s) - T0 )); [[ $t -gt $now ]] && sleep $(( t - now )); }

rc=0
for ph in $PHASES; do
    echo "=================== $ph"
    case "$ph" in
    field4)
        seed "14551 14553 14554" ""
        redirect A 1 14551; redirect A 2 14553; redirect A 3 14554     # each PX4 on its own link
        gcs_start "$ph"; T0=$(date +%s)
        start_px4 0 1 126.8307462 "$ph"; start_px4 1 2 126.8309154 "$ph"; start_px4 2 3 126.8310846 "$ph"; start_px4 3 4 126.8312538 "$ph"
        echo "T+$(( $(date +%s) - T0 )) PX4 x4 started" >> "$OUT/$ph-timeline.txt"
        # transmitters (MAVLink manual control): UAV 2 OFF→ON three times, others on all the time
        at 20
        for i in 0 2; do python3 "$HERE/rc_toggle.py" $i $((i + 1)) "on:1" > "$OUT/$ph-rc-$((i + 1)).log" 2>&1 & done
        # UAV 4: on, then OFF 65-75 s and on again — the operator follows the guided transmitter check (started at 58 s)
        python3 "$HERE/rc_toggle.py" 3 4 "on:45,off:10,on:1" > "$OUT/$ph-rc-4.log" 2>&1 &
        python3 "$HERE/rc_toggle.py" 1 2 "on:25,off:15,on:15,off:15,on:15,off:15,on:1" > "$OUT/$ph-rc-2.log" 2>&1 &
        shot "$DISP" "$OUT/$ph-030.png"
        at 50; shot "$DISP" "$OUT/$ph-050-uav2-rc-off.png"
        at 58; echo "T+58 guided transmitter check UAV 4" >> "$OUT/$ph-timeline.txt"; echo "1 rccheck 4" >> "$CMDF"
        at 70; shot "$DISP" "$OUT/$ph-070-rccheck-uav4.png"
        at 112; shot "$DISP" "$OUT/$ph-112-uav2-rc-off3.png"
        at 120; echo "2 params 1" >> "$CMDF"
        # UAV 1 telemetry cut 20 s (radio out of range); the other three must not be affected
        at 130; echo "T+130 UAV1 telemetry cut" >> "$OUT/$ph-timeline.txt"; blockudp A 0
        at 145; shot "$DISP" "$OUT/$ph-145-uav1-cut.png"
        at 150; echo "T+150 UAV1 telemetry restored" >> "$OUT/$ph-timeline.txt"; blockudp D 0
        # UAV 2 FC restart (power cycle)
        at 165; echo "T+165 UAV2 FC restart" >> "$OUT/$ph-timeline.txt"
        # power cycle: the old PX4 must be gone (it keeps sending while it shuts down), then 5 s off
        pkill -f "px4 -i 1 "; pkill -f "rc_toggle.py 1 2"
        for w in $(seq 1 20); do pgrep -f "px4 -i 1 " > /dev/null || break; sleep 0.5; done
        pkill -9 -f "px4 -i 1 " 2>/dev/null; sleep 5; start_px4 1 2 126.8309154 "$ph-restart"
        sleep 6; python3 "$HERE/rc_toggle.py" 1 2 "on:1" > "$OUT/$ph-rc-2b.log" 2>&1 &
        # operator selects UAV 3 as the command target (Ctrl+Tab steps through the vehicles)
        at 200; echo "T+200 operator: command target -> UAV 3" >> "$OUT/$ph-timeline.txt"
        echo "3 select 3" >> "$CMDF"
        # UAV 4's radio unplugged (its link closes, the vehicle is removed): the target must stay on UAV 3
        at 215; echo "T+215 UAV4 link closed (radio unplugged)" >> "$OUT/$ph-timeline.txt"; echo "4 close 4" >> "$CMDF"
        at 230; shot "$DISP" "$OUT/$ph-230-uav4-removed.png"
        # UAV 3's radio unplugged: the command target itself goes away — the change must be announced
        at 240; echo "T+240 UAV3 (command target) link closed" >> "$OUT/$ph-timeline.txt"; echo "5 close 3" >> "$CMDF"
        at 255; shot "$DISP" "$OUT/$ph-255-target-removed.png"
        gcs_stop
        redirect D 1 14551; redirect D 2 14553; redirect D 3 14554
        ;;
    wifi2)
        seed "" ""
        cp /bin/sleep "$WORK/QGroundControl"; "$WORK/QGroundControl" 75 & FAKE=$!     # another GCS program running
        GCS_ENV="ML_TEST_WIFI_NET=127.0.0.0/8" gcs_start "$ph"; T0=$(date +%s)
        at 25; echo "T+25 no vehicle yet, QGroundControl running" >> "$OUT/$ph-timeline.txt"; echo "1 conninfo 0" >> "$CMDF"
        at 27; shot "$DISP" "$OUT/$ph-027-nothing-connects.png"
        at 28; kill "$FAKE" 2>/dev/null; echo "T+28 QGroundControl closed" >> "$OUT/$ph-timeline.txt"
        python3 "$HERE/udp_bridge.py" 14560 14599 > "$OUT/$ph-bridge.log" 2>&1 & BR=$!
        redirect A 0 14560; redirect A 1 14560                                       # both aircraft → the one bridge
        at 30; start_px4 0 1 126.8307462 "$ph"; start_px4 1 2 126.8309154 "$ph"
        echo "T+30 PX4 x2 started behind one Wi-Fi bridge (GCS sees 127.0.0.1:14599)" >> "$OUT/$ph-timeline.txt"
        at 50; for i in 0 1; do python3 "$HERE/rc_toggle.py" $i $((i + 1)) "on:1" > "$OUT/$ph-rc-$((i + 1)).log" 2>&1 & done
        at 75; echo "2 conninfo 1" >> "$CMDF"; echo "3 conninfo 2" >> "$CMDF"; echo "4 connpanel 1" >> "$CMDF"
        at 79; shot "$DISP" "$OUT/$ph-079-connection-info.png"; echo "5 connpanel 0" >> "$CMDF"
        # UAV 2's telemetry drops three times (weak Wi-Fi): "unstable" once, UAV 1 unaffected
        for k in 0 1 2; do
            at $((85 + k * 16)); echo "T+$((85 + k * 16)) UAV2 telemetry cut" >> "$OUT/$ph-timeline.txt"; blockudp A 1
            at $((93 + k * 16)); blockudp D 1
        done
        at 140; echo "6 conninfo 2" >> "$CMDF"; echo "7 conninfo 1" >> "$CMDF"
        at 143; shot "$DISP" "$OUT/$ph-143-after-drops.png"
        gcs_stop; kill "$BR" 2>/dev/null; redirect D 0 14560; redirect D 1 14560; tail -n 3 "$OUT/$ph-bridge.log"
        ;;
    tpl2)
        seed "" ""
        gcs_start "$ph"; T0=$(date +%s)
        start_px4 0 1 126.8307462 "$ph"; start_px4 1 2 126.8309154 "$ph"
        at 8; for i in 0 1; do python3 "$HERE/rc_toggle.py" $i $((i + 1)) "on:1" > "$OUT/$ph-rc-$((i + 1)).log" 2>&1 & done
        at 45; echo "1 tpl t2_parallel 1,2 0.5 10 3" >> "$CMDF"; echo "2 tplsend t2_parallel 1,2 0.5 10 3" >> "$CMDF"
        echo "T+45 example mission t2_parallel (x0.5) sent to UAV 1, 2" >> "$OUT/$ph-timeline.txt"
        at 58; echo "3 tplopen 1" >> "$CMDF"
        at 61; shot "$DISP" "$OUT/$ph-061-example-missions.png"; echo "4 tplopen 0" >> "$CMDF"
        at 64; echo "5 tplstart 1,2" >> "$CMDF"; echo "T+64 mission start (UAV 1, 2)" >> "$OUT/$ph-timeline.txt"
        at 95; echo "6 status 1" >> "$CMDF"
        at 100; echo "7 brief 0" >> "$CMDF"; shot "$DISP" "$OUT/$ph-100-flying.png"
        at 230; shot "$DISP" "$OUT/$ph-230-landed.png"
        gcs_stop
        ;;
    form2)
        seed "" ""
        gcs_start "$ph"; T0=$(date +%s)
        start_px4 0 1 126.8307462 "$ph"; start_px4 1 2 126.8309154 "$ph"
        at 8; for i in 0 1; do python3 "$HERE/rc_toggle.py" $i $((i + 1)) "on:1" > "$OUT/$ph-rc-$((i + 1)).log" 2>&1 & done
        at 45; echo "1 tpl f2_square 1,2 1 10 4" >> "$CMDF"; echo "2 tplsend f2_square 1,2 1 10 4" >> "$CMDF"
        at 58; echo "3 tplopen 1" >> "$CMDF"
        at 61; shot "$DISP" "$OUT/$ph-061-formation.png"; echo "4 tplopen 0" >> "$CMDF"
        at 64; echo "5 tplstart 1,2" >> "$CMDF"; echo "T+64 formation start" >> "$OUT/$ph-timeline.txt"
        # [편대 출발] as the operator would: tried every 2 s, accepted once both wait at their start points
        n=6; for t in $(seq 70 1 200); do at $t; echo "$n pos 1,2" >> "$CMDF"; n=$((n + 1)); if [ $((t % 2)) -eq 0 ] && [ "$t" -le 140 ]; then echo "$n formgo 0" >> "$CMDF"; n=$((n + 1)); fi; done
        at 120; shot "$DISP" "$OUT/$ph-120-formation-flying.png"
        at 240; gcs_stop
        ;;
    dup2)
        seed "14551" ""; redirect A 1 14551
        gcs_start "$ph"; T0=$(date +%s)
        start_px4 0 1 126.8307462 "$ph"; sleep 7; start_px4 1 1 126.8309154 "$ph"      # booted 7 s apart
        at 70; shot "$DISP" "$OUT/$ph-070.png"; at 95; shot "$DISP" "$OUT/$ph-095.png"
        gcs_stop; redirect D 1 14551
        ;;
    dupsync)
        seed "14551" ""; redirect A 1 14551
        gcs_start "$ph"; T0=$(date +%s)
        start_px4 0 1 126.8307462 "$ph"; start_px4 1 1 126.8309154 "$ph"     # same moment: boot clocks alike
        at 70; shot "$DISP" "$OUT/$ph-070.png"; at 95; shot "$DISP" "$OUT/$ph-095.png"
        gcs_stop; redirect D 1 14551
        ;;
    dupser)
        p3=$(serbridge 2 3); sleep 1
        seed "" "/tmp/ttyML3b"
        gcs_start "$ph"; T0=$(date +%s)
        start_px4 0 1 126.8307462 "$ph"; sleep 7; start_px4 2 1 126.8310846 "$ph"
        at 75; shot "$DISP" "$OUT/$ph-075.png"; at 100; shot "$DISP" "$OUT/$ph-100.png"
        gcs_stop; redirect D 2 14562
        ;;
    dup1)
        seed "" ""
        gcs_start "$ph"; T0=$(date +%s)
        start_px4 0 1 126.8307462 "$ph"; sleep 7; start_px4 1 1 126.8309154 "$ph"
        at 70; shot "$DISP" "$OUT/$ph-070.png"; at 95; shot "$DISP" "$OUT/$ph-095.png"
        gcs_stop
        ;;
    esac
    python3 "$HERE/multifield_check.py" "$ph" "$OUT" || rc=1
    echo "--- $ph: timeline"; cat "$OUT/$ph-timeline.txt" 2>/dev/null
    echo "--- $ph: GCS link / target / voice log"
    grep -haE "MLLINK|MLDUP|MLTARGET|MLCONN(PROB|PROG|UNSTABLE|ERR| vehicle)|MLMISSION|MLTPL|MLASSIST|MLFORM|MLVOICE (queue|play|say|hold|interrupt|stale|drop)" "$OUT/$ph-app.log" | grep -vE "gps_ok|sys_start|mode_" | sed -E 's/ - MobilityLab\.[A-Za-z]+ - .*//' | cut -c1-160 | head -n 120
    echo "--- $ph: serial bridges / RC emulator"; tail -n 4 "$OUT"/socat-*.log 2>/dev/null; tail -n 8 "$OUT/$ph-rc-2.log" 2>/dev/null
    grep -haE "Opening port|Could not open|SerialLink" "$OUT/$ph-app.log" | cut -c1-160 | head -n 6
done
exit $rc
