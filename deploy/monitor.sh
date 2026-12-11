#!/usr/bin/env bash
set -Eeuo pipefail
IFS=$'\n\t'
umask 077

ROOT="$(git rev-parse --show-toplevel 2>/dev/null)" || {
    echo "ERROR: run inside repository" >&2
    exit 1
}

cd "$ROOT"

COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.prod.yml}"
PUBLIC_URL="${PUBLIC_URL:-https://agentic-data-analyst.centralindia.cloudapp.azure.com}"
LOG_DIR="${MONITOR_LOG_DIR:-$HOME/deployment-logs}"
MAX_LOGS="${MONITOR_LOG_RETENTION:-30}"

mkdir -p "$LOG_DIR"
chmod 700 "$LOG_DIR"

logfile="$LOG_DIR/monitor-$(date -u +'%Y%m%d').log"

exec 9>"$LOG_DIR/.monitor.lock"
flock -n 9 || exit 0

fail=0

record() {
    printf '[%s] %s\n' \
        "$(date -u +'%Y-%m-%dT%H:%M:%SZ')" "$*" |
        tee -a "$logfile"
}

check() {
    local label="$1"
    shift

    if "$@" >/dev/null 2>&1; then
        record "OK $label"
    else
        record "FAIL $label"
        fail=1
    fi
}

# Invoked indirectly through the check helper.
# shellcheck disable=SC2329,SC2317
required_services_running() {
    local running service

    running="$(docker compose -f "$COMPOSE_FILE" ps --status running --services)" || return 1

    for service in api worker beat db redis; do
        grep -qx "$service" <<<"$running" || return 1
    done
}

# Invoked indirectly through the check helper.
# shellcheck disable=SC2329,SC2317
worker_responds() {
    local response

    response="$(docker compose -f "$COMPOSE_FILE" exec -T worker celery -A agentic_data_analyst.celery_app:celery_app inspect ping --timeout=5)" || return 1

    grep -q pong <<<"$response"
}

# Invoked indirectly through the check helper.
# shellcheck disable=SC2329,SC2317
disk_space_available() {
    local available

    available="$(df -Pk "$ROOT" | awk 'NR==2 {print $4}')" || return 1

    [[ "$available" =~ ^[0-9]+$ ]] || return 1

    (( available >= 2097152 ))
}

# Invoked indirectly through the check helper.
# shellcheck disable=SC2329,SC2317
memory_and_swap_available() {
    free -m | awk '
        NR==2 {ram=($7>=128)}
        NR==3 {swap=($2==0 || $4>0)}
        END {exit !(ram && swap)}
    '
}

check "public HTTPS homepage" \
    curl --fail --silent --show-error \
    --connect-timeout 5 --max-time 10 "$PUBLIC_URL/"

check "public API readiness" \
    curl --fail --silent --show-error \
    --connect-timeout 5 --max-time 10 \
    "$PUBLIC_URL/api/health/ready"

check "local API readiness" \
    curl --fail --silent --show-error \
    --connect-timeout 3 --max-time 8 \
    http://127.0.0.1:8000/health/ready

check "required Compose services running" required_services_running

check "worker responds" worker_responds

check "at least 2 GiB disk free" disk_space_available

check "at least 128 MiB available RAM and non-exhausted swap" \
    memory_and_swap_available

free -m | awk '
    NR==2 {ram=$7}
    NR==3 {
        printf "available_memory_mb=%s swap_total_mb=%s swap_available_mb=%s\n", ram, $2, $4
    }
' | tee -a "$logfile"

restart_limit="${MONITOR_RESTART_LIMIT:-5}"

if [[ ! "$restart_limit" =~ ^[0-9]+$ ]]; then
    record "FAIL invalid MONITOR_RESTART_LIMIT"
    fail=1
    restart_limit=5
fi

container_ids="$(docker compose -f "$COMPOSE_FILE" ps -q)" || {
    record "FAIL listing Compose containers"
    fail=1
    container_ids=""
}

while IFS= read -r id; do
    [[ -n "$id" ]] || continue

    if ! details="$(docker inspect --format '{{.Name}} {{.State.Status}} {{.RestartCount}}' "$id")"; then
        record "FAIL inspecting container $id"
        fail=1
        continue
    fi

    record "container $details"

    IFS=' ' read -r name state restarts <<<"$details"

    if [[ "$state" != running || ! "$restarts" =~ ^[0-9]+$ || "$restarts" -gt "$restart_limit" ]]; then
        record "FAIL container status/restart threshold ($name)"
        fail=1
    fi

done <<<"$container_ids"

find "$LOG_DIR" -maxdepth 1 -type f \
    -name 'monitor-*.log' -mtime "+$MAX_LOGS" -delete

exit "$fail"