#!/usr/bin/env bash
# Database dump + uploaded files into /opt/crm/backups, optional copy off the server with rclone.
# Nightly from cron (see setup-server.sh); deploy.sh also calls it as "pre-deploy".
# Usage: ./backup.sh [label]      label defaults to "nightly"
set -euo pipefail
cd "$(dirname "$0")"
label="${1:-nightly}"
ts="$(date +%F-%H%M)"
remote="$(sed -n 's/^RCLONE_REMOTE=//p' .env)"
mkdir -p backups

dump="backups/crm-$ts-$label.dump"
docker compose exec -T postgres pg_dump -U postgres -Fc crm > "$dump.part"
mv "$dump.part" "$dump"
files=""
if [ "$label" = "nightly" ]; then
  files="backups/uploads-$ts.tgz"
  docker run --rm -v crm_uploads:/u:ro -v "$PWD/backups":/b alpine:3.20 tar czf "/b/uploads-$ts.tgz" -C /u .
fi
echo "backup: $dump $(du -h "$dump" | cut -f1)${files:+, $files $(du -h "$files" | cut -f1)}"

# Keep 7 nightly dumps and file archives, and the last 5 pre-deploy dumps.
ls -1t backups/crm-*-nightly.dump 2>/dev/null | tail -n +8 | xargs -r rm -f || true
ls -1t backups/uploads-*.tgz 2>/dev/null | tail -n +8 | xargs -r rm -f || true
ls -1t backups/crm-*-pre-deploy.dump 2>/dev/null | tail -n +6 | xargs -r rm -f || true

if [ -n "$remote" ] && command -v rclone >/dev/null; then
  rclone copy "$dump" "$remote/db/" && { [ -z "$files" ] || rclone copy "$files" "$remote/files/"; } && echo "copied off-site to $remote"
  rclone delete --min-age 35d "$remote/db/" 2>/dev/null || true
  rclone delete --min-age 15d "$remote/files/" 2>/dev/null || true
fi
