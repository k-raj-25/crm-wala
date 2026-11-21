#!/usr/bin/env bash
# Installs the server helper behind the Admin panel's Server pages (backups, restores, deploys, logs, monitoring) as a
# systemd service that starts on boot and restarts itself if it ever stops. setup-server.sh runs this; safe to run again.
#   sudo bash deploy/hostinger/install-ops-agent.sh
# It replaces any nightly backup line you added to root's crontab by hand: the helper runs the backup on the schedule
# set in Admin > Backups (02:30 by default).
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Run as root: sudo bash $0"; exit 1; }
HERE="$(cd "$(dirname "$0")" && pwd)"
val() { grep -m1 "^$1=" "$HERE/.env" 2>/dev/null | cut -d= -f2- || true; }
DATA_DIR="$(val DATA_DIR)"; DATA_DIR="${DATA_DIR:-/srv/crmwala}"
command -v python3 >/dev/null || apt-get install -y python3

# Folders the API container mounts; the helper fixes their owners again on every start.
install -d -m 755 -o root -g root "$DATA_DIR/ops" "$DATA_DIR/ops/out" "$DATA_DIR/ops/out/jobs"
install -d -m 755 -o 10001 -g 10001 "$DATA_DIR/ops/inbox"
install -d -m 700 -o 10001 -g 10001 "$DATA_DIR/ops/inbox/requests"
install -d -m 750 -o root -g 10001 "$DATA_DIR/ops/out/downloads"

cat > /etc/systemd/system/crmwala-ops.service <<UNIT
[Unit]
Description=CRM Wala server helper (Admin panel backups, restores, deploys, logs, monitoring)
After=docker.service network-online.target
Wants=docker.service network-online.target

[Service]
Type=simple
Environment=CRM_DATA_DIR=$DATA_DIR
Environment=PYTHONUNBUFFERED=1
ExecStart=/usr/bin/python3 $HERE/ops_agent.py
Restart=always
RestartSec=5
# Long tasks (restore, deploy) are children of this service: stopping it must not cut them off half way.
KillMode=process
TimeoutStopSec=30
Nice=5

[Install]
WantedBy=multi-user.target
UNIT

systemctl daemon-reload
systemctl enable crmwala-ops >/dev/null 2>&1
systemctl restart crmwala-ops

# The helper now does the nightly backup; drop the old cron line so it doesn't run twice.
if crontab -l 2>/dev/null | grep -q 'deploy/hostinger/backup.sh'; then
  crontab -l | grep -v 'deploy/hostinger/backup.sh' | crontab -
  echo "Removed the old backup line from root's crontab (the helper runs backups now)."
fi
sleep 3
systemctl is-active --quiet crmwala-ops && echo "Server helper running. Admin panel > Server shows it within a minute." \
  || { echo "The server helper didn't start:"; journalctl -u crmwala-ops -n 30 --no-pager; exit 1; }
