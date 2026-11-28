# SPDX-License-Identifier: AGPL-3.0-only
# Windows PowerShell 5.1+, Docker Desktop Linux containers. No host Python required.
$ErrorActionPreference = 'Stop'
$Root = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$ComposeArgs = @('compose', '--project-directory', (Join-Path $Root 'backend'), '--env-file', (Join-Path $Root '.env'), '-f', (Join-Path $Root 'backend/compose.yaml'))
$Services = @('api', 'worker', 'beat', 'saleor', 'saleor-worker', 'saleor-beat', 'db', 'cache', 'mailpit')
$Infra = @('db', 'cache', 'mailpit')
$LogServices = $Services + @('db-check', 'migrate', 'saleor-migrate', 'activity-init', 'dashboard', 'frontend-builtin')
function Run-Docker {
    $ErrorActionPreference = 'Continue'
    $PSNativeCommandUseErrorActionPreference = $false
    & docker @args
    if ($LASTEXITCODE -ne 0) { throw "Docker failed (exit $LASTEXITCODE). Review output above." }
}
function Show-Diagnostics {
    Write-Host 'Startup diagnostics (existing containers; no configuration or credentials dumped):'
    # Native calls avoid recursive error handling and preserve the original failure.
    $ErrorActionPreference = 'Continue'
    $PSNativeCommandUseErrorActionPreference = $false
    & docker @ComposeArgs --profile dashboard --profile frontend-builtin ps -a
    & docker @ComposeArgs logs --no-color --tail 100 db-check migrate saleor-migrate activity-init db cache
}
function DC {
    $ErrorActionPreference = 'Continue'
    $PSNativeCommandUseErrorActionPreference = $false
    & docker @ComposeArgs @args
    $status = $LASTEXITCODE
    if ($status -ne 0) {
        if ('up' -in $args -or 'run' -in $args -or 'start' -in $args -or 'restart' -in $args) {
            try { Show-Diagnostics } catch { Write-Host 'Could not collect startup diagnostics.' }
        }
        throw "Docker failed (exit $status). Review output above. Use devctl diagnostics for migration logs."
    }
}
function Test-Docker {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { throw 'Install Docker Desktop with Compose v2.' }
    & docker info *> $null
    if ($LASTEXITCODE -ne 0) { throw 'Docker daemon unavailable. Start Docker Desktop (Linux containers).' }
    Run-Docker compose version
}
function Resolve-Service([string]$Name) {
    if ($Name -eq 'frontend-builtin') { return $Name }
    if ($Name -eq 'redis') { return 'cache' }
    if ($Name -notin $Services) { throw "Unknown service: $Name" }
    return $Name
}
function Resolve-LogService([string]$Name) {
    if ($Name -eq 'redis') { return 'cache' }
    if ($Name -notin $LogServices) { throw "Unknown log service: $Name" }
    return $Name
}
function Init-Environment {
    Test-Docker
    Run-Docker run --rm -v "${Root}:/workspace" -w /workspace python:3.12-slim-bookworm python scripts/init_env.py
}
function Get-ServiceAddress([string]$Service, [int]$Port) {
    # A read-only probe may run before an optional service exists. Windows PowerShell
    # 5.1 can promote native stderr to an error even with 2>$null and Stop enabled.
    # Function-local preferences do not weaken build/up/migration error handling.
    $ErrorActionPreference = 'Continue'
    $PSNativeCommandUseErrorActionPreference = $false
    try {
        $output = @(& docker @ComposeArgs --profile dashboard --profile frontend-builtin port $Service $Port 2>$null)
        if ($LASTEXITCODE -ne 0 -or $output.Count -ne 1) { return $null }
        $address = ([string]$output[0]).Trim()
        if ($address -match '^127\.0\.0\.1:([0-9]{1,5})$' -and [int]$Matches[1] -ge 1 -and [int]$Matches[1] -le 65535) {
            return $address
        }
    } catch { return $null }
    return $null
}
function Show-Urls {
    foreach ($s in @('api', 'saleor', 'mailpit', 'dashboard', 'frontend-builtin')) {
        $p = switch ($s) { api {18471}; saleor {18472}; mailpit {18476}; dashboard {80}; frontend-builtin {8080} }
        $address = Get-ServiceAddress $s $p
        if ($address) {
            $suffix = if ($s -eq 'dashboard') { '/dashboard/' } elseif ($s -in @('mailpit','frontend-builtin')) { '/' } else { '/graphql/' }
            $label = if ($s -eq 'dashboard') { 'saleor-dashboard' } else { $s }
            Write-Host "${label}: http://${address}${suffix}"
        } elseif ($s -eq 'dashboard') {
            Write-Host 'saleor-dashboard: not running (start: scripts\devctl.cmd dashboard)'
        }
    }
}
function Select-Frontend {
    $output = @(& docker run --rm -v "${Root}:/workspace:ro" -w /workspace python:3.12-slim-bookworm python scripts/frontend_version.py --root /workspace)
    if ($LASTEXITCODE -ne 0 -or $output.Count -ne 1) { throw 'Could not select a frontend version.' }
    $directory = ([string]$output[0]).Trim()
    if ($directory -notmatch '^frontend-builtin-v[1-9][0-9]*$') { throw 'Invalid frontend selection.' }
    $env:FUZCAKE_FRONTEND_DIRECTORY = "../$directory"
    Write-Host "Selected frontend: $directory"
}
function Start-Frontend([switch]$Quiet) {
    Select-Frontend
    DC --profile frontend-builtin up -d --build --no-deps --wait --wait-timeout 600 frontend-builtin
    $address = Get-ServiceAddress 'frontend-builtin' 8080
    if (-not $address) { throw 'Frontend startup completed but its loopback port is unavailable. Run devctl status and devctl logs frontend-builtin.' }
    $url = "http://${address}/"
    if (-not $Quiet) { Write-Host "frontend-builtin: $url" }
    if ($env:CXTRA_NO_BROWSER -ne '1') {
        try { Start-Process $url | Out-Null } catch { Write-Host 'Open the frontend-builtin URL shown in the summary.' }
    }
}
function Test-BackendConfiguration {
    DC build api
    DC run --rm --no-deps api python manage.py check
}
function Start-Stack([switch]$Quiet) {
    Test-BackendConfiguration
    DC up -d --wait --wait-timeout 600 @Infra
    DC run --rm --no-deps db-check
    DC --profile dashboard --profile frontend-builtin up -d --build --remove-orphans --wait --wait-timeout 600 @Services
    if (-not $Quiet) { Show-Urls }
}
function Invoke-Lifecycle([string]$Action, [string]$Target = '') {
    if ($Action -eq 'stop') {
        if ($Target) { DC stop $Target }
        else { DC --profile dashboard --profile frontend-builtin stop }
        return
    }
    # Compose start expands dependencies, including completed initialization jobs.
    if ($Target) { $targets = @($Target) }
    else {
        $existing = @(DC --profile dashboard --profile frontend-builtin ps -a --services)
        $targets = @($existing | ForEach-Object { ([string]$_).Trim() } | Where-Object { $_ -in ($Services + @('frontend-builtin','dashboard')) })
    }
    if (-not $targets.Count) { throw 'No existing runtime containers. Use up or builtin-setup.' }
    $identities = @(DC --profile dashboard --profile frontend-builtin ps -a -q @targets | ForEach-Object { ([string]$_).Trim() } | Where-Object { $_ })
    if (-not $identities.Count) { throw 'No existing runtime containers. Use up or builtin-setup.' }
    foreach ($identity in $identities) {
        if ($identity -cnotmatch '^[a-f0-9]{12,64}$') { throw 'Docker returned an invalid container identity.' }
    }
    Run-Docker $Action @identities
}
function Destroy-Project([string]$ExplicitProject = '') {
    $project = $ExplicitProject
    if (-not $project) { $project = $env:COMPOSE_PROJECT_NAME }
    $envPath = Join-Path $Root '.env'
    $marker = Join-Path $Root '.local/destroy-project'
    if (-not $project -and (Test-Path -LiteralPath $envPath)) {
        $found = $false
        foreach ($line in [IO.File]::ReadAllLines($envPath)) {
            if ($line -cmatch '^\s*COMPOSE_PROJECT_NAME\s*=(.*)$') {
                if ($found) { throw 'Duplicate COMPOSE_PROJECT_NAME; pass destroy --yes --project NAME.' }
                $found = $true; $value = $Matches[1].Trim()
                if ($value.Length -ge 2 -and (($value.StartsWith('"') -and $value.EndsWith('"')) -or ($value.StartsWith("'") -and $value.EndsWith("'")))) {
                    $value = $value.Substring(1, $value.Length - 2)
                }
                $project = $value
            }
        }
        if (-not $project) { $project = 'backend' }
    }
    if (-not $project -and (Test-Path -LiteralPath $marker)) { $project = ([IO.File]::ReadAllText($marker)).Trim() }
    if (-not $project -or $project -cnotmatch '^[a-z0-9][a-z0-9_-]*$') { throw 'Cannot identify the project. Use destroy --yes --project NAME (the existing Compose project name).' }
    Write-Host "Destroying Docker project: $project (source: $Root)"
    New-Item -ItemType Directory -Force (Join-Path $Root '.local') | Out-Null
    [IO.File]::WriteAllText($marker, $project + [Environment]::NewLine, [Text.Encoding]::ASCII)
    Run-Docker compose --project-directory (Join-Path $Root 'backend') --env-file (Join-Path $Root '.env.template') --project-name $project -f (Join-Path $Root 'backend/compose.teardown.yaml') down --volumes --remove-orphans
    foreach ($image in @("${project}-backend:local", "${project}-frontend-builtin:local", "${project}-frontend-license:local")) {
        $ErrorActionPreference = 'Continue'
        $PSNativeCommandUseErrorActionPreference = $false
        & docker image inspect $image *> $null
        if ($LASTEXITCODE -eq 0) {
            & docker image rm $image
            if ($LASTEXITCODE -ne 0) { Write-Host "Kept shared/in-use image: $image" }
        }
    }
    # Files are removed only after Docker teardown succeeds. Any cleanup error fails.
    $ErrorActionPreference = 'Stop'
    foreach ($relative in @('backend/.activity', 'backend/.venv', 'backend/media', 'backend/staticfiles', 'backups', '.local/config-migration')) {
        $path = Join-Path $Root $relative
        if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path -Recurse -Force }
    }
    foreach ($relative in @('.env', '.env.local', '.env.license-e2e', '.env.fuzcake', '.env.demo', 'backend/test.sqlite3', 'backend/test.sqlite3-shm', 'backend/test.sqlite3-wal')) {
        $path = Join-Path $Root $relative
        if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path -Force }
    }
    Write-Host 'Project runtime destroyed. Source and .local notes retained. Run bootstrap to initialize again.'
}
function Ensure-Venv([string]$PythonPath) {
    $exe = Join-Path $Root 'backend/.venv/Scripts/python.exe'
    if (-not (Test-Path (Join-Path $Root 'backend/.venv'))) {
        if (-not $PythonPath) {
            $found = Get-Command python.exe -ErrorAction SilentlyContinue
            if (-not $found) { throw 'Pass venv C:\path\to\python.exe (Python 3.12).' }
            $PythonPath = $found.Source
        }
        & $PythonPath -c 'import sys; assert sys.version_info[:2] == (3,12)'
        if ($LASTEXITCODE -ne 0) { throw 'Python 3.12 required.' }
        & (Join-Path $PSScriptRoot 'create_venv.cmd') $PythonPath (Join-Path $Root 'backend') | Out-Host
        if ($LASTEXITCODE -ne 0) { throw 'create_venv.cmd failed or was cancelled.' }
    }
    if (-not (Test-Path $exe)) { throw 'Existing backend/.venv is invalid. Repair it manually; no automatic deletion.' }
    & $exe -c 'import sys; assert sys.prefix != sys.base_prefix and sys.version_info[:2] == (3,12)'
    if ($LASTEXITCODE -ne 0) { throw 'Existing venv is invalid or has wrong Python version.' }
    Write-Host 'Ready: backend/.venv'
    return $exe
}
function Start-Dashboard {
    if (-not (Test-Path (Join-Path $Root '.env.fuzcake'))) { throw 'Run init or builtin-setup to initialize .env.fuzcake.' }
    DC --profile dashboard up -d --wait --wait-timeout 600 dashboard
    $address = Get-ServiceAddress 'dashboard' 80
    if (-not $address) { throw 'Dashboard must bind to loopback.' }
    $previous = $env:CXTRA_DASHBOARD_URL
    try {
        $env:CXTRA_DASHBOARD_URL = "http://${address}/dashboard/"
        Builtin-DC run --rm --no-deps builtin-sync-env python /workspace/scripts/sync_builtin_env.py dashboard
    } finally { $env:CXTRA_DASHBOARD_URL = $previous }
    Start-Stack -Quiet
}
function Show-BuiltinNotice {
    Write-Host 'Builtin marketplace: copyrighted first-party interface, AGPL-3.0-only. Review frontend-builtin/LICENSE and COPYRIGHT; retain all license notices.'
}
function Confirm-BuiltinSetup([string[]]$Options) {
    $script:BuiltinAssumeYes = $false
    $script:BuiltinApiOnly = $false
    foreach ($option in $Options) {
        switch ($option) {
            '--yes' { if ($script:BuiltinAssumeYes) { throw 'Duplicate --yes' }; $script:BuiltinAssumeYes = $true }
            '--api-only' { if ($script:BuiltinApiOnly) { throw 'Duplicate --api-only' }; $script:BuiltinApiOnly = $true }
            default { throw 'Use builtin-setup [--yes] [--api-only]' }
        }
    }
    Show-BuiltinNotice
    Write-Host "Target project: $Root"
        Write-Host 'WARNING: Creates 200 fictional active identities, 40 stores and 10-50 million VND test credit per identity. The source catalog will be published; purchase and review fixtures are not yet created.'
    Write-Host 'This also enables grading/manual storage, seller-delivery/shipment-record workflows and unpaid COD order placement; no payment/cash collection, custody, result or carrier delivery is fabricated.'
    Write-Host 'These are ordinary active accounts usable on deployments and tunnels. Actions use normal business APIs.'
    Write-Host 'Eight Fuzcake experience policies are prepared. No policy acceptance is created for the prepared accounts.'
    Write-Host 'Fuzcake accounts require email registration; setup enables its email field without verifying anyone automatically.'
    Write-Host 'Credentials are kept in .env.fuzcake. Existing unrelated data/passwords are not changed. No fake payment or verification is created.'
    if (-not $script:BuiltinAssumeYes) {
        $phrase = 'USE FUZCAKE SETUP'
        $answer = Read-Host "Type $phrase to continue"
        if ($answer -cne $phrase) { throw 'Active dataset creation was not confirmed.' }
    }
}
function Builtin-DC {
    $previous = $env:CXTRA_BUILTIN_DATA_ACK
    try {
        $env:CXTRA_BUILTIN_DATA_ACK = 'CREATE_BUILTIN_DATA'
        DC --env-file (Join-Path $Root '.env.fuzcake') -f (Join-Path $Root 'backend/compose.builtin.yaml') @args
    } finally { $env:CXTRA_BUILTIN_DATA_ACK = $previous }
}
function Start-FuzcakeSetup {
    Run-Docker run --rm -e FUZCAKE_SETUP_ACK=CREATE_FUZCAKE_DATA -v "${Root}:/workspace" -w /workspace python:3.12-slim-bookworm python scripts/configure_fuzcake_setup.py
    Builtin-DC config --quiet
    DC pull --ignore-buildable
    Start-Stack -Quiet
    Builtin-DC run --rm --no-deps builtin-saleor-setup
    Builtin-DC run --rm --no-deps builtin-sync-env
    Start-Stack -Quiet
    Builtin-DC run --rm --no-deps builtin-dataset python manage.py seed_fuzcake_accounts --yes
    Builtin-DC run --rm --no-deps builtin-dataset python manage.py seed_fuzcake_policies --yes
    Builtin-DC run --rm --no-deps builtin-dataset python manage.py seed_fuzcake_content --yes
    Builtin-DC run --rm --no-deps builtin-dataset python manage.py seed_fuzcake_catalog --yes --source /app/fuzcake-datas/cardList_en.json
    Builtin-DC run --rm --no-deps builtin-dataset python manage.py seed_fuzcake_showcase --yes
    if (-not $script:BuiltinApiOnly) { Start-Dashboard; Start-Frontend -Quiet }
    Show-Urls
    Write-Host 'Fuzcake accounts and test-credit wallets prepared. Source products, eight grading examples and five fixed-date auctions prepared or preserved. Wallet purchases use the documented single-store credit workflow. No order, review or payment history was fabricated.'
}
function Show-Help {
@'
Usage: scripts\devctl.cmd COMMAND [ARGS]
  fuzcake-setup [--yes] [--api-only] | frontend-builtin | dashboard
  init | bootstrap | up [SERVICE] | down | start [SERVICE] | stop [SERVICE] | restart [SERVICE]
  status | urls | doctor | diagnostics | logs [SERVICE] | build | pull
  migrate | check | test | smoke | admin [saleor] | backup | access | db-check
  saleor-check [--channels] | notifications-process [--observe] | activity-prune
  db-clear --yes | destroy --yes [--project NAME]
  image pull|dl|up|down|clear all|SERVICE [--yes] | image prune --yes
  venv [PYTHON_EXE] | install [PYTHON_EXE] | help
Builtin setup uses .env + .env.fuzcake. Customer is the account role name.
The included marketplace is copyrighted and AGPL-3.0-only; retain license notices.
Removed setup commands are rejected. See documents/BUILTIN_SETUP.md.
'@ | Write-Host
}
try {
    $command = if ($args.Count -gt 0) { $args[0] } else { 'help' }
    $rest = @(); if ($args.Count -gt 1) { $rest = @($args[1..($args.Count - 1)]) }
    if ($command -eq 'builtin-setup') { Write-Host 'builtin-setup has been renamed to fuzcake-setup.'; $command = 'fuzcake-setup' }
    if ($command -in @('builtin-setup','fuzcake-setup')) { Confirm-BuiltinSetup $rest }
    $noArgs = @('down','status','urls','doctor','diagnostics','build','pull','bootstrap','init','frontend-builtin','migrate','check','test','smoke','backup','activity-prune','db-check','access','dashboard')
    $known = $noArgs + @('up','start','stop','restart','logs','destroy','db-clear','help','-h','--help','venv','install','builtin-setup','fuzcake-setup','saleor-check','notifications-process','admin','image')
    if ($command -notin $known) { throw "Unknown command: $command (see help)" }
    if ($command -in $noArgs -and $rest.Count) { throw "$command does not accept arguments" }
    if ($command -in @('up','start','stop','restart','logs') -and $rest.Count -gt 1) { throw "Use $command [SERVICE]" }
    if ($command -eq 'admin' -and ($rest.Count -gt 1 -or ($rest.Count -eq 1 -and $rest[0] -ne 'saleor'))) { throw 'Use admin [saleor]' }
    if ($command -in @('venv','install') -and $rest.Count -gt 1) { throw "Use $command [PYTHON_EXE]" }
    if ($command -eq 'saleor-check' -and ($rest.Count -gt 1 -or ($rest.Count -eq 1 -and $rest[0] -ne '--channels'))) { throw 'Use saleor-check [--channels]' }
    if ($command -eq 'notifications-process' -and ($rest.Count -gt 1 -or ($rest.Count -eq 1 -and $rest[0] -ne '--observe'))) { throw 'Use notifications-process [--observe]' }
    $destroyProject = ''
    if ($command -eq 'destroy') {
        if ($rest.Count -eq 3 -and $rest[0] -eq '--yes' -and $rest[1] -eq '--project') { $destroyProject = $rest[2] }
        elseif ($rest.Count -ne 1 -or $rest[0] -ne '--yes') { throw 'Use destroy --yes [--project NAME]. This permanently deletes project data and runtime files.' }
    }
    if ($command -eq 'db-clear' -and ($rest.Count -ne 1 -or $rest[0] -ne '--yes')) { throw 'Use db-clear --yes.' }
    if ($command -eq 'image') {
        if ($rest.Count -lt 2) { throw 'Use image ACTION all|SERVICE [--yes].' }
        switch ($rest[0]) {
            'prune' { if ($rest.Count -ne 2 -or $rest[1] -ne '--yes') { throw 'Use image prune --yes.' } }
            'clear' { if ($rest.Count -ne 3 -or $rest[2] -ne '--yes') { throw 'Use image clear all|SERVICE --yes.' } }
            { $_ -in @('pull','dl','up','down') } { if ($rest.Count -ne 2) { throw 'Use image ACTION all|SERVICE.' } }
            default { throw 'Unknown image action.' }
        }
    }
    if ($command -in @('help','-h','--help')) { Show-Help; exit 0 }
    if ($command -in @('venv','install')) {
        $py = if ($rest.Count) { [string]$rest[0] } else { '' }
        $venvExe = Ensure-Venv $py
        if ($command -eq 'install') {
            & $venvExe -m pip install -r (Join-Path $Root 'backend/requirements.txt')
            if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
        }
        exit 0
    }
    if ($command -eq 'init') { Init-Environment; exit 0 }
    if ($command -in @('bootstrap','builtin-setup','fuzcake-setup')) { Init-Environment } else { Test-Docker }
    if ($command -eq 'doctor') {
        if (Test-Path (Join-Path $Root '.env')) { DC config --quiet }
        Write-Host 'Docker OK. Run bootstrap, then smoke.'; exit 0
    }
    if ($command -eq 'destroy') { Destroy-Project $destroyProject; exit 0 }
    if (-not (Test-Path (Join-Path $Root '.env'))) { throw 'Run scripts\devctl.cmd init first.' }
    if ($rest.Count -and $rest[0] -eq 'frontend-builtin' -and $command -in @('up','start','stop','restart','logs')) {
        # Lifecycle/inspection must remain available for an invalid build selection.
        if ($command -eq 'up') { Select-Frontend }
        $ComposeArgs += @('--profile', 'frontend-builtin')
    }
    switch ($command) {
        'bootstrap' { DC pull --ignore-buildable; Start-Stack }
        'dashboard' { Start-Dashboard }
        'fuzcake-setup' { Start-FuzcakeSetup }
        'frontend-builtin' { Show-BuiltinNotice; Start-Dashboard; Start-Frontend -Quiet; Show-Urls }
        'up' { if ($rest.Count) { DC up -d --build --wait --wait-timeout 600 (Resolve-Service $rest[0]) } else { Start-Stack } }
        'down' { DC --profile dashboard --profile frontend-builtin down --remove-orphans }
        'access' { DC run --rm --no-deps api python manage.py access_info }
        'saleor-check' { if ($rest.Count -gt 1 -or ($rest.Count -eq 1 -and $rest[0] -ne '--channels')) { throw 'Use saleor-check [--channels]' }; DC run --rm --no-deps api python manage.py check_saleor @rest }
        'db-check' { DC up -d --wait db; DC run --rm --no-deps db-check }
        { $_ -in @('start','stop','restart') } {
            if ($rest.Count) { Invoke-Lifecycle $command (Resolve-Service $rest[0]) } else { Invoke-Lifecycle $command }
        }
        'status' { DC --profile dashboard --profile frontend-builtin ps -a }
        'diagnostics' { Show-Diagnostics }
        'urls' { Show-Urls }
        'logs' { if ($rest.Count) { DC --profile dashboard --profile frontend-builtin logs -f --tail 100 (Resolve-LogService $rest[0]) } else { DC --profile dashboard --profile frontend-builtin logs -f --tail 100 } }
        'build' { DC build --pull api }
        'pull' { DC pull --ignore-buildable }
        'migrate' {
            Test-BackendConfiguration
            Invoke-Lifecycle 'stop'
            DC up -d --wait @Infra
            DC run --rm --no-deps db-check
            DC run --rm --no-deps migrate
            DC run --rm --no-deps saleor-migrate
            Start-Stack
        }
        'check' { DC run --rm --no-deps api python manage.py check; DC run --rm --no-deps api python manage.py makemigrations --check --dry-run }
        'test' { DC run --rm --no-deps api python manage.py test apps --noinput }
        'smoke' { DC exec -T api python /app/smoke.py }
        'admin' { if ($rest.Count -and $rest[0] -eq 'saleor') { DC exec saleor python manage.py createsuperuser } else { DC exec api python manage.py createsuperuser } }
        'db-clear' {
            if ($rest.Count -ne 1 -or $rest[0] -ne '--yes') { throw 'Deletes BOTH databases. Pass db-clear --yes.' }
            DC --profile dashboard --profile frontend-builtin down --remove-orphans
            DC up -d --wait @Infra
            DC run --rm --no-deps activity-init
            DC run --rm --no-deps activity-init python manage.py activity_storage reset --yes
            DC exec -T db sh /ops/reset-db.sh
            DC exec -T cache valkey-cli -p 18474 FLUSHALL
            Start-Stack
        }
        'notifications-process' {
            if ($rest.Count -gt 1 -or ($rest.Count -eq 1 -and $rest[0] -ne '--observe')) { throw 'Use notifications-process [--observe]' }
            DC run --rm --no-deps api python manage.py notifications_process @rest
        }
        'activity-prune' { DC exec -T api python manage.py activity_storage prune }
        'backup' {
            $directory = Join-Path $Root 'backups'
            New-Item -ItemType Directory -Force $directory | Out-Null
            $stamp = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ')
            foreach ($database in @('cxtra','saleor')) {
                $file = "$database-$stamp.dump"
                # Keep binary bytes inside container; PS 5.1 redirection corrupts dumps.
                DC exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -Fc -d "$1" -f "/tmp/$2"' sh $database $file
                DC cp "db:/tmp/$file" (Join-Path $directory $file)
                DC exec -T db rm "/tmp/$file"
                Write-Host "Saved backups/$file"
            }
            $file = "activity-$stamp.sqlite3"
            DC exec -T api python manage.py activity_storage backup --output "/tmp/$file"
            DC cp "api:/tmp/$file" (Join-Path $directory $file)
            DC exec -T api rm "/tmp/$file"
        }
        'image' {
            if ($rest.Count -lt 2) { throw 'Use image ACTION all|SERVICE' }
            $action = $rest[0]; $target = $rest[1]
            if ($action -eq 'prune') {
                if ($target -ne '--yes') { throw 'Pass image prune --yes' }
                DC --profile dashboard --profile frontend-builtin down --rmi all --remove-orphans; break
            }
            $targets = @(); if ($target -ne 'all') { $targets = @((Resolve-Service $target)) }
            if ($target -eq 'frontend-builtin') {
                if ($action -eq 'up') { Select-Frontend }
                $ComposeArgs += @('--profile', 'frontend-builtin')
            }
            switch ($action) {
                { $_ -in @('pull','dl') } { DC pull --ignore-buildable @targets }
                'up' { if ($target -eq 'all') { Start-Stack } else { DC up -d --wait --wait-timeout 600 @targets } }
                'down' { if ($target -eq 'all') { Invoke-Lifecycle 'stop' } else { DC stop @targets } }
                'clear' {
                    if ($rest.Count -ne 3 -or $rest[2] -ne '--yes') { throw 'Pass image clear all|SERVICE --yes' }
                    DC --profile dashboard --profile frontend-builtin rm -s -f @targets
                }
                default { throw 'Unknown image action' }
            }
        }
        default { throw "Unknown command: $command (see help)" }
    }
    exit 0
} catch { Write-Error $_ -ErrorAction Continue; exit 1 }
