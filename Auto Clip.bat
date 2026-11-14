@echo off
title FreeOpusClip - auto clip
cd /d "%~dp0"
echo.
echo  Auto Clip: clips the videos listed in autoclip\links.txt and autoclip\inbox.
echo  Close the FreeOpusClip app window first. This can take a while on a laptop.
echo.
where python >nul 2>nul
if errorlevel 1 (
  echo  Python was not found. Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
  pause
  exit /b 1
)
python -m freeopusclip.autoclip %*
echo.
echo  Finished. The log is in autoclip\last-run.txt
if "%FOC_AUTO%"=="" pause
