@echo off
title Watermark ON
if defined FREEOPUSCLIP_HOME (set "H=%FREEOPUSCLIP_HOME%") else (set "H=%USERPROFILE%\FreeOpusClip")
if exist "%H%\watermark.key" del "%H%\watermark.key"
echo.
echo  The animated watermark is ON for every new export.
echo.
pause
