@echo off
title Update the downloader
cd /d "%~dp0"
echo.
echo  Updating the part of FreeOpusClip that downloads videos from links...
echo.
python -m pip install -U yt-dlp
if errorlevel 1 (
  echo.
  echo  The update failed. Check your internet connection, or that Python is installed.
  echo.
  pause
  exit /b 1
)
echo.
echo  Done. Close FreeOpusClip if it is open, start it again, and try your link again.
echo.
pause
