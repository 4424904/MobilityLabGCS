#!/usr/bin/env bash
# MOBILITY LAB EVE — Ubuntu 설치 (이 폴더를 ~/.local/opt/mobilitylab-eve 로 복사하고 메뉴·바탕화면 아이콘 등록)
set -e
SRC="$(cd "$(dirname "$0")" && pwd)"
DST="$HOME/.local/opt/mobilitylab-eve"
if ! ldconfig -p | grep -q libportaudio.so.2; then
  echo "음성 입출력에 libportaudio2 가 필요합니다. 설치합니다 (관리자 암호 필요)."
  sudo apt-get install -y libportaudio2 || echo "※ libportaudio2 설치 실패 — 음성은 창 재생 모드로 동작합니다."
fi
mkdir -p "$DST" "$HOME/.local/share/applications" "$HOME/.local/share/icons"
if [ "$SRC" != "$DST" ]; then rm -rf "$DST"; cp -a "$SRC" "$DST"; fi
cp "$DST/eve.png" "$HOME/.local/share/icons/mobilitylab-eve.png"
cat > "$HOME/.local/share/applications/mobilitylab-eve.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=MOBILITY LAB EVE
Comment=Embedded Virtual Engineer — 관제 보조 AI
Exec=$DST/EVE
Icon=mobilitylab-eve
Terminal=false
Categories=Utility;
DESK
D="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"
[ -d "$D" ] && cp "$HOME/.local/share/applications/mobilitylab-eve.desktop" "$D/" && chmod +x "$D/mobilitylab-eve.desktop" && \
  (gio set "$D/mobilitylab-eve.desktop" metadata::trusted true 2>/dev/null || true)
echo "설치 완료: 프로그램 메뉴 또는 바탕화면의 'MOBILITY LAB EVE' 를 실행하세요."
echo "사용자 설정·기록·음성 모델: ~/.local/share/mobilitylab-eve (업데이트해도 유지)"
