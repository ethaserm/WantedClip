# Stops WantedClip and every program it started, so its folder can be deleted or replaced. Only touches programs that belong to it.
param([string]$AppDir)
$AppDir = $AppDir.TrimEnd('\')
$me = $PID
$all = Get-CimInstance Win32_Process
function Stop-Them($list, $label) {
  foreach ($p in $list) {
    if ($p.ProcessId -eq $me) { continue }
    try { Stop-Process -Id $p.ProcessId -Force -ErrorAction Stop; Write-Host ("  stopped " + $p.Name + " (" + $label + ")") } catch { }
  }
}
# 1. the black windows that run Start WantedClip.bat (they would start the app again), but not this window
$loops = $all | Where-Object { $_.Name -eq 'cmd.exe' -and ([string]$_.CommandLine) -match '(Start WantedClip|Auto Clip|Stream Clip|Live Stream Clip)\.bat' }
Stop-Them $loops 'window'
Start-Sleep -Milliseconds 400
# 2. the app and its helpers: Python running wantedclip, stream recordings and downloads, anything started from the app folder
$all = Get-CimInstance Win32_Process
$mine = $all | Where-Object {
  $cl = [string]$_.CommandLine; $ex = [string]$_.ExecutablePath
  if ($_.Name -match '^(cmd|powershell|pwsh|conhost|explorer|WindowsTerminal)(\.exe)?$') { return $false }
  # the installer and the uninstaller run this script and have the app folder in their own command line: never stop them
  if ($_.Name -match '(\.tmp|^unins\d*(\.exe)?|-Setup(\.exe)?)$' -or $cl -match '\\is-[A-Za-z0-9]+\.tmp\\') { return $false }
  ($ex -and $ex.StartsWith($AppDir, [System.StringComparison]::OrdinalIgnoreCase)) -or
  ($_.Name -match '^(python|pythonw|py)(\.exe)?$' -and $cl -match 'wantedclip|freeopusclip') -or
  ($_.Name -match '^ffmpeg' -and $cl -match '\\(WantedClip|FreeOpusClip)\\(streams|projects|downloads|uploads)\\') -or
  ($cl -and $cl.IndexOf($AppDir, [System.StringComparison]::OrdinalIgnoreCase) -ge 0)
}
Stop-Them $mine 'app or helper'
if (-not $loops -and -not $mine) { Write-Host "  Nothing of WantedClip was running." }
