@echo off
setlocal EnableExtensions DisableDelayedExpansion
rem Double-click OR run: create_venv.cmd ["PYTHON_PATH" ["DESTINATION"]]
set "PS1=%TEMP%\venv_setup_%RANDOM%_%RANDOM%.ps1"
set "MARKER="
for /f "tokens=1 delims=:" %%N in ('findstr /n /b /c:"# POWERSHELL_START" "%~f0"') do set "MARKER=%%N"
if not defined MARKER (
  echo [ERROR] Cannot read embedded PowerShell script.
  exit /b 1
)
more +%MARKER% "%~f0" > "%PS1%"
powershell.exe -NoProfile -STA -ExecutionPolicy Bypass -File "%PS1%" %*
set "CODE=%ERRORLEVEL%"
del /q "%PS1%" >nul 2>&1
if "%~1"=="" (
  echo.
  pause
)
exit /b %CODE%
# POWERSHELL_START
$ErrorActionPreference = 'Stop'
$script:cancelled = $false
$script:partialVenv = $null
$script:creationStarted = $false
$script:venvWasAbsent = $false
$script:venvVerified = $false

function Show([string]$text, [string]$color = 'Gray') {
    Write-Host $text -ForegroundColor $color
}
function Fail([string]$message) { throw [System.Exception]::new($message) }
function Normalize([string]$value) {
    $value = $value.Trim().Trim('"')
    return [Environment]::ExpandEnvironmentVariables($value)
}
function Check-Quit([string]$value) {
    if ($value.Trim() -match '^(?i:q|quit|exit)$') { throw [OperationCanceledException]::new('User requested to quit.') }
}
function Ask([string]$prompt, [string]$default = '', [switch]$NoPasteHint) {
    # Native WinForms textbox: Ctrl+V/paste is handled by Windows, not the terminal.
    Add-Type -AssemblyName System.Windows.Forms
    Add-Type -AssemblyName System.Drawing
    $form = New-Object System.Windows.Forms.Form
    $form.Text = 'Python .venv Setup - Input'
    $form.StartPosition = 'CenterScreen'
    $form.Size = New-Object System.Drawing.Size(690,205)
    $form.MinimumSize = New-Object System.Drawing.Size(540,205)
    $form.FormBorderStyle = 'Sizable'
    $form.MaximizeBox = $false
    $form.TopMost = $true
    $label = New-Object System.Windows.Forms.Label
    $label.Text = if ($NoPasteHint) { $prompt } else { $prompt + ' (Ctrl+V to paste; Cancel/Esc to quit)' }
    $label.Location = New-Object System.Drawing.Point(16,16)
    $label.Size = New-Object System.Drawing.Size(645,24)
    $label.Anchor = 'Top,Left,Right'
    $form.Controls.Add($label)
    $inputBox = New-Object System.Windows.Forms.TextBox
    $inputBox.Location = New-Object System.Drawing.Point(16,48)
    $inputBox.Size = New-Object System.Drawing.Size(645,26)
    $inputBox.Anchor = 'Top,Left,Right'
    $inputBox.Text = $default
    $form.Controls.Add($inputBox)
    $ok = New-Object System.Windows.Forms.Button
    $ok.Text = 'OK'
    $ok.Location = New-Object System.Drawing.Point(486,92)
    $ok.Size = New-Object System.Drawing.Size(80,30)
    $ok.Anchor = 'Top,Right'
    $ok.DialogResult = [System.Windows.Forms.DialogResult]::OK
    $form.Controls.Add($ok)
    $cancel = New-Object System.Windows.Forms.Button
    $cancel.Text = 'Cancel / Esc'
    $cancel.Location = New-Object System.Drawing.Point(574,92)
    $cancel.Size = New-Object System.Drawing.Size(88,30)
    $cancel.Anchor = 'Top,Right'
    $cancel.DialogResult = [System.Windows.Forms.DialogResult]::Cancel
    $form.Controls.Add($cancel)
    $form.AcceptButton = $ok
    $form.CancelButton = $cancel
    try {
        $form.Add_Shown({ $inputBox.Focus(); $inputBox.SelectAll() })
        $result = $form.ShowDialog()
        if ($result -ne [System.Windows.Forms.DialogResult]::OK) {
            throw [OperationCanceledException]::new('Cancelled at input dialog.')
        }
        $value = $inputBox.Text
        Check-Quit $value
        return $value
    } finally { $form.Dispose() }
}
function Confirm-ReplaceVenv([string]$venv) {
    Add-Type -AssemblyName System.Windows.Forms
    $message = "An existing .venv was found:`r`n`r`n$venv`r`n`r`n" +
        "YES: Permanently delete this .venv, then create a new one.`r`n" +
        "NO: Keep the existing .venv and stop.`r`n`r`n" +
        "Installed packages and custom files inside .venv will be lost. Other project files are not deleted."
    $answer = [System.Windows.Forms.MessageBox]::Show(
        $message, 'Existing .venv - Delete and recreate?',
        [System.Windows.Forms.MessageBoxButtons]::YesNo,
        [System.Windows.Forms.MessageBoxIcon]::Warning,
        [System.Windows.Forms.MessageBoxDefaultButton]::Button2)
    if ($answer -ne [System.Windows.Forms.DialogResult]::Yes) { return $false }
    while ($true) {
        try {
            $confirmation = Ask 'Type DELETE exactly to confirm permanent removal of .venv:' '' -NoPasteHint
        } catch [OperationCanceledException] {
            Show '  Confirmation cancelled. The existing .venv has NOT been deleted.' 'Yellow'
            return $false
        }
        if ($confirmation -ceq 'DELETE') { return $true }
        Show '  [INVALID CONFIRMATION] You must type DELETE exactly (uppercase, no extra spaces).' 'Yellow'
        Show '  The existing .venv has NOT been deleted. Please try again or press Cancel / Esc.' 'Yellow'
        [void][System.Windows.Forms.MessageBox]::Show(
            "Invalid confirmation. Enter DELETE exactly (all uppercase, with no spaces).`r`n`r`n" +
            'Nothing has been deleted. Choose OK to try again, or Cancel / Esc in the next window to keep the existing .venv.',
            'Confirmation does not match',
            [System.Windows.Forms.MessageBoxButtons]::OK,
            [System.Windows.Forms.MessageBoxIcon]::Warning)
    }
}
function Find-Python([string]$source) {
    $source = Normalize $source
    if (-not (Test-Path -LiteralPath $source)) { Fail "Python input path does not exist: $source" }
    $item = Get-Item -LiteralPath $source
    if (-not $item.PSIsContainer) {
        if ($item.Name -ieq 'python.exe') { return $item.FullName }
        Show '  Input is a file, searching for python.exe next to it or below its parent folder.' 'Yellow'
        $item = Get-Item -LiteralPath $item.DirectoryName
    }
    $direct = Join-Path $item.FullName 'python.exe'
    if (Test-Path -LiteralPath $direct -PathType Leaf) { return $direct }
    Show '  Scanning subdirectories (Ctrl+C to interrupt scanning)...' 'DarkCyan'
    $found = @(Get-ChildItem -LiteralPath $item.FullName -Filter python.exe -File -Recurse -ErrorAction SilentlyContinue |
        Where-Object { $_.FullName -notmatch '[\\/](\.venv|venv|WindowsApps)[\\/]' } |
        Sort-Object FullName)
    if (-not $found.Count) { Fail "No python.exe found in: $($item.FullName)" }
    if ($found.Count -eq 1) { return $found[0].FullName }
    Show "  Found $($found.Count) Python executables:" 'Yellow'
    for ($i=0; $i -lt $found.Count; $i++) { Show "    $($i + 1). $($found[$i].FullName)" }
    while ($true) {
        $selection = Ask '  Choose number' '1'
        $index = 0
        if ([int]::TryParse($selection,[ref]$index) -and $index -ge 1 -and $index -le $found.Count) { return $found[$index-1].FullName }
        Show '  Invalid selection; enter a listed number, or q / quit / exit.' 'Yellow'
    }
}
function Test-VenvHealthy([string]$path) {
    # Do not treat a completed virtual environment as an incomplete one.
    if (-not (Test-Path -LiteralPath (Join-Path $path 'pyvenv.cfg') -PathType Leaf)) { return $false }
    $exe = Join-Path $path 'Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { return $false }
    try {
        $output = & $exe -c 'import sys; print(int(sys.prefix != sys.base_prefix))' 2>&1
        return ($LASTEXITCODE -eq 0 -and (($output | Out-String).Trim() -eq '1'))
    } catch { return $false }
}
function Create-Venv([string]$python, [string]$venv) {
    # .NET Process exposes a reliable integer ExitCode after WaitForExit().
    # Inheriting console output also avoids temporary log files and empty exit codes.
    $startInfo = New-Object System.Diagnostics.ProcessStartInfo
    $startInfo.FileName = $python
    $startInfo.Arguments = '-m venv "' + $venv + '"'
    $startInfo.UseShellExecute = $false
    $startInfo.CreateNoWindow = $true
    $proc = New-Object System.Diagnostics.Process
    $proc.StartInfo = $startInfo
    try {
        if (-not $proc.Start()) { Fail 'Windows could not start Python.' }
        Show '  Working... Press Esc in this terminal to cancel.' 'Cyan'
        $last = [DateTime]::UtcNow
        while (-not $proc.WaitForExit(150)) {
            try {
                if ([Console]::KeyAvailable) {
                    $key = [Console]::ReadKey($true)
                    if ($key.Key -eq [ConsoleKey]::Escape) {
                        Show "`n  Cancellation requested. Stopping Python and subprocesses..." 'Yellow'
                        & taskkill.exe /PID $proc.Id /T /F *> $null
                        $script:cancelled = $true
                        throw [OperationCanceledException]::new('You cancelled virtual environment creation.')
                    }
                }
            } catch [InvalidOperationException] {
                # Some IDE terminals do not expose direct key-reading.
            }
            if (([DateTime]::UtcNow - $last).TotalSeconds -ge 2) {
                Write-Host -NoNewline '.'
                $last = [DateTime]::UtcNow
            }
        }
        $proc.WaitForExit()
        Write-Host ''
        $code = [int]$proc.ExitCode
        Show "  Python process finished (exit code: $code)." 'DarkGray'
        if ($code -ne 0) {
            Fail "Python reported an error while creating .venv (exit code $code)."
        }
    } finally {
        if ($proc) { $proc.Dispose() }
    }
}

$exitCode = 1
try {
    try { $Host.UI.RawUI.WindowTitle = 'Python .venv Setup (q at prompts, Esc during creation)' } catch {}
    Show '==================================================' 'Cyan'
    Show '         PYTHON VIRTUAL ENVIRONMENT SETUP' 'Cyan'
    Show '==================================================' 'Cyan'
    Show 'WHAT WILL HAPPEN:' 'White'
    Show '  1. Select a Python executable or a folder to search.'
    Show '  2. Verify that Python works.'
    Show '  3. Create the destination folder if missing; ask before replacing an old .venv.'
    Show '  4. Create the new environment at DESTINATION\.venv.'
    Show '  5. Verify the new environment and show activation commands.'
    Show ''
    Show 'SAFETY:' 'White'
    Show '  - If .venv already exists, you choose KEEP or DELETE + RECREATE.'
    Show '  - Deleting an old .venv permanently removes its installed packages.'
    Show '  - Deletion requires Yes, then typing DELETE exactly; incorrect input can be retried.'
    Show '  - Other project files are not modified or deleted.'
    Show '  - If NEW environment creation fails or is cancelled, you can choose'
    Show '    whether to remove the incomplete .venv from THIS run.'
    Show '  - A newly created, working .venv will not be offered for cleanup.'
    Show ''
    Show 'HOW TO USE:' 'White'
    Show '  - Paste paths into the Windows input dialogs (Ctrl+V).'
    Show '  - Press Esc/Cancel in a dialog to cancel that operation safely.'
    Show '  - q / quit / exit + OK also quits during input.'
    Show '  - During creation, focus terminal and press Esc to cancel.'
    Show '  - Ctrl+C interrupts the script; cleanup prompt is not guaranteed.'
    Show '  - To replace an existing .venv, its terminal/IDE processes must be closed.'
    Show ''
    $source = if ($args.Count -ge 1) { $args[0] } else { Ask 'Python path (exe or folder)' }
    Check-Quit $source
    $source = Normalize $source
    if (-not $source) { Fail 'Python path is empty.' }
    $dest = if ($args.Count -ge 2) { $args[1] } elseif ($args.Count -eq 1) { (Get-Location).Path } else { Ask 'Destination project directory' }
    Check-Quit $dest
    $dest = Normalize $dest
    if (-not $dest) { Fail 'Destination is empty.' }
    Show "`n[1/5] Find Python interpreter" 'Cyan'
    $python = Find-Python $source
    Show "  Selected Python: $python" 'Green'
    Show '[2/5] Check Python version and execution' 'Cyan'
    $version = & $python --version 2>&1
    if ($LASTEXITCODE -ne 0) { Fail "Cannot run $python : $($version | Out-String)" }
    Show "  $($version | Out-String)" 'Green'
    Show '[3/5] Prepare destination folder' 'Cyan'
    $dest = [IO.Path]::GetFullPath($dest)
    if (Test-Path -LiteralPath $dest -PathType Leaf) { Fail "Destination is a file: $dest" }
    $venv = Join-Path $dest '.venv'
    # Check both regular paths and hidden/system entries; do not follow junctions.
    $existing = Get-Item -LiteralPath $venv -Force -ErrorAction SilentlyContinue
    if ($null -ne $existing) {
        Show "  Existing virtual environment found: $venv" 'Yellow'
        if (-not $existing.PSIsContainer) { Fail "The .venv path is a file, not a directory: $venv. Rename/remove it manually." }
        if (($existing.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
            Fail "The existing .venv is a symbolic link/junction. Refusing automatic deletion: $venv"
        }
        Show '  Choose NO to keep it and stop, or YES to request deletion and recreation.' 'Yellow'
        if (-not (Confirm-ReplaceVenv $venv)) {
            throw [OperationCanceledException]::new('Existing .venv was kept. No changes were made.')
        }
        # Double-check the target immediately before removal.
        $current = Get-Item -LiteralPath $venv -Force -ErrorAction Stop
        if (-not $current.PSIsContainer -or ($current.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            Fail "The .venv type changed; refusing to delete: $venv"
        }
        Show "  Removing confirmed old .venv: $venv" 'Yellow'
        Remove-Item -LiteralPath $venv -Recurse -Force -ErrorAction Stop
        if (Test-Path -LiteralPath $venv) { Fail "Deletion did not finish: $venv" }
        Show '  Old .venv deleted. Its previous packages are no longer available.' 'Green'
    }
    if (-not (Test-Path -LiteralPath $dest -PathType Container)) {
        Show "  Destination missing; creating folder: $dest" 'Yellow'
        [void](New-Item -ItemType Directory -Path $dest -Force)
    } else { Show "  Destination already exists; no folder created: $dest" 'Green' }
    $script:partialVenv = $venv
    $script:venvWasAbsent = $true
    Show '[4/5] Create virtual environment (.venv)' 'Cyan'
    Show "  `"$python`" -m venv `"$venv`""
    $script:creationStarted = $true
    Create-Venv $python $venv
    Show '[5/5] Verify new environment' 'Cyan'
    $venvPython = Join-Path $venv 'Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $venvPython -PathType Leaf)) { Fail "Missing after creation: $venvPython" }
    $result = & $venvPython --version 2>&1
    if ($LASTEXITCODE -ne 0) { Fail "Created Python cannot run: $($result | Out-String)" }
    $script:venvVerified = $true
    Show "`n[SUCCESS] Virtual environment created and verified: $venv" 'Green'
    Show "  $($result | Out-String)" 'Green'
    Show "  CMD activation: `"$venv\Scripts\activate.bat`"" 'Green'
    Show "  PowerShell activation: & `"$venv\Scripts\Activate.ps1`"" 'Green'
    $exitCode = 0
} catch [OperationCanceledException] {
    $script:cancelled = $true
    $exitCode = 130
    Show "`n[CANCELLED] $($_.Exception.Message)" 'Yellow'
} catch {
    Show "`n[ERROR] $($_.Exception.Message)" 'Red'
    Show '  Check the detailed message above. Common causes include:' 'Yellow'
    Show '  invalid paths, insufficient permissions, disk space, or Python venv support.' 'Yellow'
    $exitCode = 1
} finally {
    if ($exitCode -ne 0 -and $script:creationStarted -and $script:venvWasAbsent -and
        $script:partialVenv -and (Test-Path -LiteralPath $script:partialVenv)) {
        if ($script:venvVerified -or (Test-VenvHealthy $script:partialVenv)) {
            Show '[NOTE] Python reported an error, but .venv passed the health check.' 'Yellow'
            Show '       It will be kept. Please review any earlier Python error output.' 'Yellow'
            Show "  Verified environment (kept): $script:partialVenv" 'Green'
        } else {
        Show "[CLEANUP] This run may have left an incomplete environment: $script:partialVenv" 'Yellow'
        Show '  It did not exist before this run. No other folders will be deleted.' 'Yellow'
        $answer = 'n'
        try {
            if ([Environment]::UserInteractive -and -not [Console]::IsInputRedirected) {
                $answer = Ask 'Delete ONLY the incomplete .venv created by this run? (y/N)' 'N'
            } else {
                Show '  Non-interactive console: preserving .venv (no prompt).' 'Yellow'
            }
        } catch [OperationCanceledException] {
            Show '  Cleanup declined; preserving .venv.' 'Yellow'
        } catch {
            Show "  Cleanup prompt unavailable: $($_.Exception.Message)" 'Yellow'
        }
        if ($answer -match '^(?i:y|yes)$') {
            try {
                Remove-Item -LiteralPath $script:partialVenv -Recurse -Force -ErrorAction Stop
                Show '  [CLEANUP] Incomplete .venv deleted.' 'Green'
            } catch {
                Show "  [CLEANUP ERROR] Could not remove .venv: $($_.Exception.Message)" 'Red'
                Show '  Remove it manually if appropriate.' 'Yellow'
            }
        } else {
            Show "  [KEPT] $script:partialVenv" 'Yellow'
        }
        }
    }
    # Keep window open only on double-click without arguments, not on IDE terminals.
    # To avoid blocking terminal automation, no forced pause.
}
exit $exitCode
