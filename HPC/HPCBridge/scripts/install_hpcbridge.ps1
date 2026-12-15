[CmdletBinding()]
param(
    [string]$PythonPath = "",
    [string]$InstallRoot = "",
    [string]$ConfigPath = "",
    [switch]$NoPause
)

$ErrorActionPreference = "Stop"
$ScriptRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$Wheel = Join-Path $ScriptRoot "hpcbridge-0.2.1-py3-none-any.whl"
$SkillZip = Join-Path $ScriptRoot "hpcbridge-skill.zip"
$ConfigExample = Join-Path $ScriptRoot "hpcbridge.toml.example"
$ExpectedVersion = "0.2.1"

if ([string]::IsNullOrWhiteSpace($PythonPath)) {
    $PyLauncher = Get-Command py -ErrorAction SilentlyContinue
    if ($PyLauncher) {
        $PythonPath = (& $PyLauncher.Source -3 -c "import sys; print(sys.executable)").Trim()
    }
    elseif (Get-Command python -ErrorAction SilentlyContinue) {
        $PythonPath = (Get-Command python).Source
    }
}
if ([string]::IsNullOrWhiteSpace($InstallRoot)) {
    $InstallRoot = Join-Path $env:LOCALAPPDATA "HPCBridge"
}

function Write-Step([string]$Text) {
    Write-Host "`n==> $Text" -ForegroundColor Cyan
}

if (-not (Test-Path -LiteralPath $PythonPath)) {
    throw "Python not found: $PythonPath. Pass -PythonPath with the Python executable that TeamX MCP should use."
}
if (-not (Test-Path -LiteralPath $Wheel)) {
    throw "Wheel not found: $Wheel"
}
if (-not (Test-Path -LiteralPath $SkillZip)) {
    throw "Skill ZIP not found: $SkillZip"
}

$InstallRoot = [IO.Path]::GetFullPath($InstallRoot)
New-Item -ItemType Directory -Force -Path $InstallRoot | Out-Null
$TempDir = (& $PythonPath -I -c "import tempfile,sys; print(tempfile.mkdtemp(prefix='hpcbridge-', dir=sys.argv[1]))" $env:LOCALAPPDATA).Trim()
if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $TempDir)) {
    throw "Could not create a private Python temporary directory under $env:LOCALAPPDATA"
}
$PipCacheDir = Join-Path $TempDir "pip-cache"
$env:TEMP = $TempDir
$env:TMP = $TempDir
$env:TMPDIR = $TempDir
$env:PIP_CACHE_DIR = $PipCacheDir
if ([string]::IsNullOrWhiteSpace($ConfigPath)) {
    $ConfigPath = Join-Path $InstallRoot "hpcbridge.toml"
}
if (-not (Test-Path -LiteralPath $ConfigPath)) {
    if (-not (Test-Path -LiteralPath $ConfigExample)) {
        throw "Config template not found: $ConfigExample"
    }
    $ConfigText = Get-Content -LiteralPath $ConfigExample -Raw
    $StatePath = (Join-Path $InstallRoot "state").Replace("\", "\\")
    $StateLine = 'state_directory = "' + $StatePath + '"'
    if ($ConfigText -match '(?m)^\s*state_directory\s*=') {
        $ConfigText = [regex]::Replace($ConfigText, '(?m)^\s*state_directory\s*=.*$', $StateLine)
    }
    else {
        $ConfigText = [regex]::Replace($ConfigText, '(\[storage\]\r?\n)', ('$1' + $StateLine + [Environment]::NewLine))
    }
    $ConfigUtf8 = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($ConfigPath, $ConfigText, $ConfigUtf8)
}

Write-Step "Installing HPCBridge $ExpectedVersion from local wheel"
$TempCheck = & $PythonPath -I -c "import tempfile; print(tempfile.gettempdir()); print(tempfile.mkdtemp(prefix='hpcbridge-install-'))" 2>&1
if ($LASTEXITCODE -ne 0) { throw "Python cannot create temporary files in ${TempDir}: $TempCheck" }
& $PythonPath -m pip install --disable-pip-version-check --no-index --no-deps --force-reinstall $Wheel
if ($LASTEXITCODE -ne 0) {
    throw "Local wheel install failed with exit code $LASTEXITCODE"
}

Write-Step "Checking MCP runtime dependencies"
& $PythonPath -I -c "import mcp, psutil" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "MCP dependencies are missing; installing them from the configured package index." -ForegroundColor Yellow
    & $PythonPath -m pip install --disable-pip-version-check "mcp>=1.28,<2" "psutil>=5.9,<8"
    if ($LASTEXITCODE -ne 0) {
        throw "MCP dependency install failed with exit code $LASTEXITCODE"
    }
}

Write-Step "Verifying HPCBridge import and version"
$Version = (& $PythonPath -I -c "import hpcbridge; print(hpcbridge.__version__)").Trim()
if ($LASTEXITCODE -ne 0 -or $Version -ne $ExpectedVersion) {
    throw "HPCBridge verification failed. Expected $ExpectedVersion, got '$Version'."
}

Write-Step "Generating TeamX MCP configuration"
$McpConfig = [ordered]@{
    mcpServers = [ordered]@{
        hpcbridge = [ordered]@{
            command = $PythonPath
            args = @(
                "-m",
                "hpcbridge.mcp_server",
                "--config",
                $ConfigPath,
                "--transport",
                "stdio"
            )
            env = [ordered]@{}
        }
    }
}
$McpPath = Join-Path $InstallRoot "teamx-mcp.json"
$Json = $McpConfig | ConvertTo-Json -Depth 10
$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllText($McpPath, $Json + [Environment]::NewLine, $Utf8NoBom)

$InstalledSkill = Join-Path $InstallRoot "hpcbridge-skill.zip"
Copy-Item -LiteralPath $SkillZip -Destination $InstalledSkill -Force

Write-Host "`nHPCBridge $Version installed successfully." -ForegroundColor Green
Write-Host "Python:       $PythonPath"
Write-Host "Config:       $ConfigPath"
Write-Host "MCP config:   $McpPath"
Write-Host "Skill ZIP:    $InstalledSkill"
Write-Host "`nNext in TeamX:"
Write-Host "1. Import hpcbridge-skill.zip into workspace Skills and bind it to the agent."
Write-Host "2. Add an STDIO MCP server using teamx-mcp.json."
Write-Host "3. Start a new task and ask: 'Check HPC deployment first. Do not submit a job.'"

if (-not $NoPause) {
    Read-Host "`nPress Enter to close" | Out-Null
}
