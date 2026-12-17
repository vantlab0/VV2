; Inno Setup script for vv2.
; Build the app first with build_exe.bat, then run build_setup.bat.

#define MyAppName "vv2"
#define MyAppVersion "0.1.0"
#define MyAppPublisher "vv2"
#define MyAppExeName "vv2.exe"

[Setup]
AppId={{9C4B6E2A-7F3D-4A8E-B1C5-2D6F8A0E4B71}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir=..\dist
OutputBaseFilename=vv2-Setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
MinVersion=10.0
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#MyAppExeName}
#if FileExists(AddBackslash(SourcePath) + "icon.ico")
SetupIconFile=icon.ico
#endif

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "vbcable"; Description: "Open the VB-Cable download page (virtual microphone)"; GroupDescription: "Audio setup:"; Flags: checkedonce

[Files]
Source: "..\dist\vv2\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
#if DirExists(AddBackslash(SourcePath) + "models\hf")
Source: "models\hf\*"; DestDir: "{localappdata}\vv2\hf"; Flags: ignoreversion recursesubdirs createallsubdirs
#endif

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
Filename: "https://vb-audio.com/Cable/"; Flags: shellexec nowait postinstall skipifsilent; Tasks: vbcable
