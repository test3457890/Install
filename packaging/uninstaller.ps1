# Inno Setup needs two passes for a signed uninstaller: it writes the file, you sign it, then it builds around it.
# Set SIGNED_UNINSTALLER_DIR first. Run "-Step export", sign the .exe files in that folder, then run "-Step build".
param([Parameter(Mandatory)][ValidateSet('export', 'build')][string]$Step)
$ErrorActionPreference = 'Stop'
$folder = $env:SIGNED_UNINSTALLER_DIR
if (-not $folder) { throw 'Set SIGNED_UNINSTALLER_DIR.' }
if ($Step -eq 'export') {
    New-Item -ItemType Directory -Force $folder | Out-Null
    python tools/build.py package
    if ($LASTEXITCODE -eq 0) { throw 'Setup was built without asking for a signed uninstaller.' }
    $file = @(Get-ChildItem $folder -Filter *.e32)
    if ($file.Count -ne 1) { throw 'The uninstaller was not written out.' }
    Rename-Item $file[0].FullName ($file[0].BaseName + '.exe')
    # The failed first pass is expected.
    $global:LASTEXITCODE = 0
} else {
    foreach ($file in Get-ChildItem $folder -Filter *.exe) { Rename-Item $file.FullName ($file.BaseName + '.e32') }
    python tools/build.py package
    if ($LASTEXITCODE -ne 0) { throw 'The setup program could not be built.' }
}
