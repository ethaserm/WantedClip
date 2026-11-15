@echo off
rem Finds a Python that all of FreeOpusClip's parts can be installed on (3.10 to 3.13 are the safe ones, 3.12 is the best choice).
rem Sets PY to the command to use, for example  py -3.12  . If there is none it explains what to install, offers to do it, and exits with an error.
rem Whether a Python works is decided by what it PRINTS, never by its exit code: the Python install manager's "py" can report success while saying
rem "No runtime installed that matches 3.12".
set "PY="
set "TRIED="
rem the Python install manager may ask "install 3.12 now?" when a version is missing: never let it wait for an answer here
set "PYTHON_MANAGER_AUTOMATIC_INSTALL=false"

:detect
for %%V in (3.12 3.13 3.11 3.10) do (
  if not defined PY (
    for /f "delims=" %%A in ('py -%%V -c "print(12345)" 2^>nul') do if "%%A"=="12345" set "PY=py -%%V"
  )
)

for %%P in ("%LocalAppData%\Python\pythoncore-3.12-64\python.exe" "%LocalAppData%\Programs\Python\Python312\python.exe" "%LocalAppData%\Python\pythoncore-3.13-64\python.exe" "%LocalAppData%\Programs\Python\Python313\python.exe" "%LocalAppData%\Programs\Python\Python311\python.exe" "%LocalAppData%\Programs\Python\Python310\python.exe") do (
  if not defined PY if exist %%P set PY="%%~P"
)

if not defined PY (
  for /f "delims=" %%A in ('python -c "import sys;print(310<=sys.version_info[0]*100+sys.version_info[1]<=314)" 2^>nul') do if "%%A"=="True" set "PY=python"
)

if defined PY exit /b 0
if defined TRIED goto manual

echo.
echo  FreeOpusClip needs Python 3.12 (3.10 to 3.13 also work). The Python on this computer is:
python --version 2>nul
echo  (the newest Pythons are too new: some parts of the app are not made for them yet)
echo.
where py >nul 2>nul
if not errorlevel 1 goto offer_py
where winget >nul 2>nul
if not errorlevel 1 goto offer_winget
goto manual

:offer_py
set "A="
set /p A=" Install Python 3.12 for you now? Your other Python is not touched. (y/n): "
if /i not "%A%"=="y" goto manual
py install 3.12
set "TRIED=1"
goto detect

:offer_winget
set "A="
set /p A=" Install Python 3.12 for you now? Your other Python is not touched. (y/n): "
if /i not "%A%"=="y" goto manual
winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
set "TRIED=1"
goto detect

:manual
echo.
echo  Python 3.12 is still not available. Install it by ONE of these ways, then double-click this file again:
echo    - open a terminal and run:   py install 3.12      (if you installed Python with the new Python install manager)
echo    - open a terminal and run:   winget install Python.Python.3.12
echo    - download it from https://www.python.org/downloads/ and tick "Add python.exe to PATH" on the first screen
echo.
if "%FOC_AUTO%"=="" pause
exit /b 1
