# SPDX-License-Identifier: AGPL-3.0-only
# Native stderr regression checks. No Docker daemon or project credentials are used.
$ErrorActionPreference = 'Stop'
$source = Join-Path $PSScriptRoot 'devctl.ps1'
$tokens = $null; $parseErrors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile($source, [ref]$tokens, [ref]$parseErrors)
if ($parseErrors.Count) { throw 'devctl.ps1 has parse errors.' }
$names = @('Get-ServiceAddress', 'Show-Urls', 'Start-Frontend', 'Start-Stack', 'Test-BackendConfiguration', 'DC')
foreach ($node in $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] }, $true)) {
    if ($node.Name -in $names) { Invoke-Expression $node.Extent.Text }
}
$ComposeArgs = @('compose'); $Infra = @('db'); $Services = @('api')
$script:SkipLocalAdmin = $true; $script:Mode = 'absent'; $script:PortCalls = 0
$env:CXTRA_NO_BROWSER = '1'
function Show-Diagnostics {}
function docker {
    if ('port' -in $args) {
        $script:PortCalls++
        if ('frontend-builtin' -eq $args[-2] -and $script:Mode -eq 'absent') {
            # Emit actual native stderr, not a mocked PowerShell Write-Error.
            if ($env:OS -eq 'Windows_NT') {
                & $env:ComSpec /d /c 'echo service frontend-builtin is not running 1>&2 & exit /b 1'
            } else { & /bin/sh -c 'echo "service frontend-builtin is not running" >&2; exit 1' }
            $global:LASTEXITCODE = 1
            return
        }
        $global:LASTEXITCODE = 0
        if ($script:Mode -eq 'bad-port') { 'unexpected output' } else { '127.0.0.1:49171' }
        return
    }
    if ('up' -in $args -and $script:Mode -eq 'up-fails') {
        $global:LASTEXITCODE = 17
    } else { $global:LASTEXITCODE = 0 }
}

# Reproduce the first Start-Stack during bootstrap, when frontend has not started.
Start-Stack
if ($ErrorActionPreference -ne 'Stop') { throw 'The port probe changed the caller error preference.' }
if (Get-ServiceAddress 'frontend-builtin' 8080) { throw 'A stopped frontend was reported as running.' }
$script:Mode = 'running'
if ((Get-ServiceAddress 'frontend-builtin' 8080) -ne '127.0.0.1:49171') { throw 'The running frontend URL was lost.' }
Start-Frontend
# The bootstrap uses quiet startup helpers and one final summary.
$quietOutput = @(Start-Frontend -Quiet 6>&1)
if (@($quietOutput | Where-Object { ([string]$_).StartsWith('frontend-builtin:') }).Count) { throw 'Quiet frontend startup duplicated its URL.' }
$summary = @(Show-Urls 6>&1)
if (@($summary | Where-Object { ([string]$_) -eq 'frontend-builtin: http://127.0.0.1:49171/' }).Count -ne 1) { throw 'Frontend summary URL is missing or duplicated.' }
if (@($summary | Where-Object { ([string]$_) -eq 'saleor-dashboard: http://127.0.0.1:49171/dashboard/' }).Count -ne 1) { throw 'Dashboard summary URL is wrong.' }
$script:Mode = 'bad-port'
if (Get-ServiceAddress 'frontend-builtin' 8080) { throw 'Invalid port output was accepted.' }
$failed = $false
try { Start-Frontend } catch { $failed = $true }
if (-not $failed) { throw 'Frontend startup with no usable URL must fail.' }
$script:Mode = 'up-fails'; $before = $script:PortCalls; $failed = $false
try { Start-Frontend } catch { $failed = $true }
if (-not $failed -or $script:PortCalls -ne $before) { throw 'A real startup failure was masked.' }
Write-Host 'PASS: absent/running frontend, native stderr, caller preferences and startup failures.'
