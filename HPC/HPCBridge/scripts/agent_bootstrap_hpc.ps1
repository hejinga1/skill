[CmdletBinding()]
param(
    [string]$RepoUrl = "",
    [string]$Ref = "",
    [string]$SourceRoot = "",
    [string]$InstallRoot = "",
    [string]$HpcBridgeConfig = "",
    [string]$PythonPath = "",
    [string]$AgentId = "",
    [string]$AgentName = "",
    [string]$Multica = "",
    [string]$Wheelhouse = "",
    [switch]$ReusePython,
    [switch]$NoDeps,
    [switch]$RegisterTeamX,
    [switch]$ReplaceLegacyDirectHpc,
    [switch]$NonInteractive,
    [switch]$Yes,
    [switch]$WhatIf
)

$ErrorActionPreference = "Stop"
$ScriptRoot = $PSScriptRoot
if ([string]::IsNullOrWhiteSpace($SourceRoot)) {
    $SourceRoot = [IO.Path]::GetFullPath((Join-Path $ScriptRoot "..\..\.."))
}
if ([string]::IsNullOrWhiteSpace($InstallRoot)) {
    $InstallRoot = Join-Path $env:LOCALAPPDATA "CAEToolkit\HPC"
}
if ([string]::IsNullOrWhiteSpace($PythonPath)) {
    $PyLauncher = Get-Command py -ErrorAction SilentlyContinue
    if ($PyLauncher) {
        $PythonPath = (& $PyLauncher.Source -3 -c "import sys; print(sys.executable)").Trim()
    }
    elseif (Get-Command python -ErrorAction SilentlyContinue) {
        $PythonPath = (Get-Command python).Source
    }
}
if ([string]::IsNullOrWhiteSpace($Multica)) {
    $DefaultMultica = Join-Path $env:USERPROFILE ".teamx\runtime\bin\multica.exe"
    if (Test-Path -LiteralPath $DefaultMultica) { $Multica = $DefaultMultica }
}

$Arguments = @(
    "-I", (Join-Path $ScriptRoot "agent_bootstrap_hpc.py"),
    "--source-root", $SourceRoot,
    "--install-root", $InstallRoot,
    "--python", $PythonPath
)
if ($RepoUrl) { $Arguments += @("--repo-url", $RepoUrl) }
if ($Ref) { $Arguments += @("--ref", $Ref) }
if ($HpcBridgeConfig) { $Arguments += @("--hpcbridge-config", $HpcBridgeConfig) }
if ($AgentId) { $Arguments += @("--agent-id", $AgentId) }
if ($AgentName) { $Arguments += @("--agent-name", $AgentName) }
if ($Multica) { $Arguments += @("--multica", $Multica) }
if ($Wheelhouse) { $Arguments += @("--wheelhouse", $Wheelhouse) }
if ($ReusePython) { $Arguments += "--reuse-python" }
if ($NoDeps) { $Arguments += "--no-deps" }
if ($RegisterTeamX) { $Arguments += "--register-teamx" }
if ($ReplaceLegacyDirectHpc) { $Arguments += "--replace-legacy-direct-hpc" }
if ($NonInteractive) { $Arguments += "--non-interactive" }
if ($Yes) { $Arguments += "--yes" }
if ($WhatIf) { $Arguments += "--what-if" }

& $PythonPath @Arguments
exit $LASTEXITCODE
