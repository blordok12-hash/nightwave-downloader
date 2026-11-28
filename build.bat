@echo off
setlocal
cd /d "%~dp0"

python -m pip install --upgrade pyinstaller
if errorlevel 1 (
    echo Could not install PyInstaller.
    pause
    exit /b 1
)

python -m PyInstaller ^
    --noconfirm ^
    --clean ^
    --windowed ^
    --name "Nightwave" ^
    --icon "assets\icon.ico" ^
    --add-data "assets;assets" ^
    --collect-all customtkinter ^
    app.py
if errorlevel 1 (
    echo Build failed.
    pause
    exit /b 1
)

echo.
echo Build complete: dist\Nightwave\Nightwave.exe
echo Install ffmpeg separately, or copy ffmpeg.exe next to Nightwave.exe.
pause
