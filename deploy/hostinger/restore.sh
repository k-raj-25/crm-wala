#!/usr/bin/env bash
# Puts a backup back. REPLACES the live database, so it asks first. Run as root on the server:
#   bash deploy/hostinger/restore.sh /srv/crmwala/backups/db/crm-20261120-023000.dump
# Uploaded files are not touched (copy them back from the off-site copy with rclone if the disk was lost).
# The dump only works with the same ENCRYPTION_KEY it was made under (integration tokens and 2FA secrets are encrypted).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
DUMP="${1:?Give the .dump file to restore}"
[ -f "$DUMP" ] || { echo "No such file: $DUMP"; exit 1; }
dc() { docker compose -f "$HERE/docker-compose.prod.yml" --env-file "$HERE/.env" "$@"; }

read -rp "This replaces ALL current CRM data with $DUMP. Type RESTORE to go on: " ok
[ "$ok" = "RESTORE" ] || { echo "Stopped."; exit 1; }

echo "==> Safety copy of the current database first"
bash "$HERE/backup.sh" --db-only

dc stop api worker web admin
dc exec -T postgres psql -U postgres -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS crm WITH (FORCE)" -c "CREATE DATABASE crm OWNER crm_app"
dc exec -T postgres pg_restore -U postgres -d crm --exit-on-error < "$DUMP"
echo "==> Bringing the database up to this code's migrations"
dc run --rm migrate
dc up -d --no-build api worker web admin
echo "Restored. Check: bash $HERE/status.sh"
