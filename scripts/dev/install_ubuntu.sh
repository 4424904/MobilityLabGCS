#!/usr/bin/env bash
# MOBILITY LAB EVE — Ubuntu 설치 (22.04 / 24.04)
set -e
cd "$(dirname "$0")/.."
sudo apt-get install -y python3-venv python3-pip libportaudio2 || true
python3 -m venv .venv
. .venv/bin/activate
pip install --upgrade pip
pip install torch==2.4.1 torchaudio==2.4.1 --index-url https://download.pytorch.org/whl/cpu && pip install -r requirements-dev.txt
echo; echo "설치 완료. ./scripts/run_ubuntu.sh 로 실행하세요."
