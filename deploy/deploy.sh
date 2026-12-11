#!/usr/bin/env bash
set -Eeuo pipefail
IFS=$'\n\t'
umask 077
ROOT="$(git rev-parse --show-toplevel 2>/dev/null)" || { echo "ERROR: run inside the repository" >&2; exit 1; }
cd "$ROOT"
COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.prod.yml}"
FRONTEND_ROOT="${FRONTEND_ROOT:-/var/www/analyst-releases/current}"
BACKUP_ROOT="${BACKUP_ROOT:-$HOME/deployment-backups}"
MIN_FREE_KB="${MIN_FREE_KB:-2097152}"
PUBLIC_URL="${PUBLIC_URL:-https://agentic-data-analyst.centralindia.cloudapp.azure.com}"
MODE="${1:---preflight}"
log() { printf '[%s] %s\n' "$(date -u +'%Y-%m-%dT%H:%M:%SZ')" "$*"; }
die() { log "ERROR: $*" >&2; exit 1; }
on_error() { local rc=$?; log "ERROR: stopped at line ${BASH_LINENO[0]} (exit $rc); volumes were not removed." >&2; exit "$rc"; }
trap on_error ERR
case "$MODE" in --preflight|--deploy) ;; --rollback) [[ "${2:-}" == --schema-compatible ]] || die "rollback requires --schema-compatible after schema review" ;; -h|--help) echo "Usage: deploy.sh [--preflight|--deploy|--rollback --schema-compatible RELEASE]"; exit 0 ;; *) die "unknown mode: $MODE" ;; esac
for cmd in git docker curl jq df flock sha256sum npm node; do command -v "$cmd" >/dev/null || die "required command missing: $cmd"; done
docker compose version >/dev/null 2>&1 || die "Docker Compose plugin required"
[[ -f "$COMPOSE_FILE" && -f .env && -f frontend/.env.production && -f deploy/nginx/agentic-public.conf ]] || die "required production configuration missing"
[[ -d frontend && -d deploy ]] || die "repository layout incomplete"
mkdir -p "$BACKUP_ROOT/releases" "$BACKUP_ROOT/database"
chmod 700 "$BACKUP_ROOT" "$BACKUP_ROOT/releases" "$BACKUP_ROOT/database"
exec 9>"${DEPLOY_LOCK_FILE:-$BACKUP_ROOT/.deploy.lock}"
flock -n 9 || die "another deployment holds the lock"
free_kb="$(df -Pk "$ROOT" | awk 'NR==2 {print $4}')"
if [[ ! "$free_kb" =~ ^[0-9]+$ ]]; then
  die "could not determine free disk space (${free_kb:-unknown})"
fi
if [[ ! "$MIN_FREE_KB" =~ ^[0-9]+$ ]] || (( free_kb < MIN_FREE_KB )); then
  die "insufficient free disk space (${free_kb} KiB available; need ${MIN_FREE_KB} KiB)"
fi
if ! git diff --quiet || ! git diff --cached --quiet; then
  die "tracked changes exist; commit or stash before deployment"
fi
if git ls-files --error-unmatch .env >/dev/null 2>&1; then
  die ".env is tracked by Git; refusing to risk overwriting production configuration"
fi
[[ -z "$(git ls-files --others --exclude-standard)" ]] || log "Untracked files found; fetch/reset will leave them untouched."
if [[ "$MODE" == --preflight ]]; then docker compose -f "$COMPOSE_FILE" config -q; log "Preflight passed; no services or database changed."; exit 0; fi

if [[ "$MODE" == --rollback ]]; then
  release="${3:-}"
  [[ -n "$release" && -f "$BACKUP_ROOT/releases/$release/metadata" ]] || die "supply a valid release name as argument 3"
  # Parse data records without evaluating a shell file from the release directory.
  PREVIOUS_COMMIT=""; PREVIOUS_IMAGE_ID=""
  while IFS='=' read -r key value; do
    value="${value#\'}"; value="${value%\'}"
    case "$key" in PREVIOUS_COMMIT) PREVIOUS_COMMIT="$value" ;; PREVIOUS_IMAGE_ID) PREVIOUS_IMAGE_ID="$value" ;; esac
  done <"$BACKUP_ROOT/releases/$release/metadata"
  [[ -n "${PREVIOUS_IMAGE_ID:-}" && -d "$BACKUP_ROOT/releases/$release/frontend" ]] || die "recovery artifacts incomplete"
  docker image inspect "$PREVIOUS_IMAGE_ID" >/dev/null || die "previous image unavailable"
  docker tag "$PREVIOUS_IMAGE_ID" agentic-data-analyst-prod:local
  docker compose -f "$COMPOSE_FILE" up -d \
    --no-build --no-deps --force-recreate api worker beat
  [[ ! -d "$FRONTEND_ROOT" ]] || mv "$FRONTEND_ROOT" "$FRONTEND_ROOT.rollback-failed"
  cp -a "$BACKUP_ROOT/releases/$release/frontend" "$FRONTEND_ROOT"
  retry() {
    local i response

    for ((i=1;i<=12;i++)); do
        if curl --fail --silent --connect-timeout 5 \
            --max-time 10 \
            http://127.0.0.1:8000/health/ready >/dev/null &&
            response="$(docker compose -f "$COMPOSE_FILE" exec -T worker \
                celery -A agentic_data_analyst.celery_app:celery_app \
                inspect ping --timeout=5 2>/dev/null)" &&
            grep -q pong <<<"$response" &&
            curl --fail --silent --connect-timeout 5 \
                --max-time 10 \
                "$PUBLIC_URL/api/health/ready" >/dev/null; then
            return 0
        fi

        sleep 5
    done

    return 1
}
  retry || die "rollback applied but readiness did not recover; inspect services manually"
  printf '%s\n' "$PREVIOUS_COMMIT" >"$BACKUP_ROOT/.current-deployment.tmp"; chmod 600 "$BACKUP_ROOT/.current-deployment.tmp"; mv "$BACKUP_ROOT/.current-deployment.tmp" "$BACKUP_ROOT/current-deployment"
  log "Application rollback complete (${PREVIOUS_COMMIT:-unknown}); database was not restored or downgraded."
  exit 0
fi

previous_commit="$(git rev-parse HEAD)"
if [[ -f "$BACKUP_ROOT/current-deployment" ]]; then
  previous_commit="$(<"$BACKUP_ROOT/current-deployment")"
  [[ "$previous_commit" =~ ^[0-9a-f]{40,64}$ ]] || die "deployed-commit marker is invalid"
fi
remote="$(git remote get-url origin)"; repo="${remote%.git}"; repo="${repo#https://github.com/}"; repo="${repo#git@github.com:}"
[[ "$repo" == */* && "$repo" != *://* ]] || die "origin must be a GitHub URL"
log "Fetching origin/main"; git fetch --prune origin main
target="$(git rev-parse origin/main)"
runs="$(curl --fail --silent --show-error --connect-timeout 10 --max-time 30 -H 'Accept: application/vnd.github+json' -H 'X-GitHub-Api-Version: 2022-11-28' "https://api.github.com/repos/$repo/actions/runs?head_sha=$target&branch=main&per_page=100")" || die "GitHub CI status unavailable; refusing deployment"
jq -e --arg sha "$target" '[.workflow_runs[] | select(.head_sha == $sha and .path == ".github/workflows/ci.yml" and .event != "pull_request")] | sort_by(.created_at, .run_attempt) | last | (.status == "completed" and .conclusion == "success")' >/dev/null <<<"$runs" || die "latest CI run for exact target commit $target is missing or unsuccessful"
log "CI passed for $target; checking out release"
(
    umask 022
    git reset --hard "$target"
)
docker compose -f "$COMPOSE_FILE" config -q
release="$(date -u +'%Y%m%dT%H%M%SZ')-$target"; release_dir="$BACKUP_ROOT/releases/$release"
[[ ! -e "$release_dir" ]] || die "release artifact directory already exists: $release"
mkdir -p "$release_dir"; chmod 700 "$release_dir"
previous_image_id=""

for service in api worker beat; do
    container_id="$(docker compose -f "$COMPOSE_FILE" ps -q "$service")"
    [[ -n "$container_id" ]] || die "$service container not running"

    running_image="$(docker inspect --format '{{.Image}}' "$container_id")"

    if [[ -z "$previous_image_id" ]]; then
        previous_image_id="$running_image"
    elif [[ "$previous_image_id" != "$running_image" ]]; then
        die "Application containers use different images; inspect before deployment"
    fi
done

docker image tag "$previous_image_id" \
    "agentic-data-analyst-prod:rollback-$release"
printf "PREVIOUS_COMMIT='%s'\nPREVIOUS_IMAGE_ID='%s'\nTARGET_COMMIT='%s'\n" "$previous_commit" "$previous_image_id" "$target" >"$release_dir/metadata"; chmod 600 "$release_dir/metadata"
log "Creating pre-deployment PostgreSQL backup"
DEPLOY_BACKUP_RETENTION_DAYS=30 bash "$ROOT/deploy/backup.sh" --once
log "Building backend image with BuildKit cache"; DOCKER_BUILDKIT=1 docker compose -f "$COMPOSE_FILE" build api
log "Checking application import inside the new Docker image"

docker compose -f "$COMPOSE_FILE" run --rm --no-deps api \
    python -c 'from agentic_data_analyst.api import app; print("API import successful")'

log "Building frontend"; (cd frontend && npm ci --no-audit --no-fund && npm run build)
[[ -s frontend/dist/index.html ]] || die "frontend build produced no index.html"
stage="${FRONTEND_ROOT}.deploy-$release"; [[ ! -e "$stage" ]] || die "frontend staging directory already exists: $stage"; mkdir -p "$stage"; cp -a frontend/dist/. "$stage/"
log "Setting public frontend file permissions"
find "$stage" -type d -exec chmod 755 {} +
find "$stage" -type f -exec chmod 644 {} +

log "Applying forward database migrations without stopping the running API"
if ! docker compose -f "$COMPOSE_FILE" run --rm --no-deps api alembic upgrade head; then die "migration failed; rollout stopped. Inspect schema and migration state manually; no automatic downgrade is attempted."; fi
log "Switching frontend; recreating api, worker, beat only"
[[ ! -d "$FRONTEND_ROOT" ]] || mv "$FRONTEND_ROOT" "$release_dir/frontend"
mv "$stage" "$FRONTEND_ROOT"
docker compose -f "$COMPOSE_FILE" up -d \
    --no-build --no-deps --force-recreate api worker beat
retry() { local label="$1" attempts="$2" delay="$3"; shift 3; local i; for ((i=1;i<=attempts;i++)); do if "$@"; then log "$label ready"; return 0; fi; log "$label check $i/$attempts failed; retrying in ${delay}s"; sleep "$delay"; done; return 1; }
http_ready() { curl --fail --silent --show-error --connect-timeout 5 --max-time 10 "$1" >/dev/null; }
container_running() { docker compose -f "$COMPOSE_FILE" ps --status running --services | grep -qx "$1"; }
worker_ready() {
    local response

    response="$(docker compose -f "$COMPOSE_FILE" exec -T worker \
        celery -A agentic_data_analyst.celery_app:celery_app \
        inspect ping --timeout=5 2>/dev/null)" || return 1

    grep -q pong <<<"$response"
}
retry "Backend readiness" 18 5 http_ready http://127.0.0.1:8000/health/ready || die "backend readiness timed out"
retry "Worker availability" 12 5 worker_ready || die "Celery worker unavailable"
retry "Public frontend" 12 5 http_ready "$PUBLIC_URL/" || die "frontend unavailable"
retry "Public HTTPS API readiness" 18 5 http_ready "$PUBLIC_URL/api/health/ready" || die "public readiness timed out"
for service in api worker beat; do container_running "$service" || die "$service container is not running"; done
docker compose -f "$COMPOSE_FILE" ps
printf '%s\n' "$target" >"$BACKUP_ROOT/.current-deployment.tmp"; chmod 600 "$BACKUP_ROOT/.current-deployment.tmp"; mv "$BACKUP_ROOT/.current-deployment.tmp" "$BACKUP_ROOT/current-deployment"
log "Deployment succeeded: $target"
