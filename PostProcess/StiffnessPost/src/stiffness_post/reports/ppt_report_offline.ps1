param(
    [Parameter(Mandatory = $true)]
    [string]$ConfigPath
)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$OutputEncoding = [Console]::OutputEncoding
$offlineScriptVersion = '2026-08-18-r9'
Write-Output ('PPT offline script version: ' + $offlineScriptVersion)
$config = Get-Content -LiteralPath $ConfigPath -Raw -Encoding UTF8 | ConvertFrom-Json
. (Join-Path $PSScriptRoot "powerpoint_ownership.ps1")
$templatePath = [System.IO.Path]::GetFullPath([string]$config.template_path)
$outputPath = [System.IO.Path]::GetFullPath([string]$config.output_path)

if (-not (Test-Path -LiteralPath $templatePath -PathType Leaf)) {
    throw "PPT template does not exist: $templatePath"
}
if ($config.groups.Count -lt 1) {
    throw 'No successful ODB group is available for the PPT report.'
}
if ([string]::Equals($templatePath, $outputPath, [System.StringComparison]::OrdinalIgnoreCase)) {
    throw 'The report output path must be different from the template path.'
}

# Office can temporarily reject COM calls while starting, saving, or updating
# its UI. Register the standard OLE message filter so rejected calls are
# retried for up to 60 seconds instead of failing with RPC_E_CALL_REJECTED.
if (-not ('OfflinePpt.OfficeMessageFilter' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;

namespace OfflinePpt
{
    [ComImport]
    [Guid("00000016-0000-0000-C000-000000000046")]
    [InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    public interface IOleMessageFilter
    {
        [PreserveSig]
        int HandleInComingCall(int callType, IntPtr taskCaller, int tickCount, IntPtr interfaceInfo);

        [PreserveSig]
        int RetryRejectedCall(IntPtr taskCallee, int tickCount, int rejectType);

        [PreserveSig]
        int MessagePending(IntPtr taskCallee, int tickCount, int pendingType);
    }

    public sealed class OfficeMessageFilter : IOleMessageFilter
    {
        private static IOleMessageFilter oldFilter;

        [DllImport("Ole32.dll")]
        private static extern int CoRegisterMessageFilter(
            IOleMessageFilter newFilter,
            out IOleMessageFilter previousFilter);

        public static void Register()
        {
            IOleMessageFilter newFilter = new OfficeMessageFilter();
            CoRegisterMessageFilter(newFilter, out oldFilter);
        }

        public static void Revoke()
        {
            IOleMessageFilter ignored;
            CoRegisterMessageFilter(oldFilter, out ignored);
            oldFilter = null;
        }

        public int HandleInComingCall(int callType, IntPtr taskCaller, int tickCount, IntPtr interfaceInfo)
        {
            return 0;
        }

        public int RetryRejectedCall(IntPtr taskCallee, int tickCount, int rejectType)
        {
            if ((rejectType == 1 || rejectType == 2) && tickCount < 60000)
                return 500;
            return -1;
        }

        public int MessagePending(IntPtr taskCallee, int tickCount, int pendingType)
        {
            return 2;
        }
    }

    public static class NativeWindow
    {
        [DllImport("user32.dll")]
        public static extern bool ShowWindow(IntPtr windowHandle, int command);
    }
}
'@
}

function Set-TextInRegion {
    param(
        $Slide,
        [double]$MinTop,
        [double]$MaxTop,
        [double]$MinLeft,
        [double]$MaxLeft,
        [string]$Text
    )
    $lastComError = ''
    for ($attempt = 1; $attempt -le 3; $attempt++) {
        for ($index = 1; $index -le $Slide.Shapes.Count; $index++) {
            $shape = $Slide.Shapes.Item($index)
            try {
                if ($shape.HasTextFrame -ne -1) { continue }
                if ($shape.Top -lt $MinTop -or $shape.Top -ge $MaxTop) { continue }
                if ($shape.Left -lt $MinLeft -or $shape.Left -ge $MaxLeft) { continue }
                $shape.TextFrame.TextRange.Text = $Text
                return $shape
            }
            catch {
                $lastComError = $_.Exception.Message
                continue
            }
        }
        if ($attempt -lt 3) {
            Start-Sleep -Milliseconds 300
        }
    }
    throw "Could not find an inherited text box in region top=[$MinTop,$MaxTop), left=[$MinLeft,$MaxLeft). Last COM error: $lastComError"
}

function Set-CellText {
    param($Cell, [string]$Text, [double]$FontSize)
    $shape = $Cell.Shape
    $shape.TextFrame.TextRange.Text = $Text
    $shape.TextFrame.VerticalAnchor = 3
    $shape.TextFrame.MarginLeft = 3.75
    $shape.TextFrame.MarginRight = 3.75
    $shape.TextFrame.MarginTop = 1.5
    $shape.TextFrame.MarginBottom = 1.5
    $range = $shape.TextFrame.TextRange
    $range.ParagraphFormat.Alignment = 2
    $range.Font.Name = 'Microsoft YaHei'
    try { $range.Font.NameFarEast = '微软雅黑' } catch {}
    $range.Font.Size = $FontSize
    $range.Font.Color.RGB = 0
    $shape.Fill.Visible = -1
    $shape.Fill.Solid()
    $shape.Fill.ForeColor.RGB = 16777215
    for ($borderIndex = 1; $borderIndex -le 4; $borderIndex++) {
        $border = $Cell.Borders.Item($borderIndex)
        $border.Visible = -1
        $border.ForeColor.RGB = 0
        $border.Weight = 0.75
    }
}

function Result-Values {
    param($Entry)
    if ($null -eq $Entry) { return @('', '', '') }
    return @(
        [string]$Entry.odb_name,
        [string]$Entry.cracking_limit_force,
        [string]$Entry.stiffness
    )
}

function Replace-SummaryTable {
    param($Slide, $Groups, [bool]$AllUntagged)

    $tableShape = $null
    for ($index = 1; $index -le $Slide.Shapes.Count; $index++) {
        $shape = $Slide.Shapes.Item($index)
        try {
            if ($shape.HasTable -eq -1) {
                $tableShape = $shape
                break
            }
        }
        catch {}
    }
    if ($null -eq $tableShape) { throw 'The summary table was not found on template slide 2.' }

    $sourceLeft = [double]$tableShape.Left
    $sourceTop = [double]$tableShape.Top
    $sourceWidth = [double]$tableShape.Width
    $sourceHeight = [double]$tableShape.Height
    $tableShape.Delete()

    $frontRows = New-Object System.Collections.ArrayList
    $reverseRows = New-Object System.Collections.ArrayList
    foreach ($group in @($Groups)) {
        [void]$frontRows.Add($group.front)
        if (-not $AllUntagged) { [void]$reverseRows.Add($group.reverse) }
    }
    if ($frontRows.Count -eq 0) { [void]$frontRows.Add($null) }
    if ($AllUntagged -or $reverseRows.Count -eq 0) {
        $reverseRows.Clear()
        [void]$reverseRows.Add($null)
    }

    $rowCount = 1 + $frontRows.Count + $reverseRows.Count
    $tableHeight = [Math]::Min(195.0, $rowCount * 30.0)
    $tableTop = if ($rowCount -le 5) {
        $sourceTop + (($sourceHeight - $tableHeight) / 2.0)
    } else {
        $sourceTop
    }
    $newShape = $Slide.Shapes.AddTable(
        $rowCount,
        4,
        [single]$sourceLeft,
        [single]$tableTop,
        [single]$sourceWidth,
        [single]$tableHeight
    )
    $table = $newShape.Table
    for ($column = 1; $column -le 4; $column++) {
        $table.Columns.Item($column).Width = $sourceWidth / 4.0
    }
    for ($row = 1; $row -le $rowCount; $row++) {
        $table.Rows.Item($row).Height = $tableHeight / $rowCount
    }

    $headers = @('方向', '中框材料', '开裂极限力 N', '刚度 N/mm')
    for ($column = 1; $column -le 4; $column++) {
        Set-CellText $table.Cell(1, $column) $headers[$column - 1] 14
    }

    $frontStart = 2
    for ($index = 0; $index -lt $frontRows.Count; $index++) {
        $row = $frontStart + $index
        $values = Result-Values $frontRows[$index]
        Set-CellText $table.Cell($row, 1) '' 14
        Set-CellText $table.Cell($row, 2) $values[0] 12
        Set-CellText $table.Cell($row, 3) $values[1] 12
        Set-CellText $table.Cell($row, 4) $values[2] 12
    }

    $reverseStart = $frontStart + $frontRows.Count
    for ($index = 0; $index -lt $reverseRows.Count; $index++) {
        $row = $reverseStart + $index
        $values = Result-Values $reverseRows[$index]
        Set-CellText $table.Cell($row, 1) '' 14
        Set-CellText $table.Cell($row, 2) $values[0] 12
        Set-CellText $table.Cell($row, 3) $values[1] 12
        Set-CellText $table.Cell($row, 4) $values[2] 12
    }

    if ($frontRows.Count -gt 1) {
        $table.Cell($frontStart, 1).Merge($table.Cell($frontStart + $frontRows.Count - 1, 1))
    }
    Set-CellText $table.Cell($frontStart, 1) '正面' 14
    if ($reverseRows.Count -gt 1) {
        $table.Cell($reverseStart, 1).Merge($table.Cell($reverseStart + $reverseRows.Count - 1, 1))
    }
    Set-CellText $table.Cell($reverseStart, 1) '背面' 14
}

function Remove-SampleMedia {
    param($Slide)
    for ($index = $Slide.Shapes.Count; $index -ge 1; $index--) {
        $shape = $Slide.Shapes.Item($index)
        if (($shape.Type -eq 13 -or $shape.Type -eq 16) -and $shape.Top -gt 100) {
            $shape.Delete()
        }
    }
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

function Add-Animation {
    param($Slide, $Entry, $Frame, [string]$Name)
    if ($null -eq $Entry) { return }
    $sourceAnimationPath = [string]$Entry.animation_file
    if ([string]::IsNullOrWhiteSpace($sourceAnimationPath)) { return }
    $sourceAnimationPath = [System.IO.Path]::GetFullPath($sourceAnimationPath)
    if (-not (Test-Path -LiteralPath $sourceAnimationPath -PathType Leaf)) {
        throw "Animation file does not exist: $sourceAnimationPath"
    }
    $animationPath = Copy-MediaToTemp $sourceAnimationPath

    $media = $null
    $primaryError = ''
    if ([System.IO.Path]::GetExtension($animationPath).ToLowerInvariant() -eq '.gif') {
        $gifInfo = Get-Item -LiteralPath $sourceAnimationPath
        Write-Output ("PPT stage: inserting animated GIF ({0} bytes) {1} via {2}" -f $gifInfo.Length, $sourceAnimationPath, $animationPath)
        $lastGifError = $null
        for ($attempt = 1; $attempt -le 4; $attempt++) {
            try {
                $media = $Slide.Shapes.AddPicture(
                    $animationPath,
                    0,
                    -1,
                    [single]$Frame.Left,
                    [single]$Frame.Top,
                    [single]$Frame.Width,
                    [single]$Frame.Height
                )
                if ($null -eq $media) {
                    throw 'PowerPoint returned a null picture shape.'
                }
                break
            }
            catch {
                $lastGifError = $_
                Write-Output ("PPT GIF warning: AddPicture attempt {0}/4 failed: {1}" -f $attempt, $_.Exception.Message)
                if ($attempt -lt 4) {
                    Start-Sleep -Milliseconds 1000
                }
            }
        }
        if ($null -eq $media) {
            $hresult = if ($null -ne $lastGifError.Exception) {
                '0x{0:X8}' -f ($lastGifError.Exception.HResult -band 0xffffffffL)
            } else {
                'unknown'
            }
            throw ("PowerPoint could not insert animated GIF '{0}'. HRESULT={1}; error={2}; at={3}" -f $sourceAnimationPath, $hresult, $lastGifError.Exception.Message, $lastGifError.InvocationInfo.PositionMessage)
        }
        Write-Output ('PPT stage: animated GIF inserted successfully: ' + $Name)
    }
    else {
        try {
            $media = $Slide.Shapes.AddMediaObject2(
                $animationPath,
                0,
                -1,
                [single]$Frame.Left,
                [single]$Frame.Top,
                [single]$Frame.Width,
                [single]$Frame.Height
            )
        }
        catch {
            $primaryError = $_.Exception.Message
            Write-Host ('PPT media warning: AddMediaObject2 failed: ' + $primaryError)
            try {
                $media = $Slide.Shapes.AddMediaObject(
                    $animationPath,
                    [single]$Frame.Left,
                    [single]$Frame.Top,
                    [single]$Frame.Width,
                    [single]$Frame.Height
                )
            }
            catch {
                $secondaryError = $_.Exception.Message
                $fallbackPath = [string]$Entry.animation_fallback_file
                if (-not [string]::IsNullOrWhiteSpace($fallbackPath)) {
                    $fallbackPath = [System.IO.Path]::GetFullPath($fallbackPath)
                }
                if (-not [string]::IsNullOrWhiteSpace($fallbackPath) -and
                    (Test-Path -LiteralPath $fallbackPath -PathType Leaf) -and
                    [System.IO.Path]::GetExtension($fallbackPath).ToLowerInvariant() -eq '.gif') {
                    $localFallbackPath = Copy-MediaToTemp $fallbackPath
                    Write-Output ('PPT fallback: inserting GIF ' + $fallbackPath + ' via ' + $localFallbackPath)
                    try {
                        if ($null -ne $script:mediaWindow) {
                            Write-Output 'PPT fallback: closing legacy media window before GIF insertion'
                            try { $script:mediaWindow.Close() } catch {
                                Write-Output ('PPT fallback window warning: ' + $_.Exception.Message)
                            }
                            try {
                                [void][System.Runtime.InteropServices.Marshal]::FinalReleaseComObject($script:mediaWindow)
                            }
                            catch {}
                            $script:mediaWindow = $null
                            Start-Sleep -Milliseconds 500
                        }
                        $media = $Slide.Shapes.AddPicture(
                            $localFallbackPath,
                            0,
                            -1,
                            [single]$Frame.Left,
                            [single]$Frame.Top,
                            [single]$Frame.Width,
                            [single]$Frame.Height
                        )
                        if ($null -eq $media) {
                            throw 'PowerPoint returned a null fallback picture shape.'
                        }
                        Write-Output ('PPT fallback: GIF inserted successfully: ' + $Name)
                    }
                    catch {
                        throw ("PowerPoint could not insert animation '{0}' or GIF fallback '{1}'. AddMediaObject2: {2}; AddMediaObject: {3}; AddPicture: {4}" -f $sourceAnimationPath, $fallbackPath, $primaryError, $secondaryError, $_.Exception.Message)
                    }
                }
                else {
                    throw ("PowerPoint could not insert animation '{0}'. AddMediaObject2: {1}; AddMediaObject: {2}" -f $sourceAnimationPath, $primaryError, $secondaryError)
                }
            }
        }
    }
    try {
        $media.Name = $Name
    }
    catch {
        # The shape name is cosmetic. Some Office builds reject this property
        # immediately after importing a GIF even though the picture is valid.
        Write-Output ('PPT GIF naming warning: ' + $_.Exception.Message)
    }
    try {
        $media.AnimationSettings.PlaySettings.PlayOnEntry = -1
        $media.AnimationSettings.PlaySettings.PauseAnimation = 0
        $media.AnimationSettings.PlaySettings.RewindMovie = -1
    }
    catch {}
}

function Open-PresentationWithRetry {
    param(
        $PowerPoint,
        [string]$Path,
        [int]$MaxAttempts = 6,
        [int]$DelayMilliseconds = 1500
    )

    $lastErrorMessage = 'PowerPoint returned no presentation object.'
    for ($attempt = 1; $attempt -le $MaxAttempts; $attempt++) {
        Write-Host ("PPT stage: opening working template (attempt {0}/{1}) {2}" -f $attempt, $MaxAttempts, $Path)
        try {
            $candidate = $PowerPoint.Presentations.Open($Path, 0, 0, 0)
            if ($null -eq $candidate) {
                throw 'PowerPoint returned a null presentation object.'
            }
            return $candidate
        }
        catch {
            $lastErrorMessage = $_.Exception.Message
            Write-Host ("PPT open warning: attempt {0}/{1} failed: {2}" -f $attempt, $MaxAttempts, $lastErrorMessage)
            if ($attempt -lt $MaxAttempts) {
                Start-Sleep -Milliseconds $DelayMilliseconds
            }
        }
    }

    throw ("PowerPoint could not open the working template after {0} attempts. Last error: {1}" -f $MaxAttempts, $lastErrorMessage)
}

$powerPoint = $null
$presentation = $null
$mediaWindow = $null
$ownedPowerPointProcessId = 0
$powerPointPidsBefore = @()
$messageFilterRegistered = $false
$workingTemplate = $null
$mediaTempDirectory = $null
try {
    $outputDirectory = Split-Path -Parent $outputPath
    if (-not (Test-Path -LiteralPath $outputDirectory -PathType Container)) {
        New-Item -ItemType Directory -Path $outputDirectory -Force | Out-Null
    }
    if (Test-Path -LiteralPath $outputPath -PathType Leaf) {
        [System.IO.File]::Delete($outputPath)
    }

    # Open a byte-for-byte local working copy with an ASCII filename. This
    # avoids source locks, Mark-of-the-Web/Protected View, and Office path
    # issues while preserving the user template unchanged.
    $workingTemplate = Join-Path $outputDirectory '_ppt_template_working.pptx'
    if (Test-Path -LiteralPath $workingTemplate -PathType Leaf) {
        [System.IO.File]::Delete($workingTemplate)
    }
    [System.IO.File]::Copy($templatePath, $workingTemplate, $true)
    $mediaTempDirectory = Join-Path ([System.IO.Path]::GetTempPath()) ('abaqus_ppt_media_' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $mediaTempDirectory -Force | Out-Null
    Write-Output ('PPT stage: using temporary media directory ' + $mediaTempDirectory)

    [OfflinePpt.OfficeMessageFilter]::Register()
    $messageFilterRegistered = $true
    Write-Output 'PPT stage: starting Microsoft PowerPoint in background'
    Assert-NoPowerPointSession
    $powerPoint = New-Object -ComObject PowerPoint.Application
    $ownedPowerPointProcessId = Register-OwnedPowerPoint $powerPoint $config
    try { $powerPoint.DisplayAlerts = 1 } catch {}
    $presentation = Open-PresentationWithRetry $powerPoint $workingTemplate
    if ($null -eq $presentation) {
        throw 'PowerPoint returned a null presentation object after the open retry loop.'
    }
    if ($presentation.Slides.Count -lt 4) {
        throw 'The PPT template must contain at least four slides.'
    }

    Write-Output 'PPT stage: duplicating and filling slides'
    for ($index = 1; $index -lt $config.groups.Count; $index++) {
        [void]$presentation.Slides.Item(3).Duplicate()
    }

    $slide1 = $presentation.Slides.Item(1)
    [void](Set-TextInRegion $slide1 290 380 500 950 ("仿真部 " + [string]$config.report_date))

    $slide2 = $presentation.Slides.Item(2)
    [void](Set-TextInRegion $slide2 0 60 0 500 '三杆弯仿真结果')
    $summaryGroups = $config.groups
    if ($null -ne $config.PSObject.Properties['summary_groups']) {
        $summaryGroups = $config.summary_groups
    }
    Replace-SummaryTable $slide2 $summaryGroups ([bool]$config.all_untagged)

    $frontFrame = @{ Left = 88.66; Top = 193.80; Width = 376.70; Height = 157.25 }
    $reverseFrame = @{ Left = 529.48; Top = 200.98; Width = 386.10; Height = 138.05 }
    for ($index = 0; $index -lt $config.groups.Count; $index++) {
        $slide = $presentation.Slides.Item($index + 3)
        $group = $config.groups[$index]
        Remove-SampleMedia $slide
        [void](Set-TextInRegion $slide 0 60 0 500 '动图')
        [void](Set-TextInRegion $slide 60 160 0 500 ([string]$group.base_name))
        [void](Set-TextInRegion $slide 300 430 0 480 $(if ($null -ne $group.front) { '正面' } else { '' }))
        [void](Set-TextInRegion $slide 300 430 480 960 $(if ($null -ne $group.reverse) { '背面' } else { '' }))
    }

    Write-Output 'PPT stage: keeping presentation windowless; AVI insertion is attempted before GIF fallback'

    Write-Output 'PPT stage: inserting animations'
    for ($index = 0; $index -lt $config.groups.Count; $index++) {
        $slide = $presentation.Slides.Item($index + 3)
        $group = $config.groups[$index]
        Add-Animation $slide $group.front $frontFrame (([string]$group.base_name) + '-FRONT')
        Add-Animation $slide $group.reverse $reverseFrame (([string]$group.base_name) + '-REVERSE')
    }

    Write-Output 'PPT stage: saving report'
    $presentation.SaveAs($outputPath, 24)
    Write-Output 'PPT stage: report saved'
}
finally {
    if ($null -ne $presentation) {
        try { $presentation.Close() } catch { Write-Output ('PPT cleanup warning: ' + $_.Exception.Message) }
        try { [void][System.Runtime.InteropServices.Marshal]::FinalReleaseComObject($presentation) } catch {}
    }
    if ($null -ne $mediaWindow) {
        try { [void][System.Runtime.InteropServices.Marshal]::FinalReleaseComObject($mediaWindow) } catch {}
    }
    if ($null -ne $powerPoint) {
        try { if ($script:OwnedPptId -gt 0) { $powerPoint.Quit() } } catch { Write-Output ('PPT cleanup warning: ' + $_.Exception.Message) }
        try { [void][System.Runtime.InteropServices.Marshal]::FinalReleaseComObject($powerPoint) } catch {}
    }
    if ($messageFilterRegistered) {
        [OfflinePpt.OfficeMessageFilter]::Revoke()
    }
    if ($null -ne $workingTemplate -and (Test-Path -LiteralPath $workingTemplate -PathType Leaf)) {
        try { [System.IO.File]::Delete($workingTemplate) } catch {}
    }
    if ($null -ne $mediaTempDirectory -and (Test-Path -LiteralPath $mediaTempDirectory -PathType Container)) {
        try { Remove-Item -LiteralPath $mediaTempDirectory -Recurse -Force -ErrorAction SilentlyContinue } catch {}
    }
    [GC]::Collect()
    [GC]::WaitForPendingFinalizers()
    Stop-OwnedPowerPoint
}

Write-Output $outputPath
