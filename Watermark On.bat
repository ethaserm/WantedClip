@echo off
title Watermark ON
if defined WANTEDCLIP_HOME (
  if exist "%WANTEDCLIP_HOME%\watermark.key" del "%WANTEDCLIP_HOME%\watermark.key"
) else (
  if exist "%USERPROFILE%\WantedClip\watermark.key" del "%USERPROFILE%\WantedClip\watermark.key"
  if exist "%USERPROFILE%\FreeOpusClip\watermark.key" del "%USERPROFILE%\FreeOpusClip\watermark.key"
)
echo.
echo  The animated watermark is ON for every new export.
echo.
pause
