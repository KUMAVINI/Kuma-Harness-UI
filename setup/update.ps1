# Started by the app when it closes for an update. Installs this version over the old one
# and starts the app again. When that fails, the code from before is put back.
param(
    [Parameter(Mandatory = $true)][string]$Destination,
    [int]$After,  # The app's process id: wait until it is gone.
    [string]$Language = 'en',
    [switch]$Silent  # No window.
)
$ErrorActionPreference = 'Stop'
$text = switch ($Language) {
    'ko' { @{
        Title = 'kuma-harness 업데이트'; Busy = '업데이트하는 중입니다. 끝나면 앱이 다시 켜집니다.'
        Failed = '업데이트하지 못해 이전 버전으로 되돌렸습니다. 대화와 설정은 그대로입니다.'; More = '자세한 내용: {0}'
    } }
    'zh' { @{
        Title = '更新 kuma-harness'; Busy = '正在更新，完成后应用会重新打开。'
        Failed = '更新失败，已恢复到之前的版本。对话和设置保持不变。'; More = '详细信息：{0}'
    } }
    default { @{
        Title = 'Updating kuma-harness'; Busy = 'Updating. The app opens again when this is done.'
        Failed = 'The update failed, so the previous version was put back. Your chats and settings are unchanged.'; More = 'Details: {0}'
    } }
}
$app = Join-Path $Destination 'Harness'
$cache = Join-Path $Destination 'cache'
$log = Join-Path $cache 'update.log'
$before = Join-Path $cache 'before-update'

function Start-Install {
    if (Test-Path -LiteralPath $before) { Remove-Item -LiteralPath $before -Recurse -Force }
    New-Item -ItemType Directory -Path $before | Out-Null
    Copy-Item -LiteralPath (Join-Path $app 'studio.py'), (Join-Path $app 'src') -Destination $before -Recurse
    # A folder that ends in \ would escape the quote after it.
    $command = '-NoProfile -ExecutionPolicy Bypass -File "{0}" -Destination "{1}" -NoShortcut -Update' -f
        (Join-Path $PSScriptRoot 'install.ps1'), ($Destination -replace '\\$', '\\')
    $run = Start-Process (Join-Path $PSHOME 'powershell.exe') $command -NoNewWindow -PassThru `
        -RedirectStandardOutput $log -RedirectStandardError ($log + '.err')
    $null = $run.Handle  # Without this the exit code is lost.
    return $run
}

function Get-LastLine([string]$Path) {
    try {
        $file = [IO.File]::Open($Path, 'Open', 'Read', 'ReadWrite')
        try { $all = (New-Object IO.StreamReader($file)).ReadToEnd() } finally { $file.Close() }
        return @($all -split '\r?\n' | Where-Object { $_.Trim() })[-1]
    } catch { return '' }
}

$ok = $false
$problem = ''
$gone = $true
try {
    if ($After) {
        Wait-Process -Id $After -Timeout 60 -ErrorAction SilentlyContinue
        $gone = -not (Get-Process -Id $After -ErrorAction SilentlyContinue)
        if (-not $gone) { throw 'kuma-harness did not close.' }
    }
    if (-not $Silent) {
        Add-Type -AssemblyName System.Windows.Forms, System.Drawing
        [Windows.Forms.Application]::EnableVisualStyles()
        $form = New-Object Windows.Forms.Form
        $form.Text = $text.Title
        $form.Font = New-Object Drawing.Font('Segoe UI', 10)
        $form.AutoScaleMode = 'Dpi'
        $form.ClientSize = New-Object Drawing.Size(460, 118)
        $form.FormBorderStyle = 'FixedDialog'
        $form.ControlBox = $false  # Closing it halfway would leave half an update.
        $form.StartPosition = 'CenterScreen'
        $label = New-Object Windows.Forms.Label
        $label.Text = $text.Busy
        $label.Location = New-Object Drawing.Point(20, 18)
        $label.Size = New-Object Drawing.Size(420, 24)
        $bar = New-Object Windows.Forms.ProgressBar
        $bar.Style = 'Marquee'
        $bar.Location = New-Object Drawing.Point(20, 50)
        $bar.Size = New-Object Drawing.Size(420, 14)
        $line = New-Object Windows.Forms.Label
        $line.ForeColor = [Drawing.Color]::DimGray
        $line.AutoEllipsis = $true
        $line.Location = New-Object Drawing.Point(20, 76)
        $line.Size = New-Object Drawing.Size(420, 24)
        $form.Controls.AddRange(@($label, $bar, $line))
        $form.Show()
        $form.Activate()
    }
    $run = Start-Install
    while (-not $run.HasExited) {
        if (-not $Silent) {
            $line.Text = Get-LastLine $log
            [Windows.Forms.Application]::DoEvents()
        }
        Start-Sleep -Milliseconds 50
    }
    $ok = $run.ExitCode -eq 0
} catch {
    $problem = $_.Exception.Message
}
if (-not $ok) {
    if ($problem) { try { Add-Content -LiteralPath ($log + '.err') -Value $problem -Encoding UTF8 } catch {} }
    if ($gone -and (Test-Path -LiteralPath (Join-Path $before 'studio.py'))) {
        Copy-Item -Path (Join-Path $before '*') -Destination $app -Recurse -Force
    }
    if (-not $Silent) {
        if ($form) { $form.Hide() }
        Add-Type -AssemblyName System.Windows.Forms
        $words = $text.Failed + "`n`n" + ($text.More -f ($log + '.err'))
        [void][Windows.Forms.MessageBox]::Show($words, $text.Title, 'OK', 'Warning')
    }
}
foreach ($folder in $before, (Join-Path $cache 'update')) {
    try { Remove-Item -LiteralPath $folder -Recurse -Force } catch {}
}
if ($gone) {
    Start-Process (Join-Path $Destination 'python\pythonw.exe') ('-X utf8 "' + (Join-Path $app 'studio.py') + '"') -WorkingDirectory $app
}
if (-not $ok) { exit 1 }
