@echo off
title WebcamDruid - Webcam Overlay
cd /d "%~dp0"

echo.
echo   WebcamDruid - Webcam Overlay
echo   =======================================
echo.

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Virtual environment not found.
    echo.
    echo   First-time setup:
    echo     python -m venv .venv
    echo     .venv\Scripts\pip install -r requirements.txt
    echo.
    pause
    exit /b 1
)

echo   Starting up... (first launch loads AI models, may take 60-90s)
echo   Subsequent launches: ~30s
echo.

.venv\Scripts\python.exe main.py %*
if %errorlevel% neq 0 (
    echo.
    echo   [!] WebcamDruid exited with an error.
    echo       Check logs\WebcamDruid.log for details.
    echo.
    pause
)
