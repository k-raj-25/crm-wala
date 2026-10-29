# Deploying on one small VPS (Bluehost NVMe 2 or similar)

The whole CRM (API, Celery worker and beat, web app, admin app, Postgres, Redis and Caddy for HTTPS) on one
Ubuntu 24.04 server with 1 vCPU and 2 GB RAM. The files are in `deploy/vps/`; images are built by GitHub
(`.github/workflows/deploy-vps.yml`), so the server never runs a build.

Measured with these settings: about 0.8 GB used when idle, 1.1 GB with 20 people working. 2 GB of swap covers
short spikes. Move to a 4 GB plan past about 300 logins, or when `health.log` warns about swap during the day.

## What runs where

| Container | Job | Memory cap |
|---|---|---|
| caddy | HTTPS on ports 80/443, the only thing reachable from the internet | 80 MB |
| web | the CRM (Next.js), also forwards `/api/*` to the API | 300 MB |
| admin | Super Admin console (Next.js), forwards `/admin-api/*` | 220 MB |
| api | gunicorn, 2 workers × 4 threads | 450 MB |
| worker | Celery, 2 at a time | 380 MB |
| beat | Celery scheduler (exactly one) | 128 MB |
| postgres | Postgres 16, tuned for 2 GB | 400 MB |
| redis | queue and caches, capped at 64 MB | 96 MB |

Uploaded photos and brochures live in the `crm_uploads` volume (or Cloudflare R2 with `STORAGE_BACKEND=s3`).

## No domain yet

The CRM gets HTTPS on a free name that points at the server IP: for IP `203.0.113.10` the CRM is
`https://203-0-113-10.sslip.io` and Super Admin is `https://admin.203-0-113-10.sslip.io`. Typing the bare IP
(`http://203.0.113.10`) redirects to the CRM. HTTPS is not optional: secure login cookies, location for attendance
check-in, and WhatsApp/Exotel webhooks all need it.

To move to a real domain later, point `crm.yourdomain.in` and `admin.yourdomain.in` at the IP, change `WEB_HOST` and
`ADMIN_HOST` in `/opt/crm/.env`, run `./deploy.sh <current tag>`, and paste the new webhook URLs into WhatsApp,
Exotel and 99acres.

## Billing switched off

`BILLING_PROVIDER=off` (the default in `app.env.example`) hides every plan, price, trial and payment screen. New
companies are created Active on the Enterprise plan with everything unlocked, and the billing job does nothing.
Switch to `razorpay` or `stripe` later to start charging.

## First setup

1. **Server.** As root on a fresh Ubuntu 24.04 server, with your laptop's public key:

   ```bash
   curl -fsSL https://raw.githubusercontent.com/k-raj-25/crm-wala/<default-branch>/deploy/vps/setup-server.sh -o setup.sh
   SSH_PUBKEY="ssh-ed25519 AAAA... you@laptop" bash setup.sh
   ```

   It updates the system, turns on automatic security patches, adds 2 GB swap, installs Docker, creates the
   `deploy` user, turns off password and root SSH login (only once a key is in place), sets up fail2ban and a
   firewall that allows only SSH, 80 and 443, and adds the nightly backup and daily health cron jobs.

2. **Files and secrets.** From your laptop: `scp deploy/vps/* deploy@<ip>:/opt/crm/`. Then on the server, as `deploy`:

   ```bash
   cd /opt/crm && ./generate-secrets.sh          # writes .env and app.env with random secrets and the sslip.io names
   nano .env                                      # ACME_EMAIL
   nano app.env                                   # email / AI keys if you use them
   ```

   Copy `ENCRYPTION_KEY` from `app.env` somewhere safe off the server (a password manager). Without it, saved
   integration tokens and admin 2FA secrets can't be read after a rebuild.

3. **Registry login.** Create a GitHub token with only `read:packages`, then on the server:
   `echo <token> | docker login ghcr.io -u k-raj-25 --password-stdin`.

4. **GitHub secrets.** In the repository, Settings > Secrets and variables > Actions: `VPS_HOST` (the IP),
   `VPS_SSH_KEY` (a private key made for GitHub, its public half added to `/home/deploy/.ssh/authorized_keys`) and
   `VPS_KNOWN_HOSTS` (output of `ssh-keyscan <ip>`).

5. **First deploy.** Run the `deploy-vps` workflow (Actions > deploy-vps > Run workflow), or on the server
   `./deploy.sh latest`. It starts Postgres, runs `flask db upgrade heads` and `flask seed-platform`, starts
   everything and waits for the health check.

6. **Super Admin.** `docker compose run --rm api flask admin create --email you@company.com --name "You"`, then open
   `https://admin.<ip-dashed>.sslip.io` and set up 2FA. Sign up your company at `https://<ip-dashed>.sslip.io/signup`.

## Updates

Every merge into the default branch builds new images (tagged with the commit id) and runs `deploy.sh <commit>` on the
server: database backup, pull, migrations, restart, health check. If the new version doesn't come up healthy it
starts the previous version again and the workflow fails. By hand: `./deploy.sh <commit>` deploys or rolls back to
any built commit; `grep TAG= .env` shows what is running.

Migrations are additive, so rolling back the app after a migration is safe.

## Backups

- Every night at 2:00: `backups/crm-<date>-nightly.dump` (database) and `backups/uploads-<date>.tgz` (files),
  7 of each kept. Every deploy also takes a `pre-deploy` dump (last 5 kept).
- Off the server: set `RCLONE_REMOTE` in `.env` (e.g. Cloudflare R2 or Google Drive configured with `rclone config`)
  and each backup is copied there too, database dumps kept 35 days.
- Once a month: `./restore-check.sh` restores the newest dump into a scratch database, counts companies, logins and
  leads, and drops it. The live database is never touched.
- A full restore: `docker compose stop api worker beat`, then
  `docker compose exec -T postgres pg_restore -U postgres -d crm --clean --if-exists < backups/<file>.dump`, then
  `docker compose start api worker beat`.

## Day to day

| Task | Command (in `/opt/crm`) |
|---|---|
| What's running | `docker compose ps` |
| Logs | `docker compose logs -f --tail 100 api` (or worker, web, caddy…) |
| Memory per container | `docker stats --no-stream` |
| Health warnings | `grep WARN backups/health.log` |
| Restart one part | `docker compose restart worker` |
| Python shell inside the app | `docker compose run --rm api flask shell` |

## Webhook addresses

All of them are on the CRM host and show up in each company's Integrations page:

- WhatsApp (Meta): `https://<web-host>/api/v1/inbound/whatsapp/<token>` plus the verify token shown in Integrations.
- Exotel calls: `https://<web-host>/api/v1/inbound/calls/...`, as shown in Settings > Calling.
- 99acres XML push: `https://<web-host>/api/v1/inbound/99acres/<token>`. The 15-minute login pull needs nothing.
