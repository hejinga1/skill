[CmdletBinding()]
param(
    [string]$RepoUrl = "",
    [string]$Ref = "",
    [string]$SourceRoot = "",
    [string]$InstallRoot = "",
    [string]$BuildRoot = "",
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
$Target = Join-Path (Split-Path -Parent $PSScriptRoot) "bootstrap_hpc.ps1"
if (-not (Test-Path -LiteralPath $Target)) {
    throw "The complete monorepo is required; use its scripts/bootstrap_hpc.ps1 -Skill hpcbridge"
}
$Arguments = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $Target)
foreach ($Name in @("RepoUrl", "Ref", "SourceRoot", "InstallRoot", "BuildRoot", "HpcBridgeConfig",
                     "PythonPath", "AgentId", "AgentName", "Multica", "Wheelhouse")) {
    $Value = Get-Variable -Name $Name -ValueOnly
    if ($Value) { $Arguments += @("-" + $Name, $Value) }
}
foreach ($Name in @("ReusePython", "NoDeps", "RegisterTeamX", "ReplaceLegacyDirectHpc",
                     "NonInteractive", "Yes", "WhatIf")) {
    if ((Get-Variable -Name $Name -ValueOnly)) { $Arguments += "-" + $Name }
}
& powershell.exe @Arguments
exit $LASTEXITCODE
