; Setup program for aratasi on Windows, for Inno Setup 6:
;   ISCC /DVersion=1.0.0 /DSource=<built folder> /DRepo=<repository> /DOutput=<folder> windows.iss

[Setup]
AppId={{3F6C2D0B-6C1E-4E0B-9C55-7A9D0E1F4B21}
AppName=aratasi
AppVersion={#Version}
AppPublisher=Xplosion Studio
AppPublisherURL=https://github.com/Esodi/aratasi
AppSupportURL=https://github.com/Esodi/aratasi/issues
DefaultDirName={autopf}\aratasi
DisableProgramGroupPage=yes
; Installs for one person without asking for an administrator; the dialog offers everyone.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog commandline
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir={#Output}
OutputBaseFilename=aratasi-{#Version}-windows-x64-setup
SetupIconFile={#Repo}\aratasi\branding\png\aratasi.ico
UninstallDisplayIcon={app}\aratasi-launcher.exe
UninstallDisplayName=aratasi {#Version}
VersionInfoVersion={#Version}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ChangesAssociations=yes

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked
; Off unless asked for: the person may have Blender and want .blend files to stay with it.
Name: "blend"; Description: "Open .blend files with aratasi"; Flags: unchecked

[InstallDelete]
; When updating: nothing of the older version may stay between the new files. Settings and add-ons of the person are elsewhere.
Type: filesandordirs; Name: "{app}\5.2"

[UninstallDelete]
; What Python wrote beside its scripts is in no list of the setup.
Type: filesandordirs; Name: "{app}\5.2"

[Files]
Source: "{#Source}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\aratasi"; Filename: "{app}\aratasi-launcher.exe"
Name: "{autodesktop}\aratasi"; Filename: "{app}\aratasi-launcher.exe"; Tasks: desktopicon

[Registry]
Root: HKA; Subkey: "Software\Classes\.blend"; ValueType: string; ValueName: ""; ValueData: "aratasi.blend"; Flags: uninsdeletevalue; Tasks: blend
Root: HKA; Subkey: "Software\Classes\.blend\OpenWithProgids"; ValueType: string; ValueName: "aratasi.blend"; ValueData: ""; Flags: uninsdeletevalue; Tasks: blend
Root: HKA; Subkey: "Software\Classes\aratasi.blend"; ValueType: string; ValueName: ""; ValueData: ".blend file"; Flags: uninsdeletekey; Tasks: blend
Root: HKA; Subkey: "Software\Classes\aratasi.blend\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\aratasi-launcher.exe,1"; Tasks: blend
Root: HKA; Subkey: "Software\Classes\aratasi.blend\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\aratasi-launcher.exe"" ""%1"""; Tasks: blend

[Run]
Filename: "{app}\aratasi-launcher.exe"; Description: "{cm:LaunchProgram,aratasi}"; Flags: nowait postinstall skipifsilent
