#!/usr/bin/env bash
# MOBILITY LAB EVE — Ubuntu 설치 (22.04 / 24.04)
set -e
cd "$(dirname "$0")/.."
sudo apt-get install -y python3-venv python3-pip ffmpeg || true
python3 -m venv .venv
. .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
echo; echo "설치 완료. ./scripts/run_ubuntu.sh 로 실행하세요."
