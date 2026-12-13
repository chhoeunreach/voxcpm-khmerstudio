@echo off
chcp 65001 >nul
title Khmer Video Studio
cd /d "%~dp0"
set "PY=%USERPROFILE%\voxcpm2-khmer\.venv\Scripts\python.exe"
if not exist "%PY%" (
    echo [!] Python environment not found: %PY%
    echo     Run first:  powershell -ExecutionPolicy Bypass -File ".\scripts\install_voxcpm2.ps1"
    pause
    exit /b 1
)
"%PY%" -c "import fastapi, uvicorn, multipart, pptx, docx" 2>nul || "%PY%" -m pip install fastapi uvicorn python-multipart python-pptx python-docx
"%PY%" -c "import khmernltk" 2>nul || "%PY%" -m pip install khmer-nltk
echo Starting Khmer Video Studio... your browser will open at http://127.0.0.1:7870
"%PY%" "scripts\studio\server.py" %*
pause
