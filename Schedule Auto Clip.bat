@echo off
title FreeOpusClip - schedule auto clip
cd /d "%~dp0"
echo.
echo  This sets up a Windows task that runs "Auto Clip.bat" for you.
echo  If the PC is off at that time, it runs as soon as the PC is next on.
echo  (Put video links in autoclip\links.txt first.)
echo.
set /p T="What time? (for example 5:00pm, then press Enter): "
if "%T%"=="" set T=5:00pm
echo.
echo  Which days? Type them with commas and no spaces, for example Thursday,Saturday,Sunday
echo  Or just press Enter for every day.
set /p D="Days: "
if "%D%"=="" set D=Monday,Tuesday,Wednesday,Thursday,Friday,Saturday,Sunday
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0schedule_autoclip.ps1" -AppDir "%~dp0" -Time "%T%" -Days "%D%"
echo.
pause
