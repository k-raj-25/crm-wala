#!/bin/bash
# Runs once, the first time the Postgres volume is created (same idea as infra/postgres/init.sql, with a real password).
# The app connects as crm_app, a NON-superuser that can't bypass row-level security, so tenant isolation always holds.
set -euo pipefail
psql -v ON_ERROR_STOP=1 --username postgres -v pw="$APP_DB_PASSWORD" <<'SQL'
CREATE ROLE crm_app LOGIN PASSWORD :'pw' NOSUPERUSER NOCREATEROLE NOCREATEDB NOBYPASSRLS;
CREATE DATABASE crm OWNER crm_app;
SQL
