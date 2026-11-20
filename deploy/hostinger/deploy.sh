#!/usr/bin/env bash
# Puts the newest code live. Run on the server, as root, from anywhere:
#   bash deploy/hostinger/deploy.sh               pull the branch, back up, build, migrate, restart, check
#   bash deploy/hostinger/deploy.sh --skip-build  use images already loaded by ship-images.sh (built on your laptop)
#   bash deploy/hostinger/deploy.sh --no-pull     deploy the code that is checked out now
#   bash deploy/hostinger/deploy.sh --rollback    go back to the images from before the last deploy
# Builds run one image at a time at low priority so the live CRM keeps answering (slowly) while they run.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
cd "$HERE"
[ -f .env ] || { echo "No deploy/hostinger/.env yet: run generate-env.sh first."; exit 1; }
PULL=1 BUILD=1 ROLLBACK=0
for a in "$@"; do
  case "$a" in
    --skip-build) BUILD=0 ;;
    --no-pull) PULL=0 ;;
    --rollback) ROLLBACK=1 PULL=0 BUILD=0 ;;
    *) echo "Unknown option $a"; exit 1 ;;
  esac
done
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

if [ "$ROLLBACK" = 1 ]; then
  for i in "${IMAGES[@]}"; do docker image inspect "crmwala/$i:previous" >/dev/null 2>&1 || { echo "No previous $i image to go back to."; exit 1; }; done
  for i in "${IMAGES[@]}"; do docker tag "crmwala/$i:previous" "crmwala/$i:latest"; done
  dc up -d --no-build api worker web admin
  wait_healthy
  echo "Rolled back. Migrations are not undone; they only ever add columns/tables, so the older code runs on the newer database."
  exit 0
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
wait_healthy || { echo "Go back with: bash deploy/hostinger/deploy.sh --rollback"; exit 1; }

echo "==> Tidying old images and build cache (keeps :previous for rollback)"
docker image prune -f >/dev/null
docker builder prune -af --filter until=168h >/dev/null   # build cache older than a week (newer cache speeds up the next build)
dc ps
