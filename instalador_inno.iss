#define MyAppName "Contador de FluxoV2"
#define MyAppVersion "0.1.0"
#define MyAppPublisher "ContadorFluxoV2"

[Setup]
AppId={{E3FA1D53-3D8E-4E6B-8D60-7D9BB6F7C8D0}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\ContadorFluxoV2
DefaultGroupName={#MyAppName}
OutputDir=installer
OutputBaseFilename=ContadorFluxoV2Setup
Compression=lzma
SolidCompression=yes
WizardStyle=modern
SetupIconFile=app_icon.ico

[Files]
Source: "dist\ContadorFluxoV2\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "dist\ContadorFluxoV2\config.json"; DestDir: "{commonappdata}\ContadorFluxoV2"; Flags: ignoreversion onlyifdoesntexist

[Dirs]
Name: "{commonappdata}\ContadorFluxoV2"; Permissions: users-modify

[Icons]
Name: "{group}\Contador em segundo plano"; Filename: "{app}\ContadorFluxoV2Tray.exe"
Name: "{group}\Calibrador"; Filename: "{app}\CalibradorFluxoV2.exe"
Name: "{group}\Pasta de dados"; Filename: "{commonappdata}\ContadorFluxoV2"
Name: "{autostartup}\Contador de FluxoV2"; Filename: "{app}\ContadorFluxoV2Tray.exe"

[Run]
Filename: "{app}\ContadorFluxoV2Tray.exe"; Description: "Iniciar Contador de FluxoV2"; Flags: nowait postinstall skipifsilent
