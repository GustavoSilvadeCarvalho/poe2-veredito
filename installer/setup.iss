; Instalador do PoE2 Veredito (Inno Setup 6). Compilado pelo GitHub Actions.
; Instala por usuário (sem pedir administrador), então a atualização automática roda sem UAC.
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6B0F3C1E-9D2A-4F7B-8E51-2C7A9F0D4B11}
AppName=PoE2 Veredito
AppVersion={#AppVersion}
AppPublisher=PoE2 Veredito
DefaultDirName={localappdata}\Programs\PoE2 Veredito
DefaultGroupName=PoE2 Veredito
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=PoE2-Veredito-{#AppVersion}-Setup
SetupIconFile=..\assets\icone.ico
UninstallDisplayIcon={app}\PoE2Veredito.exe
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "Criar atalho na área de trabalho"

[Files]
Source: "..\dist\PoE2Veredito\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{group}\PoE2 Veredito"; Filename: "{app}\PoE2Veredito.exe"; AppUserModelID: "PoE2Veredito.App"
Name: "{autodesktop}\PoE2 Veredito"; Filename: "{app}\PoE2Veredito.exe"; AppUserModelID: "PoE2Veredito.App"; Tasks: desktopicon

[Run]
Filename: "{app}\PoE2Veredito.exe"; Description: "Abrir o PoE2 Veredito"; Flags: nowait postinstall
