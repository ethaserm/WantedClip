@echo off
title FreeOpusClip - live stream clipper
cd /d "%~dp0"
echo.
echo  LIVE STREAM CLIPPER: records a stream that is live right now and clips the moments the chat goes wild.
echo  Keep this window open and the computer on. Press Ctrl+C to stop. Clips appear in the "clips" folder.
echo.
where python >nul 2>nul
if errorlevel 1 (
  echo  Python was not found. Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
  pause
  exit /b 1
)
python -c "import chat_downloader" >nul 2>nul
if errorlevel 1 (
  echo  First time only: installing the live chat helper ...
  python -m pip install chat-downloader
)
set /p S="Paste the link of the live stream, then press Enter: "
python -m freeopusclip.streamclip %S% --live -o clips
echo.
echo  Stopped. Open the "clips" folder: the clips and moments.txt are inside.
pause
