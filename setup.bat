@echo off
setlocal
cd /d "%~dp0"

echo ============================================
echo  Nightwave setup
echo ============================================
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo Python was not found. Install Python 3.10+ from python.org
    echo and enable "Add Python to PATH".
    pause
    exit /b 1
)

echo Installing Python packages...
python -m pip install --upgrade -r requirements.txt
if errorlevel 1 (
    echo.
    echo Package installation failed.
    pause
    exit /b 1
)

where ffmpeg >nul 2>nul
if errorlevel 1 (
    echo.
    echo ffmpeg is missing. Trying winget...
    winget install --id Gyan.FFmpeg -e --accept-source-agreements --accept-package-agreements
    if errorlevel 1 (
        echo.
        echo Could not install ffmpeg automatically.
        echo Install it manually from https://www.gyan.dev/ffmpeg/builds/
        echo and add its bin folder to PATH, then reopen Nightwave.
    )
)

echo.
echo Setup complete. Run run.bat to start Nightwave.
pause
