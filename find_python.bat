@echo off
rem Finds a Python that all of FreeOpusClip's parts can be installed on (3.10 to 3.13 are the safe ones, 3.12 is the best choice).
rem Sets PY to the command to use, for example  py -3.12  . If there is none it explains what to install and exits with an error.
set "PY="
rem the Python install manager may ask "install 3.12 now?" when a version is missing: never let it wait for an answer here
set "PYTHON_MANAGER_AUTOMATIC_INSTALL=false"

for %%V in (3.12 3.13 3.11 3.10) do (
  if not defined PY (
    py -%%V -c "import sys" <nul >nul 2>nul
    if not errorlevel 1 set "PY=py -%%V"
  )
)

for %%P in ("%LocalAppData%\Python\pythoncore-3.12-64\python.exe" "%LocalAppData%\Programs\Python\Python312\python.exe" "%LocalAppData%\Python\pythoncore-3.13-64\python.exe" "%LocalAppData%\Programs\Python\Python313\python.exe" "%LocalAppData%\Programs\Python\Python311\python.exe" "%LocalAppData%\Programs\Python\Python310\python.exe") do (
  if not defined PY if exist %%P set PY="%%~P"
)

if not defined PY (
  python -c "import sys; sys.exit(0 if (3, 10) <= sys.version_info[:2] <= (3, 14) else 1)" <nul >nul 2>nul
  if not errorlevel 1 set "PY=python"
)

if defined PY exit /b 0

echo.
echo  FreeOpusClip needs Python 3.12 (3.10 to 3.13 also work).
python --version 2>nul
if not errorlevel 1 echo  - that Python is too new or too old for some of the parts, so they cannot be installed on it.
echo.
where winget >nul 2>nul
if errorlevel 1 goto manual
set "A="
set /p A=" Install Python 3.12 for you now? Your other Python is not touched. (y/n): "
if /i not "%A%"=="y" goto manual
winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
echo.
echo  When that has finished, close this window and double-click the file again.
if "%FOC_AUTO%"=="" pause
exit /b 1

:manual
echo.
echo  Install Python 3.12 from https://www.python.org/downloads/ (tick "Add python.exe to PATH" on the first screen),
echo  or open a terminal and run:   winget install Python.Python.3.12
echo  Then double-click this file again.
echo.
if "%FOC_AUTO%"=="" pause
exit /b 1
