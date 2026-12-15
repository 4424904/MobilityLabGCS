@echo off
rem RVC voice conversion environment (rvc-env, Python 3.10), about 2-3 GB
rem Requires: Python 3.10 (py -3.10) and ffmpeg (winget install Gyan.FFmpeg)
cd /d "%~dp0\.."
py -3.10 -m venv rvc-env || (echo Python 3.10 is required. & pause & exit /b 1)
rvc-env\Scripts\python.exe -m pip install --upgrade "pip<24.1"
rvc-env\Scripts\pip install torch==2.1.2 torchaudio==2.1.2 --index-url https://download.pytorch.org/whl/cpu || goto :err
rvc-env\Scripts\pip install -r requirements-rvc.txt || goto :err
echo.
echo  [OK] Done. Set voice.rvc in config\eve.yaml (enabled: true, model path).
echo  First conversion downloads hubert_base.pt and rmvpe.pt (internet needed once).
pause
exit /b 0
:err
echo  [ERROR] See docs\VOICE.md troubleshooting.
pause
exit /b 1
