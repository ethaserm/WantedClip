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

call "%~dp0find_python.bat"
if errorlevel 1 exit /b 1

%PY% -c "import faster_whisper, cv2, yt_dlp_ejs" >nul 2>nul
if errorlevel 1 (
  echo.
  echo  First run: installing the parts FreeOpusClip needs.
  echo  This takes a few minutes, please wait...
  echo.
  %PY% -m pip install -r requirements.txt
  %PY% -c "import faster_whisper, cv2, yt_dlp_ejs" >nul 2>nul
  if errorlevel 1 (
    echo.
    echo  The setup did not finish, so the app cannot start yet.
    echo  The Python being used here is:
    %PY% --version
    echo  The usual cause is a Python that is too new: some parts are not made for it yet.
    echo  Install Python 3.12 ^(open a terminal and run:  winget install Python.Python.3.12 ^), then double-click this file again.
    echo.
    pause
    exit /b 1
  )
)

%PY% -m freeopusclip.gui
echo.
pause
