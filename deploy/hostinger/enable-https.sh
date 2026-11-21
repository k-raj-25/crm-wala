#!/usr/bin/env bash
# HTTPS (Let's Encrypt) for both addresses, the nginx site, and coturn for calls. Run as root after DNS points here:
#   bash deploy/hostinger/enable-https.sh you@example.com
# Safe to run again (e.g. after changing a domain in .env). Certificates renew by themselves (certbot's systemd timer).
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Run as root."; exit 1; }
cd "$(dirname "$0")"
[ -f .env ] || { echo "Run generate-env.sh first."; exit 1; }
val() { grep -m1 "^$1=" .env | cut -d= -f2-; }
export APP_DOMAIN="$(val APP_DOMAIN)" ADMIN_DOMAIN="$(val ADMIN_DOMAIN)" PUBLIC_IP="$(val PUBLIC_IP)" CHAT_TURN_SECRET="$(val CHAT_TURN_SECRET)"
EMAIL="${1:-}"
[ -n "$APP_DOMAIN" ] && [ -n "$ADMIN_DOMAIN" ] && [ -n "$PUBLIC_IP" ] && [ -n "$CHAT_TURN_SECRET" ] || { echo "APP_DOMAIN, ADMIN_DOMAIN, PUBLIC_IP and CHAT_TURN_SECRET must be set in .env"; exit 1; }

echo "==> Checking DNS"
for d in "$APP_DOMAIN" "$ADMIN_DOMAIN"; do
  got="$(getent ahostsv4 "$d" | awk 'NR==1{print $1}')"
  if [ "$got" != "$PUBLIC_IP" ]; then
    echo "  $d points to '${got:-nothing}', not $PUBLIC_IP. Add an A record for it and wait a few minutes."; exit 1
  fi
  echo "  $d -> $got"
done

install -m 644 nginx/crmwala-proxy.conf /etc/nginx/snippets/crmwala-proxy.conf
mkdir -p /var/www/certbot

if [ ! -f /etc/letsencrypt/live/crmwala/fullchain.pem ] || ! openssl x509 -in /etc/letsencrypt/live/crmwala/cert.pem -noout -text | grep -q "DNS:${ADMIN_DOMAIN}"; then
  echo "==> Getting the certificate (HTTP challenge)"
  cat > /etc/nginx/sites-available/crmwala.conf <<EOF
server {
    listen 80;
    listen [::]:80;
    server_name ${APP_DOMAIN} ${ADMIN_DOMAIN};
    location /.well-known/acme-challenge/ { root /var/www/certbot; }
    location / { return 503; }
}
EOF
  ln -sf /etc/nginx/sites-available/crmwala.conf /etc/nginx/sites-enabled/crmwala.conf
  nginx -t && systemctl reload nginx
  if [ -n "$EMAIL" ]; then reg=(-m "$EMAIL"); else reg=(--register-unsafely-without-email); fi
  certbot certonly --webroot -w /var/www/certbot --cert-name crmwala -d "$APP_DOMAIN" -d "$ADMIN_DOMAIN" \
    --agree-tos --non-interactive --expand "${reg[@]}"
fi

echo "==> nginx site"
envsubst '${APP_DOMAIN} ${ADMIN_DOMAIN}' < nginx/crmwala.conf.template > /etc/nginx/sites-available/crmwala.conf
# nginx 1.25.1+ (Ubuntu 26.04) wants "http2 on;"; the old "listen ... ssl http2" still works there but warns. Ubuntu 24.04's 1.24 only knows the old form.
NGINX_VER="$(nginx -v 2>&1 | grep -oE '[0-9]+\.[0-9]+\.[0-9]+')"
if [ "$(printf '%s\n1.25.1\n' "$NGINX_VER" | sort -V | head -1)" = "1.25.1" ]; then
  sed -E -i 's/(listen [^;]*443 ssl) http2;/\1;/; s/(listen \[::\]:443 ssl;)/\1\n    http2 on;/' /etc/nginx/sites-available/crmwala.conf
fi
ln -sf /etc/nginx/sites-available/crmwala.conf /etc/nginx/sites-enabled/crmwala.conf
nginx -t
systemctl enable nginx
systemctl reload nginx

echo "==> Renewal hook: reload nginx, give coturn its copy of the certificate"
mkdir -p /etc/letsencrypt/renewal-hooks/deploy
cat > /etc/letsencrypt/renewal-hooks/deploy/crmwala.sh <<'EOF'
#!/bin/sh
# coturn runs as "turnserver" and can't read /etc/letsencrypt/live, so it gets its own copy.
set -e
install -d -m 750 -o turnserver -g turnserver /etc/coturn/certs
install -m 640 -o turnserver -g turnserver /etc/letsencrypt/live/crmwala/fullchain.pem /etc/coturn/certs/fullchain.pem
install -m 600 -o turnserver -g turnserver /etc/letsencrypt/live/crmwala/privkey.pem /etc/coturn/certs/privkey.pem
systemctl reload nginx || true
systemctl restart coturn || true
EOF
chmod 755 /etc/letsencrypt/renewal-hooks/deploy/crmwala.sh

echo "==> coturn"
LOCAL_IP="$(ip -4 route get 1.1.1.1 | awk '{for (i = 1; i < NF; i++) if ($i == "src") print $(i + 1)}')"
export LOCAL_IP="${LOCAL_IP:-$PUBLIC_IP}"
envsubst '${PUBLIC_IP} ${LOCAL_IP} ${APP_DOMAIN} ${CHAT_TURN_SECRET}' < coturn/turnserver.conf.template > /etc/turnserver.conf
chown root:turnserver /etc/turnserver.conf
chmod 640 /etc/turnserver.conf
[ -f /etc/default/coturn ] && sed -i 's/^#\?TURNSERVER_ENABLED=.*/TURNSERVER_ENABLED=1/' /etc/default/coturn
systemctl enable coturn
/etc/letsencrypt/renewal-hooks/deploy/crmwala.sh
sleep 2
systemctl is-active --quiet coturn && echo "  coturn running" || { echo "  coturn failed to start: journalctl -u coturn -n 50"; exit 1; }

echo
echo "HTTPS is on: https://${APP_DOMAIN} and https://${ADMIN_DOMAIN}"
