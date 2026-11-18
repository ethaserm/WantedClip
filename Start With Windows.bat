@echo off
title WantedClip - start with Windows
cd /d "%~dp0"
echo.
echo  This makes WantedClip start by itself, minimised, every time you sign in to Windows.
echo  It then picks up the streams it was watching, and looks back over what it missed.
echo  (To undo it, double-click "Stop Starting With Windows.bat".)
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0startup_shortcut.ps1" -AppDir "%~dp0"
echo.
pause
