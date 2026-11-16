@echo off
title Watermark ON
if defined REELHOUND_HOME (
  if exist "%REELHOUND_HOME%\watermark.key" del "%REELHOUND_HOME%\watermark.key"
) else (
  if exist "%USERPROFILE%\Reelhound\watermark.key" del "%USERPROFILE%\Reelhound\watermark.key"
  if exist "%USERPROFILE%\FreeOpusClip\watermark.key" del "%USERPROFILE%\FreeOpusClip\watermark.key"
)
echo.
echo  The animated watermark is ON for every new export.
echo.
pause
