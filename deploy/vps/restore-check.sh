#!/usr/bin/env bash
# Monthly restore drill: loads the newest dump into a scratch database, counts a few tables, then drops it.
# Never touches the live "crm" database. Usage: ./restore-check.sh [dump-file]
set -euo pipefail
cd "$(dirname "$0")"
dump="${1:-$(ls -1t backups/crm-*.dump | head -1)}"
echo "restoring $dump into crm_restore_check"
psql() { docker compose exec -T postgres psql -U postgres -v ON_ERROR_STOP=1 "$@"; }
psql -c "DROP DATABASE IF EXISTS crm_restore_check" -c "CREATE DATABASE crm_restore_check"
docker compose exec -T postgres pg_restore -U postgres -d crm_restore_check --no-owner < "$dump"
psql -d crm_restore_check -c "SELECT (SELECT count(*) FROM workspaces) AS companies, (SELECT count(*) FROM users) AS logins, (SELECT count(*) FROM leads) AS leads, (SELECT version_num FROM alembic_version LIMIT 1) AS schema"
psql -c "DROP DATABASE crm_restore_check"
echo "restore check passed"
