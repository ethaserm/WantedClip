@echo off
title Update FreeOpusClip
cd /d "%~dp0"
call "%~dp0find_python.bat"
if errorlevel 1 exit /b 1

echo.
echo  Updating FreeOpusClip to the latest version...
echo  Your projects are NOT touched: they live in your own FreeOpusClip folder in your user folder.
echo.

set "ZIP=%TEMP%\FreeOpusClip-latest.zip"
set "OUT=%TEMP%\FreeOpusClip-latest"

powershell -NoProfile -Command "try { [Net.ServicePointManager]::SecurityProtocol = 'Tls12'; Invoke-WebRequest -UseBasicParsing -Uri 'https://github.com/ethaserm/FreeOpusClip/archive/refs/heads/main.zip' -OutFile '%ZIP%' } catch { exit 1 }"
if errorlevel 1 (
  echo  Could not download the update. Check your internet connection.
  echo  If it keeps failing, the repo may still be private.
  echo.
  pause
  exit /b 1
)

if exist "%OUT%" rmdir /s /q "%OUT%"
powershell -NoProfile -Command "Expand-Archive -Force -Path '%ZIP%' -DestinationPath '%OUT%'"
if errorlevel 1 (
  echo  The download could not be unpacked. Try again.
  pause
  exit /b 1
)

rem the zip holds one folder (FreeOpusClip-main): copy what is inside it over this folder
robocopy "%OUT%\FreeOpusClip-main" "%~dp0." /E /NFL /NDL /NJH /NJS /NP /XF "Update FreeOpusClip.bat" >nul
if errorlevel 8 (
  echo  Some files could not be replaced. Close FreeOpusClip first, then run this again.
  pause
  exit /b 1
)

rem keep the pip packages in step with the new version
%PY% -m pip install -q -r requirements.txt

del "%ZIP%" >nul 2>nul
rmdir /s /q "%OUT%" >nul 2>nul

echo.
echo  Done. Start FreeOpusClip as usual.
echo.
pause
