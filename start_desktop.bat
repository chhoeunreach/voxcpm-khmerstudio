@echo off
chcp 65001 >nul
title Khmer Video Studio (Desktop App)
cd /d "%~dp0"
set "PYW=%USERPROFILE%\voxcpm2-khmer\.venv\Scripts\pythonw.exe"
if not exist "%PYW%" set "PYW=%USERPROFILE%\voxcpm2-khmer\.venv\Scripts\python.exe"
if not exist "%PYW%" (
    echo [!] Python environment not found.
    pause
    exit /b 1
)
start "" "%PYW%" "scripts\studio\desktop_app.py"
