param(
    [ValidateSet('client', 'cloud')][string]$Role = 'client',
    [string]$Python = 'python',
    [switch]$Offline
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$venv = Join-Path $root '.venv'
if (-not (Test-Path (Join-Path $venv 'Scripts\python.exe'))) {
    & $Python -m venv $venv
    if ($LASTEXITCODE -ne 0) { throw 'Python 3.11+ is required.' }
}
$exe = Join-Path $venv 'Scripts\python.exe'
$options = @()
if ($Offline) { $options += @('--no-index', '--find-links', (Join-Path $root 'wheelhouse')) }
& $exe -m pip install @options 'setuptools>=68' 'mcp>=1.20,<2'
if ($LASTEXITCODE -ne 0) { throw 'Dependency install failed. See docs/MIGRATION.md for offline wheelhouse preparation.' }
# Source launcher uses relative paths; neither TeamX nor software is started here.
Write-Output "Installed $Role dependencies. No credentials, TeamX bindings or native execution were created."
Write-Output ('Python: ' + $exe)
