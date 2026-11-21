#!/usr/bin/env bash
# One-time: lets GitHub deploy to this server. Run as root after the first deploy works by hand:
#   bash deploy/hostinger/setup-runner.sh
# It makes a normal (non-root) user "crmdeploy" for the GitHub Actions runner, lets that user run Docker and own the
# CRM folder, and prints the few commands that install the runner itself (they need a token from the GitHub page).
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Run as root."; exit 1; }
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$HERE/../.." && pwd)"
val() { grep -m1 "^$1=" "$HERE/.env" | cut -d= -f2-; }
DATA_DIR="$(val DATA_DIR)"; DATA_DIR="${DATA_DIR:-/srv/crmwala}"

id crmdeploy >/dev/null 2>&1 || adduser --disabled-password --gecos "GitHub deploy runner" crmdeploy
usermod -aG docker crmdeploy

# The runner updates the code and runs deploy.sh, so it owns the checkout and the backup folder.
# (Docker itself is root-equivalent: anyone in the docker group can control the server. Only this user, and only the
# workflows of this repository's default branch, ever run here. See "Automatic deploys" in docs/DEPLOY_HOSTINGER.md.)
chown -R crmdeploy:crmdeploy "$REPO_DIR"
chown -R crmdeploy:crmdeploy "$DATA_DIR/backups"
# root keeps working in the same checkout: git refuses folders owned by someone else unless told it is fine
git config --global --add safe.directory "$REPO_DIR" || true

echo
echo "User crmdeploy is ready. Now install the GitHub runner (about 5 minutes):"
echo "  1. GitHub > repository > Settings > Actions > Runners > New self-hosted runner > Linux, x64."
echo "     Keep that page open: it shows the exact commands and a token that expires in an hour."
echo "  2. On this server:  su - crmdeploy"
echo "  3. Run the page's Download commands (they make a folder and unpack the runner)."
echo "  4. Run the page's Configure command, adding:  --labels crm-vps --name crm-vps --unattended"
echo "  5. Back as root (exit), install it as a service that starts at boot:"
echo "       cd /home/crmdeploy/<runner folder> && ./svc.sh install crmdeploy && ./svc.sh start"
echo "     (If it asks for missing libraries first, run ./bin/installdependencies.sh as root.)"
echo "  6. GitHub > Settings > Secrets and variables > Actions > Variables > New: AUTO_DEPLOY = true"
