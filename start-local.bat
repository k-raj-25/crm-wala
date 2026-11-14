@echo off
rem ============================================================================
rem  CRM Wala - start everything on this Windows PC with one double-click.
rem
rem  1. Opens Docker Desktop (if it is not running) and waits for it.
rem  2. Starts the Postgres (crm-pg) and Redis (crm-redis) containers.
rem  3. Applies database migrations (flask db upgrade heads + seed-platform).
rem  4. Opens the API, the web app (and, if you say yes, the Super Admin app)
rem     in their own windows, then opens the CRM in your browser.
rem
rem  Ports come from backend\.env: the Postgres port from DATABASE_URL and the
rem  API port from API_ORIGIN. Close a window (or press Ctrl+C in it) to stop
rem  that part. Your data stays in Docker volumes; nothing here deletes it.
rem ============================================================================
setlocal EnableExtensions
cd /d "%~dp0"
set "ROOT=%~dp0"
title CRM Wala - starting

echo.
echo  CRM Wala - local start
echo  ----------------------
echo.

rem ---------------------------------------------------------------- backend\.env
if exist "backend\.env" goto env_ok
echo  [X] backend\.env is missing.
echo.
echo      The API reads its settings and secret keys from backend\.env, which is
echo      not in git. If you have an older copy of this project, copy its
echo      backend\.env here (it holds your encryption keys, so keep the same one).
echo      Otherwise copy .env.example to backend\.env and fill it in, as the
echo      README "Quick start" explains.
goto fail
:env_ok

rem Read ports from backend\.env (falls back to 5432 / 5000 if not set).
set "DB_PORT=5432"
set "API_PORT=5000"
for /f "usebackq delims=" %%P in (`powershell -NoProfile -Command "$t=[IO.File]::ReadAllText('backend\.env'); $m=[regex]::Match($t,'(?m)^\s*DATABASE_URL\s*=[^\r\n#]*@[^:/\s]+:(\d+)/'); if($m.Success){$m.Groups[1].Value}"`) do set "DB_PORT=%%P"
for /f "usebackq delims=" %%P in (`powershell -NoProfile -Command "$t=[IO.File]::ReadAllText('backend\.env'); $m=[regex]::Match($t,'(?m)^\s*API_ORIGIN\s*=\s*https?://[^:/\s]+:(\d+)'); if($m.Success){$m.Groups[1].Value}"`) do set "API_PORT=%%P"
echo  [ok] backend\.env found (Postgres port %DB_PORT%, API port %API_PORT%)

rem ---------------------------------------------------------------- Docker
set "DOCKER_EXE="
if exist "%ProgramFiles%\Docker\Docker\Docker Desktop.exe" set "DOCKER_EXE=%ProgramFiles%\Docker\Docker\Docker Desktop.exe"
if not defined DOCKER_EXE if exist "C:\Users\Kamal Rajput\AppData\Local\Programs\DockerDesktop\Docker Desktop.exe" set "DOCKER_EXE=C:\Users\Kamal Rajput\AppData\Local\Programs\DockerDesktop\Docker Desktop.exe"

where docker >nul 2>&1
if not errorlevel 1 goto docker_cli_ok
if defined DOCKER_EXE goto docker_cli_ok
echo  [X] Docker Desktop is not installed.
echo      Install it from https://www.docker.com/products/docker-desktop/ and run this again.
choice /c YN /m "      Open the download page now"
if not errorlevel 2 start "" "https://www.docker.com/products/docker-desktop/"
goto fail
:docker_cli_ok

docker info >nul 2>&1
if not errorlevel 1 goto docker_ready
if not defined DOCKER_EXE (
  echo  [X] Docker is installed but not running, and Docker Desktop.exe was not found.
  echo      Start Docker Desktop yourself, then run this again.
  goto fail
)
echo  [..] Opening Docker Desktop and waiting for it to be ready (can take a minute)...
start "" "%DOCKER_EXE%"
set /a TRIES=0
:docker_wait
timeout /t 3 /nobreak >nul
docker info >nul 2>&1
if not errorlevel 1 goto docker_ready
set /a TRIES+=1
if %TRIES% lss 60 goto docker_wait
echo  [X] Docker did not become ready within 3 minutes.
echo      Check the Docker Desktop window for an error, then run this again.
goto fail
:docker_ready
echo  [ok] Docker is running

rem ---------------------------------------------------------------- containers
rem If the containers already exist (your current setup) they are just started,
rem so the data in them is kept. If not, they are created from
rem docker-compose.dev.yml with Postgres published on DB_PORT.
set "CRM_PG_PORT=%DB_PORT%"
docker container inspect crm-pg >nul 2>&1
if errorlevel 1 (
  echo  [..] Creating the crm-pg Postgres container on port %DB_PORT%...
  docker compose -f docker-compose.dev.yml up -d postgres
) else (
  docker start crm-pg >nul
)
if errorlevel 1 (
  echo  [X] Could not start the crm-pg container. See the message above.
  goto fail
)
docker container inspect crm-redis >nul 2>&1
if errorlevel 1 (
  echo  [..] Creating the crm-redis Redis container...
  docker compose -f docker-compose.dev.yml up -d redis
) else (
  docker start crm-redis >nul
)
if errorlevel 1 (
  echo  [X] Could not start the crm-redis container. See the message above.
  goto fail
)

set /a TRIES=0
:pg_wait
docker exec crm-pg pg_isready -U postgres >nul 2>&1
if not errorlevel 1 goto pg_ready
set /a TRIES+=1
if %TRIES% geq 30 (
  echo  [X] Postgres in crm-pg did not get ready within a minute.
  goto fail
)
timeout /t 2 /nobreak >nul
goto pg_wait
:pg_ready
echo  [ok] Postgres (crm-pg) and Redis (crm-redis) are running

rem ---------------------------------------------------------------- Python venv
if exist "backend\.venv\Scripts\flask.exe" goto venv_ok
echo  [!] The Python environment (backend\.venv) is not set up yet.
choice /c YN /m "      Create it and install the backend packages now"
if errorlevel 2 goto fail
set "PY="
where py >nul 2>&1 && set "PY=py -3"
if not defined PY where python >nul 2>&1 && set "PY=python"
if not defined PY (
  echo  [X] Python 3.12+ is not installed. Get it from https://www.python.org/downloads/
  echo      ^(tick "Add python.exe to PATH"^), then run this again.
  goto fail
)
%PY% -m venv backend\.venv || goto fail
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt || goto fail
:venv_ok
echo  [ok] Python environment ready

rem ---------------------------------------------------------------- node_modules
where npm >nul 2>&1
if errorlevel 1 (
  echo  [X] Node.js is not installed. Get Node 22+ from https://nodejs.org/ and run this again.
  goto fail
)
if exist "node_modules\next" goto node_ok
echo  [!] The web app packages (node_modules) are not installed yet.
choice /c YN /m "      Run npm install now (takes a few minutes)"
if errorlevel 2 goto fail
call npm install || goto fail
:node_ok
echo  [ok] Web app packages installed

rem ---------------------------------------------------------------- migrations
set "FLASK_APP=wsgi.py"
set "API_URL=http://localhost:%API_PORT%"
echo  [..] Updating the database (migrations)...
pushd backend
.venv\Scripts\flask.exe db upgrade heads && .venv\Scripts\flask.exe seed-platform
set "MIGRATE_ERR=%errorlevel%"
popd
if "%MIGRATE_ERR%"=="0" goto migrate_ok
echo.
echo  [!] The database update failed (see the message above).
choice /c YN /m "      Start the CRM anyway"
if errorlevel 2 goto fail
:migrate_ok
echo  [ok] Database is up to date

rem ---------------------------------------------------------------- start apps
curl -sf "http://localhost:%API_PORT%/healthz" >nul 2>&1
if not errorlevel 1 (
  echo  [ok] API already running on port %API_PORT%
) else (
  echo  [..] Starting the API on port %API_PORT% in its own window
  start "CRM Wala - API (port %API_PORT%)" /d "%ROOT%backend" cmd /k ".venv\Scripts\flask.exe run -p %API_PORT%"
)

curl -s -o nul "http://localhost:3000" >nul 2>&1
if not errorlevel 1 (
  echo  [ok] Web app already running on port 3000
) else (
  echo  [..] Starting the web app on port 3000 in its own window
  start "CRM Wala - Web (port 3000)" /d "%ROOT%" cmd /k "npm run dev:web"
)

set "WITH_ADMIN=N"
choice /c YN /t 8 /d N /m "      Also start the Super Admin app on port 3001 (auto No in 8 s)"
if not errorlevel 2 set "WITH_ADMIN=Y"
if "%WITH_ADMIN%"=="Y" start "CRM Wala - Super Admin (port 3001)" /d "%ROOT%" cmd /k "npm run dev:admin"

rem ---------------------------------------------------------------- browser
echo  [..] Waiting for the API and web app to answer...
set /a TRIES=0
:api_wait
curl -sf "http://localhost:%API_PORT%/healthz" >nul 2>&1
if not errorlevel 1 goto api_up
set /a TRIES+=1
if %TRIES% geq 45 (
  echo  [!] The API is not answering yet. Check the "CRM Wala - API" window for errors.
  goto web_wait_start
)
timeout /t 2 /nobreak >nul
goto api_wait
:api_up
echo  [ok] API is up

:web_wait_start
set /a TRIES=0
:web_wait
curl -s -o nul "http://localhost:3000" >nul 2>&1
if not errorlevel 1 goto web_up
set /a TRIES+=1
if %TRIES% geq 60 goto open_browser
timeout /t 2 /nobreak >nul
goto web_wait
:web_up
echo  [ok] Web app is up

:open_browser
start "" "http://localhost:3000"
if "%WITH_ADMIN%"=="Y" start "" "http://localhost:3001"
echo.
echo  CRM Wala is running:  http://localhost:3000
if "%WITH_ADMIN%"=="Y" echo  Super Admin:          http://localhost:3001
echo  API:                  http://localhost:%API_PORT%
echo.
echo  To stop, close the "CRM Wala - ..." windows. Docker can stay open.
echo  This window closes in 15 seconds.
timeout /t 15 >nul
exit /b 0

:fail
echo.
echo  Nothing else was started. Fix the problem above and double-click start-local.bat again.
pause
exit /b 1
