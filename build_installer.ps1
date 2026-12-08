# Build the UBC125XLT Remote installer (.msi) with a choice of folder and shortcuts.
#
#   1. cx_Freeze bundles the app (Python, tkinter, pyserial) into build\exe.*
#   2. WiX 5 (local copy in tools\) wraps that folder into dist\*.msi
#
# Usage:  .\build_installer.ps1            (version from setup_msi.py)
param([string]$Version)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not $Version) {
    $Version = (Select-String -Path setup_msi.py -Pattern 'VERSION = "([\d.]+)"').Matches[0].Groups[1].Value
}

# App icon (design A), drawn fresh each build so no image lives in git
& .\.venv-build\Scripts\python.exe icons.py ico A app.ico
if ($LASTEXITCODE) { throw "Icon build failed" }

# Fresh app bundle
if (Test-Path build) { Remove-Item -Recurse -Force build }
& .\.venv-build\Scripts\python.exe setup_msi.py build_exe | Out-Null
if ($LASTEXITCODE) { throw "cx_Freeze build failed" }
$appDir = (Get-ChildItem build -Directory -Filter "exe.*")[0].FullName

New-Item -ItemType Directory -Force dist | Out-Null
$out = "dist\UBC125XLT-Remote-$Version-setup.msi"
& .\tools\wix.exe build installer\UBC125XLT.wxs -arch x64 `
    -ext WixToolset.UI.wixext `
    -d Version=$Version -d "AppDir=$appDir" -d "AppIcon=$PSScriptRoot\app.ico" -o $out
if ($LASTEXITCODE) { throw "WiX build failed" }
Write-Host "Built $out"
