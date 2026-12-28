; Per-user Windows setup. It needs no administrator rights and leaves installed projects alone on uninstall.
; tools/build.py supplies AppVersion, Source, Output, Name and Arch. Release builds also define SignedUninstallerDir.
[Setup]
AppId={{6E0B7B5C-1F52-4D1E-9F5B-6C1E3C1B7A42}
AppName=Portfolio Install
AppVersion={#AppVersion}
AppPublisherURL=https://github.com/test3457890/Install
DefaultDirName={localappdata}\Programs\Portfolio Install
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
MinVersion=10.0.17763
#if Arch == "arm64"
ArchitecturesAllowed=arm64
ArchitecturesInstallIn64BitMode=arm64
#else
; Windows on ARM runs this build under emulation. The app still detects the real CPU.
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
#endif
OutputDir={#Output}
OutputBaseFilename={#Name}
SetupLogging=yes
CloseApplications=yes
UninstallDisplayIcon={app}\Portfolio-Install.exe
#ifdef SignedUninstallerDir
SignedUninstaller=yes
SignedUninstallerDir={#SignedUninstallerDir}
#endif

[InstallDelete]
; Clear libraries from an earlier version. This folder holds only files that this setup installed.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#Source}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs

[Icons]
Name: "{autoprograms}\Portfolio Install"; Filename: "{app}\Portfolio-Install.exe"

[Run]
Filename: "{app}\Portfolio-Install.exe"; Description: "Open Portfolio Install"; Flags: nowait postinstall skipifsilent
