; WantedClip-Setup.exe: installs the app with its own Python and ffmpeg for the signed-in user (no administrator needed).
; Built by .github/workflows/windows-installer.yml:  iscc installer\WantedClip.iss /DVersion=0.1.0 /DStage=stage /DOut=dist
#ifndef Version
  #define Version "0.0.0"
#endif
#ifndef Stage
  #define Stage "..\stage"
#endif
#ifndef Out
  #define Out "..\dist"
#endif

[Setup]
AppId={{6F1C2B8E-4A0D-4B7C-9E53-7A2D5C1E9B40}
AppName=WantedClip
AppVersion={#Version}
AppPublisher=WantedClip
DefaultDirName={localappdata}\Programs\WantedClip
DefaultGroupName=WantedClip
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir={#Out}
OutputBaseFilename=WantedClip-Setup
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\WantedClip.exe
UninstallDisplayName=WantedClip
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=no
RestartApplications=no

[Tasks]
Name: "desktopicon"; Description: "Put an icon on the desktop"; Flags: checkedonce
Name: "startup"; Description: "Start WantedClip when Windows starts (so it keeps watching your streams)"; Flags: unchecked

[Files]
Source: "{#Stage}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\WantedClip"; Filename: "{app}\WantedClip.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\WantedClip"; Filename: "{app}\WantedClip.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "WantedClip"; ValueData: """{app}\WantedClip.exe"" startup"; Tasks: startup; Flags: uninsdeletevalue

[Run]
Filename: "{app}\WantedClip.exe"; Description: "Start WantedClip now"; Flags: nowait postinstall skipifsilent
; an update runs this installer silently: the app that started it was stopped, so it starts again here
Filename: "{app}\WantedClip.exe"; Flags: nowait skipifnotsilent

[UninstallDelete]
; the app writes files of its own (updates of the downloader, caches): they go too. Your projects, clips and settings live in your WantedClip folder (in your user folder), not here, and stay.
Type: filesandordirs; Name: "{app}"

[Code]
procedure StopWantedClip();
var
  script: string;
  code: Integer;
begin
  script := ExpandConstant('{app}\stop_wantedclip.ps1');
  if FileExists(script) then
    Exec('powershell.exe', '-NoProfile -ExecutionPolicy Bypass -File "' + script + '" -AppDir "' + ExpandConstant('{app}') + '"',
         '', SW_HIDE, ewWaitUntilTerminated, code);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssInstall then
    StopWantedClip();       { an older copy that is running would keep its files locked }
end;

function InitializeUninstall(): Boolean;
begin
  StopWantedClip();
  Result := True;
end;
