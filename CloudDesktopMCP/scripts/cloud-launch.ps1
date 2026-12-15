param(
    [Parameter(Mandatory=$true)][string]$Config,
    [ValidateSet('serve', 'doctor', 'worker')][string]$Action = 'serve',
    [switch]$ExecuteApproved,
    [switch]$Watch
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { throw 'Run scripts/install.ps1 on this machine first.' }
$args = @((Join-Path $PSScriptRoot 'bootstrap.py'), '--config', $Config, $Action)
if ($Action -eq 'worker') {
    if (-not $ExecuteApproved) { throw 'Worker requires explicit -ExecuteApproved; it can consume a software license.' }
    $args += '--execute-approved'
    if ($Watch) { $args += '--watch' }
}
& $python @args
exit $LASTEXITCODE
