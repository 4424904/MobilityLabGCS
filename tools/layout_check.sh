#!/usr/bin/env bash
# v1.3.3 layout check: runs a built AppImage at one screen resolution under several display scales
# and captures what the in-app layout driver (ML_LAYOUT_TEST=1, MLLayoutDriver.qml) reports:
#   MLLAYOUT probe {...}   text overlaps / clipped / off-screen text and overlapping panels per state
#   MLTOUR shot L_<state>  → <out>/<config>/<state>.jpg (whole screen) + <state>_bar.png (top 200 px)
# With MODE=before (a release built before the layout driver existed) the regular screen tour
# (ML_TOUR=1) is run instead and its multi-vehicle screens are captured at the same sizes.
#
#   usage: layout_check.sh <AppImage> <out dir> <WxH> [MODE]
#   configs per resolution: display scale 100 / 125 / 150 / 200 % (QT_SCALE_FACTOR, as Windows and
#   Ubuntu scale windows), a window smaller than the screen, and at 1920x1080 also Ubuntu-style
#   text scaling (QT_FONT_DPI 120).
set -uo pipefail
APP="$1"; mkdir -p "$2"; OUT="$(cd "$2" && pwd)"; RES="$3"; MODE="${4:-layout}"
SW="${RES%x*}"; SH="${RES#*x}"
W="$(mktemp -d)"
(cd "$W" && "$APP" --appimage-extract > /dev/null)
BIN="$W/squashfs-root/AppRun"
sudo usermod -a -G dialout "$USER" || true

seed () {
    rm -rf "$HOME/.config/MobilityLab" "$HOME/Documents/MobilityLab"
    rm -rf "$HOME/.local/share/MobilityLab/MobilityLabGCS/Logs/running.json" "$HOME/.local/share/MobilityLab/MobilityLabGCS/Autosave"
    mkdir -p "$HOME/.config/MobilityLab"
    printf '[FlightMap]\nmapProvider=Esri\nmapType=World Satellite\n[Viewer3D]\nenabled=true\n' > "$HOME/.config/MobilityLab/MobilityLabGCS.ini"
}
stop_app() {
    pkill -INT -f squashfs-root/ 2>/dev/null
    for _ in $(seq 1 10); do pgrep -f squashfs-root/ > /dev/null || break; sleep 1; done
    pkill -9 -f squashfs-root/ 2>/dev/null; sleep 2
}
place () {   # place <display> <w> <h>   main window only
    for w in $(DISPLAY=$1 xdotool search --class "MobilityLabGCS" 2>/dev/null); do
        [[ "$(DISPLAY=$1 xdotool getwindowname "$w" 2>/dev/null)" == "MobilityLabGCS" ]] || continue
        DISPLAY=$1 xdotool windowmove "$w" 0 0 windowsize "$w" "$2" "$3" 2>/dev/null
    done
}

configs=("s100:1" "s125:1.25" "s150:1.5" "s200:2" "win100:1:window")
[[ "$RES" == "1920x1080" ]] && configs+=("font120:1:font")
# with a video stream configured: the video window and QGC's camera / video control are on screen
[[ "$RES" == "1920x1080" || "$RES" == "1366x768" ]] && configs+=("video125:1.25:video")
[[ "$MODE" == "before" ]] && configs=("s100:1" "s125:1.25" "s150:1.5")

D=:57
for c in "${configs[@]}"; do
    IFS=: read -r name scale kind <<< "$c"
    C="$OUT/${RES}_$name"; mkdir -p "$C"
    seed
    [[ "$kind" == "video" ]] && printf '[Video]\nvideoSource=UDP h.264 Video Stream\nudpUrl=0.0.0.0:5600\n' >> "$HOME/.config/MobilityLab/MobilityLabGCS.ini"
    Xvfb $D -screen 0 "${SW}x${SH}x24" -nolisten tcp > /dev/null 2>&1 & XV=$!
    sleep 2
    ww=$SW; wh=$SH
    [[ "$kind" == "window" ]] && { ww=$(( SW * 3 / 4 )); wh=$(( SH * 4 / 5 )); }
    envx="QT_SCALE_FACTOR=$scale"
    [[ "$kind" == "font" ]] && envx="QT_SCALE_FACTOR=1 QT_FONT_DPI=120"
    if [[ "$MODE" == "before" ]]; then envx="$envx ML_TOUR=1"; else envx="$envx ML_LAYOUT_TEST=1"; fi
    L="$C/app.log"
    echo "== $RES $name (scale $scale, window ${ww}x${wh}, $kind)" | tee "$C/CONFIG.txt"
    sg dialout -c "$envx ML_TEST_ACACT=1 ML_TEST_ACACT_CASE=none MLGCS_NO_ONBOARDING=1 DISPLAY=$D QT_QPA_PLATFORM=xcb LIBGL_ALWAYS_SOFTWARE=1 '$BIN' > '$L' 2>&1" &
    end=$((SECONDS + 720)); seen=""; placed=0
    while (( SECONDS < end )); do
        sleep 0.5
        # place the window until the driver starts (it resizes the window itself later)
        if (( placed < 40 )); then place $D "$ww" "$wh"; placed=$((placed + 1)); fi
        while read -r n; do
            [[ " $seen " == *" $n "* ]] && continue
            seen="$seen $n"
            if [[ "$MODE" == "before" ]]; then
                case "$n" in 09_standard_single_flying|14_standard_multi_ground|15_standard_multi_flying|16_standard_avoidance|12_advanced_single) ;; *) continue ;; esac
                place $D "$ww" "$wh"; sleep 0.8
            else
                sleep 0.4
            fi
            # capture only (fast); converting is done after the run so a slow 4K convert never lags the driver
            DISPLAY=$D import -window root "$C/$n.raw.png" 2>/dev/null
            echo "captured $name $n"
        done < <(grep -o "MLTOUR shot [0-9A-Za-z_]*" "$L" 2>/dev/null | awk '{print $3}')
        if [[ "$MODE" == "before" ]]; then
            [[ " $seen " == *" 16_standard_avoidance "* ]] && break
        else
            grep -q "MLLAYOUT done" "$L" && break
        fi
        pgrep -f squashfs-root/ > /dev/null || { echo "app exited early ($name)"; break; }
    done
    stop_app; kill $XV 2>/dev/null; sleep 1
    for f in "$C"/*.raw.png; do
        [ -f "$f" ] || continue
        n="$(basename "$f" .raw.png)"
        convert "$f" -quality 82 "$C/$n.jpg"
        convert "$f" -crop "${SW}x$(( SH < 1000 ? 200 : 260 ))+0+0" +repage "$C/${n}_bar.png"
        rm -f "$f"
    done
    grep -E "MLLAYOUT|MLTOUR|qml.*(Error|TypeError|ReferenceError|Binding loop|binding loop)|\.qml:[0-9]+" "$L" > "$C/layout.log" || true
    gzip -f "$L"
done
ls -la "$OUT"
