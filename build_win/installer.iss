; Inno Setup script for the Windows installer. Built by .github/workflows/build-windows.yml
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{8E4B7C1A-6F2D-4B8E-9C3A-PS99SNIPER01}
AppName=PS99 Sniper
AppVersion={#AppVersion}
AppPublisher=PS99 Sniper
DefaultDirName={localappdata}\Programs\PS99 Sniper
DefaultGroupName=PS99 Sniper
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=PS99-Sniper-Setup
SetupIconFile=..\assets\ps99sniper.ico
UninstallDisplayIcon={app}\PS99 Sniper.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[InstallDelete]
; an update replaces the whole program folder, so files an older version had (and this one doesn't) don't pile up.
; (your settings, logs and icon library live in %APPDATA%\PS99 Sniper and are never touched)
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\PS99 Sniper\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\PS99 Sniper"; Filename: "{app}\PS99 Sniper.exe"
Name: "{autodesktop}\PS99 Sniper"; Filename: "{app}\PS99 Sniper.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\PS99 Sniper.exe"; Description: "Open PS99 Sniper"; Flags: nowait postinstall skipifsilent
; auto-update: the app runs this installer silently with /RELAUNCH=1, so reopen it afterwards
Filename: "{app}\PS99 Sniper.exe"; Flags: nowait; Check: ShouldRelaunch

[UninstallRun]
; (only if you set up the separate Roblox account: Windows asks, then its Windows user is deleted)
Filename: "{app}\PS99 Sniper.exe"; Parameters: "--uninstalling"; RunOnceId: "GameUser"

[Code]
function ShouldRelaunch: Boolean;
begin
  Result := ExpandConstant('{param:RELAUNCH|0}') = '1';
end;
