@echo off
title WantedClip - stop starting with Windows
cd /d "%~dp0"
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0startup_shortcut.ps1" -AppDir "%~dp0" -Remove
echo.
pause
