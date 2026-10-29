#!/bin/sh
# Runs once, on the first start of an empty data volume. The app connects as crm_app, which is NOT a superuser and
# cannot bypass row-level security, so one company can never read another company's data.
set -eu
psql -v ON_ERROR_STOP=1 -U postgres <<SQL
CREATE ROLE crm_app LOGIN PASSWORD '${POSTGRES_APP_PASSWORD}' NOSUPERUSER NOCREATEROLE NOBYPASSRLS;
CREATE DATABASE crm OWNER crm_app;
SQL
