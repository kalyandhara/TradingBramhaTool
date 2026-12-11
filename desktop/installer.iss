; Bramha Charts installer. Built by build.py, which passes AppVersion, Source,
; Output and Icon. Per-user: never asks for administrator rights.
#define Name "Bramha Charts"
#define Exe "BramhaCharts.exe"

[Setup]
; Never change AppId: it is how an update finds the installed copy.
AppId={{7B0C6E52-3D0B-4C5B-9C53-52B1D6A0F4E1}
AppName={#Name}
AppVersion={#AppVersion}
AppVerName={#Name} {#AppVersion}
VersionInfoVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\{#Name}
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
; Held by the running app (app.py, first_instance)
AppMutex=Local\BramhaCharts
SetupIconFile={#Icon}
UninstallDisplayIcon={app}\{#Exe}
OutputDir={#Output}
OutputBaseFilename=BramhaCharts-Setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: desktopicon; Description: "Add a desktop shortcut"; Flags: unchecked

[InstallDelete]
; An update replaces the program whole, so no old file is left behind.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#Source}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\{#Name}"; Filename: "{app}\{#Exe}"
Name: "{autodesktop}\{#Name}"; Filename: "{app}\{#Exe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#Exe}"; Description: "Open {#Name}"; Flags: nowait postinstall skipifsilent

[Code]
const
  WebView2Key = 'Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';
  WebView2Url = 'https://go.microsoft.com/fwlink/p/?LinkId=2124703';

function HasVersion(Root: Integer; Key: String): Boolean;
var
  V: String;
begin
  Result := RegQueryStringValue(Root, Key, 'pv', V) and (V <> '') and (V <> '0.0.0.0');
end;

function WebView2Installed: Boolean;
begin
  Result := HasVersion(HKLM32, 'SOFTWARE\' + WebView2Key) or HasVersion(HKCU, 'Software\' + WebView2Key);
end;

{ The app's window needs WebView2. Windows 11 has it; some Windows 10 PCs don't. }
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  Result := '';
  if WebView2Installed then
    Exit;
  try
    DownloadTemporaryFile(WebView2Url, 'MicrosoftEdgeWebview2Setup.exe', '', nil);
    Exec(ExpandConstant('{tmp}\MicrosoftEdgeWebview2Setup.exe'), '/silent /install', '', SW_HIDE,
      ewWaitUntilTerminated, Code);
  except
    Log(GetExceptionMessage);
  end;
  if not WebView2Installed then
    Result := '{#Name} needs Microsoft Edge WebView2, and it could not be added.' + #13#10 +
      'Check your internet connection and run this installer again.';
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var
  Data: String;
begin
  Data := ExpandConstant('{localappdata}\BramhaCharts');
  if (Step = usPostUninstall) and DirExists(Data) then
    if SuppressibleMsgBox('Delete your drawings, settings and saved data too?' + #13#10#13#10 +
        'Choose No if you plan to install {#Name} again.',
        mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
      DelTree(Data, True, True, True);
end;
