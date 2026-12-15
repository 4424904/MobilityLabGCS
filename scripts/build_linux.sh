#!/usr/bin/env bash
# Ubuntu 실행 파일(dist/EVE/EVE) 만들기
set -e
cd "$(dirname "$0")/.."
. .venv/bin/activate
pip install pyinstaller
pyinstaller --noconfirm eve.spec
cp -r config tools README.md dist/EVE/
echo "완료: dist/EVE/EVE"
