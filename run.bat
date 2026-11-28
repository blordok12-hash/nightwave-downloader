@echo off
setlocal
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    echo Python 3.10 or newer is required.
    echo Install it from https://www.python.org/downloads/ and tick "Add Python to PATH".
    pause
    exit /b 1
)

python -c "import customtkinter, yt_dlp, PIL" >nul 2>nul
if errorlevel 1 (
    echo Installing Nightwave dependencies...
    python -m pip install --upgrade -r requirements.txt
    if errorlevel 1 (
        echo.
        echo Dependency install failed. Check your internet connection and try again.
        pause
        exit /b 1
    )
)

where ffmpeg >nul 2>nul
if errorlevel 1 (
    if not exist "ffmpeg.exe" (
        echo.
        echo Note: ffmpeg was not found. MP3 conversion and video merging need it.
        echo Install with:  winget install Gyan.FFmpeg
        echo Then run Nightwave again. Video-only downloads may still work.
        echo.
    )
)

start "" pythonw "%~dp0app.py"
if errorlevel 1 start "" python "%~dp0app.py"
exit /b 0
