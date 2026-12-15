; MOBILITY LAB EVE — Windows 설치 프로그램 (Inno Setup 6)
#define AppVer GetEnv("EVE_VERSION")
[Setup]
AppId={{6E1B2C7A-3F0D-4C2E-9B7A-A1E000000001}
AppName=MOBILITY LAB EVE
AppVersion={#AppVer}
AppVerName=MOBILITY LAB EVE {#AppVer}
AppPublisher=MOBILITY LAB
DefaultDirName={autopf}\MOBILITY LAB EVE
DefaultGroupName=MOBILITY LAB EVE
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\out
OutputBaseFilename=MOBILITY-LAB-EVE-v{#AppVer}-Setup
SetupIconFile=eve.ico
UninstallDisplayIcon={app}\EVE.exe
Compression=lzma2/normal
SolidCompression=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern
CloseApplications=yes

[Languages]
Name: "korean"; MessagesFile: "compiler:Languages\Korean.isl"

[Tasks]
Name: "desktopicon"; Description: "바탕화면에 EVE 아이콘 만들기"; GroupDescription: "추가 아이콘:"

[Files]
Source: "..\dist\EVE\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\MOBILITY LAB EVE"; Filename: "{app}\EVE.exe"; IconFilename: "{app}\EVE.exe"
Name: "{group}\EVE 사용자 폴더 (설정·음성 모델·기록)"; Filename: "{userappdata}\MobilityLab\EVE"
Name: "{group}\MOBILITY LAB EVE 제거"; Filename: "{uninstallexe}"
Name: "{autodesktop}\MOBILITY LAB EVE"; Filename: "{app}\EVE.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\EVE.exe"; Description: "지금 EVE 실행"; Flags: nowait postinstall skipifsilent

; 사용자 설정·대화 기록·음성 모델(%APPDATA%\MobilityLab\EVE)은 업데이트·제거 시에도 지우지 않습니다.
