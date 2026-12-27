@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if not errorlevel 1 (
  py -3 -m venv .venv
) else (
  python -m venv .venv
)
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m playwright install chromium
if errorlevel 1 goto failed
echo.
echo Ready. Run Start.cmd, or open run.py in PyCharm with this .venv interpreter.
pause
exit /b 0
:failed
echo Installation failed. Install Python 3.11 or newer with its launcher or PATH option.
echo Read the error above before retrying.
pause
exit /b 1
