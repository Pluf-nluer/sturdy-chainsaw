#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
set -Eeuo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
COMPOSE=(docker compose --project-directory "$ROOT/backend" --env-file "$ROOT/.env" -f "$ROOT/backend/compose.yaml")
SERVICES=(api worker beat saleor saleor-worker saleor-beat db cache mailpit)
INFRA=(db cache mailpit)
LOG_SERVICES=("${SERVICES[@]}" db-check migrate saleor-migrate activity-init dashboard frontend-builtin)
fail() { echo "ERROR: $*" >&2; exit 1; }
diagnostics() {
  echo 'Startup diagnostics (existing containers; no configuration or credentials dumped):' >&2
  "${COMPOSE[@]}" --profile dashboard --profile frontend-builtin ps -a || true
  "${COMPOSE[@]}" logs --no-color --tail 100 db-check migrate saleor-migrate activity-init db cache || true
}
dc() {
  local status=0 arg
  "${COMPOSE[@]}" "$@" || status=$?
  if (( status != 0 )); then
    for arg in "$@"; do
      if [[ "$arg" == up || "$arg" == run || "$arg" == start || "$arg" == restart ]]; then diagnostics; break; fi
    done
    return "$status"
  fi
}
docker_check() { command -v docker >/dev/null || fail 'Install Docker Engine/Desktop + Compose v2'; docker info >/dev/null; docker compose version >/dev/null; }
need_env() { [[ -f "$ROOT/.env" ]] || fail 'Run scripts/devctl.sh init first'; }
service() {
  [[ "$1" == frontend-builtin ]] && { echo frontend-builtin; return; }
  [[ "$1" == redis ]] && { echo cache; return; }
  local s; for s in "${SERVICES[@]}"; do [[ "$1" == "$s" ]] && { echo "$s"; return; }; done
  fail "Unknown service: $1"
}
log_service() {
  local s; for s in "${LOG_SERVICES[@]}"; do [[ "$1" == "$s" ]] && { echo "$s"; return; }; done
  service "$1"
}
init_env() {
  docker_check
  local owner=(); [[ "$(uname -s)" == Linux ]] && owner=(--user "$(id -u):$(id -g)")
  docker run --rm "${owner[@]}" -v "$ROOT:/workspace" -w /workspace python:3.12-slim-bookworm python scripts/init_env.py
}
urls() {
  local s p addr
  for s in api saleor mailpit dashboard frontend-builtin; do
    case "$s" in api) p=18471;; saleor) p=18472;; mailpit) p=18476;; dashboard) p=80;; frontend-builtin) p=8080;; esac
    addr="$(dc --profile dashboard --profile frontend-builtin port "$s" "$p" 2>/dev/null || true)"
    if [[ -n "$addr" ]]; then
      if [[ "$s" == dashboard ]]; then echo "saleor-dashboard: http://$addr/dashboard/"
      elif [[ "$s" == mailpit || "$s" == frontend-builtin ]]; then echo "$s: http://$addr/"
      else echo "$s: http://$addr/graphql/"; fi
    elif [[ "$s" == dashboard ]]; then
      echo 'saleor-dashboard: not running (start: bash scripts/devctl.sh dashboard)'
    fi
  done
}
select_frontend() {
  local directory
  directory="$(docker run --rm -v "$ROOT:/workspace:ro" -w /workspace python:3.12-slim-bookworm python scripts/frontend_version.py --root /workspace)" || fail 'Could not select a frontend version.'
  [[ "$directory" =~ ^frontend-builtin-v[1-9][0-9]*$ ]] || fail 'Invalid frontend selection.'
  export FUZCAKE_FRONTEND_DIRECTORY="../$directory"
  echo "Selected frontend: $directory"
}
start_frontend() {
  select_frontend
  dc --profile frontend-builtin up -d --build --no-deps --wait --wait-timeout 600 frontend-builtin
  local address url
  address="$(dc --profile frontend-builtin port frontend-builtin 8080)"
  [[ "$address" == 127.0.0.1:* ]] || fail 'Frontend must bind to loopback.'
  url="http://$address/"
  [[ "${1:-}" == quiet ]] || echo "frontend-builtin: $url"
  if [[ "${CXTRA_NO_BROWSER:-0}" != 1 ]]; then
    if [[ "$(uname -s)" == Darwin ]] && command -v open >/dev/null; then
      open "$url" >/dev/null 2>&1 || echo 'Open the frontend-builtin URL shown in the summary.'
    elif command -v xdg-open >/dev/null && [[ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]]; then
      (xdg-open "$url" >/dev/null 2>&1 || true) &
    else echo 'Open the frontend-builtin URL shown in the summary.'; fi
  fi
}
backend_preflight() {
  # Fail on invalid settings before spending time migrating Saleor or starting apps.
  dc build api
  dc run --rm --no-deps api python manage.py check
}
up_all() {
  backend_preflight
  dc up -d --wait --wait-timeout 600 "${INFRA[@]}"
  dc run --rm --no-deps db-check
  dc --profile dashboard --profile frontend-builtin up -d --build --remove-orphans --wait --wait-timeout 600 "${SERVICES[@]}"
  [[ "${1:-}" == quiet ]] || urls
}
lifecycle() {
  local action="$1" target="${2:-}" existing s resolved identity
  if [[ "$action" == stop ]]; then
    if [[ -n "$target" ]]; then dc stop "$target";
    else dc --profile dashboard --profile frontend-builtin stop; fi
    return
  fi
  # Compose start expands depends_on, including completed initialization jobs.
  # Resolve only this project's existing runtime containers before acting.
  local targets=()
  if [[ -n "$target" ]]; then targets+=("$target");
  else
    existing="$(dc --profile dashboard --profile frontend-builtin ps -a --services)"
    while IFS= read -r s; do
      case "$s" in
        api|worker|beat|saleor|saleor-worker|saleor-beat|db|cache|mailpit|frontend-builtin|dashboard) targets+=("$s");;
      esac
    done <<< "$existing"
  fi
  [[ ${#targets[@]} -gt 0 ]] || fail 'No existing runtime containers. Use up or builtin-setup.'
  resolved="$(dc --profile dashboard --profile frontend-builtin ps -a -q "${targets[@]}")"
  local identities=()
  while IFS= read -r identity; do
    [[ -n "$identity" ]] || continue
    [[ "$identity" =~ ^[a-f0-9]{12,64}$ ]] || fail 'Docker returned an invalid container identity.'
    identities+=("$identity")
  done <<< "$resolved"
  [[ ${#identities[@]} -gt 0 ]] || fail 'No existing runtime containers. Use up or builtin-setup.'
  docker "$action" "${identities[@]}"
}
destroy_project() {
  local project="${DESTROY_PROJECT:-${COMPOSE_PROJECT_NAME:-}}" line value found=0
  if [[ -z "$project" && -f "$ROOT/.env" ]]; then
    while IFS= read -r line || [[ -n "$line" ]]; do
      line="${line%$'\r'}"
      if [[ "$line" =~ ^[[:space:]]*COMPOSE_PROJECT_NAME[[:space:]]*=(.*)$ ]]; then
        (( found == 0 )) || fail 'Duplicate COMPOSE_PROJECT_NAME; pass destroy --yes --project NAME.'
        found=1; value="${BASH_REMATCH[1]}"
        value="${value#"${value%%[![:space:]]*}"}"; value="${value%"${value##*[![:space:]]}"}"
        if [[ "$value" == \"*\" || "$value" == \'*\' ]]; then value="${value:1:${#value}-2}"; fi
        project="$value"
      fi
    done < "$ROOT/.env"
    # Compose's default project is the --project-directory basename.
    [[ -n "$project" ]] || project=backend
  fi
  if [[ -z "$project" && -f "$ROOT/.local/destroy-project" ]]; then
    IFS= read -r project < "$ROOT/.local/destroy-project" || true
  fi
  [[ "$project" =~ ^[a-z0-9][a-z0-9_-]*$ ]] || fail 'Cannot identify the project. Use destroy --yes --project NAME (the existing Compose project name).'
  echo "Destroying Docker project: $project (source: $ROOT)"
  mkdir -p "$ROOT/.local"
  printf '%s\n' "$project" > "$ROOT/.local/destroy-project"
  # This model deliberately works with missing/broken .env and invalid app policies.
  docker compose --project-directory "$ROOT/backend" --env-file "$ROOT/.env.template" --project-name "$project" -f "$ROOT/backend/compose.teardown.yaml" down --volumes --remove-orphans
  # Shared/in-use images are never forced out; upstream images remain cached.
  local image
  for image in "$project-backend:local" "$project-frontend-builtin:local" "$project-frontend-license:local"; do
    if docker image inspect "$image" >/dev/null 2>&1; then
      docker image rm "$image" || echo "Kept shared/in-use image: $image" >&2
    fi
  done
  for path in backend/.activity backend/.venv backend/media backend/staticfiles backups .local/config-migration; do
    rm -rf -- "$ROOT/$path"
  done
  rm -f -- "$ROOT/.env" "$ROOT/.env.local" "$ROOT/.env.license-e2e" "$ROOT/.env.fuzcake" "$ROOT/.env.demo" "$ROOT/backend/test.sqlite3" "$ROOT/backend/test.sqlite3-shm" "$ROOT/backend/test.sqlite3-wal"
  echo 'Project runtime destroyed. Source and .local notes retained. Run bootstrap to initialize again.'
}
start_dashboard() {
  [[ -f "$ROOT/.env.fuzcake" ]] || fail 'Run init or builtin-setup to initialize .env.fuzcake.'
  dc --profile dashboard up -d --wait --wait-timeout 600 dashboard
  local address
  address="$(dc --profile dashboard port dashboard 80)"
  [[ "$address" == 127.0.0.1:* ]] || fail 'Dashboard must bind to loopback.'
  CXTRA_DASHBOARD_URL="http://$address/dashboard/" builtin_dc run --rm --no-deps builtin-sync-env python /workspace/scripts/sync_builtin_env.py dashboard
  up_all quiet
}
builtin_notice() {
  echo 'Builtin marketplace: copyrighted first-party interface, AGPL-3.0-only. Review frontend-builtin/LICENSE and COPYRIGHT; retain all license notices.'
}
confirm_builtin_setup() {
  BUILTIN_ASSUME_YES=0
  BUILTIN_API_ONLY=0
  local option
  for option in "$@"; do
    case "$option" in
      --yes) [[ "$BUILTIN_ASSUME_YES" == 0 ]] || fail 'Duplicate --yes'; BUILTIN_ASSUME_YES=1;;
      --api-only) [[ "$BUILTIN_API_ONLY" == 0 ]] || fail 'Duplicate --api-only'; BUILTIN_API_ONLY=1;;
      *) fail 'Use fuzcake-setup [--yes] [--api-only]';;
    esac
  done
  builtin_notice
  echo "Target project: $ROOT"
    echo 'WARNING: Creates 200 fictional active identities (160 customers, 39 sellers, 1 admin), stores and 10-50 million VND test credit per identity. The source catalog will be published; purchase and review fixtures are not yet created.'
  echo 'This also enables grading/manual storage, seller-delivery/shipment-record workflows and unpaid COD order placement; no payment/cash collection, custody, result or carrier delivery is fabricated.'
  echo 'These are ordinary active accounts usable on deployments and tunnels. Actions use normal business APIs.'
  echo 'Eight Fuzcake experience policies are prepared. No policy acceptance is created for the prepared accounts.'
  echo 'Fuzcake accounts require email registration; setup enables its email field without verifying anyone automatically.'
  echo 'Credentials are kept in .env.fuzcake. Existing unrelated data/passwords are not changed. No fake payment or verification is created.'
  if [[ "$BUILTIN_ASSUME_YES" != 1 ]]; then
    local answer=''
    local phrase='USE FUZCAKE SETUP'
    read -r -p "Type $phrase to continue: " answer || fail 'Active dataset creation was not confirmed.'
    [[ "$answer" == "$phrase" ]] || fail 'Active dataset creation was not confirmed.'
  fi
}
builtin_dc() {
  CXTRA_BUILTIN_DATA_ACK=CREATE_BUILTIN_DATA dc --env-file "$ROOT/.env.fuzcake" -f "$ROOT/backend/compose.builtin.yaml" "$@"
}
fuzcake_setup() {
  [[ -f "$ROOT/.env.fuzcake" ]] || fail 'Run init to initialize .env.fuzcake.'
  local owner=(); [[ "$(uname -s)" == Linux ]] && owner=(--user "$(id -u):$(id -g)")
  docker run --rm "${owner[@]}" -e FUZCAKE_SETUP_ACK=CREATE_FUZCAKE_DATA -v "$ROOT:/workspace" -w /workspace python:3.12-slim-bookworm python scripts/configure_fuzcake_setup.py
  builtin_dc config --quiet
  dc pull --ignore-buildable
  up_all quiet
  builtin_dc run --rm --no-deps builtin-saleor-setup
  builtin_dc run --rm --no-deps builtin-sync-env
  up_all quiet
  builtin_dc run --rm --no-deps builtin-dataset python manage.py seed_fuzcake_accounts --yes
  builtin_dc run --rm --no-deps builtin-dataset python manage.py seed_fuzcake_policies --yes
  builtin_dc run --rm --no-deps builtin-dataset python manage.py seed_fuzcake_content --yes
  builtin_dc run --rm --no-deps builtin-dataset python manage.py seed_fuzcake_catalog --yes --source /app/fuzcake-datas/cardList_en.json
  builtin_dc run --rm --no-deps builtin-dataset python manage.py seed_fuzcake_showcase --yes
  if [[ "$BUILTIN_API_ONLY" != 1 ]]; then start_dashboard; start_frontend quiet; fi
  urls
  echo 'Fuzcake accounts and test-credit wallets prepared. Source products, eight grading examples and five fixed-date auctions prepared or preserved. Wallet purchases use the documented single-store credit workflow. No order, review or payment history was fabricated.'
}
help_text() {
cat <<'EOF'
Usage: scripts/devctl.sh COMMAND [ARGS]
  fuzcake-setup [--yes]     Prepare fictional personas and the selected frontend
  builtin-setup [--yes] [--api-only]  Confirm license + active data + native Saleor staff; start Dashboard/marketplace
  frontend-builtin           Start Dashboard and builtin marketplace for an existing API; do not reseed
  init | bootstrap | up [SERVICE] | down | start [SERVICE] | stop [SERVICE] | restart [SERVICE]
  status | urls | doctor | diagnostics | logs [SERVICE] | build | pull | dashboard
  migrate | check | test | smoke | admin [saleor] | backup | access | db-check
  saleor-check [--channels] | notifications-process [--observe] | activity-prune
  db-clear --yes | destroy --yes [--project NAME]
  image pull|dl|up|down|clear all|SERVICE [--yes] | image prune --yes
  venv [PYTHON] | install [PYTHON] | help
Builtin setup uses .env + .env.fuzcake. Customer is the account role name.
The included marketplace is copyrighted and AGPL-3.0-only; retain license notices.
Removed setup commands are rejected; upgrade instructions are in documents/BUILTIN_SETUP.md.
Destructive commands require --yes; no global Docker prune is performed.
EOF
}
cmd="${1:-help}"; [[ $# -gt 0 ]] && shift
if [[ "$cmd" == builtin-setup ]]; then echo "builtin-setup has been renamed to fuzcake-setup."; cmd=fuzcake-setup; fi
if [[ "$cmd" == builtin-setup || "$cmd" == fuzcake-setup ]]; then confirm_builtin_setup "$@"; fi
case "$cmd" in
  destroy)
    [[ "${1:-}" == --yes ]] || fail 'Permanently deletes project data and runtime files. Pass destroy --yes [--project NAME].'
    DESTROY_PROJECT=''
    if [[ $# == 3 && "$2" == --project ]]; then DESTROY_PROJECT="$3";
    elif [[ $# != 1 ]]; then fail 'Use destroy --yes [--project NAME].'; fi;;
  up|start|stop|restart|logs)
    [[ $# -le 1 ]] || fail "Use $cmd [SERVICE]";;
  down|status|urls|doctor|diagnostics|build|pull|bootstrap|init|frontend-builtin|migrate|check|test|smoke|backup|activity-prune|db-check|access|dashboard)
    [[ $# == 0 ]] || fail "$cmd does not accept arguments";;
  db-clear) [[ $# == 1 && "$1" == --yes ]] || fail 'Use db-clear --yes.';;
  admin) [[ $# == 0 || $# == 1 && "$1" == saleor ]] || fail 'Use admin [saleor]';;
  venv|install) [[ $# -le 1 ]] || fail "Use $cmd [PYTHON]";;
  saleor-check) [[ $# == 0 || $# == 1 && "$1" == --channels ]] || fail 'Use saleor-check [--channels]';;
  notifications-process) [[ $# == 0 || $# == 1 && "$1" == --observe ]] || fail 'Use notifications-process [--observe]';;
  help|-h|--help|builtin-setup|fuzcake-setup|image) ;;
  *) fail "Unknown command: $cmd (see help)";;
esac
if [[ "$cmd" == image ]]; then
  case "${1:-}" in
    prune) [[ $# == 2 && "$2" == --yes ]] || fail 'Use image prune --yes';;
    clear) [[ $# == 3 && "$3" == --yes ]] || fail 'Use image clear all|SERVICE --yes';;
    pull|dl|up|down) [[ $# == 2 ]] || fail 'Use image ACTION all|SERVICE';;
    *) fail 'Use image pull|dl|up|down|clear all|SERVICE [--yes], or image prune --yes';;
  esac
fi
case "$cmd" in
  help|-h|--help) help_text; exit 0;;
  venv|install)
    py="${1:-python3}"
    "$py" -c 'import sys; assert sys.version_info[:2] == (3,12), "Use Python 3.12"'
    [[ -e "$ROOT/backend/.venv" ]] || "$py" -m venv "$ROOT/backend/.venv"
    "$ROOT/backend/.venv/bin/python" -c 'import sys; assert sys.prefix != sys.base_prefix and sys.version_info[:2] == (3,12), "Invalid venv; repair manually"'
    [[ "$cmd" == install ]] && "$ROOT/backend/.venv/bin/python" -m pip install -r "$ROOT/backend/requirements.txt"
    echo "Ready: backend/.venv"; exit 0;;
  init) init_env; exit 0;;
  bootstrap|builtin-setup|fuzcake-setup) init_env;;
esac
docker_check
if [[ "$cmd" == doctor ]]; then
  [[ ! -f "$ROOT/.env" ]] && { echo 'Docker OK. Run init, then bootstrap.'; exit 0; }
  dc config --quiet
  echo 'Docker and Compose configuration OK. Use smoke after bootstrap.'
  exit 0
fi
if [[ "$cmd" == destroy ]]; then destroy_project; exit 0; fi
need_env
selected=""
case "$cmd" in
  up|start|stop|restart) [[ $# -eq 0 ]] || selected="$(service "$1")";;
  logs) [[ $# -eq 0 ]] || selected="$(log_service "$1")";;
esac
if [[ "$selected" == frontend-builtin ]]; then
  # Existing containers can be stopped/inspected even when a build selection is broken.
  [[ "$cmd" != up ]] || select_frontend
  COMPOSE+=(--profile frontend-builtin)
fi
case "$cmd" in
  bootstrap) dc pull --ignore-buildable; up_all;;
  fuzcake-setup) fuzcake_setup;;
  frontend-builtin) builtin_notice; start_dashboard; start_frontend quiet; urls;;
  dashboard) start_dashboard;;
  up) if [[ $# -gt 0 ]]; then dc up -d --build --wait --wait-timeout 600 "$selected"; else up_all; fi;;
  down) dc --profile dashboard --profile frontend-builtin down --remove-orphans;;
  access) dc run --rm --no-deps api python manage.py access_info;;
  saleor-check)
    [[ $# -eq 0 || $# -eq 1 && "$1" == --channels ]] || fail 'Use saleor-check [--channels]'
    dc run --rm --no-deps api python manage.py check_saleor "$@";;
  db-check) dc up -d --wait db; dc run --rm --no-deps db-check;;
  start|stop|restart) lifecycle "$cmd" "$selected";;
  status) dc --profile dashboard --profile frontend-builtin ps -a;;
  diagnostics) diagnostics;;
  urls) urls;;
  logs) if [[ $# -gt 0 ]]; then dc --profile dashboard --profile frontend-builtin logs -f --tail 100 "$selected"; else dc --profile dashboard --profile frontend-builtin logs -f --tail 100; fi;;
  build) dc build --pull api;;
  pull) dc pull --ignore-buildable;;
  migrate)
    backend_preflight
    lifecycle stop
    dc up -d --wait "${INFRA[@]}"
    dc run --rm --no-deps db-check
    dc run --rm --no-deps migrate
    dc run --rm --no-deps saleor-migrate
    up_all;;
  check) dc run --rm --no-deps api python manage.py check; dc run --rm --no-deps api python manage.py makemigrations --check --dry-run;;
  test) dc run --rm --no-deps api python manage.py test apps --noinput;;
  smoke) dc exec -T api python /app/smoke.py;;
  admin) if [[ "${1:-}" == saleor ]]; then dc exec saleor python manage.py createsuperuser; else dc exec api python manage.py createsuperuser; fi;;
  db-clear)
    [[ "${1:-}" == --yes && $# == 1 ]] || fail 'This deletes ALL data in cxtra + saleor. Pass db-clear --yes.'
    dc --profile dashboard --profile frontend-builtin down --remove-orphans
    dc up -d --wait "${INFRA[@]}"
    dc run --rm --no-deps activity-init
    dc run --rm --no-deps activity-init python manage.py activity_storage reset --yes
    dc exec -T db sh /ops/reset-db.sh
    dc exec -T cache valkey-cli -p 18474 FLUSHALL
    up_all;;
  notifications-process)
    [[ $# -le 1 ]] || fail 'Use notifications-process [--observe]'
    if [[ $# -eq 1 ]]; then [[ "$1" == --observe ]] || fail 'Use notifications-process [--observe]'; fi
    dc run --rm --no-deps api python manage.py notifications_process "$@";;
  activity-prune) dc exec -T api python manage.py activity_storage prune;;
  backup)
    mkdir -p "$ROOT/backups"
    stamp="$(date -u +%Y%m%dT%H%M%SZ)"
    for database in cxtra saleor; do
      file="$database-$stamp.dump"
      dc exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -Fc -d "$1" -f "/tmp/$2"' sh "$database" "$file"
      dc cp "db:/tmp/$file" "$ROOT/backups/$file"
      dc exec -T db rm "/tmp/$file"
      echo "Saved backups/$file"
    done
    file="activity-$stamp.sqlite3"
    dc exec -T api python manage.py activity_storage backup --output "/tmp/$file"
    dc cp "api:/tmp/$file" "$ROOT/backups/$file"
    dc exec -T api rm "/tmp/$file"
    chmod 600 "$ROOT/backups/$file";;
  image)
    action="${1:-}"; target="${2:-}"
    if [[ "$action" == prune ]]; then
      [[ "$target" == --yes ]] || fail 'Pass image prune --yes'
      dc --profile dashboard --profile frontend-builtin down --rmi all --remove-orphans; exit 0
    fi
    [[ -n "$action" && -n "$target" ]] || fail 'Use image ACTION all|SERVICE'
    targets=(); if [[ "$target" != all ]]; then selected="$(service "$target")"; targets=("$selected"); fi
    if [[ "$selected" == frontend-builtin ]]; then
      [[ "$action" != up ]] || select_frontend
      COMPOSE+=(--profile frontend-builtin)
    fi
    case "$action" in
      pull|dl) dc pull --ignore-buildable "${targets[@]}";;
      up) if [[ "$target" == all ]]; then up_all; else dc up -d --wait --wait-timeout 600 "${targets[@]}"; fi;;
      down) if [[ "$target" == all ]]; then lifecycle stop; else dc stop "${targets[@]}"; fi;;
      clear) [[ "${3:-}" == --yes ]] || fail 'Pass image clear all|SERVICE --yes'; dc --profile dashboard --profile frontend-builtin rm -s -f "${targets[@]}";;
      *) fail 'Unknown image action';;
    esac;;
  *) fail "Unknown command: $cmd (see help)";;
esac
