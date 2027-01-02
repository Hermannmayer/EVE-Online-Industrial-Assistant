#ifndef MyAppVersion
  #define MyAppVersion "1.0.2"
#endif
#ifndef SourceDir
  #define SourceDir "..\..\release\win-unpacked"
#endif
#ifndef OutputDir
  #define OutputDir "..\..\release"
#endif

[Setup]
AppId={{7E8C3A41-9F6B-4D2E-B1F0-8A2C5D9E4F12}}
AppName=EVE Industrial Assistant
AppVersion={#MyAppVersion}
AppVerName=EVE Industrial Assistant {#MyAppVersion}
AppPublisher=Hermannmayer
AppPublisherURL=https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant
AppSupportURL=https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/issues
AppUpdatesURL=https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases
#if Pos("-", MyAppVersion) > 0
  #define MyAppVersionCore Copy(MyAppVersion, 1, Pos("-", MyAppVersion) - 1)
#else
  #define MyAppVersionCore MyAppVersion
#endif
VersionInfoVersion={#MyAppVersionCore}.0
VersionInfoCompany=Hermannmayer
VersionInfoDescription=EVE Online Industrial Assistant Installer
VersionInfoProductName=EVE Industrial Assistant
VersionInfoCopyright=Copyright (C) Hermannmayer
DefaultDirName={autopf}\EVE Industrial Assistant
DefaultGroupName=EVE Industrial Assistant
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=force
CloseApplicationsFilter=*.exe,*.dll,*.pyd,*.asar
RestartApplications=no
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
SetupIconFile=..\..\..\web\public\assets\app.ico
UninstallDisplayIcon={app}\EVE Industrial Assistant.exe
OutputDir={#OutputDir}
OutputBaseFilename=EVE-Industrial-Assistant-{#MyAppVersion}-x64

[Languages]
Name: "chinesesimplified"; MessagesFile: "compiler:Default.isl,ChineseSimplified.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\EVE Industrial Assistant"; Filename: "{app}\EVE Industrial Assistant.exe"
Name: "{autodesktop}\EVE Industrial Assistant"; Filename: "{app}\EVE Industrial Assistant.exe"; Tasks: desktopicon; Check: not FileExists(ExpandConstant('{autodesktop}\EVE Industrial Assistant.lnk'))

[Run]
Filename: "{app}\EVE Industrial Assistant.exe"; Description: "{cm:LaunchProgram,EVE Industrial Assistant}"; Flags: nowait postinstall skipifsilent
Filename: "{app}\EVE Industrial Assistant.exe"; Flags: nowait postinstall; Check: IsAutoStartRequested
Filename: "https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant"; Description: "GitHub - Hermannmayer/EVE-Online-Industrial-Assistant"; Flags: shellexec postinstall skipifsilent unchecked

[Code]
function IsAutoStartRequested(): Boolean;
var
  I: Integer;
begin
  Result := False;
  for I := 1 to ParamCount do
  begin
    if CompareText(ParamStr(I), '/AUTOSTART') = 0 then
    begin
      Result := True;
      Exit;
    end;
  end;
end;

function EscapePsSingleQuoted(const S: String): String;
begin
  Result := S;
  StringChangeEx(Result, '''', '''''', True);
end;

function EscapeWmiLikePath(const S: String): String;
begin
  Result := S;
  StringChangeEx(Result, '\', '\\', True);
  StringChangeEx(Result, '''', '\''', True);
end;

function IsProcessRunning(const ExeName: String): Boolean;
var
  ResultCode: Integer;
  CmdArgs: String;
begin
  CmdArgs := '/C tasklist /FI "IMAGENAME eq ' + ExeName + '" /FO CSV /NH | "' +
    ExpandConstant('{sys}') + '\findstr.exe" /B /I /C:"\"' + ExeName + '\""';
  Exec(ExpandConstant('{cmd}'), CmdArgs, '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Result := (ResultCode = 0);
end;

procedure KillEmbeddedPython(const InstallDir: String);
var
  ResultCode: Integer;
  PsExe: String;
  PsCmd: String;
  DirWithSlash: String;
  SafeDir: String;
  WmiDir: String;
begin
  if InstallDir = '' then
    Exit;

  DirWithSlash := AddBackslash(InstallDir);
  PsExe := ExpandConstant('{sys}') + '\WindowsPowerShell\v1.0\powershell.exe';
  SafeDir := EscapePsSingleQuoted(DirWithSlash);
  PsCmd := '-NoProfile -NonInteractive -Command "' +
    'Get-CimInstance Win32_Process -Filter \"Name=''python.exe''\" -ErrorAction SilentlyContinue | ' +
    'Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith(''' + SafeDir + ''', [System.StringComparison]::OrdinalIgnoreCase) } | ' +
    'ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"';
  if (not Exec(PsExe, PsCmd, '', SW_HIDE, ewWaitUntilTerminated, ResultCode)) or (ResultCode <> 0) then
  begin
    WmiDir := EscapeWmiLikePath(DirWithSlash);
    Exec(
      ExpandConstant('{cmd}'),
      '/C wmic process where "name=''python.exe'' and ExecutablePath like ''' + WmiDir + '%''" call terminate',
      '',
      SW_HIDE,
      ewWaitUntilTerminated,
      ResultCode
    );
  end;
end;

function IsEmbeddedPythonRunning(const InstallDir: String): Boolean;
var
  ResultCode: Integer;
  PsExe: String;
  PsCmd: String;
  SafeDir: String;
begin
  Result := False;
  if InstallDir = '' then
    Exit;
  PsExe := ExpandConstant('{sys}') + '\WindowsPowerShell\v1.0\powershell.exe';
  SafeDir := EscapePsSingleQuoted(AddBackslash(InstallDir));
  PsCmd := '-NoProfile -NonInteractive -Command "' +
    'if (Get-CimInstance Win32_Process -Filter \"Name=''python.exe''\" -ErrorAction SilentlyContinue | ' +
    'Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith(''' + SafeDir + ''', [System.StringComparison]::OrdinalIgnoreCase) }) { exit 0 } else { exit 1 }"';
  if Exec(PsExe, PsCmd, '', SW_HIDE, ewWaitUntilTerminated, ResultCode) and ((ResultCode = 0) or (ResultCode = 1)) then
    Result := (ResultCode = 0)
  else
    Result := IsProcessRunning('python.exe');
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
  AppDir: String;
  Attempt: Integer;
  GraceStep: Integer;
begin
  Result := '';
  AppDir := ExpandConstant('{app}');

  if IsProcessRunning('EVE Industrial Assistant.exe') then
  begin
    Exec(ExpandConstant('{cmd}'), '/C taskkill /IM "EVE Industrial Assistant.exe"', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
    for GraceStep := 1 to 5 do
    begin
      if not IsProcessRunning('EVE Industrial Assistant.exe') then
        Break;
      Sleep(300);
    end;
  end;

  if IsProcessRunning('EVE Industrial Assistant.exe') then
    Exec(ExpandConstant('{cmd}'), '/C taskkill /F /IM "EVE Industrial Assistant.exe"', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  KillEmbeddedPython(AppDir);

  for Attempt := 1 to 10 do
  begin
    if (not IsProcessRunning('EVE Industrial Assistant.exe')) and (not IsEmbeddedPythonRunning(AppDir)) then
      Break;
    Sleep(300);
    Exec(ExpandConstant('{cmd}'), '/C taskkill /F /IM "EVE Industrial Assistant.exe"', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
    KillEmbeddedPython(AppDir);
  end;

  if IsProcessRunning('EVE Industrial Assistant.exe') or IsEmbeddedPythonRunning(AppDir) then
    Result := '无法自动关闭正在运行的 EVE Industrial Assistant 或内置 Python 后台进程，请先手动退出程序后再重新运行安装程序。';
end;

procedure CleanupLegacyNsisUninstall();
var
  OldUninstaller: String;
  SubKeys: TArrayOfString;
  I: Integer;
  KeyPath: String;
  UninstStr: String;
begin
  OldUninstaller := ExpandConstant('{app}\Uninstall EVE Industrial Assistant.exe');
  if FileExists(OldUninstaller) then
    DeleteFile(OldUninstaller);

  if RegGetSubkeyNames(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Uninstall', SubKeys) then
  begin
    for I := 0 to GetArrayLength(SubKeys) - 1 do
    begin
      if (Length(SubKeys[I]) < 4) or (CompareText(Copy(SubKeys[I], Length(SubKeys[I]) - 3, 4), '_is1') <> 0) then
      begin
        KeyPath := 'Software\Microsoft\Windows\CurrentVersion\Uninstall\' + SubKeys[I];
        if RegQueryStringValue(HKCU, KeyPath, 'UninstallString', UninstStr) then
        begin
          if Pos('uninstall eve industrial assistant.exe', LowerCase(UninstStr)) > 0 then
            RegDeleteKeyIncludingSubkeys(HKCU, KeyPath);
        end;
      end;
    end;
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
    CleanupLegacyNsisUninstall();
end;
