#!/usr/bin/env bash
# Capture of the real GCS UI for the brand film (tooling only, the GCS itself is not changed).
# Everything runs on the GCS's built-in demo vehicles (simulation) at 2560x1440:
#   A  the built-in UI tour (ML_TOUR=1): a still of every screen, JPEG
#   B  screen recordings: circle-loop demo (dark), circle-loop demo (light theme), crossing demo
#      with ACACT avoidance (dark) — 30 fps, no mouse cursor, cut into < 90 MB pieces
#   usage: film_capture.sh <MobilityLabGCS.AppImage> <out dir>
set -uo pipefail
APP="$1"; mkdir -p "$2"; OUT="$(cd "$2" && pwd)"
W="$(mktemp -d)"
(cd "$W" && "$APP" --appimage-extract > /dev/null)
BIN="$W/squashfs-root/AppRun"
sudo usermod -a -G dialout "$USER" || true
RW=2560; RH=1440

seed () {   # seed [extra ini lines]
    rm -rf "$HOME/.config/MobilityLab" "$HOME/Documents/MobilityLab"
    rm -rf "$HOME/.local/share/MobilityLab/MobilityLabGCS/Logs/running.json" "$HOME/.local/share/MobilityLab/MobilityLabGCS/Autosave"
    mkdir -p "$HOME/.config/MobilityLab"
    printf '[General]\n%s\n[FlightMap]\nmapProvider=Esri\nmapType=World Satellite\n[Viewer3D]\nenabled=true\n' "${1:-}" > "$HOME/.config/MobilityLab/MobilityLabGCS.ini"
}
maximise () {  # maximise <display> <w> <h>
    for w in $(DISPLAY=$1 xdotool search --class "MobilityLabGCS" 2>/dev/null); do
        [[ "$(DISPLAY=$1 xdotool getwindowname "$w" 2>/dev/null)" == "MobilityLabGCS" ]] || continue
        DISPLAY=$1 xdotool windowmove "$w" 0 0 windowsize "$w" "$2" "$3" 2>/dev/null
    done
}
stop_app() {
    pkill -INT -f squashfs-root/ 2>/dev/null
    for _ in $(seq 1 20); do pgrep -f squashfs-root/ > /dev/null || break; sleep 1; done
    pkill -9 -f squashfs-root/ 2>/dev/null; sleep 2
}
shot () { DISPLAY=$1 import -window root -crop ${RW}x${RH}+0+0 +repage -quality 95 "$OUT/$2.jpg"; }

# ---- A: tour stills ---------------------------------------------------------------------------
seed
Xvfb :55 -screen 0 $((RW * 2))x${RH}x24 -nolisten tcp > /dev/null 2>&1 &
sleep 2
LOG="$OUT/tour-app.log"
sg dialout -c "ML_TOUR=1 ML_TEST_ACACT=1 ML_TEST_ACACT_CASE=none DISPLAY=:55 QT_QPA_PLATFORM=xcb LIBGL_ALWAYS_SOFTWARE=1 '$BIN' > '$LOG' 2>&1" &
seen=""; keys_done=0; mouse_done=0
end=$((SECONDS + 1800))
while (( SECONDS < end )); do
    sleep 0.5
    (( SECONDS % 5 == 0 )) && maximise :55 $RW $RH
    while read -r name; do
        [[ " $seen " == *" $name "* ]] && continue
        seen="$seen $name"
        if [[ "$name" == "25_dual_monitor" ]]; then
            for w in $(DISPLAY=:55 xdotool search --onlyvisible --name "비행 계기" 2>/dev/null); do DISPLAY=:55 xdotool windowmove "$w" $RW 0 windowsize "$w" 800 $RH; done
            for w in $(DISPLAY=:55 xdotool search --onlyvisible --name "기체 시스템" 2>/dev/null); do DISPLAY=:55 xdotool windowmove "$w" $((RW + 820)) 0 windowsize "$w" 800 $RH; done
            sleep 2
            DISPLAY=:55 import -window root -quality 95 "$OUT/$name.jpg"
        else
            maximise :55 $RW $RH; sleep 0.8
            shot :55 "$name"
        fi
        echo "captured $name"
    done < <(grep -o "MLTOUR shot [0-9a-z_]*" "$LOG" 2>/dev/null | awk '{print $3}')
    nk=$(grep -c "MLTOUR key " "$LOG" 2>/dev/null); nk=${nk:-0}
    while (( keys_done < nk )); do
        keys_done=$((keys_done + 1))
        k=$(grep "MLTOUR key " "$LOG" | sed -n "${keys_done}p" | grep -o "key [A-Za-z+]*" | awk '{print $2}')
        DISPLAY=:55 xdotool key "$k"
    done
    nm=$(grep -c "MLTOUR mouse " "$LOG" 2>/dev/null); nm=${nm:-0}
    while (( mouse_done < nm )); do
        mouse_done=$((mouse_done + 1))
        read -r _ _ op a b c d < <(grep "MLTOUR mouse " "$LOG" | sed -n "${mouse_done}p" | grep -o "MLTOUR mouse .*" | sed 's/ - qml.*//')
        if [[ "$op" == "click" ]]; then
            DISPLAY=:55 xdotool mousemove "$a" "$b" sleep 0.3 click "$c"
        elif [[ "$op" == "drag" ]]; then
            DISPLAY=:55 xdotool mousemove "$a" "$b" sleep 0.4 mousedown 1 sleep 0.4 mousemove "$(( (a + c) / 2 ))" "$(( (b + d) / 2 ))" sleep 0.3 mousemove "$c" "$d" sleep 0.4 mouseup 1
        fi
    done
    grep -q "MLTOUR done" "$LOG" && break
done
stop_app
pkill Xvfb; sleep 1

# ---- B: recordings ------------------------------------------------------------------------------
record () {   # record <name> <scenario> <warmup s> <length s> [ini line]
    seed "${5:-}"
    Xvfb :57 -screen 0 ${RW}x${RH}x24 -nolisten tcp > /dev/null 2>&1 & XV=$!
    sleep 2
    sg dialout -c "MLGCS_DEMO=$2 MLGCS_DEMO_AUTO=1 MLGCS_DEMO_DELAY_MS=3000 ML_TEST_ACACT=1 ML_TEST_ACACT_CASE=none DISPLAY=:57 QT_QPA_PLATFORM=xcb LIBGL_ALWAYS_SOFTWARE=1 '$BIN' > '$OUT/$1-app.log' 2>&1" &
    for _ in $(seq 1 10); do sleep 2; maximise :57 $RW $RH; done
    # close the crash notice if a previous run left one (Escape), then let the demo run
    DISPLAY=:57 xdotool key Escape
    sleep "$3"
    shot :57 "$1_start"
    ffmpeg -loglevel error -f x11grab -draw_mouse 0 -video_size ${RW}x${RH} -framerate 30 -i :57+0,0 -t "$4" \
        -c:v libx264 -preset veryfast -crf 17 -pix_fmt yuv420p -g 60 \
        -f segment -segment_time 20 -reset_timestamps 1 "$OUT/rec_$1_%02d.mp4"
    shot :57 "$1_end"
    grep -E "MLDEMO|MLACACT" "$OUT/$1-app.log" > "$OUT/$1-events.txt"
    stop_app; kill $XV 2>/dev/null; sleep 1
}
record loop_dark loop 55 45
record loop_light loop 55 25 "indoorPalette=false"
record duo_dark duo 6 110
ls -la "$OUT"
