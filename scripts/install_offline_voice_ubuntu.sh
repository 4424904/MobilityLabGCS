#!/usr/bin/env bash
# 오프라인 음성: faster-whisper(음성 인식) + MeloTTS 한국어(음성 합성)
set -e
cd "$(dirname "$0")/.."
. .venv/bin/activate
pip install -r requirements-offline-voice.txt
python -c "from faster_whisper import WhisperModel; WhisperModel('small', device='cpu', compute_type='int8'); print('Whisper small 준비 완료')"
# MeloTTS (한국어) — Python 3.10/3.11 권장
pip install "git+https://github.com/myshell-ai/MeloTTS.git" || { echo "MeloTTS 설치 실패 (docs/VOICE.md)"; exit 1; }
python -m unidic download || true
python -c "from melo.api import TTS; TTS(language='KR', device='cpu'); print('MeloTTS KR 준비 완료')"
