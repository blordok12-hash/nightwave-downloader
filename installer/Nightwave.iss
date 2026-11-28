; Nightwave installer — Inno Setup 7
; Build with: ISCC.exe installer\Nightwave.iss

#define AppName "Nightwave"
#define AppVersion "1.0.0"
#define AppPublisher "Nightwave"
#define AppExe "Nightwave.exe"
#define AppId "{{35B5D219-DFAD-4901-9097-7A0AA9B0EEB2}"

[Setup]
AppId={#AppId}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
AppCopyright=Copyright (C) 2026 {#AppPublisher}
VersionInfoVersion=1.0.0.0
VersionInfoCompany={#AppPublisher}
VersionInfoDescription={#AppName} Video & Music Downloader Setup
VersionInfoProductName={#AppName}
VersionInfoProductVersion={#AppVersion}
VersionInfoOriginalFileName=Nightwave-Setup-{#AppVersion}.exe

DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
AllowNoIcons=yes
PrivilegesRequired=lowest
UsePreviousAppDir=yes

ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763

OutputDir=..\installer_output
OutputBaseFilename=Nightwave-Setup-{#AppVersion}
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}

Compression=lzma2/ultra64
SolidCompression=yes
CloseApplications=yes
RestartApplications=no
SetupLogging=yes

DisableWelcomePage=no
WizardStyle=modern dark includetitlebar
WizardImageFile=wizard_large.png
WizardSmallImageFile=wizard_small.png
WizardImageBackColor=$100B09
WizardSmallImageBackColor=$100B09
InfoBeforeFile=before_install.txt

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\Nightwave\Nightwave.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\Nightwave\_internal\*"; DestDir: "{app}\_internal"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\dist\Nightwave\ffmpeg.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\Nightwave\ffprobe.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\Nightwave\deno.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\Nightwave\ffmpeg-LICENSE.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\Nightwave\ffmpeg-README.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\Nightwave\deno-LICENSE.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\Nightwave\THIRD_PARTY_NOTICES.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\Nightwave\README.md"; DestDir: "{app}"; Flags: ignoreversion isreadme

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"; Comment: "Video & music downloader"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon; Comment: "Video & music downloader"

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\_internal"
Type: dirifempty; Name: "{app}"
