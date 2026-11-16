# Sets up a task that runs Auto Clip on the days and time you choose, and when the PC is next on if it was off.
param([string]$AppDir, [string]$Time = "5:00pm", [string]$Days = "Monday,Tuesday,Wednesday,Thursday,Friday,Saturday,Sunday")
$AppDir = $AppDir.TrimEnd('\')
$bat = Join-Path $AppDir "Auto Clip.bat"
$action = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c set FOC_AUTO=1 && `"$bat`"" -WorkingDirectory $AppDir
$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek ($Days -split ',') -At $Time
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -WakeToRun -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 4)
Unregister-ScheduledTask -TaskName "FreeOpusClip auto clip" -Confirm:$false -ErrorAction SilentlyContinue   # the one made under the old name
Register-ScheduledTask -TaskName "WantedClip auto clip" -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null
Write-Host "Done. Auto Clip will run on $Days at $Time (or as soon as the PC is next on)."
