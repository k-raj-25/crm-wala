#!/usr/bin/env bash
# One screen to see whether the server is coping:  bash deploy/hostinger/status.sh
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
val() { grep -m1 "^$1=" "$HERE/.env" | cut -d= -f2-; }
DATA_DIR="$(val DATA_DIR)"; DATA_DIR="${DATA_DIR:-/srv/crmwala}"

echo "== Memory (swap in use all day = time for more RAM)"; free -h
echo; echo "== Disk"; df -h / | tail -1
echo "   uploads: $(du -sh "$DATA_DIR/uploads" 2>/dev/null | cut -f1)   backups: $(du -sh "$DATA_DIR/backups" 2>/dev/null | cut -f1)   docker: $(docker system df --format '{{.Type}} {{.Size}}' | tr '\n' ' ')"
echo; echo "== Load (1 vCPU: above 1.0 for long means requests are queueing)"; uptime
echo; echo "== Containers"; docker stats --no-stream --format 'table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}'
echo; echo "== Health"
curl -fsS -o /dev/null -w "   api  %{http_code} in %{time_total}s\n" http://127.0.0.1:5000/healthz || echo "   api  DOWN"
curl -fsS -o /dev/null -w "   web  %{http_code} in %{time_total}s\n" http://127.0.0.1:3000/login || echo "   web  DOWN"
systemctl is-active --quiet nginx && echo "   nginx running" || echo "   nginx DOWN"
systemctl is-active --quiet coturn && echo "   coturn running" || echo "   coturn not running (calls on strict networks will fail)"
[ -f /etc/letsencrypt/live/crmwala/cert.pem ] && echo "   certificate $(openssl x509 -enddate -noout -in /etc/letsencrypt/live/crmwala/cert.pem)"
last="$(ls -t "$DATA_DIR"/backups/db/crm-*.dump 2>/dev/null | head -1)"
echo "   last backup: ${last:-NONE} ${last:+($(date -r "$last" '+%d %b %H:%M'))}"
