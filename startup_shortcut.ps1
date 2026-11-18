# Puts (or removes) a shortcut to WantedClip in the Windows Startup folder, so the app starts by itself when you sign in.
param([string]$AppDir, [switch]$Remove)
$AppDir = $AppDir.TrimEnd('\')
$link = Join-Path ([Environment]::GetFolderPath('Startup')) 'WantedClip.lnk'
if ($Remove) {
  if (Test-Path $link) { Remove-Item $link -Force; Write-Host " Done. WantedClip will no longer start by itself." }
  else { Write-Host " It was not set up, so there is nothing to undo." }
  exit 0
}
$shell = New-Object -ComObject WScript.Shell
$s = $shell.CreateShortcut($link)
$s.TargetPath = Join-Path $AppDir 'Start WantedClip.bat'
$s.Arguments = 'startup'
$s.WorkingDirectory = $AppDir
$s.WindowStyle = 7
$s.Description = 'WantedClip (starts by itself when you sign in)'
$s.Save()
Write-Host " Done. WantedClip will start by itself, minimised, every time you sign in."
Write-Host " (It does not open the browser: open http://127.0.0.1:8795 when you want to look.)"
