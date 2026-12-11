; Nassim Image Studio — Inno Setup script
#define AppName      "Nassim Image Studio"
#define AppPublisher "Nassim Hamiti"
#define AppEmail     "nas.hamiti89@gmail.com"
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif
#define AppExeName   "NassimImageStudio.exe"

[Setup]
AppId={{7C2B6F10-9C3A-4B5E-9A41-8F2D0C3A1B5E}}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL=mailto:{#AppEmail}
AppSupportURL=mailto:{#AppEmail}
DefaultDirName={autopf}\NassimImageStudio
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
OutputDir=dist\installer
OutputBaseFilename=NassimImageStudio-Setup-{#AppVersion}
Compression=lzma
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#AppExeName}
; SetupIconFile=assets\app.ico   ← أزل التعليق فقط إذا كان الملف موجوداً فعلاً

[Languages]
Name: "arabic";  MessagesFile: "compiler:Languages\Arabic.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "dist\NassimImageStudio\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}";                       Filename: "{app}\{#AppExeName}"
Name: "{group}\{cm:UninstallProgram,{#AppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}";                 Filename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(AppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
