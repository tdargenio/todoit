# Builds release\v<version>\ToDoIt_<version>_x64.msix for upload to Partner Center.
# Usage (from the project root):  powershell -ExecutionPolicy Bypass -File packaging\build_msix.ps1 -Version 24.0.9.0
param([string]$Version = "24.0.14.0", [string]$Dist = "build\pkg-dist")  # -Dist lets you build while a test copy is open
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root

Write-Host "1/4  Running tests"
python -m pytest -q
if ($LASTEXITCODE -ne 0) { throw "Tests failed; not packaging." }

Write-Host "2/4  Building with PyInstaller"
python -m PyInstaller packaging\todoit.spec --noconfirm --distpath $Dist --workpath "$Dist-work"
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed." }

Write-Host "3/4  Staging package files"
$stage = Join-Path $root "build\msix"
if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
Copy-Item (Join-Path $Dist "ToDoIt") $stage -Recurse
Copy-Item "packaging\Assets" (Join-Path $stage "Assets") -Recurse
(Get-Content "packaging\AppxManifest.template.xml" -Raw).Replace("{VERSION}", $Version) |
    Set-Content (Join-Path $stage "AppxManifest.xml") -Encoding utf8

Write-Host "4/4  Packing"
$makeappx = Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\*\x64\makeappx.exe" | Sort-Object FullName | Select-Object -Last 1
$out = Join-Path $root "release\v$Version"
New-Item -ItemType Directory -Force $out | Out-Null
$msix = Join-Path $out "ToDoIt_${Version}_x64.msix"
& $makeappx.FullName pack /d $stage /p $msix /o
if ($LASTEXITCODE -ne 0) { throw "makeappx failed." }
Write-Host "Done: $msix  (unsigned; Partner Center signs it on upload)"
