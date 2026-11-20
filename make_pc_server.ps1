# Sets this PC up to keep watching streams all the time. Every change is a normal Windows setting and can be undone in Windows' own settings.
param([string]$AppDir)
$me = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
  Start-Process powershell -Verb RunAs -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" -AppDir `"$AppDir`""
  exit
}
Write-Host ""
Write-Host " Changing this PC's settings ..."
Write-Host ""
# 1. never sleep or hibernate (plugged in, and on battery too: a power cut should not stop the watching), the screen may switch itself off
powercfg /change standby-timeout-ac 0
powercfg /change standby-timeout-dc 0
powercfg /change hibernate-timeout-ac 0
powercfg /change hibernate-timeout-dc 0
powercfg /change monitor-timeout-ac 10
Write-Host " [1/4] The PC no longer goes to sleep."
# 2. closing the lid does nothing
powercfg /setacvalueindex SCHEME_CURRENT SUB_BUTTONS LIDACTION 0
powercfg /setdcvalueindex SCHEME_CURRENT SUB_BUTTONS LIDACTION 0
powercfg /setactive SCHEME_CURRENT
Write-Host " [2/4] Closing the lid does nothing (keep the PC plugged in, somewhere airy: a closed laptop that is recording gets warm)."
# 3. let devices on a private (home) network open the app
if (-not (Get-NetFirewallRule -DisplayName 'WantedClip' -ErrorAction SilentlyContinue)) {
  New-NetFirewallRule -DisplayName 'WantedClip' -Direction Inbound -Protocol TCP -LocalPort 8795 -Action Allow -Profile Private | Out-Null
}
Write-Host " [3/4] Devices on your home Wi-Fi may open the app (private networks only)."
# 4. Windows Update must not restart the PC while it is watching (the longest "active hours" Windows allows is 18 hours)
try {
  $key = 'HKLM:\SOFTWARE\Microsoft\WindowsUpdate\UX\Settings'
  if (-not (Test-Path $key)) { New-Item -Path $key -Force | Out-Null }
  Set-ItemProperty -Path $key -Name ActiveHoursStart -Value 6 -Type DWord
  Set-ItemProperty -Path $key -Name ActiveHoursEnd -Value 0 -Type DWord
  Write-Host " [4/4] Windows Update will not restart the PC between 06:00 and midnight."
} catch { Write-Host " [4/4] Could not set Windows Update's active hours here: set them yourself in Settings, Windows Update, Advanced options." }
Write-Host ""
Write-Host " Done. Two more things make it dependable:"
Write-Host "  * After a power cut, Windows waits at the sign-in screen and WantedClip only starts once you sign in. To avoid that, press the Windows key,"
Write-Host "    type netplwiz, press Enter, untick 'Users must enter a user name and password', OK. (Only do that on a PC nobody else can reach.)"
Write-Host "  * In the app: Settings -> 'Use it from my phone and other devices', then install the free Tailscale app on this PC and your phone to reach it away from home."
Write-Host ""
