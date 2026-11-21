#!/usr/bin/env bash
# Puts the newest code live. Run on the server, as root, from anywhere:
#   bash deploy/hostinger/deploy.sh               pull the branch, back up, build, migrate, restart, check
#   bash deploy/hostinger/deploy.sh --skip-build  use images already loaded by ship-images.sh (built on your laptop)
#   bash deploy/hostinger/deploy.sh --no-pull     deploy the code that is checked out now
#   bash deploy/hostinger/deploy.sh --rollback    go back to the images from before the last deploy
#   bash deploy/hostinger/deploy.sh --auto-rollback  if the new version isn't healthy, put the old one back by itself (CI uses this)
# Builds run one image at a time at low priority so the live CRM keeps answering (slowly) while they run.
# Two deploys never run at once (a manual one waits for nothing: it stops with a message).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
cd "$HERE"
[ -f .env ] || { echo "No deploy/hostinger/.env yet: run generate-env.sh first."; exit 1; }
PULL=1 BUILD=1 ROLLBACK=0 AUTO_RB=0
for a in "$@"; do
  case "$a" in
    --skip-build) BUILD=0 ;;
    --no-pull) PULL=0 ;;
    --rollback) ROLLBACK=1 PULL=0 BUILD=0 ;;
    --auto-rollback) AUTO_RB=1 ;;
    *) echo "Unknown option $a"; exit 1 ;;
  esac
done
# One deploy at a time (lock file is world-writable so root and the CI user can both take it).
LOCK=/run/lock/crmwala-deploy.lock
( umask 000; : >> "$LOCK" ) 2>/dev/null || LOCK="$HERE/.deploy.lock"
exec 9>>"$LOCK"
flock -n 9 || { echo "Another deploy is running right now. Wait for it to finish."; exit 1; }

dc() { docker compose -f "$HERE/docker-compose.prod.yml" --env-file "$HERE/.env" "$@"; }
IMAGES=(api web admin)

wait_healthy() {
  echo "==> Waiting for the API and the app to answer"
  for _ in $(seq 1 60); do
    if curl -fs -o /dev/null http://127.0.0.1:5000/healthz && curl -fs -o /dev/null http://127.0.0.1:3000/login; then
      echo "  healthy"; return 0
    fi
    sleep 5
  done
  echo "  Not healthy after 5 minutes. Logs: docker compose -f $HERE/docker-compose.prod.yml logs --tail 100 api web"
  return 1
}

rollback() {
  for i in "${IMAGES[@]}"; do docker image inspect "crmwala/$i:previous" >/dev/null 2>&1 || { echo "No previous $i image to go back to."; return 1; }; done
  for i in "${IMAGES[@]}"; do docker tag "crmwala/$i:previous" "crmwala/$i:latest"; done
  dc up -d --no-build api worker web admin
  wait_healthy
  echo "Rolled back. Migrations are not undone; they only ever add columns/tables, so the older code runs on the newer database."
}

if [ "$ROLLBACK" = 1 ]; then
  rollback
  exit $?
fi

if [ "$PULL" = 1 ]; then
  echo "==> Pulling the latest code"
  git -C "$HERE" pull --ff-only
fi

if dc ps --status running --services 2>/dev/null | grep -qx postgres; then
  echo "==> Backing up the database first"
  bash "$HERE/backup.sh" --db-only
fi

if [ "$BUILD" = 1 ]; then
  # Keep what is live now for --rollback (ship-images.sh does this itself before it loads new images).
  for i in "${IMAGES[@]}"; do
    docker image inspect "crmwala/$i:latest" >/dev/null 2>&1 && docker tag "crmwala/$i:latest" "crmwala/$i:previous"
  done
  echo "==> Building images one at a time (API ~2-4 min, each Next.js app ~5-12 min on 1 vCPU)"
  for i in "${IMAGES[@]}"; do
    echo "  - $i"
    nice -n 10 docker compose -f "$HERE/docker-compose.prod.yml" --env-file "$HERE/.env" build "$i"
  done
else
  for i in "${IMAGES[@]}"; do docker image inspect "crmwala/$i:latest" >/dev/null 2>&1 || { echo "Image crmwala/$i:latest is missing. Run ship-images.sh from your laptop first."; exit 1; }; done
fi

echo "==> Database and Redis"
dc up -d postgres redis
echo "==> Migrations (flask db upgrade heads) and platform defaults"
dc run --rm migrate

echo "==> Starting the new version"
dc up -d --no-build --remove-orphans api worker web admin
if ! wait_healthy; then
  if [ "$AUTO_RB" = 1 ]; then
    echo "==> The new version is not healthy: putting the previous one back"
    rollback || echo "Rollback failed too. Look at the logs on the server."
  else
    echo "Go back with: bash deploy/hostinger/deploy.sh --rollback"
  fi
  exit 1
fi

echo "==> Tidying old images and build cache (keeps :previous for rollback)"
docker image prune -f >/dev/null
docker builder prune -af --filter until=168h >/dev/null   # build cache older than a week (newer cache speeds up the next build)
dc ps
