@echo off
rem MOBILITY LAB EVE - Windows setup. Installs Python 3.12 automatically if missing.
cd /d "%~dp0\.."
set PY=
py -3 --version >nul 2>nul && set PY=py -3
if not defined PY (python --version >nul 2>nul && set PY=python)
if not defined PY (
  echo  Python not found. Installing Python 3.12 with winget...
  winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
  if errorlevel 1 goto :nopy
  echo.
  echo  [OK] Python installed. CLOSE this window and run install_windows.bat again.
  pause
  exit /b 0
)
echo  Using: %PY%
%PY% -m venv .venv || goto :err
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install torch==2.4.1 torchaudio==2.4.1 --index-url https://download.pytorch.org/whl/cpu && pip install -r requirements-dev.txt || goto :err
echo.
echo  [OK] Setup complete. Run scripts\run_windows.bat
pause
exit /b 0
:nopy
echo  [ERROR] Automatic install failed. Install Python 3.12 from https://www.python.org/downloads/
echo          and CHECK "Add python.exe to PATH" on the first screen. Then run this again.
pause
exit /b 1
:err
echo  [ERROR] Setup failed. Check the messages above.
pause
exit /b 1
