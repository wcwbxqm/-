@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "PY=python"
if defined CONDA_PREFIX set "PY=%CONDA_PREFIX%\python.exe"
if exist "%USERPROFILE%\miniconda3\envs\cuoti\python.exe" set "PY=%USERPROFILE%\miniconda3\envs\cuoti\python.exe"
if exist "%USERPROFILE%\anaconda3\envs\cuoti\python.exe" set "PY=%USERPROFILE%\anaconda3\envs\cuoti\python.exe"
if exist "D:\Anaconda3\envs\cuoti\python.exe" set "PY=D:\Anaconda3\envs\cuoti\python.exe"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
if defined CUOTI_PYTHON set "PY=%CUOTI_PYTHON%"
"%PY%" -c "import numpy,PIL,docx,pypdf,pydantic,rapidocr_onnxruntime;from cuoti import app" >nul 2>nul
if errorlevel 1 (
  echo Open VS Code in this folder and run:
  echo   conda create -n cuoti python=3.12 -y
  echo   conda activate cuoti
  echo   python -m pip install -r requirements.txt -r requirements-formula.txt
  echo   python scripts/prepare_models.py
  echo   python run.py
  pause
  exit /b 1
)
echo http://127.0.0.1:8787
echo Press Ctrl+C to stop.
start "" cmd /c "timeout /t 3 >nul & start http://127.0.0.1:8787"
"%PY%" run.py
pause
