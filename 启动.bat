@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto install
py -3.12 -c "import struct; assert struct.calcsize('P') == 8" >nul 2>&1
if not errorlevel 1 (
  py -3.12 -m venv .venv
  goto install
)
python -c "import sys, struct; assert sys.version_info[:2] == (3,12) and struct.calcsize('P') == 8" >nul 2>&1
if errorlevel 1 (
  echo Please install Python 3.12 x64 with pip and the Python launcher.
  pause
  exit /b 1
)
python -m venv .venv
:install
if not exist ".venv\Scripts\python.exe" goto failed
if exist "wheels\" (
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check --no-index --find-links wheels -r requirements.txt
) else (
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
)
if errorlevel 1 goto failed
set "TRACE_BROWSER=1"
echo Local app: http://127.0.0.1:8787
".venv\Scripts\python.exe" app.py
if errorlevel 1 goto failed
exit /b 0
:failed
echo Startup failed. See README.md and check Python, dependencies and ports.
pause
exit /b 1
