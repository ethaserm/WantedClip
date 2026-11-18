@echo off
title Stop WantedClip
cd /d "%~dp0"
echo.
echo  Closing WantedClip and everything it started (the app, stream recordings, helpers) ...
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0stop_wantedclip.ps1" -AppDir "%~dp0"
echo.
echo  Now the old folder can be deleted. If one file still will not delete: close any File Explorer or terminal window
echo  that is open inside that folder, then try again (or restart the computer once).
echo.
pause
