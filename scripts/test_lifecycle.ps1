# SPDX-License-Identifier: AGPL-3.0-only
# Native PowerShell lifecycle contract tests. All Docker calls are stubbed.
$ErrorActionPreference = 'Stop'
$source = Join-Path $PSScriptRoot 'devctl.ps1'
$tokens = $null; $parseErrors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile($source, [ref]$tokens, [ref]$parseErrors)
if ($parseErrors.Count) { throw 'devctl.ps1 has parse errors.' }
$names = @('Run-Docker','DC','Invoke-Lifecycle','Destroy-Project','Start-Stack','Test-BackendConfiguration')
foreach ($node in $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] }, $true)) {
    if ($node.Name -in $names) { Invoke-Expression $node.Extent.Text }
}
$Root = Join-Path ([IO.Path]::GetTempPath()) ('cxtra lifecycle test ' + [Guid]::NewGuid().ToString('N'))
$ComposeArgs = @('compose'); $Services = @('db','cache','api','worker'); $Infra = @('db','cache')
$script:Calls = New-Object 'System.Collections.Generic.List[object]'
$script:Failure = ''; $script:SkipLocalAdmin = $true
$priorProject = $env:COMPOSE_PROJECT_NAME; $env:COMPOSE_PROJECT_NAME = ''
function Show-Diagnostics {}
function Show-Urls {}
function docker {
    $script:Calls.Add(@($args))
    if ($script:Failure -and $script:Failure -in $args) { $global:LASTEXITCODE = 17; return }
    $global:LASTEXITCODE = 0
    if ('--services' -in $args) { 'db'; 'cache'; 'api'; 'frontend-builtin'; 'dashboard'; 'migrate'; 'activity-init' }
}
try {
    New-Item -ItemType Directory -Force $Root | Out-Null
    foreach ($action in @('start','restart')) {
        $script:Calls.Clear(); Invoke-Lifecycle $action
        $last = $script:Calls[$script:Calls.Count - 1]
        if ('frontend-builtin' -notin $last -or 'dashboard' -notin $last -or 'migrate' -in $last -or 'activity-init' -in $last) { throw 'Lifecycle included jobs or omitted optional UIs.' }
    }
    $script:Calls.Clear(); Invoke-Lifecycle 'stop'
    $last = $script:Calls[$script:Calls.Count - 1]
    if ('dashboard' -notin $last -or 'frontend-builtin' -notin $last) { throw 'Stop omitted optional UIs.' }

    $script:Calls.Clear(); $script:Failure = 'check'; $failed = $false
    try { Start-Stack } catch { $failed = $true }
    if (-not $failed -or @($script:Calls | Where-Object { 'up' -in $_ }).Count) { throw 'Invalid settings were not rejected before starting infrastructure.' }

    $envPath = Join-Path $Root '.env'
    [IO.File]::WriteAllText($envPath, "COMPOSE_PROJECT_NAME=custom-project`nBROKEN_LINE`n")
    [IO.File]::WriteAllText((Join-Path $Root 'keep-source.txt'), 'source')
    New-Item -ItemType Directory -Force (Join-Path $Root 'backups') | Out-Null
    [IO.File]::WriteAllText((Join-Path $Root 'backups/saved.dump'), 'backup')
    $script:Calls.Clear(); $script:Failure = 'down'; $failed = $false
    try { Destroy-Project } catch { $failed = $true }
    if (-not $failed -or -not (Test-Path $envPath) -or -not (Test-Path (Join-Path $Root 'backups/saved.dump'))) { throw 'Failed teardown deleted recovery files.' }

    $script:Calls.Clear(); $script:Failure = ''; Destroy-Project
    if (Test-Path $envPath) { throw 'Destroy did not remove runtime env.' }
    if (-not (Test-Path (Join-Path $Root 'keep-source.txt'))) { throw 'Destroy removed source.' }
    $down = @($script:Calls | Where-Object { 'down' -in $_ })
    if ($down.Count -ne 1 -or 'custom-project' -notin $down[0] -or (Join-Path $Root 'backend/compose.teardown.yaml') -notin $down[0]) { throw 'Wrong teardown scope or model.' }
    if (@($script:Calls | Where-Object { '--force' -in $_ -or '--rmi' -in $_ -or 'prune' -in $_ }).Count) { throw 'Destroy attempted force/shared image removal.' }
    $script:Calls.Clear(); Destroy-Project
    $down = @($script:Calls | Where-Object { 'down' -in $_ })
    if ('custom-project' -notin $down[0]) { throw 'Repeated destroy lost saved project identity.' }
    $script:Calls.Clear(); $failed = $false
    try { Destroy-Project '../other-project' } catch { $failed = $true }
    if (-not $failed -or $script:Calls.Count) { throw 'Invalid project name reached Docker.' }
    Write-Host 'PASS: optional UIs, job exclusion, early policy failure, scoped destroy, failure retention and repeated destroy.'
} finally {
    $env:COMPOSE_PROJECT_NAME = $priorProject
    if (Test-Path -LiteralPath $Root) { Remove-Item -LiteralPath $Root -Recurse -Force }
}
