#!/usr/bin/env bash
# Deploys one commit's images: backup -> pull -> migrate -> restart -> health check -> roll back on failure.
# Usage (on the server, in /opt/crm):  ./deploy.sh <tag>      tag = the commit id GitHub built, or "latest"
set -euo pipefail
cd "$(dirname "$0")"
TAG_NEW="${1:?usage: ./deploy.sh <tag>}"
TAG_OLD="$(sed -n 's/^TAG=//p' .env)"
set_tag() { sed -i "s/^TAG=.*/TAG=$1/" .env; }
log() { echo "[deploy $(date '+%F %T')] $*"; }

healthy() {
  # API answers /healthz, and the web app answers through Caddy over HTTPS.
  for _ in $(seq 1 30); do
    if docker compose exec -T api python -c "import urllib.request as u; u.urlopen('http://localhost:5000/healthz', timeout=5)" >/dev/null 2>&1 \
       && docker compose exec -T web node -e "fetch('http://localhost:3000/login').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))" >/dev/null 2>&1; then
      return 0
    fi
    sleep 4
  done
  return 1
}

log "deploying $TAG_NEW (running: ${TAG_OLD:-none})"
if docker compose ps --status running postgres | grep -q postgres; then ./backup.sh pre-deploy; fi
set_tag "$TAG_NEW"
if ! docker compose pull --quiet api web admin; then
  log "could not pull images for $TAG_NEW"; set_tag "$TAG_OLD"; exit 1
fi
docker compose up -d postgres redis
if ! docker compose run --rm migrate; then
  log "migration failed; keeping $TAG_OLD running"; set_tag "$TAG_OLD"; exit 1
fi
docker compose up -d --remove-orphans
docker compose exec -T caddy caddy reload --config /etc/caddy/Caddyfile >/dev/null 2>&1 || true
if healthy; then
  log "healthy on $TAG_NEW"
  docker image prune -f >/dev/null
  exit 0
fi
log "health check failed on $TAG_NEW; rolling back to $TAG_OLD"
docker compose logs --tail 80 api web
if [ -n "$TAG_OLD" ] && [ "$TAG_OLD" != "$TAG_NEW" ]; then
  set_tag "$TAG_OLD"
  docker compose up -d --remove-orphans
  healthy && log "rolled back to $TAG_OLD" || log "rollback is unhealthy too; check: docker compose ps / logs"
fi
exit 1
