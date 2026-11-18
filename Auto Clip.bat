@echo off
title WantedClip - auto clip
cd /d "%~dp0"
echo.
echo  Auto Clip: clips the videos listed in autoclip\links.txt, the ones in autoclip\inbox,
 echo  and every video in the folder you chose in Settings (for example your Google Drive folder).
echo  Close the WantedClip app window first. This can take a while on a laptop.
echo.
call "%~dp0find_python.bat"
if errorlevel 1 exit /b 1
%PY% -m wantedclip.ytupdate
%PY% -m wantedclip.autoclip %*
echo.
echo  Finished. The log is in autoclip\last-run.txt
if "%FOC_AUTO%"=="" pause
