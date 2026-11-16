@echo off
title Licence
cd /d "%~dp0"
echo.
echo  Licence
echo  --------
echo  Enter your licence code if you have one. Press Enter to leave it as it is.
echo.
set "CODE="
set /p CODE=" Code: "
if not defined CODE exit /b 0
call "%~dp0find_python.bat"
if errorlevel 1 exit /b 1
rem write the code where the app keeps its files: never create a new folder next to an old one, or the app would switch to the empty one
if defined WANTEDCLIP_HOME (set "H=%WANTEDCLIP_HOME%") else if exist "%USERPROFILE%\WantedClip" (set "H=%USERPROFILE%\WantedClip") else if exist "%USERPROFILE%\FreeOpusClip" (set "H=%USERPROFILE%\FreeOpusClip") else (set "H=%USERPROFILE%\WantedClip")
if not exist "%H%" mkdir "%H%"
>"%H%\watermark.key" echo %CODE%
echo.
%PY% -m wantedclip.watermark > "%TEMP%\wantedclip-licence.txt"
type "%TEMP%\wantedclip-licence.txt"
findstr /c:"OFF" "%TEMP%\wantedclip-licence.txt" >nul
if errorlevel 1 (
  del "%H%\watermark.key" 2>nul
  echo  That code is not right, so the watermark stays on.
)
echo.
pause
