#!/usr/bin/env bash
# Writes /opt/crm/.env and /opt/crm/app.env from the examples, with every random secret filled in and the server IP worked out.
# Usage: ./generate-secrets.sh [server-ip]
set -euo pipefail
cd "$(dirname "$0")"
for f in .env app.env; do [ -e "$f" ] && { echo "$f already exists; not touching anything." >&2; exit 1; }; done
ip="${1:-$(curl -fsS4 https://api.ipify.org || hostname -I | awk '{print $1}')}"
dashed="${ip//./-}"
rand() { openssl rand -base64 48 | tr -d '/+=\n' | cut -c1-48; }
fernet() { openssl rand -base64 32 | tr '+/' '-_'; }
umask 077
sed -e "s/^SERVER_IP=.*/SERVER_IP=$ip/" \
    -e "s/^WEB_HOST=.*/WEB_HOST=$dashed.sslip.io/" \
    -e "s/^ADMIN_HOST=.*/ADMIN_HOST=admin.$dashed.sslip.io/" \
    -e "s|^POSTGRES_SUPERUSER_PASSWORD=.*|POSTGRES_SUPERUSER_PASSWORD=$(rand)|" \
    -e "s|^POSTGRES_APP_PASSWORD=.*|POSTGRES_APP_PASSWORD=$(rand)|" \
    env.example > .env
sed -e "s|^SECRET_KEY=.*|SECRET_KEY=$(rand)|" \
    -e "s|^JWT_SECRET=.*|JWT_SECRET=$(rand)|" \
    -e "s|^ADMIN_JWT_SECRET=.*|ADMIN_JWT_SECRET=$(rand)|" \
    -e "s|^ENCRYPTION_KEY=.*|ENCRYPTION_KEY=$(fernet)|" \
    app.env.example > app.env
echo "Wrote .env and app.env for https://$dashed.sslip.io (admin: https://admin.$dashed.sslip.io)."
echo "Still to fill by hand: ACME_EMAIL in .env, and email/AI keys in app.env if you use them."
echo "Copy ENCRYPTION_KEY from app.env somewhere safe OFF the server."
