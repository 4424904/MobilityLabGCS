#!/usr/bin/env bash
# SITL checks against MobilityLab GCS.
#   usage: ci_sitl.sh <build-dir | MobilityLabGCS*.AppImage> <output-dir> <px4-build-dir or ""> [case]
#   case: targets (default: 목표 조정 commands on ArduPilot + PX4)
#         s7duo | preflight | user | gcskill | linkloss | operator | modes  (ACACT, two PX4 SIH, see acact_sitl.py)
#         field  (v1.3.1) long PX4 SIH session: flight-mode changes, PX4 restarts, link cuts, operator disconnects,
#                plan editing + view switching all the while, then ArduCopter mode changes; memory samples;
#                the crash recorder self-test (field_sitl.py, field_check.py)
# Writes sitl-*.json, screenshots and logs to <output-dir>.
set -uo pipefail

APP_IN="$1"
OUT="$(mkdir -p "$2" && cd "$2" && pwd)"
PX4_BUILD="${3:-}"
CASE="${4:-targets}"
HERE="$(cd "$(dirname "$0")" && pwd)"
WORK="$(mktemp -d)"

if [[ -f "$APP_IN" && "$APP_IN" == *.AppImage ]]; then
    chmod +x "$APP_IN"
    (cd "$WORK" && "$APP_IN" --appimage-extract > /dev/null)
    BIN="$WORK/squashfs-root/AppRun"
    KILLPAT="$WORK/squashfs-root"
    echo "AppImage extracted: $BIN"
else
    BIN="$(find "$APP_IN" -maxdepth 3 -type f -name MobilityLabGCS -perm -u+x | head -n1)"
    KILLPAT="$BIN"
fi
[[ -z "$BIN" || ! -x "$BIN" ]] && { echo "::error::MobilityLabGCS not found in $APP_IN"; exit 1; }

# the GCS asks for serial-port permission otherwise (run through "sg dialout")
sudo usermod -a -G dialout "$USER" || true
python3 -m pip install --quiet pymavlink pillow || python3 -m pip install --quiet --break-system-packages pymavlink pillow

shot () { python3 -c "from PIL import ImageGrab; ImageGrab.grab(xdisplay='$1').save('$2')" || echo "screenshot failed: $2"; }

seed_settings () {
    rm -rf "$HOME/.config/MobilityLab"
    mkdir -p "$HOME/.config/MobilityLab"
    for f in MobilityLabGCS.ini MobilityLabGCS.conf; do
        printf '[FlightMap]\nmapProvider=Esri\nmapType=World Satellite\n' > "$HOME/.config/MobilityLab/$f"
    done
}

# ---- ArduCopter SITL binary -------------------------------------------------
get_arducopter () {
    local d="$WORK/ardupilot"
    mkdir -p "$d"
    for ch in stable latest; do
        if curl -fsSL -o "$d/arducopter" "https://firmware.ardupilot.org/Copter/$ch/SITL_x86_64_linux_gnu/arducopter"; then
            chmod +x "$d/arducopter"
            echo "ArduCopter SITL ($ch) downloaded" >&2
            break
        fi
    done
    curl -fsSL -o "$d/copter.parm" https://raw.githubusercontent.com/ArduPilot/ardupilot/master/Tools/autotest/default_params/copter.parm || true
    printf 'SERIAL1_PROTOCOL 2\nSERIAL1_BAUD 57\nSYSID_THISMAV 1\n' > "$d/extra.parm"
    [[ -x "$d/arducopter" ]] && echo "$d"
}

# ---- one run ------------------------------------------------------------------
# run_fw <fw> <command that starts the SITL, run in its own dir> <dir> <verifier link>
run_fw () {
    local fw="$1" start_cmd="$2" dir="$3" link="$4" extra_env="${5:-}"
    local disp=":$((80 + RANDOM % 9))"
    echo "=================== $fw on $disp"

    Xvfb "$disp" -screen 0 1920x1080x24 -nolisten tcp &
    local xvfb=$!
    sleep 2

    seed_settings
    sg dialout -c "$extra_env DISPLAY='$disp' QT_QPA_PLATFORM=xcb LIBGL_ALWAYS_SOFTWARE=1 ML_TEST_SETPOINTS=1 nice -n 10 '$BIN' > '$OUT/sitl-$fw-app.log' 2>&1" &
    sleep 10
    DISPLAY="$disp" xdotool search --onlyvisible --name ".*" 2>/dev/null | while read -r w; do
        DISPLAY="$disp" xdotool windowmove "$w" 0 0 windowsize "$w" 100% 100% || true
    done

    (cd "$dir" && eval "$start_cmd") > "$OUT/sitl-$fw-sim.log" 2>&1 &
    local sim=$!

    python3 "$HERE/sitl_check.py" --fw "$fw" --conn "$link" --out "$OUT" --timeout 450 > "$OUT/sitl-$fw-check.log" 2>&1 &
    local chk=$!

    local n=0
    while kill -0 "$chk" 2>/dev/null; do
        sleep 30
        n=$((n + 1))
        shot "$disp" "$OUT/sitl-$fw-$n.png"
        [[ $n -ge 15 ]] && break
    done
    wait "$chk"; local rc=$?
    shot "$disp" "$OUT/sitl-$fw-final.png"

    echo "--- $fw check log"
    tail -n 40 "$OUT/sitl-$fw-check.log"
    echo "--- $fw GCS test steps"
    grep -h "MLTEST" "$OUT/sitl-$fw-app.log" || echo "(no MLTEST lines)"

    kill "$sim" 2>/dev/null; pkill -f arducopter 2>/dev/null; pkill -f "bin/px4" 2>/dev/null
    pkill -f "$KILLPAT" 2>/dev/null; sleep 2; pkill -9 -f "$KILLPAT" 2>/dev/null
    kill "$xvfb" 2>/dev/null
    wait 2>/dev/null
    return $rc
}

status=0

# Simulator flake: a starved PX4 SIH reports "BARO #0 failed: TIMEOUT" and lands at once (not a GCS bug).
# When a case fails AND its PX4 log shows that, the first try is kept under try1/ and the case runs once more;
# a failure without that sign is never retried. The retry is written to bench-retries.txt for the report.
sih_flaked () { grep -qhE "BARO #0 failed: +TIMEOUT|No valid data from Baro" "$@" 2>/dev/null; }
keep_try1 () {   # keep_try1 <name> <files...>
    local name="$1"; shift
    mkdir -p "$OUT/try1-$name"; mv "$@" "$OUT/try1-$name/" 2>/dev/null || true
    echo "$name: PX4 SIH sensor timeout on the first try (logs in try1-$name/); case run again" >> "$OUT/bench-retries.txt"
    echo "::warning::$name: PX4 SIH sensor timeout (simulator) on the first try; running the case once more"
}

# ---- ACACT cases: two PX4 SIH quadcopters (oregon layout, D2 15 m east of D1, facing north) ------
start_app () {   # start_app <case> <log>   (case "modes" = the "user" flight with ML_TEST_UI_MODES=1)
    local drv="$1" modes=0
    if [[ "$1" == "modes" ]]; then drv="user"; modes=1; fi
    sg dialout -c "ML_TEST_UI_MODES=$modes ML_TEST_ACACT=1 ML_TEST_ACACT_N=2 ML_TEST_ACACT_CASE='$drv' ML_TEST_PLAN_DIR='$OUT/plans' DISPLAY='$disp' QT_QPA_PLATFORM=xcb LIBGL_ALWAYS_SOFTWARE=1 LP_NUM_THREADS=1 nice -n 19 taskset -c $GCS_CPUS '$BIN' > '$2' 2>&1" &
    sleep 10
    DISPLAY="$disp" xdotool search --onlyvisible --name ".*" 2>/dev/null | while read -r w; do
        DISPLAY="$disp" xdotool windowmove "$w" 0 0 windowsize "$w" 100% 100% || true
    done
}
wait_log () {    # wait_log <file> <regex> <timeout s>
    local end=$((SECONDS + $3))
    while (( SECONDS < end )); do grep -qE "$2" "$1" 2>/dev/null && return 0; sleep 0.2; done
    return 1
}
kill_app () { pkill -9 -f "$KILLPAT" 2>/dev/null; sleep 1; }
link () {        # link cut|restore <instance>: PX4 instance i talks to the GCS from udp 18570+i
    local port=$((18570 + $2)) op="-I"
    [[ "$1" == restore ]] && op="-D"
    sudo iptables $op INPUT -i lo -p udp --sport "$port" -j DROP
    sudo iptables $op INPUT -i lo -p udp --dport "$port" -j DROP
}

# CPU split: the GCS (software-rendered map, llvmpipe limited to one thread) on the last core at low priority,
# the two PX4 SIH instances on all cores at high priority. A starved SIH misses sensor updates
# ("BARO #0 failed: TIMEOUT") and PX4 lands at once ("Failsafe: blind land") — a test-bench artefact.
# (Pinning each PX4 instance to one core made it worse: each instance runs many threads.)
NCPU=$(nproc)
GCS_CPUS="$((NCPU - 1))"
echo "CPUs: $NCPU (GCS on $GCS_CPUS, PX4 on all)"

run_acact () {
    local c="$1"
    disp=":$((90 + RANDOM % 9))"
    echo "=================== ACACT case $c (2 x PX4 SIH) on $disp"
    Xvfb "$disp" -screen 0 1920x1080x24 -nolisten tcp &
    local xvfb=$!
    sleep 2
    seed_settings
    rm -rf "$HOME/Documents/MobilityLab/ACACT"
    python3 "$HERE/acact_sitl.py" --make-plans "$OUT/plans"
    local applog="$OUT/sitl-acact-$c-app.log"
    start_app "$c" "$applog"
    # same vehicle parameters as the original set_params.py, except what SITL has no hardware for (RC)
    local common="PX4_SIM_MODEL=sihsim_quadx PX4_PARAM_COM_OF_LOSS_T=1.0 PX4_PARAM_COM_OBL_RC_ACT=5 PX4_PARAM_NAV_ACC_RAD=2.0 \
PX4_PARAM_MPC_TKO_SPEED=1.0 PX4_PARAM_MPC_XY_CRUISE=3.0 PX4_PARAM_MIS_TAKEOFF_ALT=8.0 PX4_PARAM_RTL_CONE_ANG=0 \
PX4_PARAM_COM_RC_IN_MODE=4 PX4_PARAM_NAV_RCL_ACT=0 PX4_PARAM_COM_RCL_EXCEPT=7 PX4_PARAM_NAV_DLL_ACT=0 PX4_PARAM_SIM_BAT_DRAIN=1800"
    rm -rf "$PX4_BUILD/rootfs0" "$PX4_BUILD/rootfs1"; mkdir -p "$PX4_BUILD/rootfs0" "$PX4_BUILD/rootfs1"
    (cd "$PX4_BUILD/rootfs0" && eval "$common PX4_PARAM_SIH_LOC_LAT0=37.2100856 PX4_PARAM_SIH_LOC_LON0=126.8307462 PX4_PARAM_RTL_RETURN_ALT=20 ../bin/px4 -i 0 -d ../etc") > "$OUT/sitl-acact-$c-px4-0.log" 2>&1 &
    local p0=$!
    (cd "$PX4_BUILD/rootfs1" && eval "$common PX4_PARAM_SIH_LOC_LAT0=37.2100856 PX4_PARAM_SIH_LOC_LON0=126.8309154 PX4_PARAM_RTL_RETURN_ALT=26 ../bin/px4 -i 1 -d ../etc") > "$OUT/sitl-acact-$c-px4-1.log" 2>&1 &
    local p1=$!
    # the runner is small: keep the simulators ahead of the GCS's software-rendered map so the PX4 estimators
    # do not starve (seen as "Failsafe: blind land" right after takeoff on a loaded runner)
    # every thread of both PX4 processes (renice works per thread on Linux); again once all modules are up
    px4_prio () { for pid in $(pgrep -f "bin/px4"); do for t in /proc/$pid/task/*; do sudo renice -n -10 -p "${t##*/}" > /dev/null 2>&1; done; done; }
    sleep 2; px4_prio
    ( sleep 15; px4_prio ) &
    python3 "$HERE/acact_sitl.py" --out "$OUT" --case "$c" --app-log "$applog" --timeout 1200 > "$OUT/sitl-acact-$c-check.log" 2>&1 &
    local chk=$!

    # fault injection
    case "$c" in
        gcskill)
            (
                if wait_log "$applog" "MLACACT D[0-9]+ \| 회피 개입" 900; then
                    sleep 1
                    kill_app
                    date +%s.%N > "$OUT/gcs_killed_at"
                    echo "GCS killed (kill -9) during avoidance"
                    sleep 15
                    shot "$disp" "$OUT/sitl-acact-$c-after-kill.png"
                    start_app restart "$OUT/sitl-acact-$c-app-restart.log"
                    date +%s.%N > "$OUT/gcs_restarted_at"
                    echo "GCS restarted"
                fi
            ) &
            ;;
        linkloss)
            (
                if wait_log "$applog" "MLACACT D[0-9]+ \| 회피 개입" 900; then
                    sleep 1
                    link cut 1
                    date +%s.%N > "$OUT/link_cut_at"
                    echo "D2 link cut"
                    sleep 12
                    link restore 1
                    date +%s.%N > "$OUT/link_restored_at"
                    echo "D2 link restored"
                fi
            ) &
            ;;
    esac

    local n=0
    while kill -0 "$chk" 2>/dev/null; do
        sleep 20
        n=$((n + 1))
        shot "$disp" "$OUT/sitl-acact-$c-$n.png"
        [[ $n -ge 75 ]] && break
    done
    wait "$chk"; local rc=$?
    shot "$disp" "$OUT/sitl-acact-$c-final.png"
    echo "--- ACACT $c check"; cat "$OUT/sitl-acact-$c-check.log"
    echo "--- GCS ACACT events"; grep -h "MLACACT" "$OUT"/sitl-acact-$c-app*.log | sed 's/ - qml.*//' | grep -v "preflight D[0-9] 배터리"
    echo "--- PX4 failsafe / warnings"; grep -hiE -B2 -A2 "failsafe|warn|error|lost|land|battery|estimat" "$OUT"/sitl-acact-$c-px4-*.log | head -n 120
    [[ "$c" == linkloss ]] && link restore 1 2>/dev/null
    kill "$p0" "$p1" 2>/dev/null; pkill -f "bin/px4" 2>/dev/null
    pkill -f "$KILLPAT" 2>/dev/null; sleep 3; pkill -9 -f "$KILLPAT" 2>/dev/null
    # the GCS writes its own log + summary on exit
    cp -r "$HOME/Documents/MobilityLab/ACACT" "$OUT/acact-logs-$c" 2>/dev/null || true
    kill "$xvfb" 2>/dev/null
    wait 2>/dev/null
    return $rc
}


# ---- v1.3.1 field-style case -------------------------------------------------------------------------
run_field () {
    disp=":$((70 + RANDOM % 9))"
    echo "=================== field case on $disp"
    Xvfb "$disp" -screen 0 1920x1080x24 -nolisten tcp &
    local xvfb=$!
    sleep 2
    seed_settings
    # v1.3.2: voice pack with a real (null-sink) audio output, as in the demo case
    printf '\n[MLVoice]\npack=ci-base\nenabled=true\n' >> "$HOME/.config/MobilityLab/MobilityLabGCS.ini"
    sudo DEBIAN_FRONTEND=noninteractive apt-get -o Acquire::Retries=3 install -y -qq --no-install-recommends pulseaudio pulseaudio-utils > /dev/null 2>&1 || true
    python3 -m pip install --quiet numpy 2>/dev/null || python3 -m pip install --quiet --break-system-packages numpy
    local VP; VP="$(mktemp -d)"
    if git clone -q --depth 1 -b voice-base "https://github.com/${GITHUB_REPOSITORY:-4424904/MobilityLabGCS}.git" "$VP/vb" 2>/dev/null; then
        (cd "$VP" && unzip -q vb/base_wav.zip)
        python3 "$HERE/voice/build_pack.py" "$HERE/voice/phrases.json" "$VP/base" "$VP/packs/ci-base" ci-base "CI base speech" "CI" > "$OUT/voicepack-build.txt" 2>&1 || echo "::warning::field: voice pack build failed (see voicepack-build.txt)"
    fi
    export MLGCS_VOICEPACK_DIR="$VP/packs"
    pulseaudio --start --exit-idle-time=-1 > /dev/null 2>&1 || true
    pactl load-module module-null-sink sink_name=mlnull > /dev/null 2>&1 && pactl set-default-sink mlnull 2>/dev/null || true
    local logs="$HOME/.local/share/MobilityLab/MobilityLabGCS/Logs"
    rm -rf "$logs" "$HOME/.local/share/MobilityLab/MobilityLabGCS/Autosave"
    local applog="$OUT/sitl-field-app.log"
    local T0=$(date +%s)
    # operator Disconnect cycles from 5 min to 17 min (after the PX4 mode sequence, before ArduPilot)
    sg dialout -c "MLGCS_VOICEPACK_DIR='$MLGCS_VOICEPACK_DIR' MLGCS_NO_ONBOARDING=1 ML_TEST_FIELD=1 ML_TEST_FIELD_DISCONNECT=300-1020 DISPLAY='$disp' QT_QPA_PLATFORM=xcb LIBGL_ALWAYS_SOFTWARE=1 LP_NUM_THREADS=1 nice -n 19 taskset -c $GCS_CPUS '$BIN' > '$applog' 2>&1" &
    sleep 12
    DISPLAY="$disp" xdotool search --onlyvisible --name ".*" 2>/dev/null | while read -r w; do
        DISPLAY="$disp" xdotool windowmove "$w" 0 0 windowsize "$w" 100% 100% || true
    done
    local gpid
    # the program itself (process name MobilityLabGCS; started through sg, so /proc/<pid>/exe is not readable)
    for i in $(seq 1 20); do
        gpid="$(pgrep -n -x MobilityLabGCS || pgrep -n -f 'usr/bin/MobilityLabGCS' || true)"
        [[ -n "$gpid" ]] && break; sleep 1
    done
    echo "GCS pid $gpid"
    ( while kill -0 "$gpid" 2>/dev/null; do echo "$(date +%s) $(awk '/VmRSS/{print $2}' /proc/$gpid/status 2>/dev/null) $(ps -o %cpu= -p $gpid)" >> "$OUT/field-rss.txt"; sleep 15; done ) &
    local px4common="PX4_SIM_MODEL=sihsim_quadx PX4_PARAM_COM_RC_IN_MODE=1 PX4_PARAM_NAV_RCL_ACT=0 PX4_PARAM_COM_RCL_EXCEPT=7 \
PX4_PARAM_NAV_DLL_ACT=0 PX4_PARAM_COM_OF_LOSS_T=2.0 PX4_PARAM_COM_OBL_RC_ACT=5 PX4_PARAM_MIS_TAKEOFF_ALT=8.0 PX4_PARAM_SIM_BAT_DRAIN=3600 \
PX4_PARAM_SIH_LOC_LAT0=37.2100856 PX4_PARAM_SIH_LOC_LON0=126.8307462 PX4_PARAM_RTL_RETURN_ALT=20 PX4_PARAM_SYS_FAILURE_EN=1"
    px4_prio () { for pid in $(pgrep -f "bin/px4"); do for t in /proc/$pid/task/*; do sudo renice -n -10 -p "${t##*/}" > /dev/null 2>&1; done; done; }
    start_px4 () {
        local i="${1:-0}"
        rm -rf "$PX4_BUILD/rootfs$i"; mkdir -p "$PX4_BUILD/rootfs$i"
        local extra=""; [[ "$i" != 0 ]] && extra="PX4_PARAM_SIH_LOC_LAT0=37.2102856 PX4_PARAM_SIH_LOC_LON0=126.8309462"
        (cd "$PX4_BUILD/rootfs$i" && eval "$px4common $extra ../bin/px4 -i $i -d ../etc") >> "$OUT/sitl-field-px4-$i.log" 2>&1 &
        sleep 2; px4_prio; ( sleep 15; px4_prio ) &
    }
    start_px4
    wait_log "$applog" "MLVOICE queue connected" 120 || echo "::warning::GCS did not report the PX4 connection"
    # 1. flight-mode changes on PX4 (the FC reports them; the GCS must announce each change once)
    python3 "$HERE/field_sitl.py" px4 --conn udpin:0.0.0.0:14540 --out "$OUT" > "$OUT/field-px4-driver.log" 2>&1
    shot "$disp" "$OUT/sitl-field-1-px4.png"
    # 2. PX4 restarts (power cycle of the vehicle) and link cuts, while the operator side keeps editing
    for i in 1 2 3 4; do
        pkill -9 -f "bin/px4"; sleep 15; start_px4; sleep 35
        echo "PX4 restart $i done"
    done
    for i in 1 2; do link cut 0; sleep 12; link restore 0; sleep 25; echo "link cut $i done"; done
    shot "$disp" "$OUT/sitl-field-2-reconnect.png"
    # 3. connected, telemetry flowing, editing + operator disconnects going on; a second vehicle joins and
    #    leaves twice (multi-vehicle connect / disconnect)
    local soak="${FIELD_SOAK:-420}"
    local n=0
    while (( n * 30 < soak )); do
        sleep 30; n=$((n + 1))
        case $n in
            1|7) start_px4 1; echo "second vehicle on ($n)" ;;
            4|10) pkill -9 -f "bin/px4 -i 1"; echo "second vehicle off ($n)" ;;
        esac
    done
    pkill -9 -f "bin/px4 -i 1" 2>/dev/null
    shot "$disp" "$OUT/sitl-field-3-soak.png"
    pkill -9 -f "bin/px4"
    # 4. ArduCopter mode changes (after the operator-disconnect window)
    while (( $(date +%s) - T0 < 1040 )); do sleep 5; done
    local apd; apd="$(get_arducopter)"
    if [[ -n "$apd" ]]; then
        (cd "$apd" && ./arducopter --model quad --speedup 1 --home 37.2100,126.8300,20,0 --defaults copter.parm,extra.parm -I0 \
            --serial0 udpclient:127.0.0.1:14550 --serial1 udpclient:127.0.0.1:14551) > "$OUT/sitl-field-ap.log" 2>&1 &
        python3 "$HERE/field_sitl.py" ap --conn udpin:0.0.0.0:14551 --out "$OUT" > "$OUT/field-ap-driver.log" 2>&1
        shot "$disp" "$OUT/sitl-field-4-ardupilot.png"
        pkill -f arducopter
    fi
    sleep 10
    if kill -0 "$gpid" 2>/dev/null; then echo alive > "$OUT/field-alive.txt"; else echo "ended early" > "$OUT/field-alive.txt"; fi
    shot "$disp" "$OUT/sitl-field-final.png"
    # normal end (SIGTERM → the GCS quits by itself)
    kill -TERM "$gpid" 2>/dev/null; sleep 8; pkill -9 -f "$KILLPAT" 2>/dev/null; sleep 2
    mkdir -p "$OUT/field-logs"; cp "$logs"/*.txt "$logs"/session-*.log "$OUT/field-logs/" 2>/dev/null || true
    # 5. crash recorder self-test: a deliberate crash leaves a record; the next start reports it
    sg dialout -c "MLGCS_CRASH_SELFTEST=8 DISPLAY='$disp' QT_QPA_PLATFORM=xcb LIBGL_ALWAYS_SOFTWARE=1 '$BIN' > '$OUT/field-crash-app.log' 2>&1" &
    local cpid=$!
    for i in $(seq 1 60); do kill -0 "$cpid" 2>/dev/null || break; sleep 1; done
    pkill -9 -f "$KILLPAT" 2>/dev/null; sleep 1
    ls -t "$logs"/crash-*.txt 2>/dev/null | head -n1 | xargs -r -I{} cp {} "$OUT/field-crash-selftest.txt"
    sg dialout -c "DISPLAY='$disp' QT_QPA_PLATFORM=xcb LIBGL_ALWAYS_SOFTWARE=1 '$BIN' > '$OUT/field-after-crash-app.log' 2>&1" &
    sleep 25
    shot "$disp" "$OUT/sitl-field-crash-notice.png"
    pkill -9 -f "$KILLPAT" 2>/dev/null; sleep 1
    kill "$xvfb" 2>/dev/null
    wait 2>/dev/null
    python3 "$HERE/field_check.py" --out "$OUT" --app-log "$applog"
}

if [[ "$CASE" == field ]]; then
    [[ -n "$PX4_BUILD" && -x "$PX4_BUILD/bin/px4" ]] || { echo "::error::PX4 SITL missing"; exit 1; }
    run_field; exit $?
fi

if [[ "$CASE" != targets ]]; then
    [[ -n "$PX4_BUILD" && -x "$PX4_BUILD/bin/px4" ]] || { echo "::error::PX4 SITL missing"; exit 1; }
    if ! run_acact "$CASE"; then
        if sih_flaked "$OUT"/sitl-acact-$CASE-px4-*.log; then
            keep_try1 "acact-$CASE" "$OUT"/sitl-acact-$CASE-* "$OUT/acact-logs-$CASE"
            run_acact "$CASE" || status=1
        else
            status=1
        fi
    fi
    exit $status
fi


AP_DIR="$(get_arducopter)"
if [[ -n "$AP_DIR" ]]; then
    run_fw ardupilot \
        "./arducopter --model quad --speedup 1 --home 37.2100,126.8300,20,0 --defaults copter.parm,extra.parm -I0 --serial0 udpclient:127.0.0.1:14550 --serial1 udpclient:127.0.0.1:14551" \
        "$AP_DIR" "udpin:0.0.0.0:14551" || status=1
else
    echo "::warning::ArduCopter SITL binary could not be downloaded"
    echo '{"fw":"ardupilot","checks":{},"notes":["SITL binary download failed"]}' > "$OUT/sitl-ardupilot.json"
    status=1
fi

if [[ -n "$PX4_BUILD" && -x "$PX4_BUILD/bin/px4" ]]; then
    px4_target () {
        rm -rf "$PX4_BUILD/rootfs" && mkdir -p "$PX4_BUILD/rootfs"
        run_fw px4 \
            "PX4_SIM_MODEL=sihsim_quadx PX4_HOME_LAT=37.21 PX4_HOME_LON=126.83 PX4_HOME_ALT=20 ../bin/px4 -d ../etc" \
            "$PX4_BUILD/rootfs" "udpin:0.0.0.0:14540"
    }
    if ! px4_target; then
        if sih_flaked "$OUT/sitl-px4-sim.log"; then
            keep_try1 "px4" "$OUT"/sitl-px4*
            px4_target || status=1
        else
            status=1
        fi
    fi
else
    echo "::warning::PX4 SITL not available"
    echo '{"fw":"px4","checks":{},"notes":["PX4 SITL build missing"]}' > "$OUT/sitl-px4.json"
    status=1
fi

echo "=================== SITL summary"
cat "$OUT"/sitl-*.json
exit $status
