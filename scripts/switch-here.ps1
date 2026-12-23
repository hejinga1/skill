[CmdletBinding()]
param(
    [string]$RepoUrl = "",
    [string]$Ref = "",
    [string]$SourceRoot = "",
    [string]$InstallRoot = "",
    [string]$BuildRoot = "",
    [string]$PythonPath = "",
    [string]$Wheelhouse = "",
    [ValidateSet("full", "hpc")]
    [string]$Profile = "full",
    [string]$HmbatchPath = "",
    [string]$TemplatePath = "",
    [string]$AbaqusPath = "",
    [string]$HpcBridgeConfig = "",
    [string]$ThreeBarConfig = "",
    [string]$StiffnessPostConfig = "",
    [string]$Squad = "",
    [string[]]$AgentId = @(),
    [string[]]$AgentName = @(),
    [string]$WorkspaceId = "",
    [string]$RuntimeId = "",
    [string]$Provider = "",
    [string]$Model = "",
    [string]$Multica = "",
    [switch]$NoDeps,
    [switch]$SkipUserPath,
    [switch]$SkipSkills,
    [switch]$KeepStaleCaeMcp,
    [switch]$AllowOfflineRuntime,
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

$Arguments = @("-I", (Join-Path $PSScriptRoot "switch_here.py"), "--python", $PythonPath, "--profile", $Profile)
if ($SourceRoot) { $Arguments += @("--source-root", $SourceRoot) }
if ($RepoUrl) { $Arguments += @("--repo-url", $RepoUrl) }
if ($Ref) { $Arguments += @("--ref", $Ref) }
if ($InstallRoot) { $Arguments += @("--install-root", $InstallRoot) }
if ($BuildRoot) { $Arguments += @("--build-root", $BuildRoot) }
if ($Wheelhouse) { $Arguments += @("--wheelhouse", $Wheelhouse) }
if ($HmbatchPath) { $Arguments += @("--hmbatch-path", $HmbatchPath) }
if ($TemplatePath) { $Arguments += @("--template-path", $TemplatePath) }
if ($AbaqusPath) { $Arguments += @("--abaqus-path", $AbaqusPath) }
if ($HpcBridgeConfig) { $Arguments += @("--hpcbridge-config", $HpcBridgeConfig) }
if ($ThreeBarConfig) { $Arguments += @("--threebar-config", $ThreeBarConfig) }
if ($StiffnessPostConfig) { $Arguments += @("--stiffness-post-config", $StiffnessPostConfig) }
if ($Squad) { $Arguments += @("--squad", $Squad) }
foreach ($Item in $AgentId) { if ($Item) { $Arguments += @("--agent-id", $Item) } }
foreach ($Item in $AgentName) { if ($Item) { $Arguments += @("--agent-name", $Item) } }
if ($WorkspaceId) { $Arguments += @("--workspace-id", $WorkspaceId) }
if ($RuntimeId) { $Arguments += @("--runtime-id", $RuntimeId) }
if ($Provider) { $Arguments += @("--provider", $Provider) }
if ($Model) { $Arguments += @("--model", $Model) }
if ($Multica) { $Arguments += @("--multica", $Multica) }
if ($NoDeps) { $Arguments += "--no-deps" }
if ($SkipUserPath) { $Arguments += "--skip-user-path" }
if ($SkipSkills) { $Arguments += "--skip-skills" }
if ($KeepStaleCaeMcp) { $Arguments += "--keep-stale-cae-mcp" }
if ($AllowOfflineRuntime) { $Arguments += "--allow-offline-runtime" }
if ($Yes) { $Arguments += "--yes" }
if ($WhatIf) { $Arguments += "--what-if" }

& $PythonPath @Arguments
exit $LASTEXITCODE
