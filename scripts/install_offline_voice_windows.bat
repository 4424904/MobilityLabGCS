@echo off
rem Offline speech recognition (faster-whisper) + pre-download Whisper model
cd /d "%~dp0\.."
if not exist .venv\Scripts\activate.bat (echo Run install_windows.bat first & pause & exit /b 1)
call .venv\Scripts\activate.bat
pip install -r requirements-offline-voice.txt
python -c "from faster_whisper import WhisperModel; WhisperModel('small', device='cpu', compute_type='int8'); print('Whisper small ready')"
echo.
echo  MeloTTS (offline Korean TTS) is not auto-installed on Windows. See docs\VOICE.md
pause
