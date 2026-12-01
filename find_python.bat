@echo off
rem Finds a Python that all of WantedClip's parts can be installed on (3.10 to 3.13 are the safe ones, 3.12 is the best choice).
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
if defined ASKED goto try_next

echo.
echo  WantedClip needs Python 3.12 (3.10 to 3.13 also work). The Python on this computer is:
python --version 2>nul
echo  (the newest Pythons are too new: some parts of the app are not made for them yet)
echo.
set "A="
set /p A=" Install Python 3.12 for you now? Your other Python is not touched. (y/n): "
if /i not "%A%"=="y" goto manual
set "ASKED=1"

rem one way after the other until Python 3.12 is there: a way that fails (a broken winget, no internet for one of them) just moves on to the next
:try_next
if not defined T_PY goto try_py
if not defined T_WG goto try_winget
if not defined T_DL goto try_download
goto manual

:try_py
set "T_PY=1"
where py >nul 2>nul
if errorlevel 1 goto detect
echo.
echo  Trying the Python install manager...
py install 3.12
goto detect

:try_winget
set "T_WG=1"
where winget >nul 2>nul
if errorlevel 1 goto detect
echo.
echo  Trying winget...
winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
goto detect

:try_download
set "T_DL=1"
echo.
echo  Downloading Python 3.12 from python.org (about 25 MB, one or two minutes - please wait)...
set "PYURL=https://www.python.org/ftp/python/3.12.8/python-3.12.8-amd64.exe"
set "PYEXE=%TEMP%\wantedclip-python-3.12.exe"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ProgressPreference='SilentlyContinue'; try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -UseBasicParsing -Uri '%PYURL%' -OutFile '%PYEXE%' } catch { exit 1 }"
if errorlevel 1 goto detect
if not exist "%PYEXE%" goto detect
echo  Installing it for you only (no admin needed; your other Python is not touched)...
"%PYEXE%" /quiet InstallAllUsers=0 PrependPath=0 Include_launcher=0 Include_test=0 Include_doc=0 Shortcuts=0
del "%PYEXE%" >nul 2>nul
goto detect

:manual
echo.
echo  Python 3.12 is still not available. Install it by ONE of these ways, then double-click this file again:
echo    - download it from https://www.python.org/downloads/release/python-3128/ ^(Windows installer 64-bit^), run it and tick "Add python.exe to PATH" on the first screen
echo    - open a terminal and run:   py install 3.12      (if you installed Python with the new Python install manager)
echo    - open a terminal and run:   winget install Python.Python.3.12      (if winget says the source is missing, first run:  winget source reset --force  as administrator)
echo.
if "%FOC_AUTO%"=="" pause
exit /b 1
