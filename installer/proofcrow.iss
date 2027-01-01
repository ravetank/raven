; The installer for Windows, made with Inno Setup from the folder that package.py fills:
;   iscc /DVersion=1.0.0 installer\proofcrow.iss
; It installs for one account and needs no administrator.

#ifndef Version
  #error Say which version: /DVersion=1.0.0
#endif

[Setup]
AppId={{F0DF515C-A2C4-451C-AA74-CE887328C7D8}
AppName=Proofcrow
AppVersion={#Version}
AppVerName=Proofcrow {#Version}
DefaultDirName={localappdata}\Proofcrow
DisableDirPage=yes
DisableProgramGroupPage=yes
DefaultGroupName=Proofcrow
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir=..\dist
OutputBaseFilename=proofcrow-{#Version}-windows-x64
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern dark
SetupIconFile=..\window\icons\icon.ico
UninstallDisplayIcon={app}\bin\proofcrow-window.exe
ChangesEnvironment=yes
UninstallDisplayName=Proofcrow
SetupLogging=yes

[Files]
Source: "..\dist\windows\*"; DestDir: "{tmp}\proofcrow"; Flags: recursesubdirs createallsubdirs dontcopy

[Tasks]
Name: desktop; Description: "Put Proofcrow on the desktop"; Flags: unchecked

[Icons]
Name: "{group}\Proofcrow"; Filename: "{app}\bin\proofcrow-window.exe"; Comment: "Ask your own documents"; Check: HasWindow
Name: "{userdesktop}\Proofcrow"; Filename: "{app}\bin\proofcrow-window.exe"; Comment: "Ask your own documents"; Tasks: desktop; Check: HasWindow
Name: "{group}\Start Proofcrow"; Filename: "{cmd}"; Parameters: "/k """"{app}\bin\proofcrow.cmd"" start"""; Comment: "Runs Proofcrow for chat apps and assistants"
Name: "{group}\Set up Proofcrow"; Filename: "{cmd}"; Parameters: "/k """"{app}\bin\proofcrow.cmd"" setup"""; Comment: "Finds or fetches the models that Proofcrow needs"
Name: "{group}\Proofcrow command line"; Filename: "{cmd}"; Parameters: "/k """"{app}\bin\proofcrow.cmd"" --help"""; WorkingDir: "{userdocs}"

[Run]
Filename: "{app}\bin\proofcrow-window.exe"; Description: "Open Proofcrow"; Flags: postinstall nowait skipifsilent; Check: HasWindow
Filename: "{cmd}"; Parameters: "/k """"{app}\bin\proofcrow.cmd"" setup"""; Description: "Set up Proofcrow now: find or fetch the models that it needs"; Flags: postinstall nowait skipifsilent; Check: not HasWindow

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/im proofcrow-window.exe"; Flags: runhidden; RunOnceId: "window"
Filename: "{app}\bin\proofcrow.cmd"; Parameters: "stop"; Flags: runhidden; RunOnceId: "stop"
Filename: "{app}\bin\proofcrow.cmd"; Parameters: "autostart off"; Flags: runhidden; RunOnceId: "autostart"

[UninstallDelete]
; Never the data folder: your documents, collections and settings stay
Type: filesandordirs; Name: "{app}\versions"
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\cache"
Type: filesandordirs; Name: "{app}\bin"
Type: files; Name: "{app}\current"
Type: files; Name: "{app}\previous"
Type: dirifempty; Name: "{app}"

[Code]
var
  DataPage: TInputDirWizardPage;

function KnownDataFolder: String;
var
  Line: AnsiString;
begin
  Result := ExpandConstant('{localappdata}\Proofcrow\data');
  if LoadStringFromFile(ExpandConstant('{localappdata}\Proofcrow\data_folder'), Line) then
    Result := Trim(UTF8Decode(Line));
end;

procedure InitializeWizard;
begin
  DataPage := CreateInputDirPage(wpWelcome, 'Where should Proofcrow keep your collections?',
    'Proofcrow keeps a copy of the text of your documents there, with what it learned from them.',
    'Choose a disk with room if you have many documents. Upgrades and removing Proofcrow never touch this folder.', False, '');
  DataPage.Add('');
  DataPage.Values[0] := KnownDataFolder;
end;

function HasWindow: Boolean;
begin
  Result := FileExists(ExpandConstant('{app}\bin\proofcrow-window.exe'));
end;

{ The part of Windows that shows the app's pages. Windows 11 has it, and Windows 10 LTSC may not. }
function HasWebView: Boolean;
var
  Found: String;
begin
  Result := (RegQueryStringValue(HKLM32, 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', Found)
             or RegQueryStringValue(HKCU, 'Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', Found))
            and (Found <> '') and (Found <> '0.0.0.0');
end;

procedure FetchWebView;
var
  Code: Integer;
begin
  if HasWebView then
    exit;
  WizardForm.PreparingLabel.Caption := 'Fetching WebView2 from Microsoft, which shows the app''s pages ...';
  try
    DownloadTemporaryFile('https://go.microsoft.com/fwlink/p/?LinkId=2124703', 'MicrosoftEdgeWebview2Setup.exe', '', nil);
    Exec(ExpandConstant('{tmp}\MicrosoftEdgeWebview2Setup.exe'), '/silent /install', '', SW_SHOWNORMAL, ewWaitUntilTerminated, Code);
  except
    Log('WebView2: ' + GetExceptionMessage);
  end;
  if not HasWebView then
    Log('WebView2 isn''t there, so the app opens in the browser');
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
  Options, Data: String;
begin
  { Everything that can go wrong happens here, before Setup changes anything itself }
  Result := '';
  Data := ExpandConstant('{param:data|}');
  if Data = '' then
    Data := DataPage.Values[0];
  Options := '"' + ExpandConstant('{app}') + '"';
  if CompareText(Data, ExpandConstant('{app}\data')) <> 0 then
    Options := Options + ' --data "' + Data + '"';
  if ExpandConstant('{param:build|}') <> '' then
    Options := Options + ' --build ' + ExpandConstant('{param:build|}');
  FetchWebView;
  WizardForm.PreparingLabel.Caption := 'Fetching Python and Proofcrow''s packages. The black window shows how far it is ...';
  ExtractTemporaryFiles('{tmp}\proofcrow\*');
  if not Exec(ExpandConstant('{cmd}'), '/s /c ""' + ExpandConstant('{tmp}\proofcrow\install.cmd') + '" ' + Options + '"', '',
              SW_SHOWNORMAL, ewWaitUntilTerminated, Code) or (Code <> 0) then
    Result := 'Proofcrow couldn''t be installed. The black window said why. If you had a Proofcrow before, it still works.';
end;

procedure ChangePath(Add: Boolean);
var
  Paths, Ours: String;
begin
  Ours := ExpandConstant('{app}\bin');
  if not RegQueryStringValue(HKEY_CURRENT_USER, 'Environment', 'Path', Paths) then
    Paths := '';
  if Add and (Pos(';' + Uppercase(Ours) + ';', ';' + Uppercase(Paths) + ';') = 0) then
  begin
    if (Paths <> '') and (Copy(Paths, Length(Paths), 1) <> ';') then
      Paths := Paths + ';';
    RegWriteExpandStringValue(HKEY_CURRENT_USER, 'Environment', 'Path', Paths + Ours);
  end;
  if not Add then
  begin
    StringChangeEx(Paths, ';' + Ours, '', True);
    StringChangeEx(Paths, Ours + ';', '', True);
    if Paths = Ours then
      Paths := '';
    RegWriteExpandStringValue(HKEY_CURRENT_USER, 'Environment', 'Path', Paths);
  end;
end;

procedure CurStepChanged(Step: TSetupStep);
begin
  if Step = ssPostInstall then
    ChangePath(True);
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
begin
  if Step = usPostUninstall then
    ChangePath(False);
end;
