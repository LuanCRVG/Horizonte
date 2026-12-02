; Gerado com Inno Setup 6.7.4. tools/build_installer.py fornece a versão.
; O banco do usuário não é instalado nem removido por este script.
#ifndef MyAppVersion
  #define MyAppVersion "1.11.1"
#endif
#ifndef MySourceDir
  #define MySourceDir "..\dist\" + MyAppVersion + "\Horizonte"
#endif
[Setup]
#ifdef QaMode
AppId=Horizonte-Installer-QA
CreateUninstallRegKey=no
DefaultGroupName=Horizonte-Installer-QA
#else
AppId={{D60409ED-45B6-4B54-9F75-D435DDA42152}
DefaultGroupName=Horizonte
#endif
AppName=Horizonte
AppVersion={#MyAppVersion}
AppPublisher=Horizonte Finanças
DefaultDirName={localappdata}\Programs\Horizonte
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=Horizonte-{#MyAppVersion}-Instalador
SetupIconFile=horizonte.ico
UninstallDisplayIcon={app}\Horizonte.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
AllowNoIcons=yes
InfoBeforeFile=..\docs\INSTALACAO.txt

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "Criar atalho na área de trabalho"; GroupDescription: "Atalhos:"; Flags: unchecked

[Files]
Source: "{#MySourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; Remove somente os três arquivos estáticos da antiga configuração de e-mail.
Type: files; Name: "{app}\configuracao-email\Code.gs"
Type: files; Name: "{app}\configuracao-email\appsscript.json"
Type: files; Name: "{app}\configuracao-email\LEIA-ME.txt"
Type: dirifempty; Name: "{app}\configuracao-email"

[Icons]
#ifdef QaMode
Name: "{app}\Atalhos\Horizonte"; Filename: "{app}\Horizonte.exe"; WorkingDir: "{app}"
#else
Name: "{group}\Horizonte"; Filename: "{app}\Horizonte.exe"
Name: "{autodesktop}\Horizonte"; Filename: "{app}\Horizonte.exe"; Tasks: desktopicon
#endif

[Run]
Filename: "{app}\Horizonte.exe"; Description: "Abrir Horizonte"; Flags: nowait postinstall skipifsilent
