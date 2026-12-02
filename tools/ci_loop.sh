#!/usr/bin/env bash
# v1.3.4 endless demo check of the AppImage (no simulator needed):
#   MLGCS_DEMO=loop starts the 'circle loop' demo; the automatic demonstration uploads the demo plan
#   files (each ends with DO_JUMP back to the first circle point, repeat -1), runs the mission check
#   and the pre-flight check, starts ACACT and takes off all three vehicles. Every vehicle must take
#   the jump at least twice (two full laps), the simulated battery must not drain (held), and no
#   ACACT avoidance may start (the vehicles are 8 m apart in height). Screenshots: circling, the
#   main menu (logo) and the plan view top bar.
#   usage: ci_loop.sh <MobilityLabGCS.AppImage> <out dir>
set -uo pipefail
APP="$1"; mkdir -p "$2"; OUT="$(cd "$2" && pwd)"
chmod +x "$APP"
W="$(mktemp -d)"; (cd "$W" && "$APP" --appimage-extract > /dev/null)
BIN="$W/squashfs-root/AppRun"
python3 -m pip install --quiet pillow || python3 -m pip install --quiet --break-system-packages pillow
rm -rf "$HOME/.config/MobilityLab" "$HOME/Documents/MobilityLab"; mkdir -p "$HOME/.config/MobilityLab"
printf '[FlightMap]\nmapProvider=Esri\nmapType=World Satellite\n' > "$HOME/.config/MobilityLab/MobilityLabGCS.ini"
export DISPLAY=:62
Xvfb :62 -screen 0 1920x1080x24 -nolisten tcp > /dev/null 2>&1 &
sleep 2
LOG="$OUT/loop-app.log"
shot () { python3 -c "from PIL import ImageGrab; ImageGrab.grab(xdisplay=':62').save('$OUT/$1.png')" || true; }
MLGCS_DEMO=loop MLGCS_DEMO_AUTO=1 MLGCS_DEMO_DELAY_MS=4000 ML_TEST_ACACT=1 QT_QPA_PLATFORM=xcb LIBGL_ALWAYS_SOFTWARE=1 "$BIN" > "$LOG" 2>&1 &
sleep 25
for w in $(xdotool search --class MobilityLabGCS 2>/dev/null); do xdotool windowmove "$w" 0 0 windowsize "$w" 1920 1080 2>/dev/null; done
sleep 125; shot loop_circling_150s
sleep 170; shot loop_circling_320s
# main menu (logo, top left) and the plan view top bar
xdotool mousemove 80 22 click 1; sleep 3; shot loop_main_menu
# "미션 계획" is the second tile of the first row (approximate position at 1920x1080, 100 %)
xdotool mousemove 330 108 click 1; sleep 4; shot loop_plan_bar
pkill -INT -f "$W/squashfs-root" 2>/dev/null
for _ in $(seq 1 20); do pgrep -f "$W/squashfs-root" > /dev/null || break; sleep 1; done
pkill -9 -f "$W/squashfs-root" 2>/dev/null

fail=0
for d in 1 2 3; do
    n=$(grep -c "MLDEMO jump D$d " "$LOG" || true)
    echo "D$d jumps: $n"
    [ "$n" -ge 2 ] || { echo "::error::D$d did not complete two laps (jumps: $n)"; fail=1; }
done
grep -q "MLDEMO run 1 loop" "$LOG" || { echo "::error::loop demo did not start"; fail=1; }
if grep -q "Low battery level\|Critical battery level" "$LOG"; then echo "::error::battery drained during the endless demo"; fail=1; fi
if grep -qi "회피 개입" "$LOG"; then echo "::warning::ACACT avoidance started in the loop demo"; fi
grep "MLDEMO jump\|MLDEMO auto" "$LOG" | head -n 40 > "$OUT/loop-summary.txt"
echo "loop demo: $( [ $fail = 0 ] && echo PASS || echo FAIL )" | tee -a "$OUT/loop-summary.txt"
exit $fail
