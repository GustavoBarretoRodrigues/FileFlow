; Instalador do FileFlow (Inno Setup 6). Gere via packaging\build.ps1.
; Compilacao manual: ISCC.exe /DMyAppVersion=0.9.0 packaging\installer.iss

#ifndef MyAppVersion
  #define MyAppVersion "0.9.0"
#endif
#define MyAppName "FileFlow"
#define MyAppPublisher "FileFlow"
#define MyAppExeName "FileFlow.exe"

[Setup]
; GUID fixo: identifica o app em atualizacoes e na desinstalacao. NAO mude depois de publicar.
AppId={{737EBDCA-0A84-4A54-9BDE-D4E3FDE3D9C6}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
; instala por usuario, sem pedir administrador (o usuario pode escolher "para todos")
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist-installer
OutputBaseFilename=FileFlow-Setup-{#MyAppVersion}
SetupIconFile=..\assets\fileflow.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
; o app cria este mutex: o instalador pede para fecha-lo antes de atualizar/remover
AppMutex=FileFlowSingleInstance
CloseApplications=yes
RestartApplications=no
VersionInfoVersion={#MyAppVersion}

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "Criar um atalho na Área de Trabalho"; GroupDescription: "Atalhos:"; Flags: unchecked
Name: "startup"; Description: "Iniciar o FileFlow com o Windows (em segundo plano)"; GroupDescription: "Monitoramento:"; Flags: unchecked

[Files]
Source: "..\dist\FileFlow\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Registry]
; mesmo valor que o proprio app grava em Configuracoes > Iniciar com o Windows
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "FileFlow"; ValueData: """{app}\{#MyAppExeName}"" --minimized"; Flags: uninsdeletevalue; Tasks: startup

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Abrir o {#MyAppName}"; Flags: nowait postinstall skipifsilent

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
  begin
    if not UninstallSilent then
      if MsgBox('Deseja remover também os dados do FileFlow (histórico, regras e configurações)?' + #13#10 +
                'Backups em pastas personalizadas não serão apagados.',
                mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        DelTree(ExpandConstant('{userappdata}\FileFlow'), True, True, True);
  end;
end;
