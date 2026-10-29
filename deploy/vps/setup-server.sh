#!/usr/bin/env bash
# One-time hardening + Docker install for a fresh Ubuntu 24.04 VPS. Run as root:
#   curl -fsSL https://raw.githubusercontent.com/k-raj-25/crm-wala/<branch>/deploy/vps/setup-server.sh -o setup.sh && bash setup.sh
# Safe to run again. It never turns off password login until the deploy user has a working SSH key.
set -euo pipefail
DEPLOY_USER="${DEPLOY_USER:-deploy}"
APP_DIR=/opt/crm
[ "$(id -u)" = 0 ] || { echo "run as root" >&2; exit 1; }
. /etc/os-release
[ "$ID" = ubuntu ] || { echo "expected Ubuntu, found $PRETTY_NAME" >&2; exit 1; }
step() { echo; echo "==> $*"; }

step "System updates, firewall tools, automatic security patches"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get -yq -o Dpkg::Options::=--force-confold full-upgrade
apt-get install -yq ca-certificates curl gnupg ufw fail2ban unattended-upgrades rclone cron
dpkg-reconfigure -f noninteractive unattended-upgrades
timedatectl set-timezone Asia/Kolkata || true
timedatectl set-ntp true || true

step "2 GB swap (used only when memory runs short)"
if ! swapon --show | grep -q /swapfile; then
  fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi
cat > /etc/sysctl.d/90-crm.conf <<SYSCTL
vm.swappiness=10
vm.vfs_cache_pressure=50
SYSCTL
sysctl --system >/dev/null

step "Docker Engine + Compose plugin"
if ! command -v docker >/dev/null; then
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $VERSION_CODENAME stable" > /etc/apt/sources.list.d/docker.list
  apt-get update -q
  apt-get install -yq docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
mkdir -p /etc/docker
cat > /etc/docker/daemon.json <<JSON
{ "log-driver": "json-file", "log-opts": { "max-size": "10m", "max-file": "3" } }
JSON
systemctl enable --now docker
systemctl restart docker

step "Deploy user '$DEPLOY_USER' (SSH key login, runs Docker)"
id "$DEPLOY_USER" >/dev/null 2>&1 || adduser --disabled-password --gecos "" "$DEPLOY_USER"
usermod -aG docker,sudo "$DEPLOY_USER"
echo "$DEPLOY_USER ALL=(ALL) NOPASSWD:ALL" > "/etc/sudoers.d/90-$DEPLOY_USER" && chmod 440 "/etc/sudoers.d/90-$DEPLOY_USER"
install -d -m 700 -o "$DEPLOY_USER" -g "$DEPLOY_USER" "/home/$DEPLOY_USER/.ssh"
keys="/home/$DEPLOY_USER/.ssh/authorized_keys"
touch "$keys"
[ -s /root/.ssh/authorized_keys ] && sort -u /root/.ssh/authorized_keys "$keys" -o "$keys"
[ -n "${SSH_PUBKEY:-}" ] && { echo "$SSH_PUBKEY" >> "$keys"; sort -u "$keys" -o "$keys"; }
chown "$DEPLOY_USER:$DEPLOY_USER" "$keys" && chmod 600 "$keys"
install -d -o "$DEPLOY_USER" -g "$DEPLOY_USER" "$APP_DIR" "$APP_DIR/backups"

step "SSH hardening"
if [ -s "$keys" ]; then
  cat > /etc/ssh/sshd_config.d/90-crm.conf <<SSHD
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
MaxAuthTries 4
SSHD
  sshd -t && systemctl reload ssh
  echo "Password and root login are now OFF. Log in as: ssh $DEPLOY_USER@<server-ip>"
else
  echo "!! No SSH key for $DEPLOY_USER yet, so password login stays ON."
  echo "   Re-run with SSH_PUBKEY='ssh-ed25519 AAAA... you@laptop' bash setup.sh to finish hardening."
fi
cat > /etc/fail2ban/jail.d/sshd.local <<F2B
[sshd]
enabled = true
maxretry = 5
bantime = 1h
F2B
systemctl enable --now fail2ban
systemctl restart fail2ban

step "Firewall: only SSH, HTTP and HTTPS"
ufw default deny incoming
ufw default allow outgoing
ufw allow OpenSSH
ufw allow 80/tcp
ufw allow 443/tcp
ufw allow 443/udp
ufw --force enable

step "Nightly backup at 2:00 and a daily disk/swap check"
cat > /etc/cron.d/crm <<CRON
SHELL=/bin/bash
0 2 * * * $DEPLOY_USER cd $APP_DIR && ./backup.sh nightly >> $APP_DIR/backups/backup.log 2>&1
30 9 * * * $DEPLOY_USER cd $APP_DIR && ./health-report.sh >> $APP_DIR/backups/health.log 2>&1
CRON

echo
echo "Server ready. Next: copy deploy/vps/* to $APP_DIR, run ./generate-secrets.sh, log in to ghcr.io, then ./deploy.sh <tag>."
