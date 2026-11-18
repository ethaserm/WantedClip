@echo off
title WantedClip
cd /d "%~dp0"

if not exist "requirements.txt" (
  echo.
  echo  The app's files are not next to this file.
  echo  This usually means you opened it from INSIDE the zip file.
  echo.
  echo    1. Close this window.
  echo    2. Right-click the zip file and choose "Extract All..." then Extract.
  echo    3. Open the new folder. If it holds another folder, open that too.
  echo    4. Double-click "Start WantedClip.bat" there.
  echo.
  pause
  exit /b 1
)

call "%~dp0find_python.bat"
if errorlevel 1 exit /b 1

%PY% -c "import faster_whisper, cv2, yt_dlp_ejs" >nul 2>nul
if errorlevel 1 (
  echo.
  echo  First run: installing the parts WantedClip needs.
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

rem YouTube links need a small JavaScript helper. The pip one only exists for 64-bit Windows, so if there is none, fetch the portable one.
%PY% -c "import sys; from wantedclip.gui.ytauth import have_js_runtime; sys.exit(0 if have_js_runtime() else 1)" >nul 2>nul
if errorlevel 1 (
  echo.
  echo  One more small helper is needed for YouTube links. Getting it now ^(about 30 MB, only the first time^)...
  echo.
  set "FOC_AUTO=1"
  call "%~dp0Install Download Helper.bat"
  set "FOC_AUTO="
)

rem YouTube changes every week or two and an old downloader stops recording streams: look for a newer one (at most once a day)
rem Started by Windows when you sign in ("Start With Windows.bat" sets that up): no browser pop-up and no waiting for a key at the end
set "FOC_ARGS="
if /i "%~1"=="startup" set "FOC_ARGS=--no-browser"

%PY% -m wantedclip.ytupdate

set "FOC_TRIES=0"
:run
%PY% -m wantedclip.gui %FOC_ARGS%
if errorlevel 1 (
  set /a FOC_TRIES+=1
  if %FOC_TRIES% LSS 40 (
    echo.
    echo  WantedClip stopped unexpectedly ^(that was number %FOC_TRIES%^). Starting it again in 5 seconds; it picks the streams up where they were.
    echo  What went wrong is written to crash.log in your WantedClip folder.
    timeout /t 5 /nobreak >nul
    goto run
  )
)
echo.
if /i "%~1"=="startup" exit /b
pause
