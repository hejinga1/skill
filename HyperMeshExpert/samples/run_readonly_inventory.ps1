$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$env:PYTHONPATH = Join-Path $root 'src'
$env:PYTHONIOENCODING = 'utf-8'
$config = Join-Path $root 'private/local.toml'
$spec = Join-Path $root 'private/readonly_inventory.spec.json'

$specData = Get-Content -LiteralPath $spec -Raw | ConvertFrom-Json
$reportPath = $specData.outputs[0].path

function Invoke-Expert {
    param([string[]]$Arguments)
    $raw = & python -m hypermesh_expert.cli --config $config @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "hypermesh-expert failed: $raw"
    }
    return ($raw | ConvertFrom-Json)
}

Write-Host '== runtime-info =='
$info = Invoke-Expert @('runtime-info')
Write-Host ("mode={0} native_allowed={1} hmbatch={2} workspace={3}" -f `
    $info.execution_mode, $info.native_execution_allowed, `
    $info.checks.hmbatch.exists, $info.checks.workspace_dir.exists)
if (-not $info.native_execution_allowed) {
    throw 'native execution is not enabled; set execution.mode = "native" in private/local.toml'
}

$statePath = $info.checks.state_dir.path
$approvalPath = Join-Path (Split-Path -Parent $statePath) 'readonly_inventory.approval.json'
Write-Host ("state_dir = {0}" -f $statePath)
New-Item -ItemType Directory -Force -Path $statePath | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $statePath 'jobs') | Out-Null
$probeCode = 'import os,sys; p=os.path.join(sys.argv[1],".hmexpert_write_probe"); os.makedirs(sys.argv[1],exist_ok=True); open(p,"w",encoding="utf-8").write("x"); os.remove(p); print("ok")'
$probe = & python -c $probeCode $statePath
if ($LASTEXITCODE -ne 0) {
    throw ("Python cannot write to state_dir: {0}. Update paths.state_dir in private/local.toml to a writable path." -f $statePath)
}
Write-Host ("python write probe = {0}" -f ($probe -join ' '))

Write-Host '== create-job (freeze plan) =='
$created = Invoke-Expert @('create-job', '--spec', $spec)
if (-not $created.success) {
    throw ("create-job failed: {0} {1}" -f $created.status, $created.error)
}
Write-Host ("job_id      = {0}" -f $created.job.job_id)
Write-Host ("plan_sha256 = {0}" -f $created.plan.plan_sha256)
Write-Host ("script_sha  = {0}" -f $created.plan.script_sha256)
Write-Host ("inputs      = {0}  outputs = {1}  acceptance = {2}" -f `
    $created.plan.inputs, $created.plan.outputs, $created.plan.acceptance)

$answer = Read-Host 'Review the frozen plan above. Type YES to approve this native read-only run'
if ($answer -ne 'YES') {
    Write-Host 'Not approved. Nothing was executed.'
    exit 1
}

$stamp = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
$approval = [ordered]@{
    approval_format = 1
    plan_sha256     = $created.plan.plan_sha256
    approved_by     = 'host:interactive'
    approved_at     = $stamp
    scope           = 'native'
    note            = 'Approved interactively after reviewing the frozen plan summary'
}
[IO.File]::WriteAllText($approvalPath, ($approval | ConvertTo-Json),
    (New-Object Text.UTF8Encoding($false)))
Write-Host ("approval written: {0}" -f $approvalPath)

Write-Host '== run-job (native read-only inventory) =='
$run = Invoke-Expert @('run-job', '--job', $created.job.job_id, '--approval', $approvalPath)
Write-Host ("run status = {0}  native_run = {1}  cpu_enforced = {2}" -f `
    $run.status, $run.result.native_run, $run.result.cpu_limit_enforced)
if ($run.status -ne 'completed') {
    if ($run.error) { Write-Host ("error: {0}" -f $run.error) }
    if ($run.result.stdout) { Write-Host ("stdout: {0}" -f $run.result.stdout) }
    if ($run.result.stderr) { Write-Host ("stderr: {0}" -f $run.result.stderr) }
    throw ("run-job did not complete: {0}" -f $run.status)
}

Write-Host '== inspect-job =='
$inspect = Invoke-Expert @('inspect-job', '--job', $created.job.job_id)
$events = ($inspect.ledger | ForEach-Object { $_.event }) -join ', '
Write-Host ("job status = {0}" -f $inspect.job.status)
Write-Host ("ledger = {0}" -f $events)

Write-Host ("== report: {0} ==" -f $reportPath)
if (-not (Test-Path -LiteralPath $reportPath)) {
    throw ("report missing: {0}" -f $reportPath)
}
Get-Content -LiteralPath $reportPath -TotalCount 120
Write-Host 'Read-only inventory finished. No model save/modification was requested by the frozen script.'
