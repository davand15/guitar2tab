; Installer Windows (Inno Setup). Nessun privilegio admin richiesto.
#define AppVersion GetEnv("GT2TAB_VERSION")
#if AppVersion == ""
  #define AppVersion "0.2.0"
#endif

[Setup]
AppId={{6B1C8C2E-4E0B-4C1E-9A57-1F2D3C4B5A60}
AppName=gt2tab
AppVersion={#AppVersion}
AppPublisher=davand
DefaultDirName={autopf}\gt2tab
DefaultGroupName=gt2tab
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist
OutputBaseFilename=gt2tab-setup-{#AppVersion}-windows
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "italian"; MessagesFile: "compiler:Languages\Italian.isl"

[Tasks]
Name: "desktopicon"; Description: "Crea un'icona sul desktop"; Flags: unchecked

[Files]
Source: "..\dist\gt2tab\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\gt2tab"; Filename: "{app}\gt2tab.exe"
Name: "{group}\Disinstalla gt2tab"; Filename: "{uninstallexe}"
Name: "{autodesktop}\gt2tab"; Filename: "{app}\gt2tab.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\gt2tab.exe"; Description: "Avvia gt2tab"; Flags: nowait postinstall skipifsilent
