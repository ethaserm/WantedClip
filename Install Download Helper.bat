@echo off
title Install the YouTube download helper
cd /d "%~dp0"
echo.
echo  Adding the small helper program that YouTube downloads need now (Node.js).
echo  It is saved inside this app folder, in a folder called "tools". Nothing else on this computer changes.
echo.
powershell -NoProfile -Command "$ErrorActionPreference='Stop'; [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; $arch = if ($env:PROCESSOR_ARCHITECTURE -eq 'ARM64') {'win-arm64'} else {'win-x64'}; $base='https://nodejs.org/dist/latest-v22.x/'; $sums=(Invoke-WebRequest -UseBasicParsing ($base+'SHASUMS256.txt')).Content; $line=($sums -split '\r?\n' | Where-Object { $_ -match ('node-v[0-9.]+-'+$arch+'\.zip\s*$') } | Select-Object -First 1); if(-not $line){throw ('No download found for '+$arch)}; $p=$line.Trim() -split '\s+'; $hash=$p[0].ToLower(); $name=$p[1]; $zip=Join-Path $env:TEMP $name; Write-Host ('Downloading '+$name+' (about 30 MB)...'); Invoke-WebRequest -UseBasicParsing ($base+$name) -OutFile $zip; if((Get-FileHash $zip -Algorithm SHA256).Hash.ToLower() -ne $hash){Remove-Item $zip -Force; throw 'The download did not match its checksum, so it was thrown away.'}; $tmp=Join-Path $env:TEMP 'foc-node'; if(Test-Path $tmp){Remove-Item $tmp -Recurse -Force}; Expand-Archive -Path $zip -DestinationPath $tmp -Force; $exe=Get-ChildItem $tmp -Recurse -Filter node.exe | Select-Object -First 1; if(-not $exe){throw 'node.exe was not inside the download.'}; New-Item -ItemType Directory -Force '%~dp0tools' | Out-Null; Copy-Item $exe.FullName '%~dp0tools\node.exe' -Force; Remove-Item $zip,$tmp -Recurse -Force; Write-Host 'Helper version:'; & '%~dp0tools\node.exe' --version"
if errorlevel 1 (
  echo.
  echo  That did not work. The network may be blocking nodejs.org, or PowerShell may be restricted here.
  echo  You can do it by hand instead: see "YouTube downloads need a helper" in README.md.
  echo.
  if "%FOC_AUTO%"=="" pause
  exit /b 1
)
echo.
echo  Done. Close WantedClip, start it again, and open Options: "YouTube downloads helper" should say Ready.
echo.
if "%FOC_AUTO%"=="" pause
