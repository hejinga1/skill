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
throw "This legacy loader has been disabled because it overwrites shared Skills/MCPs and can delete private Skills. From the complete monorepo, run scripts/bootstrap_hpc.ps1 -RegisterTeamX instead; existing bindings and records are preserved."
