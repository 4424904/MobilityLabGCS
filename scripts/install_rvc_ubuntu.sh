#!/usr/bin/env bash
# RVC 음색 변환 전용 환경(rvc-env, Python 3.10) — 약 2~3 GB
set -e
cd "$(dirname "$0")/.."
sudo apt-get install -y ffmpeg build-essential || true
command -v uv >/dev/null || pip install --user uv
~/.local/bin/uv venv -p 3.10 rvc-env 2>/dev/null || uv venv -p 3.10 rvc-env
rvc-env/bin/python -m ensurepip -U >/dev/null 2>&1 || true
rvc-env/bin/python -m pip install --upgrade "pip<24.1"
rvc-env/bin/pip install torch==2.1.2 torchaudio==2.1.2 --index-url https://download.pytorch.org/whl/cpu
rvc-env/bin/pip install -r requirements-rvc.txt
echo "완료. config/eve.yaml 의 voice.rvc 를 설정하세요."
