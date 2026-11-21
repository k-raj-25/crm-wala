#!/usr/bin/env bash
# Nightly backup: a compressed Postgres dump (checked after writing), kept KEEP_DAYS days on this server.
# With rclone set up (RCLONE_REMOTE in .env, e.g. r2:crmwala-backups) it also copies the dumps and the uploaded files
# off the server. Without an off-site copy, a dead disk or a deleted VPS loses everything, so set one up (see the guide).
#   bash deploy/hostinger/backup.sh            database + uploads off-site (the server helper runs this nightly)
#   bash deploy/hostinger/backup.sh --db-only  database only (deploy.sh runs this before each release)
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
val() { grep -m1 "^$1=" "$HERE/.env" | cut -d= -f2-; }
DATA_DIR="$(val DATA_DIR)"; DATA_DIR="${DATA_DIR:-/srv/crmwala}"
KEEP_DAYS="${BACKUP_KEEP_DAYS:-$(val BACKUP_KEEP_DAYS)}"; KEEP_DAYS="${KEEP_DAYS:-14}"   # the Admin panel's setting wins
RCLONE_REMOTE="$(val RCLONE_REMOTE)"
DIR="$DATA_DIR/backups/db"
mkdir -p "$DIR"
dc() { docker compose -f "$HERE/docker-compose.prod.yml" --env-file "$HERE/.env" "$@"; }

ts="$(date +%Y%m%d-%H%M%S)"
out="$DIR/crm-$ts.dump"
dc exec -T postgres pg_dump -U postgres -Fc crm > "$out.part"
# A dump that can't be listed can't be restored: fail loudly instead of keeping a broken file.
dc exec -T postgres pg_restore -l < "$out.part" > /dev/null
mv "$out.part" "$out"
chmod 600 "$out"
find "$DIR" -name 'crm-*.dump' -mtime +"$KEEP_DAYS" -delete
echo "Database backup: $out ($(du -h "$out" | cut -f1))"

if [ "${1:-}" != "--db-only" ] && [ -n "$RCLONE_REMOTE" ]; then
  command -v rclone >/dev/null || { echo "RCLONE_REMOTE is set but rclone isn't installed (apt install rclone)."; exit 1; }
  rclone copy "$DIR" "$RCLONE_REMOTE/db" --max-age 48h
  rclone delete "$RCLONE_REMOTE/db" --min-age "$((KEEP_DAYS * 2))d" || true
  rclone sync "$DATA_DIR/uploads" "$RCLONE_REMOTE/uploads" --transfers 2 --checkers 4
  echo "Copied off-site to $RCLONE_REMOTE"
fi
