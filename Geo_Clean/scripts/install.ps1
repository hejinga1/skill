param([string]$Python = "python")
$ErrorActionPreference = "Stop"
$root = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))
if (-not (Test-Path -LiteralPath (Join-Path $root "pyproject.toml"))) { throw "Geom-Clean project root not found" }
$runtime = Join-Path $root ".runtime"
$venv = Join-Path $root ".venv"
if (-not (Test-Path -LiteralPath $runtime)) { New-Item -ItemType Directory -Path $runtime | Out-Null }
if (-not (Test-Path -LiteralPath $venv)) {
    & $Python -c "import sys; assert sys.version_info >= (3, 11), 'Python 3.11+ required'"
    if ($LASTEXITCODE -ne 0) { throw "Unsupported Python" }
    & $Python -m venv $venv
    if ($LASTEXITCODE -ne 0) { throw "Virtual environment creation failed" }
}
$executable = Join-Path $venv "Scripts\python.exe"
$saved = @{}
foreach ($key in @("TEMP", "TMP", "TMPDIR", "PIP_CONFIG_FILE")) {
    $saved[$key] = [Environment]::GetEnvironmentVariable($key, "Process")
}
try {
    foreach ($key in @("TEMP", "TMP", "TMPDIR")) { [Environment]::SetEnvironmentVariable($key, $runtime, "Process") }
    # Avoid interactive keyring/index configuration and inaccessible user caches.
    [Environment]::SetEnvironmentVariable("PIP_CONFIG_FILE", "NUL", "Process")
    & $executable -u -m pip --disable-pip-version-check --no-input install --no-cache-dir --keyring-provider disabled --index-url https://pypi.org/simple --timeout 15 --retries 1 -r (Join-Path $root "requirements.lock.txt")
    if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed" }
    & $executable -u -m pip --disable-pip-version-check --no-input install --no-cache-dir --keyring-provider disabled --no-build-isolation --no-deps -e $root
    if ($LASTEXITCODE -ne 0) { throw "Geom-Clean installation failed" }
    & $executable -m pip check
    if ($LASTEXITCODE -ne 0) { throw "Dependency check failed" }
} finally {
    foreach ($key in $saved.Keys) { [Environment]::SetEnvironmentVariable($key, $saved[$key], "Process") }
}
"Installed Geom-Clean. Configure config/config.local.yaml, then run .venv/Scripts/geom-clean.exe --input <model.stp>"
