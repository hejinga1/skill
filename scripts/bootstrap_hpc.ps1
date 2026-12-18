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
$Target = Join-Path $PSScriptRoot "bootstrap.ps1"
$Arguments = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $Target, "-Skill", "hpcbridge")
if ($RepoUrl) { $Arguments += @("-RepoUrl", $RepoUrl) }
if ($Ref) { $Arguments += @("-Ref", $Ref) }
if ($SourceRoot) { $Arguments += @("-SourceRoot", $SourceRoot) }
if ($InstallRoot) { $Arguments += @("-InstallRoot", $InstallRoot) }
if ($BuildRoot) { $Arguments += @("-BuildRoot", $BuildRoot) }
if ($HpcBridgeConfig) { $Arguments += @("-HpcBridgeConfig", $HpcBridgeConfig) }
if ($PythonPath) { $Arguments += @("-PythonPath", $PythonPath) }
if ($AgentId) { $Arguments += @("-AgentId", $AgentId) }
if ($AgentName) { $Arguments += @("-AgentName", $AgentName) }
if ($Multica) { $Arguments += @("-Multica", $Multica) }
if ($Wheelhouse) { $Arguments += @("-Wheelhouse", $Wheelhouse) }
if ($ReusePython) { $Arguments += "-ReusePython" }
if ($NoDeps) { $Arguments += "-NoDeps" }
if ($RegisterTeamX) { $Arguments += "-RegisterTeamX" }
if ($ReplaceLegacyDirectHpc) { $Arguments += "-ReplaceLegacyDirectHpc" }
if ($NonInteractive) { $Arguments += "-NonInteractive" }
if ($Yes) { $Arguments += "-Yes" }
if ($WhatIf) { $Arguments += "-WhatIf" }

& powershell.exe @Arguments
exit $LASTEXITCODE
