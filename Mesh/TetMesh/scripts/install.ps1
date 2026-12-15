param([string]$Python = "python")
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
if (-not (Test-Path -LiteralPath $root -PathType Container)) { throw "Project directory is missing" }
& $Python -m venv (Join-Path $root ".venv")
if ($LASTEXITCODE -ne 0) { throw "Python environment creation failed" }
$exe = Join-Path $root ".venv\Scripts\python.exe"
& $exe -m pip install -r (Join-Path $root "requirements.lock.txt")
if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed" }
& $exe -m pip install --no-deps --no-build-isolation -e $root
if ($LASTEXITCODE -ne 0) { throw "Package installation failed" }
& $exe (Join-Path $PSScriptRoot "export-mcp.py") --home $root
if ($LASTEXITCODE -ne 0) { throw "MCP connection export failed" }
"Configure software.hypermesh_path and software.simlab_path in $root\config.toml."
"SimLab launcher MUST be configured on first use and after device migration."
& $exe -m tet_mesh_opt.cli --home $root runtime-info
