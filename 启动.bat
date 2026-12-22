@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
if /i "%~1"=="--lan" (
  set "CUOTI_WEB_HOST=0.0.0.0"
  set "CUOTI_WEB_ALLOW_HOSTS=*"
)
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
"%PY%" -c "import torch,transformers,keyring,rapid_latex_ocr" >nul 2>nul
if errorlevel 1 (
  echo Optional BGE/formula/keyring dependencies are incomplete.
  echo   BGE:     python -m pip install -r requirements-semantic.txt ^& python scripts/download_semantic_model.py
  echo   Formula: python -m pip install -r requirements-formula.txt ^& python scripts/prepare_models.py
  echo   Keyring: python -m pip install keyring
  echo The app will still start and fall back to static vectors/text OCR where possible.
)
if not exist "data\models\bge-small-zh-v1.5\config.json" echo [optional] BGE model folder not found: data\models\bge-small-zh-v1.5
if not exist "models\latex\decoder.onnx" echo [optional] Formula weights not found: models\latex
echo http://127.0.0.1:8787
if /i "%~1"=="--lan" echo 局域网模式已开启，请使用启动日志中的局域网地址访问。
echo Press Ctrl+C to stop.
start "" cmd /c "timeout /t 3 >nul & start http://127.0.0.1:8787"
"%PY%" run.py
pause
