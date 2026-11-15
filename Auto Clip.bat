@echo off
title FreeOpusClip - auto clip
cd /d "%~dp0"
echo.
echo  Auto Clip: clips the videos listed in autoclip\links.txt and autoclip\inbox.
echo  Close the FreeOpusClip app window first. This can take a while on a laptop.
echo.
call "%~dp0find_python.bat"
if errorlevel 1 exit /b 1
%PY% -m freeopusclip.autoclip %*
echo.
echo  Finished. The log is in autoclip\last-run.txt
if "%FOC_AUTO%"=="" pause
