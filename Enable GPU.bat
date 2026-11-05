@echo off
title FreeOpusClip - turn on the graphics card
cd /d "%~dp0"

echo.
echo  This makes speech recognition much faster on a computer with an NVIDIA graphics card.
echo  It is optional. FreeOpusClip works fine without it.
echo.

where nvidia-smi >nul 2>nul
if errorlevel 1 (
  echo  No NVIDIA graphics card was found on this computer, so there is nothing to turn on.
  echo  (AMD and Intel graphics cards are not supported for this.)
  echo.
  pause
  exit /b 1
)

where python >nul 2>nul
if errorlevel 1 (
  echo  Python was not found. Run "Start FreeOpusClip.bat" once first, then come back here.
  echo.
  pause
  exit /b 1
)

echo  Installing the NVIDIA parts (about 1 GB). Please wait...
echo.
python -m pip install nvidia-cublas-cu12 nvidia-cudnn-cu12
if errorlevel 1 (
  echo.
  echo  The install did not finish. Check your internet connection and try again.
  echo.
  pause
  exit /b 1
)

echo.
python -c "import ctranslate2; n = ctranslate2.get_cuda_device_count(); print('  Graphics cards FreeOpusClip can use:', n)"
echo.
echo  Done. Start FreeOpusClip as usual. Open Settings in the app: "Graphics card" should say Found.
echo  If a GPU run ever fails, the app quietly falls back to the processor, so nothing breaks.
echo.
pause
