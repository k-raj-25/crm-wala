#!/usr/bin/env bash
# CRM Wala - start everything on a Mac (or Linux) with one command:  ./start-local.sh
# Same job as start-local.bat: Docker -> Postgres + Redis -> venv/npm install (first time)
# -> migrations -> API + web app (+ Super Admin if you pass --admin) -> opens the browser.
# Ports come from backend/.env (Postgres from DATABASE_URL, API from API_ORIGIN).
# Ctrl+C stops the API and web app. Your data stays in Docker volumes.
set -uo pipefail
cd "$(dirname "$0")"
ROOT=$PWD
WITH_ADMIN=N; [ "${1:-}" = "--admin" ] && WITH_ADMIN=Y
ok() { echo " [ok] $*"; }; step() { echo " [..] $*"; }; die() { echo " [X] $*" >&2; exit 1; }

# ---- backend/.env (generated with safe local defaults if missing)
if [ ! -f backend/.env ]; then
  PY=$(command -v python3.12 || command -v python3) || die "Python 3 not found. Run: brew install python@3.12"
  rk() { "$PY" -c "import secrets;print(secrets.token_urlsafe(48))"; }
  FK=$("$PY" -c "import base64,os;print(base64.urlsafe_b64encode(os.urandom(32)).decode())")
  cat > backend/.env <<ENV
APP_ENV=development
SECRET_KEY=$(rk)
JWT_SECRET=$(rk)
ADMIN_JWT_SECRET=$(rk)
ENCRYPTION_KEY=$FK
DATABASE_URL=postgresql+psycopg://crm_app:crm_app_dev@localhost:5432/crm
REDIS_URL=redis://localhost:6379/0
WEB_ORIGIN=http://localhost:3000
ADMIN_ORIGIN=http://localhost:3001
API_ORIGIN=http://localhost:5050
API_URL=http://localhost:5050
COOKIE_SECURE=false
COOKIE_DOMAIN=
ADMIN_REQUIRE_2FA=true
REQUIRE_EMAIL_VERIFICATION=false
BILLING_PROVIDER=mock
AI_PROVIDER=mock
EMAIL_PROVIDER=console
EMAIL_FROM="CRM Wala <no-reply@example.com>"
STORAGE_BACKEND=local
MAX_UPLOAD_MB=25
LOG_LEVEL=INFO
WHATSAPP_GRAPH_VERSION=v21.0
WHATSAPP_DEFAULT_COUNTRY_CODE=91
ENV
  ok "created backend/.env (new keys; API on 5050 because macOS AirPlay holds 5000)"
  NEW_ENV=1
fi
DB_PORT=$(sed -nE 's#^[[:space:]]*DATABASE_URL[[:space:]]*=[^#]*@[^:/ ]+:([0-9]+)/.*#\1#p' backend/.env | head -1); DB_PORT=${DB_PORT:-5432}
API_PORT=$(sed -nE 's#^[[:space:]]*API_ORIGIN[[:space:]]*=[[:space:]]*https?://[^:/ ]+:([0-9]+).*#\1#p' backend/.env | head -1); API_PORT=${API_PORT:-5000}
ok "backend/.env found (Postgres port $DB_PORT, API port $API_PORT)"

# ---- Docker
command -v docker >/dev/null || die "Docker not installed. Run: brew install --cask docker"
if ! docker info >/dev/null 2>&1; then
  step "Opening Docker Desktop and waiting (can take a minute)..."
  open -a Docker 2>/dev/null || true
  for _ in $(seq 1 60); do docker info >/dev/null 2>&1 && break; sleep 3; done
  docker info >/dev/null 2>&1 || die "Docker did not start. Open Docker Desktop, then run this again."
fi
ok "Docker is running"

export CRM_PG_PORT=$DB_PORT
for c in crm-pg:postgres crm-redis:redis; do
  name=${c%%:*}; svc=${c##*:}
  if docker container inspect "$name" >/dev/null 2>&1; then docker start "$name" >/dev/null
  else step "Creating $name..."; docker compose -f docker-compose.dev.yml up -d "$svc" || die "Could not start $name"; fi
done
for _ in $(seq 1 30); do docker exec crm-pg pg_isready -U postgres >/dev/null 2>&1 && break; sleep 2; done
docker exec crm-pg pg_isready -U postgres >/dev/null 2>&1 || die "Postgres did not get ready."
ok "Postgres (crm-pg) and Redis (crm-redis) are running"

# ---- Python venv + node_modules (first time only)
if [ ! -x backend/.venv/bin/flask ]; then
  PY=$(command -v python3.12 || command -v python3) || die "Python 3.12 not found. Run: brew install python@3.12"
  step "Creating the Python environment (first time, a few minutes)..."
  "$PY" -m venv backend/.venv && backend/.venv/bin/pip install -q --upgrade pip && backend/.venv/bin/pip install -q -r backend/requirements.txt || die "pip install failed"
fi
ok "Python environment ready"
command -v npm >/dev/null || die "Node not installed. Run: brew install node@22 && brew link --overwrite node@22"
if [ ! -d node_modules/next ]; then step "npm install (first time, a few minutes)..."; npm install || die "npm install failed"; fi
ok "Web app packages installed"

# ---- migrations
step "Updating the database..."
( cd backend && export FLASK_APP=wsgi.py && .venv/bin/flask db upgrade heads && .venv/bin/flask seed-platform \
  && { [ -z "${NEW_ENV:-}" ] || .venv/bin/flask seed-demo --reset; } ) || die "Database update failed (see above)."
ok "Database is up to date"
[ -n "${NEW_ENV:-}" ] && echo "      Demo login: demo@demo.crmwala.dev / Demo@12345"

# ---- apps
export API_URL="http://localhost:$API_PORT"
mkdir -p logs; PIDS=()
trap 'echo; echo "Stopping..."; kill "${PIDS[@]}" 2>/dev/null; wait 2>/dev/null; exit 0' INT TERM
if curl -sf "localhost:$API_PORT/healthz" >/dev/null; then ok "API already running on $API_PORT"
else step "Starting the API on $API_PORT"; ( cd backend && FLASK_APP=wsgi.py exec .venv/bin/flask run -p "$API_PORT" ) >logs/api.log 2>&1 & PIDS+=($!); fi
if curl -s -o /dev/null localhost:3000; then ok "Web app already running on 3000"
else step "Starting the web app on 3000"; npm run dev:web >logs/web.log 2>&1 & PIDS+=($!); fi
if [ $WITH_ADMIN = Y ]; then step "Starting Super Admin on 3001"; npm run dev:admin >logs/admin.log 2>&1 & PIDS+=($!); fi

step "Waiting for the API and web app..."
for _ in $(seq 1 45); do curl -sf "localhost:$API_PORT/healthz" >/dev/null && break; sleep 2; done
for _ in $(seq 1 60); do curl -s -o /dev/null localhost:3000 && break; sleep 2; done
open http://localhost:3000 2>/dev/null || true
echo; echo " CRM Wala is running: http://localhost:3000   API: http://localhost:$API_PORT"
[ $WITH_ADMIN = Y ] && echo " Super Admin: http://localhost:3001"
echo " Logs in logs/. Press Ctrl+C here to stop."
[ ${#PIDS[@]} -gt 0 ] && wait
