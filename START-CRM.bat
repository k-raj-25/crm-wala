@echo off
set "ROOT=%~dp0"

rem 1. Backend terminal
start "CRM Backend" powershell -NoExit -ExecutionPolicy Bypass -Command "Set-Location -LiteralPath '%ROOT%backend'; .\.venv\Scripts\Activate.ps1; $env:FLASK_APP='wsgi.py'; $env:ADMIN_REQUIRE_2FA='true'; flask run -p 5000"

rem 2. Web terminal
start "CRM Web" powershell -NoExit -ExecutionPolicy Bypass -Command "Set-Location -LiteralPath '%ROOT%'; npm run dev:web"

rem 3. Docker Desktop
start "" "C:\Users\Kamal Rajput\AppData\Local\Programs\DockerDesktop\Docker Desktop.exe"