@echo off
title FreeOpusClip
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
  echo.
  echo  Python was not found on this computer.
  echo  Install it from https://www.python.org/downloads/
  echo  and tick "Add python.exe to PATH" on the first screen.
  echo  Then double-click this file again.
  echo.
  pause
  exit /b 1
)

python -c "import faster_whisper, cv2" >nul 2>nul
if errorlevel 1 (
  echo.
  echo  First run: installing the parts FreeOpusClip needs.
  echo  This takes a few minutes, please wait...
  echo.
  python -m pip install -r requirements.txt
)

python -m freeopusclip.gui
echo.
pause
