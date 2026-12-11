#!/usr/bin/env bash
set -Eeuo pipefail
IFS=$'\n\t'
umask 077
ROOT="$(git rev-parse --show-toplevel 2>/dev/null)" || { echo "ERROR: run inside repository" >&2; exit 1; }
cd "$ROOT"
COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.prod.yml}"
BACKUP_DIR="${BACKUP_DIR:-$HOME/deployment-backups/database}"
RETENTION_DAYS="${DEPLOY_BACKUP_RETENTION_DAYS:-7}"
log() { printf '[%s] %s\n' "$(date -u +'%Y-%m-%dT%H:%M:%SZ')" "$*"; }
die() { log "ERROR: $*" >&2; exit 1; }
[[ "${1:---once}" == --once && $# -le 1 ]] || { echo "Usage: backup.sh --once" >&2; exit 2; }
[[ "$RETENTION_DAYS" =~ ^[1-9][0-9]*$ ]] || die "retention days must be a positive integer"
for cmd in docker flock sha256sum; do command -v "$cmd" >/dev/null || die "required command missing: $cmd"; done
docker compose version >/dev/null 2>&1 || die "Docker Compose plugin required"
[[ -f "$COMPOSE_FILE" && -f .env ]] || die "production Compose file or .env missing"
mkdir -p "$BACKUP_DIR"; chmod 700 "$BACKUP_DIR"
exec 9>"$BACKUP_DIR/.backup.lock"; flock -n 9 || die "another database backup is running"
stamp="$(date -u +'%Y%m%dT%H%M%SZ')"; partial="$BACKUP_DIR/.database-$stamp.dump.partial"; final="$BACKUP_DIR/database-$stamp.dump"
trap '[[ ! -e "$partial" ]] || rm -f -- "$partial"' EXIT
log "Creating PostgreSQL custom-format archive"
docker compose -f "$COMPOSE_FILE" exec -T db sh -c 'pg_dump -Fc -U "$POSTGRES_USER" -d "$POSTGRES_DB"' >"$partial"
[[ -s "$partial" ]] || die "pg_dump produced an empty archive"
docker compose -f "$COMPOSE_FILE" exec -T db \
  pg_restore --list < "$partial" >/dev/null \
  || die "pg_restore could not validate archive"
chmod 600 "$partial"; mv -- "$partial" "$final"
find "$BACKUP_DIR" -maxdepth 1 -type f -name 'database-*.dump' -mtime "+$RETENTION_DAYS" -delete
checksum="$(sha256sum "$final" | awk '{print $1}')"
log "Validated backup saved at $final (sha256 $checksum); retention is ${RETENTION_DAYS} days"
