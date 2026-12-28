# Build the permanent onedir app, portable ZIP and JARVIS-Setup-<version>.exe installer.
param([switch]$Clean)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    throw "Missing .venv. Create it and run: .\.venv\Scripts\python.exe -m pip install -e `".[build]`""
}

& $python -m pip show pyinstaller *> $null
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller is not installed. Run: .\.venv\Scripts\python.exe -m pip install -e `".[build]`""
}

if ($Clean) {
    Remove-Item -Recurse -Force build, dist -ErrorAction SilentlyContinue
}
& $python (Join-Path $PSScriptRoot "build_installer.py")
exit $LASTEXITCODE
