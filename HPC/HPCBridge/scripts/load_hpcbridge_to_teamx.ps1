[CmdletBinding()]
param(
    [string]$Multica = (Join-Path $env:USERPROFILE ".teamx\runtime\bin\multica.exe"),
    [Parameter(Mandatory = $true)]
    [string]$AgentId,
    [string]$SkillZip = (Join-Path (Split-Path -Parent $PSScriptRoot) "dist\hpcbridge-teamx-skill.zip"),
    [Parameter(Mandatory = $true)]
    [string]$McpConfig,
    [string]$McpEntry = "",
    [switch]$WhatIf
)

$ErrorActionPreference = "Stop"
if ([string]::IsNullOrWhiteSpace($McpEntry)) {
    $McpEntry = Join-Path (Split-Path -Parent $McpConfig) "hpcbridge-mcp-entry.json"
}

function Invoke-Multica([string[]]$Arguments) {
    $Output = (& $Multica @Arguments) -join "`n"
    if ($LASTEXITCODE -ne 0) {
        throw "multica command failed ($LASTEXITCODE): multica $($Arguments -join ' ')"
    }
    return $Output
}

function Invoke-Mutation([string]$Description, [string[]]$Arguments) {
    if ($WhatIf) {
        Write-Host "WHATIF: $Description"
        Write-Host "  multica $($Arguments -join ' ')"
        return
    }
    Write-Host "==> $Description"
    return Invoke-Multica $Arguments
}

if (-not (Test-Path -LiteralPath $Multica)) { throw "multica CLI not found: $Multica" }
if (-not (Test-Path -LiteralPath $SkillZip)) { throw "Skill ZIP not found: $SkillZip" }
if (-not (Test-Path -LiteralPath $McpConfig)) { throw "MCP config not found: $McpConfig" }

if ($WhatIf) {
    Write-Host "WHATIF: import/update hpcbridge skill and bind it to agent $AgentId"
    Write-Host "WHATIF: register/update hpcbridge MCP server and bind it to agent $AgentId"
    return
}

Write-Host "==> Reading current agent skills"
$AgentSkills = Invoke-Multica @("agent", "skills", "list", $AgentId, "--output", "json") | ConvertFrom-Json
$ExistingSkill = $AgentSkills | Where-Object { $_.name -eq "hpcbridge" } | Select-Object -First 1

Write-Host "==> Importing/updating hpcbridge skill"
$ImportResult = Invoke-Mutation "Import skill" @("skill", "import", "--file", $SkillZip, "--on-conflict", "overwrite", "--output", "json") | ConvertFrom-Json
$SkillId = $ImportResult.skill.id
if (-not $SkillId) { $SkillId = $ImportResult.id }
if (-not $SkillId) { throw "Could not determine imported skill id" }

if ($ExistingSkill -and $ExistingSkill.source -eq "agent" -and $ExistingSkill.id -ne $SkillId) {
    Write-Host "==> Removing legacy agent-owned hpcbridge skill: $($ExistingSkill.id)"
    Invoke-Mutation "Delete legacy skill" @("skill", "delete", $ExistingSkill.id, "--yes") | Out-Null
}
Invoke-Mutation "Bind skill to agent" @("agent", "skills", "add", $AgentId, "--skill-ids", $SkillId, "--output", "json") | Out-Null

Write-Host "==> Preparing MCP server entry"
$Config = Get-Content -LiteralPath $McpConfig -Raw | ConvertFrom-Json
$ServerEntry = $Config.mcpServers.hpcbridge
if (-not $ServerEntry) { throw "MCP config does not contain mcpServers.hpcbridge" }
$Json = $ServerEntry | ConvertTo-Json -Depth 10
[System.IO.File]::WriteAllText($McpEntry, $Json + [Environment]::NewLine, [System.Text.UTF8Encoding]::new($false))

Write-Host "==> Reading workspace MCP library"
$Servers = Invoke-Multica @("workspace", "mcp", "list", "--output", "json") | ConvertFrom-Json
$ExistingServer = $Servers | Where-Object { $_.name -eq "hpcbridge" } | Select-Object -First 1
if ($ExistingServer) {
    $ServerId = $ExistingServer.id
    Invoke-Mutation "Update MCP server" @("workspace", "mcp", "update", $ServerId, "--server-config-file", $McpEntry, "--output", "json") | Out-Null
}
else {
    $ServerResult = Invoke-Mutation "Register MCP server" @("workspace", "mcp", "add", "hpcbridge", "--server-config-file", $McpEntry, "--output", "json") | ConvertFrom-Json
    $ServerId = $ServerResult.id
    if (-not $ServerId) { throw "Could not determine MCP server id" }
}

Invoke-Mutation "Bind MCP server to agent" @("agent", "mcp", "add", $AgentId, $ServerId, "--output", "json") | Out-Null

[ordered]@{
    success = $true
    agent_id = $AgentId
    skill_id = $SkillId
    mcp_server_id = $ServerId
    skill_zip = $SkillZip
    mcp_entry = $McpEntry
} | ConvertTo-Json -Compress
