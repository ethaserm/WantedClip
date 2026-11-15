@echo off
title Update the downloader
cd /d "%~dp0"
call "%~dp0find_python.bat"
if errorlevel 1 exit /b 1
echo.
echo  Updating the part of FreeOpusClip that downloads videos from links...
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
echo.
echo  Done. Close FreeOpusClip if it is open, start it again, and try your link again.
echo.
pause
