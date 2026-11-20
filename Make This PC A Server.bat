@echo off
title WantedClip - make this PC watch streams all the time
cd /d "%~dp0"
echo.
echo  This sets up this Windows PC to keep WantedClip watching streams all the time:
echo    - it never goes to sleep, and closing the lid does nothing
echo    - WantedClip starts by itself whenever you sign in to Windows
echo    - Windows Update is told not to restart the PC between 6 in the morning and midnight
echo    - your phone and other devices on your Wi-Fi are allowed to open the app
echo  Windows will ask if you allow it to make changes: say Yes.
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0startup_shortcut.ps1" -AppDir "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0make_pc_server.ps1" -AppDir "%~dp0"
echo.
pause
