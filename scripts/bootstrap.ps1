[CmdletBinding()]
param(
    [string]$RepoUrl = "",
    [string]$Ref = "",
    [string]$SourceRoot = "",
    [string]$InstallRoot = "",
    [string]$BuildRoot = "",
    [string]$PythonPath = "",
    [string]$Wheelhouse = "",
    [string[]]$Skill = @(),
    [string]$Skills = "",
    [ValidateSet("hpc", "full")]
    [string]$Profile = "",
    [string]$HpcBridgeConfig = "",
    [string]$ThreeBarConfig = "",
    [string]$StiffnessPostConfig = "",
    [string]$HmbatchPath = "",
    [string]$TemplatePath = "",
    [string]$AbaqusPath = "",
    [switch]$Unified,
    [string]$AgentId = "",
    [string]$AgentName = "",
    [string]$Multica = "",
    [switch]$ReusePython,
    [switch]$NoDeps,
    [switch]$RegisterTeamX,
    [switch]$ReplaceLegacyDirectHpc,
    [switch]$NonInteractive,
    [switch]$Yes,
    [switch]$WhatIf
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
if ($RepoUrl -and $SourceRoot) { throw "-SourceRoot and -RepoUrl are mutually exclusive" }
if ($Ref -and -not $RepoUrl) { throw "-Ref requires -RepoUrl; use a pre-checked-out directory for -SourceRoot" }
if (-not $RepoUrl -and [string]::IsNullOrWhiteSpace($SourceRoot)) { $SourceRoot = $RepoRoot }
if ([string]::IsNullOrWhiteSpace($PythonPath)) {
    $PyLauncher = Get-Command py -ErrorAction SilentlyContinue
    if ($PyLauncher) { $PythonPath = (& $PyLauncher.Source -3 -c "import sys; print(sys.executable)").Trim() }
    elseif (Get-Command python -ErrorAction SilentlyContinue) { $PythonPath = (Get-Command python).Source }
}
if ([string]::IsNullOrWhiteSpace($Multica)) {
    $DefaultMultica = Join-Path $env:USERPROFILE ".teamx\runtime\bin\multica.exe"
    if (Test-Path -LiteralPath $DefaultMultica) { $Multica = $DefaultMultica }
}

$Arguments = @("-I", (Join-Path $PSScriptRoot "bootstrap.py"),
    "--python", $PythonPath)
if ($InstallRoot) { $Arguments += @("--install-root", $InstallRoot) }
if ($BuildRoot) { $Arguments += @("--build-root", $BuildRoot) }
if ($SourceRoot) { $Arguments += @("--source-root", $SourceRoot) }
if ($RepoUrl) { $Arguments += @("--repo-url", $RepoUrl) }
if ($Ref) { $Arguments += @("--ref", $Ref) }
if ($Wheelhouse) { $Arguments += @("--wheelhouse", $Wheelhouse) }
foreach ($Item in $Skill) { if ($Item) { $Arguments += @("--skill", $Item) } }
if ($Skills) { $Arguments += @("--skills", $Skills) }
if ($Profile) { $Arguments += @("--profile", $Profile) }
if ($HpcBridgeConfig) { $Arguments += @("--hpcbridge-config", $HpcBridgeConfig) }
if ($ThreeBarConfig) { $Arguments += @("--threebar-config", $ThreeBarConfig) }
if ($StiffnessPostConfig) { $Arguments += @("--stiffness-post-config", $StiffnessPostConfig) }
if ($HmbatchPath) { $Arguments += @("--hmbatch-path", $HmbatchPath) }
if ($TemplatePath) { $Arguments += @("--template-path", $TemplatePath) }
if ($AbaqusPath) { $Arguments += @("--abaqus-path", $AbaqusPath) }
if ($Unified) { $Arguments += "--unified" }
if ($AgentId) { $Arguments += @("--agent-id", $AgentId) }
if ($AgentName) { $Arguments += @("--agent-name", $AgentName) }
if ($Multica) { $Arguments += @("--multica", $Multica) }
if ($ReusePython) { $Arguments += "--reuse-python" }
if ($NoDeps) { $Arguments += "--no-deps" }
if ($RegisterTeamX) { $Arguments += "--register-teamx" }
if ($ReplaceLegacyDirectHpc) { $Arguments += "--replace-legacy-direct-hpc" }
if ($NonInteractive) { $Arguments += "--non-interactive" }
if ($Yes) { $Arguments += "--yes" }
if ($WhatIf) { $Arguments += "--what-if" }

& $PythonPath @Arguments
exit $LASTEXITCODE
