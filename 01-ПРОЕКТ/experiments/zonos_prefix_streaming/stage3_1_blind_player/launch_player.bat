@echo off
rem Auraloom Blind Listening Player - standalone launcher (research utility).
rem Double-click this file to open the player.
setlocal
chcp 65001 >nul
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    echo Python 3.10+ was not found.
    echo Install it from https://www.python.org and enable "Add python.exe to PATH".
    pause
    exit /b 1
)

python -c "import PySide6" >nul 2>nul
if errorlevel 1 (
    echo PySide6 is not installed.
    echo Run: python -m pip install PySide6
    pause
    exit /b 1
)

python blind_player.py %*
if errorlevel 1 (
    echo.
    echo The player exited with an error. See the message above.
    pause
)
endlocal
