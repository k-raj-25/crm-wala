#!/usr/bin/env bash
# Writes deploy/hostinger/.env with fresh random secrets. Asks for the two web addresses.
#   bash deploy/hostinger/generate-env.sh
# Refuses to overwrite an existing .env: a new ENCRYPTION_KEY or database password would lock you out of your data.
set -euo pipefail
cd "$(dirname "$0")"
[ -f .env ] && { echo ".env already exists. Edit it by hand (nano deploy/hostinger/.env)."; exit 1; }

rand() { openssl rand -hex "${1:-32}"; }
fernet() { openssl rand -base64 32 | tr '+/' '-_'; }   # 32 random bytes, url-safe base64 = a Fernet key

read -rp "Customer app address (e.g. crm.example.com): " APP_DOMAIN
APP_DOMAIN="${APP_DOMAIN#https://}"; APP_DOMAIN="${APP_DOMAIN%/}"
read -rp "Super Admin address [admin.${APP_DOMAIN}]: " ADMIN_DOMAIN
ADMIN_DOMAIN="${ADMIN_DOMAIN:-admin.${APP_DOMAIN}}"
PUBLIC_IP="$(curl -4fsS https://api.ipify.org || true)"
read -rp "This server's public IPv4 [${PUBLIC_IP}]: " ip
PUBLIC_IP="${ip:-$PUBLIC_IP}"

APP_DB_PASSWORD="$(rand 24)"
sed \
  -e "s|^APP_DOMAIN=.*|APP_DOMAIN=${APP_DOMAIN}|" \
  -e "s|^ADMIN_DOMAIN=.*|ADMIN_DOMAIN=${ADMIN_DOMAIN}|" \
  -e "s|^WEB_ORIGIN=.*|WEB_ORIGIN=https://${APP_DOMAIN}|" \
  -e "s|^ADMIN_ORIGIN=.*|ADMIN_ORIGIN=https://${ADMIN_DOMAIN}|" \
  -e "s|^API_ORIGIN=.*|API_ORIGIN=https://${APP_DOMAIN}|" \
  -e "s|^PUBLIC_IP=.*|PUBLIC_IP=${PUBLIC_IP}|" \
  -e "s|^SECRET_KEY=.*|SECRET_KEY=$(rand)|" \
  -e "s|^JWT_SECRET=.*|JWT_SECRET=$(rand)|" \
  -e "s|^ADMIN_JWT_SECRET=.*|ADMIN_JWT_SECRET=$(rand)|" \
  -e "s|^ENCRYPTION_KEY=.*|ENCRYPTION_KEY=$(fernet)|" \
  -e "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(rand 24)|" \
  -e "s|^APP_DB_PASSWORD=.*|APP_DB_PASSWORD=${APP_DB_PASSWORD}|" \
  -e "s|^DATABASE_URL=.*|DATABASE_URL=postgresql+psycopg://crm_app:${APP_DB_PASSWORD}@postgres:5432/crm|" \
  -e "s|^CHAT_TURN_SECRET=.*|CHAT_TURN_SECRET=$(rand)|" \
  -e "s|crm\.example\.com|${APP_DOMAIN}|g" \
  env.example > .env
chmod 600 .env

echo
echo "Wrote deploy/hostinger/.env (readable by root only). Keep a copy of it in your password manager:"
echo "without ENCRYPTION_KEY and the database passwords a backup can't be used."
echo "Optional now: email (EMAIL_PROVIDER), AI keys, Razorpay keys. Next: point DNS at ${PUBLIC_IP}, then run deploy.sh."
