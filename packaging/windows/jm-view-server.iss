; Inno Setup 6 per-user installer script for jm-view-server
; Must remain UTF-8 with BOM so Chinese messages compile cleanly on any locale.

#ifndef AppVersion
  #define AppVersion "0.4.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\..\dist\jm-view-server"
#endif
#ifndef OutputDir
  #define OutputDir "..\..\dist\release"
#endif
#ifndef IconFile
  #define IconFile "..\..\build\jms.ico"
#endif

#define AppName "jm-view-server"
#define AppExeName "jm-view-server.exe"
#define AppPublisher "hect0x7"
#define AppURL "https://github.com/hect0x7/jm-view-server"

[Setup]
AppId={{7B6E3D5A-9C4F-4E2A-B81D-3F5A9E2C4D1B}}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL={#AppURL}
AppSupportURL={#AppURL}/issues
AppUpdatesURL={#AppURL}/releases
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutputDir}
OutputBaseFilename=jm-view-server-{#AppVersion}-windows-x64-setup
SetupIconFile={#IconFile}
UninstallDisplayIcon={app}\{#AppExeName}
UninstallDisplayName={#AppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=force
CloseApplicationsFilter=*.exe,*.dll,*.pyd
RestartApplications=no
ChangesEnvironment=yes

[Languages]
#if FileExists(AddBackslash(CompilerPath) + "Languages\ChineseSimplified.isl")
Name: "chinesesimplified"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"
#else
Name: "chinesesimplified"; MessagesFile: "ChineseSimplified.isl"
#endif
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
chinesesimplified.TaskDesktopIcon=创建桌面快捷方式
english.TaskDesktopIcon=Create a desktop shortcut
chinesesimplified.TaskContextMenu=添加文件夹右键菜单「用 jm-view-server 打开」
english.TaskContextMenu=Add Explorer folder context menu "Open with jm-view-server"
chinesesimplified.TaskAddToPath=将 jms 命令行添加到用户 PATH
english.TaskAddToPath=Add jms CLI to user PATH
chinesesimplified.ContextMenuLabel=用 jm-view-server 打开
english.ContextMenuLabel=Open with jm-view-server
chinesesimplified.LaunchAfterInstall=启动 jm-view-server
english.LaunchAfterInstall=Launch jm-view-server
chinesesimplified.UninstallRemoveUserData=是否同时删除用户数据与配置目录（~/.jm_view_server，含收藏、同步与日志）？%n建议选择「否」以保留你的收藏和阅读记录。
english.UninstallRemoveUserData=Also delete user data and configuration (~/.jm_view_server, including favorites, sync state, and logs)?%nChoose "No" to keep your favorites and reading history.

[Tasks]
Name: "desktopicon"; Description: "{cm:TaskDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "contextmenu"; Description: "{cm:TaskContextMenu}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "addtopath"; Description: "{cm:TaskAddToPath}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
; Clean previous runtime directory on in-place upgrades so stale DLLs never pile up
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}\{#AppName}"; Filename: "{app}\{#AppExeName}"
Name: "{autoprograms}\{#AppName}\{cm:UninstallProgram,{#AppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Registry]
; Explorer folder context menu (HKCU only, cleaned cleanly on uninstall)
Root: HKCU; Subkey: "Software\Classes\Directory\shell\jm-view-server"; ValueType: string; ValueName: ""; ValueData: "{cm:ContextMenuLabel}"; Tasks: contextmenu; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\Directory\shell\jm-view-server"; ValueType: string; ValueName: "Icon"; ValueData: """{app}\{#AppExeName}"",0"; Tasks: contextmenu
Root: HKCU; Subkey: "Software\Classes\Directory\shell\jm-view-server\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExeName}"" ""%1"""; Tasks: contextmenu

Root: HKCU; Subkey: "Software\Classes\Directory\Background\shell\jm-view-server"; ValueType: string; ValueName: ""; ValueData: "{cm:ContextMenuLabel}"; Tasks: contextmenu; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\Directory\Background\shell\jm-view-server"; ValueType: string; ValueName: "Icon"; ValueData: """{app}\{#AppExeName}"",0"; Tasks: contextmenu
Root: HKCU; Subkey: "Software\Classes\Directory\Background\shell\jm-view-server\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExeName}"" ""%V"""; Tasks: contextmenu

[Run]
Filename: "{app}\{#AppExeName}"; Description: "{cm:LaunchAfterInstall}"; Flags: nowait postinstall skipifsilent
Filename: "{app}\{#AppExeName}"; Parameters: "--background"; Flags: nowait; Check: IsRelaunch

[Code]
const
  SYNCHRONIZE = $00100000;
  APP_MUTEX_NAME = 'Local\jm-view-server.desktop';
  ENV_SUBKEY = 'Environment';
  RUN_SUBKEY = 'Software\Microsoft\Windows\CurrentVersion\Run';
  RUN_VALUE_NAME = 'jm-view-server';

function OpenMutexW(dwDesiredAccess: DWORD; bInheritHandle: BOOL; lpName: string): THandle;
  external 'OpenMutexW@kernel32.dll stdcall';
function CloseHandle(hObject: THandle): BOOL;
  external 'CloseHandle@kernel32.dll stdcall';
procedure Sleep(dwMilliseconds: DWORD);
  external 'Sleep@kernel32.dll stdcall';

procedure WaitForAppMutexRelease(MaxAttempts: Integer);
var
  H: THandle;
  Attempts: Integer;
begin
  // Poll single-instance mutex instead of using AppMutex (which aborts silent updates).
  for Attempts := 1 to MaxAttempts do
  begin
    H := OpenMutexW(SYNCHRONIZE, False, APP_MUTEX_NAME);
    if H = 0 then
      Break;
    CloseHandle(H);
    Sleep(250);
  end;
end;

function InitializeSetup(): Boolean;
begin
  // Wait up to 15s for a running desktop instance to exit gracefully; CloseApplications=force is fallback.
  WaitForAppMutexRelease(60);
  Result := True;
end;

function InitializeUninstall(): Boolean;
begin
  // Briefly wait up to 10s if the desktop instance is currently shutting down.
  WaitForAppMutexRelease(40);
  Result := True;
end;

function IsRelaunch(): Boolean;
begin
  Result := CompareText(ExpandConstant('{param:RELAUNCH|0}'), '1') = 0;
end;

function NormalizePathEntry(const S: string): string;
begin
  Result := Trim(S);
  while (Length(Result) > 3) and (Result[Length(Result)] = '\') do
    Delete(Result, Length(Result), 1);
end;

procedure AddDirToUserPath(const DirPath: string);
var
  OrigPath, Target, Remaining, Part: string;
  SepPos: Integer;
begin
  Target := NormalizePathEntry(DirPath);
  if Target = '' then
    Exit;

  OrigPath := '';
  RegQueryStringValue(HKEY_CURRENT_USER, ENV_SUBKEY, 'Path', OrigPath);

  Remaining := OrigPath;
  while Remaining <> '' do
  begin
    SepPos := Pos(';', Remaining);
    if SepPos > 0 then
    begin
      Part := Copy(Remaining, 1, SepPos - 1);
      Delete(Remaining, 1, SepPos);
    end
    else
    begin
      Part := Remaining;
      Remaining := '';
    end;
    if CompareText(NormalizePathEntry(Part), Target) = 0 then
      Exit;
  end;

  if OrigPath = '' then
    OrigPath := Target
  else if OrigPath[Length(OrigPath)] = ';' then
    OrigPath := OrigPath + Target
  else
    OrigPath := OrigPath + ';' + Target;

  RegWriteExpandStringValue(HKEY_CURRENT_USER, ENV_SUBKEY, 'Path', OrigPath);
end;

procedure RemoveDirFromUserPath(const DirPath: string);
var
  OrigPath, NewPath, Target, Remaining, Part: string;
  SepPos: Integer;
  Changed: Boolean;
begin
  Target := NormalizePathEntry(DirPath);
  if Target = '' then
    Exit;

  if not RegQueryStringValue(HKEY_CURRENT_USER, ENV_SUBKEY, 'Path', OrigPath) then
    Exit;

  NewPath := '';
  Changed := False;
  Remaining := OrigPath;
  while Remaining <> '' do
  begin
    SepPos := Pos(';', Remaining);
    if SepPos > 0 then
    begin
      Part := Copy(Remaining, 1, SepPos - 1);
      Delete(Remaining, 1, SepPos);
    end
    else
    begin
      Part := Remaining;
      Remaining := '';
    end;

    if Trim(Part) = '' then
      Continue;

    if CompareText(NormalizePathEntry(Part), Target) = 0 then
    begin
      Changed := True;
      Continue;
    end;

    if NewPath = '' then
      NewPath := Part
    else
      NewPath := NewPath + ';' + Part;
  end;

  if Changed then
    RegWriteExpandStringValue(HKEY_CURRENT_USER, ENV_SUBKEY, 'Path', NewPath);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if (CurStep = ssPostInstall) and WizardIsTaskSelected('addtopath') then
    AddDirToUserPath(ExpandConstant('{app}'));
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir, AppDirNorm, RunCmd: string;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    AppDirNorm := NormalizePathEntry(ExpandConstant('{app}'));
    RemoveDirFromUserPath(AppDirNorm);

    // Only delete the HKCU Run autostart entry if it points to this installation directory
    // so uninstalling does not break a separate portable copy.
    if RegQueryStringValue(HKEY_CURRENT_USER, RUN_SUBKEY, RUN_VALUE_NAME, RunCmd) then
    begin
      if (AppDirNorm <> '') and (Pos(LowerCase(AppDirNorm), LowerCase(RunCmd)) > 0) then
        RegDeleteValue(HKEY_CURRENT_USER, RUN_SUBKEY, RUN_VALUE_NAME);
    end;

    if not UninstallSilent then
    begin
      DataDir := ExpandConstant('{%USERPROFILE}\.jm_view_server');
      if DirExists(DataDir) then
      begin
        if MsgBox(ExpandConstant('{cm:UninstallRemoveUserData}'),
                  mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        begin
          DelTree(DataDir, True, True, True);
        end;
      end;
    end;
  end;
end;
