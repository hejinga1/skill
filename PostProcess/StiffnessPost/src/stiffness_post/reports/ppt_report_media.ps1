param(
    [Parameter(Mandatory = $true)]
    [string]$ConfigPath
)

$ErrorActionPreference = 'Stop'
$config = Get-Content -LiteralPath $ConfigPath -Raw -Encoding UTF8 | ConvertFrom-Json
. (Join-Path $PSScriptRoot "powerpoint_ownership.ps1")
$pptxPath = [System.IO.Path]::GetFullPath([string]$config.output_path)

if (-not (Test-Path -LiteralPath $pptxPath -PathType Leaf)) {
    throw "PPT report does not exist: $pptxPath"
}

function Copy-MediaToTemp {
    param([string]$SourcePath)
    if ([string]::IsNullOrWhiteSpace($script:mediaTempDirectory)) {
        throw 'The temporary media directory has not been initialized.'
    }
    $destinationName = '{0}_{1}' -f ([guid]::NewGuid().ToString('N')), ([System.IO.Path]::GetFileName($SourcePath))
    $destinationPath = Join-Path $script:mediaTempDirectory $destinationName
    [System.IO.File]::Copy($SourcePath, $destinationPath, $true)
    return $destinationPath
}

$powerPoint = $null
$presentation = $null
$mediaTempDirectory = $null
try {
    $mediaTempDirectory = Join-Path ([System.IO.Path]::GetTempPath()) ('abaqus_ppt_media_' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $mediaTempDirectory -Force | Out-Null
    Write-Output ('PPT stage: using temporary media directory ' + $mediaTempDirectory)
    Assert-NoPowerPointSession
    $powerPoint = New-Object -ComObject PowerPoint.Application
    [void](Register-OwnedPowerPoint $powerPoint $config)
    $presentation = $powerPoint.Presentations.Open($pptxPath, 0, 0, 0)

    $frontFrame = @{ Left = 88.66; Top = 193.80; Width = 376.70; Height = 157.25 }
    $reverseFrame = @{ Left = 529.48; Top = 200.98; Width = 386.10; Height = 138.05 }

    for ($index = 0; $index -lt $config.groups.Count; $index++) {
        $slide = $presentation.Slides.Item($index + 3)
        $group = $config.groups[$index]

        $entries = @(
            @{ Value = $group.front; Frame = $frontFrame; Suffix = 'FRONT' },
            @{ Value = $group.reverse; Frame = $reverseFrame; Suffix = 'REVERSE' }
        )
        foreach ($entry in $entries) {
            if ($null -eq $entry.Value) { continue }
            $animationPath = [string]$entry.Value.animation_file
            if ([string]::IsNullOrWhiteSpace($animationPath)) { continue }
            $animationPath = [System.IO.Path]::GetFullPath($animationPath)
            if (-not (Test-Path -LiteralPath $animationPath -PathType Leaf)) {
                throw "Animation file does not exist: $animationPath"
            }

            $frame = $entry.Frame
            $sourceAnimationPath = $animationPath
            $animationPath = Copy-MediaToTemp $sourceAnimationPath
            if ([System.IO.Path]::GetExtension($animationPath).ToLowerInvariant() -eq '.gif') {
                $media = $slide.Shapes.AddPicture(
                    $animationPath,
                    0,
                    -1,
                    [single]$frame.Left,
                    [single]$frame.Top,
                    [single]$frame.Width,
                    [single]$frame.Height
                )
            }
            else {
                try {
                    $media = $slide.Shapes.AddMediaObject2(
                        $animationPath,
                        0,
                        -1,
                        [single]$frame.Left,
                        [single]$frame.Top,
                        [single]$frame.Width,
                        [single]$frame.Height
                    )
                }
                catch {
                    try {
                        $media = $slide.Shapes.AddMediaObject(
                            $animationPath,
                            [single]$frame.Left,
                            [single]$frame.Top,
                            [single]$frame.Width,
                            [single]$frame.Height
                        )
                    }
                    catch {
                        $fallbackPath = [string]$entry.Value.animation_fallback_file
                        if (-not [string]::IsNullOrWhiteSpace($fallbackPath)) {
                            $fallbackPath = [System.IO.Path]::GetFullPath($fallbackPath)
                        }
                        if (-not [string]::IsNullOrWhiteSpace($fallbackPath) -and
                            (Test-Path -LiteralPath $fallbackPath -PathType Leaf) -and
                            [System.IO.Path]::GetExtension($fallbackPath).ToLowerInvariant() -eq '.gif') {
                            $fallbackPath = Copy-MediaToTemp $fallbackPath
                            $media = $slide.Shapes.AddPicture(
                                $fallbackPath,
                                0,
                                -1,
                                [single]$frame.Left,
                                [single]$frame.Top,
                                [single]$frame.Width,
                                [single]$frame.Height
                            )
                        }
                        else {
                            throw
                        }
                    }
                }
            }
            $media.Name = (([string]$group.base_name) + '-' + $entry.Suffix)
            try {
                $media.AnimationSettings.PlaySettings.PlayOnEntry = -1
                $media.AnimationSettings.PlaySettings.PauseAnimation = 0
                $media.AnimationSettings.PlaySettings.RewindMovie = -1
            }
            catch {
                # The media is still embedded even when a codec does not expose play settings.
            }
        }
    }

    $presentation.Save()
}
finally {
    if ($null -ne $presentation) {
        $presentation.Close()
        [void][System.Runtime.InteropServices.Marshal]::FinalReleaseComObject($presentation)
    }
    if ($null -ne $powerPoint) {
        if ($script:OwnedPptId -gt 0) { $powerPoint.Quit() }
        [void][System.Runtime.InteropServices.Marshal]::FinalReleaseComObject($powerPoint)
        Stop-OwnedPowerPoint
    }
    if ($null -ne $mediaTempDirectory -and (Test-Path -LiteralPath $mediaTempDirectory -PathType Container)) {
        try { Remove-Item -LiteralPath $mediaTempDirectory -Recurse -Force -ErrorAction SilentlyContinue } catch {}
    }
    [GC]::Collect()
    [GC]::WaitForPendingFinalizers()
}

Write-Output $pptxPath
