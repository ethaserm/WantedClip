@echo off
title FreeOpusClip
cd /d "%~dp0"

if not exist "requirements.txt" (
  echo.
  echo  The app's files are not next to this file.
  echo  This usually means you opened it from INSIDE the zip file.
  echo.
  echo    1. Close this window.
  echo    2. Right-click the zip file and choose "Extract All..." then Extract.
  echo    3. Open the new folder. If it holds another folder, open that too.
  echo    4. Double-click "Start FreeOpusClip.bat" there.
  echo.
  pause
  exit /b 1
)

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

python -c "import faster_whisper, cv2, yt_dlp_ejs" >nul 2>nul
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
