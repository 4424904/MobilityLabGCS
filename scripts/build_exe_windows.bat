@echo off
rem Build Windows executable dist\EVE\EVE.exe (run install_windows.bat first)
cd /d "%~dp0\.."
if not exist .venv\Scripts\activate.bat (echo Run install_windows.bat first & pause & exit /b 1)
call .venv\Scripts\activate.bat
pip install pyinstaller
pyinstaller --noconfirm eve.spec || (pause & exit /b 1)
xcopy /E /I /Y config dist\EVE\config >nul
xcopy /E /I /Y tools dist\EVE\tools >nul
copy /Y README.md dist\EVE\ >nul
echo.
echo  [OK] dist\EVE\EVE.exe  (copy the whole dist\EVE folder)
pause
