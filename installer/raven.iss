; The installer for Windows, made with Inno Setup from the folder that package.py fills:
;   iscc /DVersion=1.0.0 installer\raven.iss
; It installs for one account and needs no administrator.

#ifndef Version
  #error Say which version: /DVersion=1.0.0
#endif

[Setup]
AppId={{6E0C0B7C-3F0B-4C55-9B1E-2B7F6A9D51C4}
AppName=Raven
AppVersion={#Version}
AppVerName=Raven {#Version}
DefaultDirName={localappdata}\Raven
DisableDirPage=yes
DisableProgramGroupPage=yes
DefaultGroupName=Raven
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir=..\dist
OutputBaseFilename=raven-{#Version}-windows-x64
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ChangesEnvironment=yes
UninstallDisplayName=Raven
SetupLogging=yes

[Files]
Source: "..\dist\windows\*"; DestDir: "{tmp}\raven"; Flags: recursesubdirs createallsubdirs dontcopy

[Icons]
Name: "{group}\Start Raven"; Filename: "{cmd}"; Parameters: "/k """"{app}\bin\raven.cmd"" start"""; Comment: "Runs Raven for chat apps and assistants"
Name: "{group}\Set up Raven"; Filename: "{cmd}"; Parameters: "/k """"{app}\bin\raven.cmd"" setup"""; Comment: "Finds or fetches the models that Raven needs"
Name: "{group}\Raven command line"; Filename: "{cmd}"; Parameters: "/k """"{app}\bin\raven.cmd"" --help"""; WorkingDir: "{userdocs}"

[Run]
Filename: "{cmd}"; Parameters: "/k """"{app}\bin\raven.cmd"" setup"""; Description: "Set up Raven now: find or fetch the models that it needs"; Flags: postinstall nowait skipifsilent

[UninstallRun]
Filename: "{app}\bin\raven.cmd"; Parameters: "stop"; Flags: runhidden; RunOnceId: "stop"
Filename: "{app}\bin\raven.cmd"; Parameters: "autostart off"; Flags: runhidden; RunOnceId: "autostart"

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
  Result := ExpandConstant('{localappdata}\Raven\data');
  if LoadStringFromFile(ExpandConstant('{localappdata}\Raven\data_folder'), Line) then
    Result := Trim(UTF8Decode(Line));
end;

procedure InitializeWizard;
begin
  DataPage := CreateInputDirPage(wpWelcome, 'Where should Raven keep your collections?',
    'Raven keeps a copy of the text of your documents there, with what it learned from them.',
    'Choose a disk with room if you have many documents. Upgrades and removing Raven never touch this folder.', False, '');
  DataPage.Add('');
  DataPage.Values[0] := KnownDataFolder;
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
  WizardForm.PreparingLabel.Caption := 'Fetching Python and Raven''s packages. The black window shows how far it is ...';
  ExtractTemporaryFiles('{tmp}\raven\*');
  if not Exec(ExpandConstant('{cmd}'), '/s /c ""' + ExpandConstant('{tmp}\raven\install.cmd') + '" ' + Options + '"', '',
              SW_SHOWNORMAL, ewWaitUntilTerminated, Code) or (Code <> 0) then
    Result := 'Raven couldn''t be installed. The black window said why. If you had a Raven before, it still works.';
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
