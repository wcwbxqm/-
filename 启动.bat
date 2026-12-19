@echo off
setlocal
cd /d "%~dp0"
echo ============================================
echo   Cuoti Trace - Midterm Demo
echo ============================================

set "PY=D:\Anaconda3\python.exe"
if not exist "%PY%" (
  where python >nul 2>nul
  if errorlevel 1 (
    echo [ERROR] Python not found.
    echo Install Python 3.12+ and the requirements first.
    pause
    exit /b 1
  )
  set "PY=python"
)

"%PY%" -c "import numpy, PIL, rapidocr_onnxruntime, docx, pypdf" >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Python dependencies are incomplete.
  echo Run:
  echo   "%PY%" -m pip install -r requirements.txt -r requirements-ocr.txt -r requirements-import.txt
  pause
  exit /b 1
)

echo Main UI : http://127.0.0.1:8787
echo AI API  : http://<LAN-IP>:8788  (local: http://127.0.0.1:8788)
echo Press Ctrl+C to stop.
echo.
start "" cmd /c "timeout /t 2 >nul & start http://127.0.0.1:8787"
"%PY%" run.py
pause
