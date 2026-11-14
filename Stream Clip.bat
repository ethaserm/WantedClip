@echo off
title FreeOpusClip - stream clipper
cd /d "%~dp0"
echo.
echo  STREAM CLIPPER: finds the moments the chat went wild and clips them. You never watch the stream.
echo.
where python >nul 2>nul
if errorlevel 1 (
  echo  Python was not found. Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
  pause
  exit /b 1
)
set /p S="Paste the stream link (or drag the stream video file here), then press Enter: "
set C=
echo.
echo  If you have a chat file, drag it here. If you pasted a link, just press Enter.
set /p C="Chat file: "
set EXTRA=
set /p V="Make vertical Shorts instead of plain cuts? (y/n): "
if /i "%V%"=="y" set EXTRA=--shorts
if "%C%"=="" (
  python -m freeopusclip.streamclip %S% -o clips %EXTRA%
) else (
  python -m freeopusclip.streamclip %S% --chat %C% -o clips %EXTRA%
)
echo.
echo  Done. Open the "clips" folder here: the clips and moments.txt are inside.
pause
