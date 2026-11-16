@echo off
title Update the downloader
cd /d "%~dp0"
call "%~dp0find_python.bat"
if errorlevel 1 exit /b 1
echo.
echo  Updating the part of WantedClip that downloads videos from links...
echo  (this also adds the small helper YouTube needs now)
echo.
%PY% -m pip install -U "yt-dlp[default]"
if errorlevel 1 (
  echo.
  echo  The update failed. Check your internet connection, or that Python is installed.
  echo.
  pause
  exit /b 1
)
rem the helper (a JavaScript runtime): it comes as a pip package on 64-bit Windows. If it can't be added, the rest still works.
%PY% -m pip install -U deno
%PY% -c "import sys; from wantedclip.gui.ytauth import have_js_runtime; sys.exit(0 if have_js_runtime() else 1)" >nul 2>nul
if errorlevel 1 (
  echo.
  echo  pip could not add the helper on this computer ^(common on Windows ARM laptops^): getting the portable one instead...
  set "FOC_AUTO=1"
  call "%~dp0Install Download Helper.bat"
  set "FOC_AUTO="
)
echo.
echo  Done. Close WantedClip if it is open, start it again, and try your link again.
echo.
pause
