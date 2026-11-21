#!/usr/bin/env bash
# One-time preparation of a fresh Ubuntu 24.04 or 26.04 server (Hostinger KVM 1). Run as root:
#   bash deploy/hostinger/setup-server.sh
# Safe to run again. It does not touch SSH settings (so it can't lock you out); the guide covers SSH keys.
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Run as root (sudo -i first)."; exit 1; }
DATA_DIR="${DATA_DIR:-/srv/crmwala}"
SWAP_GB="${SWAP_GB:-2}"
export DEBIAN_FRONTEND=noninteractive

echo "==> Updates, time zone, basic tools"
apt-get update -y
apt-get upgrade -y
apt-get install -y ca-certificates curl gnupg git ufw fail2ban unattended-upgrades nginx certbot coturn gettext-base cron openssl
timedatectl set-timezone "${TZ_NAME:-Asia/Kolkata}" || true
dpkg-reconfigure -f noninteractive unattended-upgrades || true

echo "==> ${SWAP_GB} GB swap (a safety net for builds and busy moments, not extra RAM)"
if ! swapon --show | grep -q /swapfile; then
  fallocate -l "${SWAP_GB}G" /swapfile
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi
cat > /etc/sysctl.d/90-crmwala.conf <<'EOF'
vm.swappiness=10
vm.vfs_cache_pressure=50
EOF
sysctl --system >/dev/null

echo "==> Docker Engine (official repository)"
if ! command -v docker >/dev/null; then
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update -y
  apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
systemctl enable --now docker

echo "==> Firewall: SSH, web, TURN"
ufw default deny incoming
ufw default allow outgoing
ufw allow OpenSSH
ufw allow 80/tcp
ufw allow 443/tcp
ufw allow 3478/tcp
ufw allow 3478/udp
ufw allow 5349/tcp
ufw allow 5349/udp
ufw allow 49160:49659/udp
ufw --force enable
systemctl enable --now fail2ban

echo "==> Folders"
mkdir -p "$DATA_DIR/uploads" "$DATA_DIR/backups/db" /var/www/certbot
chown -R 10001:10001 "$DATA_DIR/uploads"   # the app user inside the API image
chmod 700 "$DATA_DIR/backups"

# coturn stays off until enable-https.sh has written its config and certificate.
systemctl disable --now coturn 2>/dev/null || true
rm -f /etc/nginx/sites-enabled/default

echo "==> Server helper for the Admin panel (backups on a schedule, restores, deploys, logs, monitoring)"
bash "$(dirname "$0")/install-ops-agent.sh"

echo
echo "Done. Next: bash deploy/hostinger/generate-env.sh (see docs/DEPLOY_HOSTINGER.md, step 4)."
free -h
