# Isolated report instances only. Never attach to/quit an existing user session.
if (-not ('StiffnessPost.WindowPid' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
namespace StiffnessPost {
    public static class WindowPid {
        [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint processId);
    }
}
'@
}
$script:OwnedPptId = 0
$script:OwnedPptIdentity = ''
function Assert-NoPowerPointSession {
    if (@(Get-Process -Name POWERPNT -ErrorAction SilentlyContinue).Count -gt 0) {
        throw 'An existing PowerPoint session is active; close it explicitly before a report retry. No user session was touched.'
    }
}
function Register-OwnedPowerPoint {
    param($Application, $Config)
    $Application.Visible = -1
    [uint32]$applicationPid = 0
    [void][StiffnessPost.WindowPid]::GetWindowThreadProcessId([IntPtr]$Application.HWND, [ref]$applicationPid)
    if ($applicationPid -lt 1) { throw 'Cannot verify PowerPoint COM process ownership; refusing presentation operations.' }
    $process = Get-Process -Id $applicationPid -ErrorAction Stop
    if ($Application.Presentations.Count -gt 0) { throw 'PowerPoint contains a user presentation; refusing to attach.' }
    if ([string]::IsNullOrWhiteSpace([string]$Config.owner_manifest)) { throw 'Missing isolated owner manifest path.' }
    $script:OwnedPptId = [int]$applicationPid
    $script:OwnedPptIdentity = $process.StartTime.ToUniversalTime().ToFileTimeUtc().ToString()
    @{ pid=$script:OwnedPptId; identity=$script:OwnedPptIdentity } | ConvertTo-Json -Compress |
        Set-Content -LiteralPath ([string]$Config.owner_manifest) -Encoding UTF8
    return $script:OwnedPptId
}
function Stop-OwnedPowerPoint {
    if ($script:OwnedPptId -gt 0) {
        $process = Get-Process -Id $script:OwnedPptId -ErrorAction SilentlyContinue
        if ($null -ne $process -and $process.StartTime.ToUniversalTime().ToFileTimeUtc().ToString() -eq $script:OwnedPptIdentity) {
            Stop-Process -Id $script:OwnedPptId -Force -ErrorAction Stop
        }
    }
}
