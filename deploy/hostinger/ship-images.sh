#!/usr/bin/env bash
# Builds the three images on YOUR computer (fast, and the server's single CPU keeps serving users) and sends them to the
# server over SSH, then deploys them there. Needs Docker and bash (Git Bash or WSL on Windows, Terminal on a Mac).
#   SERVER=root@203.0.113.10 bash deploy/hostinger/ship-images.sh
# Expect roughly 1 GB to upload on the first run; later runs send the same amount (docker save has no layer reuse),
# so on a slow connection building on the server (plain deploy.sh) can be quicker.
set -euo pipefail
: "${SERVER:?Set SERVER, e.g. SERVER=root@203.0.113.10}"
REMOTE_DIR="${REMOTE_DIR:-/opt/crm-wala}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
# The server is x86-64; Apple Silicon Macs must cross-build for it.
P=(--platform linux/amd64)

echo "==> Building on this computer"
docker build "${P[@]}" -t crmwala/api:latest backend
docker build "${P[@]}" -f deploy/node.Dockerfile --build-arg APP=web --build-arg API_URL=http://api:5000 -t crmwala/web:latest .
docker build "${P[@]}" -f deploy/node.Dockerfile --build-arg APP=admin --build-arg API_URL=http://api:5000 -t crmwala/admin:latest .

echo "==> Sending images to $SERVER"
# Keep what is live now as :previous (for deploy.sh --rollback), then load the new images over :latest.
ssh "$SERVER" 'for i in api web admin; do docker image inspect crmwala/$i:latest >/dev/null 2>&1 && docker tag crmwala/$i:latest crmwala/$i:previous; done; true'
docker save crmwala/api:latest crmwala/web:latest crmwala/admin:latest | gzip -1 | ssh "$SERVER" 'gunzip | docker load'

echo "==> Deploying on the server"
ssh "$SERVER" "cd $REMOTE_DIR && git pull --ff-only && bash deploy/hostinger/deploy.sh --skip-build --no-pull"
