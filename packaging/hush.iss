; Inno Setup script for the Hush installer (EXPERIMENTAL: not yet built or tested, and not code-signed).
;
; Build:
;   npm run build
;   python tools/make_portable.py --stage build/stage
;   iscc packaging/hush.iss
;
; The installer copies the portable bundle to the user's profile (no admin rights needed) and adds Start Menu and
; optional desktop shortcuts to Start-Hush.bat. Python 3.10+ must be installed; the installer checks and says so.
; Windows SmartScreen will warn about an unsigned installer. Signing needs a code-signing certificate (see docs/LAUNCH_CHECKLIST.md).

#define AppName "Hush"
#ifndef AppVersion
  #define AppVersion "0.9.0"
#endif

[Setup]
AppId={{7D1E5A2C-3B84-4F6A-9C0E-5A1B2D3E4F60}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Hush
AppPublisherURL=https://akshayjadhav237237-cmd.github.io/hush-agent/
AppSupportURL=https://github.com/akshayjadhav237237-cmd/hush-agent/issues
DefaultDirName={localappdata}\Programs\Hush
DefaultGroupName=Hush
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
OutputDir=..\release
OutputBaseFilename=hush-{#AppVersion}-setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName={#AppName}
LicenseFile=..\LICENSE

[Files]
Source: "..\build\stage\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Hush"; Filename: "{app}\Start-Hush.bat"; WorkingDir: "{app}"
Name: "{autodesktop}\Hush"; Filename: "{app}\Start-Hush.bat"; WorkingDir: "{app}"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Run]
Filename: "{app}\Start-Hush.bat"; Description: "Start Hush now"; Flags: postinstall nowait skipifsilent unchecked

[UninstallDelete]
; Settings and run history live in the app folder; remove them only when the user confirms in the uninstall wizard.
Type: filesandordirs; Name: "{app}\agent\.deps-installed"

[Code]
function PythonInstalled(): Boolean;
var
  ResultCode: Integer;
begin
  Result := Exec(ExpandConstant('{cmd}'), '/C python --version', '', SW_HIDE, ewWaitUntilTerminated, ResultCode) and (ResultCode = 0);
end;

function InitializeSetup(): Boolean;
begin
  Result := True;
  if not PythonInstalled() then
    MsgBox('Hush needs Python 3.10 or newer, which was not found.' + #13#10 + #13#10 +
           'You can finish installing Hush now, then install Python from https://www.python.org/downloads/ ' +
           '(tick "Add python.exe to PATH") before you start it.', mbInformation, MB_OK);
end;
