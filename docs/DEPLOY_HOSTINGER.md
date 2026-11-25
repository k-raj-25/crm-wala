# Deploying on a Hostinger VPS (KVM 1, Ubuntu 24.04 or 26.04)

Everything runs on one server: the customer app, Super Admin, the API, background jobs, Postgres, Redis, nginx with
free HTTPS, and a TURN server for team calls. The files are in `deploy/hostinger/`.

```
 phone / laptop ──HTTPS──> nginx ──/api/*──> api  (Flask, gunicorn)  ──> Postgres, Redis
                             │  └──other───> web  (Next.js customer app)
                             └─admin name──> admin (Next.js Super Admin)
 team calls ──(only when two networks can't connect directly)──> coturn
 worker (Celery + scheduler): reminders, campaigns, WhatsApp flows, scheduled emails, AI notes
```

## Is KVM 1 (1 vCPU, 4 GB RAM, 50 GB NVMe) enough?

Yes for one company with up to about 20-30 people working in it at the same time. In the earlier 1-CPU load tests
10 users got 95 % of answers within 0.2 s, and 40 heavy users within 1.9 s. The single CPU, not the memory, is what
you will feel first. Here is where it strains, measured with the whole stack in Docker pinned to one CPU core
(2026-11-20) and with the earlier load tests on a 1-CPU box (October 2026):

| | What to expect | What to do |
|---|---|---|
| **Memory** | The running stack uses about 0.8 GB idle (API 240 MB, worker 300-340 MB, Postgres 60 MB, each Next.js app 60-80 MB). Earlier load tests on one CPU peaked at about 1 GB with 40 busy users and 1.8 GB in a very heavy 200-user test. 4 GB leaves plenty of room. | Nothing. `status.sh` shows it; if swap is in use all day, go to KVM 2. |
| **Building a new version on the server** | Here the API image built in under a minute and each Next.js app in about 1.5 minutes on one fast core; on the VPS's shared core expect roughly 2-5 minutes each, with the CPU at 100 %. A Next.js build needs about 2 GB on top of the running CRM (1.5 GB with `SKIP_TYPECHECK=1`), so memory gets close to the 4 GB line and the 2 GB swap catches the overflow. During a build the CRM still works but is slow. | Deploy at a quiet hour, or build on your laptop with `ship-images.sh` so the server only restarts. |
| **Team calls** | Most calls connect browser to browser and never touch the server. Each person in a call polls the server about once a second, so an 8-person call adds ~8 requests a second: fine. When a call needs the TURN relay (strict office Wi-Fi, some mobile data), video for 3-4 relayed people is fine; a full 8-person video call all through the relay would load the single CPU and slow everyone. | Keep big calls audio-only, or turn cameras off for people on mobile data. |
| **Call recordings** (up to 300 MB each) | Uploading is easy on the server: nginx keeps the file on disk until it has all of it, then hands it to the API in one go. Disk is the limit. | See disk below; move files to Cloudflare R2 when the disk passes 70 %. |
| **Disk** | Ubuntu takes about 4 GB, the three images about 5 GB (up to 10 GB while the previous version is kept for rollback) and the build cache up to ~3 GB, leaving roughly 30 GB for the database, uploads and backups. That is about 100 recordings at the 300 MB maximum (short calls are much smaller). | `status.sh` shows usage. Move files to Cloudflare R2 (10 GB free, then ~$0.015/GB a month) before it fills: see "Moving files off the server" below. |
| **Heavy one-off work** | Society comparison PDFs with many photos, big imports and exports run inside the request and take the CPU for a few seconds each. | Nothing for normal use. |
| **Bandwidth** | 4 TB a month is far more than a CRM uses; even many relayed video calls stay well under it. | Nothing. |

Upgrade to KVM 2 (2 vCPU, 8 GB) when `status.sh` shows load above 1.0 for long stretches in working hours, swap in use
all day, or pages feel slow with ~40+ people online. The same files work there; set `WEB_CONCURRENCY=3`.

## What you need before you start

- The VPS with **Ubuntu 24.04 LTS or 26.04 LTS** (plain OS template, no control panel) and its **IP address** and root
  password (hPanel > VPS > Overview). If you reset or reinstall the VPS, its SSH identity changes: run
  `ssh-keygen -R <server-ip>` on your computer once, then connect again and accept the new key.
  Ubuntu 26.04 "Resolute Raccoon" (April 2026) is supported: Docker publishes packages for it, and its nginx 1.28,
  coturn 4.6, certbot 4 and ufw are what the scripts use (`enable-https.sh` writes nginx's newer `http2 on;` form there).
- A **domain**. You need two names pointing at the server, for example `crm.yourcompany.com` (the CRM) and
  `admin.crm.yourcompany.com` (Super Admin). Any registrar works; at Hostinger it's hPanel > Domains > DNS.
- About 45 minutes, most of it waiting for builds.

Have no domain yet? You can try it on `<ip-with-dashes>.sslip.io` (for 203.0.113.10 that's `203-0-113-10.sslip.io`
and `admin.203-0-113-10.sslip.io`): these names point at your IP without any setup and Let's Encrypt usually issues
certificates for them. Move to a real domain before your team relies on it.

## Step by step

### 1. Point the domain at the server
At your DNS provider add two **A records** with the server's IPv4 address, e.g. `crm` and `admin.crm`. Delete any
AAAA (IPv6) record for those names unless you know the server answers on IPv6. It can take a few minutes to an hour.

### 2. Log in and get the code
From your computer (PowerShell, Terminal or the hPanel browser terminal):
```bash
ssh root@<server-ip>
```
The repository is private, so give the server read-only access with a deploy key:
```bash
ssh-keygen -t ed25519 -N "" -f ~/.ssh/id_ed25519 -C crm-server
cat ~/.ssh/id_ed25519.pub
```
GitHub > the repository > Settings > Deploy keys > **Add deploy key** > paste it, leave "Allow write access" off. Then:
```bash
git clone -b main git@github.com:k-raj-25/crm-wala.git /opt/crm-wala
cd /opt/crm-wala
```
Production runs the `main` branch, which automatic deploys move forward. If `main` doesn't exist yet, create it first on
GitHub from the stable dev branch (see "Which branch deploys where" below).

### 3. Prepare the server (once)
```bash
bash deploy/hostinger/setup-server.sh
```
Installs updates, Docker, nginx, certbot and coturn; adds 2 GB of swap; turns on the firewall (SSH, 80, 443 and the
TURN ports only) and fail2ban; sets the time zone to India; creates `/srv/crmwala` for uploads and backups; and starts
the **server helper** (`crmwala-ops`), which runs the nightly backups and powers the Admin panel's Server pages.
If you use Hostinger's own firewall (hPanel > VPS > Security > Firewall), open the same ports there: 22, 80, 443,
3478 TCP+UDP, 5349 TCP+UDP and 49160-49659 UDP.

### 4. Create the settings file
```bash
bash deploy/hostinger/generate-env.sh
```
It asks for the two addresses and the server IP, then writes `deploy/hostinger/.env` with fresh random secrets.
**Copy that file somewhere safe** (a password manager): without `ENCRYPTION_KEY` and the database passwords a backup
can't be restored. Then open it (`nano deploy/hostinger/.env`) for the optional parts:
- **Email**: `EMAIL_PROVIDER=smtp` plus the `SMTP_*` lines (a Gmail app password works), or `resend`. Until then
  invitations and password resets are only written to the log.
- **AI**: `AI_PROVIDER=openai` or `anthropic` with its key (workspaces can also add their own key in Settings).
  AI notes for call recordings need an OpenAI key.
- **Payments**: production refuses the test checkout, so the file says `BILLING_PROVIDER=razorpay`. With the
  Razorpay keys left empty nobody can pay online, which is fine for your own company: step 8 gives your workspace a
  plan by hand. Add the keys when you sell the CRM to others.

### 5. Build and start the CRM
```bash
bash deploy/hostinger/deploy.sh
```
The first run takes about 10-20 minutes (downloads plus three images built one after another). It then creates the database, runs every
migration (`flask db upgrade heads`, currently up to `0028_chat_receipts`), loads the platform defaults and starts
everything. It ends with "healthy" and a list of running containers.

### 6. Turn on HTTPS and calls
```bash
bash deploy/hostinger/enable-https.sh you@yourcompany.com
```
Checks that both names point at this server, gets one Let's Encrypt certificate for both (the email gets expiry
warnings), installs the nginx site, and starts coturn with the same certificate. Certificates renew by themselves;
the renewal hook reloads nginx and coturn.

Open `https://crm.yourcompany.com`: you should see the sign-in page.

### 7. Create your Super Admin
```bash
cd /opt/crm-wala/deploy/hostinger
docker compose -f docker-compose.prod.yml run --rm migrate flask admin create --email you@yourcompany.com --name "Your Name"
```
It asks for a password (12+ characters, letters and numbers). Open `https://admin.crm.yourcompany.com`, sign in and
scan the QR code with an authenticator app (two-step sign-in is required for Super Admin).

### 8. Create your company's workspace
1. On `https://crm.yourcompany.com` click **Sign up** and create the owner account and workspace.
2. New workspaces start on a 3-day trial. In Super Admin > **Workspaces** > your workspace > **Change plan**, pick the
   plan you want (e.g. Business), yearly, and a long period such as 3650 days. No payment is involved.
3. Invite your team from Settings > Team.

### 9. Backups (nothing to run)
The server helper makes a database backup every night at 02:30, keeps 14 days of them in `/srv/crmwala/backups/db`,
checks every Sunday that the newest one really restores, and emails you if a backup fails. See and change all of it in
**Super Admin > Backups**, where **Back up now**, **Download** and **Restore** are one click each. Make the first one
there now.

**Those copies live on the same disk**, so also set up an off-site copy, which takes ten minutes:
1. Create a free Cloudflare R2 bucket (or Backblaze B2, Google Drive...).
2. `apt install -y rclone && rclone config` and add it as a remote, e.g. named `r2`.
3. In `.env` set `RCLONE_REMOTE=r2:crmwala-backups`. From then on the nightly run also copies the dumps and every
   uploaded file there, and Super Admin > Backups shows "Copy off this server: On".

Hostinger's own VPS snapshots/backups in hPanel are a good extra layer, not a replacement: they restore the whole
server at once.

### 10. Connect the outside services
All of them call the CRM on the customer address; nothing else needs to be public.
- **WhatsApp** (Meta): the webhook URL (`https://crm.yourcompany.com/api/v1/inbound/whatsapp/<token>`) and verify
  token are shown in the CRM under Integrations > WhatsApp. See [WHATSAPP.md](WHATSAPP.md).
- **Calling** (Exotel / Twilio / Edesy) and **99acres**: copy the URLs from their Integrations cards, as in
  [CALLING.md](CALLING.md) and [99ACRES.md](99ACRES.md).
- **Instant alerts (web push)** need nothing: they work as soon as the site is on HTTPS. On iPhones people must add the
  CRM to the Home Screen first.
- **Team calls**: `CHAT_TURN_URLS` and `CHAT_TURN_SECRET` are already filled in. To check the relay, open a call
  between a phone on mobile data and a laptop on Wi-Fi.

## Automatic deploys (merging the dev branch into main = deploy)

Once the first manual deploy works (steps 1-9), GitHub can deploy for you: every time something is merged into the `main`
branch (your production branch), the server gets the new version by itself. A few minutes later the site is updated, or, if the new version
doesn't start properly, the old one is put back automatically.

```
 merge dev branch into main ──> GitHub starts the "deploy-hostinger" workflow
                          │  (waits for the runner installed on your server)
                          ▼
  runner on the VPS: fetch exactly this commit ─> deploy.sh --auto-rollback
        backup database ─> build 3 images ─> migrations (upgrade heads) ─> restart ─> health check
                          │ unhealthy? ──> previous images put back, workflow turns red, GitHub emails you
                          ▼
  final check: https://<your-domain>/login answers through nginx and the real certificate
```

**Why a runner on the server itself:** your repository's free GitHub Actions minutes have run out (that is why checks on
pull requests fail in seconds). A runner you install yourself is free, and it needs no SSH key or password stored in
GitHub: the job already runs where the CRM runs. The workflow only reacts to merges, never to pull requests, so
unreviewed code can't run on your server.

### Set it up (once, about 15 minutes)
1. **Be sure the manual deploy works** (`bash deploy/hostinger/deploy.sh` and the site opens).
2. On the server, as root:
   ```bash
   bash /opt/crm-wala/deploy/hostinger/setup-runner.sh
   ```
   It creates a normal user `crmdeploy` that can run Docker and owns the CRM folder, then prints the exact steps.
3. Install the runner: GitHub > the repository > **Settings > Actions > Runners > New self-hosted runner > Linux, x64**.
   Run the page's commands as `crmdeploy` (`su - crmdeploy`), adding `--labels crm-vps --name crm-vps --unattended` to
   the Configure command. Then, as root, `./svc.sh install crmdeploy && ./svc.sh start` inside the runner folder so it
   starts again after every reboot. In **Settings > Actions > Runners** it should show **crm-vps, Idle**.
4. Switch it on: **Settings > Secrets and variables > Actions > Variables > New repository variable**, name
   `AUTO_DEPLOY`, value `true`. (Set it to `false` or delete it to pause automatic deploys.)
5. Try it: **Actions > deploy-hostinger > Run workflow**. You should see the steps turn green.

### Which branch deploys where
- Feature branches are merged into `claude/zealous-hamilton-vz3nn9`, the repository's default ("dev") branch. Each of those
  merges updates the **Render development server**, as before. It does **not** touch this VPS.
- When the dev branch is stable, you merge it into `main` by hand. **Only a push to `main` starts this deploy** to the
  Hostinger production server. Nobody, and no tool, should push to `main` directly.
- The workflow file is read from the commit that was pushed to `main`, so it works whatever the default branch is called.

`main` is not a "child" of the dev branch. It starts as a copy of it, and after that the two are equal branches: dev moves
ahead with every feature, and `main` stays behind until you release.

**Create `main` (once):** GitHub > branch selector > type `main` > Create branch, made from the stable dev branch. Nothing
deploys yet, because the workflow only reacts to later pushes. Optionally add a branch protection rule for `main`
(Settings > Branches) that requires a pull request, so nobody pushes to it by accident.

**Release (each time the dev branch is stable):**
1. GitHub > Pull requests > **New pull request**.
2. Set **base: `main`** and **compare: `claude/zealous-hamilton-vz3nn9`**. GitHub lists what is new since the last release.
3. Create it (for example "Release 21 Nov"), read through the list of changes and wait for the checks.
4. Click **Merge pull request** and choose **Create a merge commit**. This starts the deploy: watch it in Actions >
   deploy-hostinger.

Use a plain merge commit, never "Squash" or "Rebase": those rewrite history, so the two branches look different to Git and
the next release shows conflicts for changes that were already released.

**Good habits**
- If you ever fix something urgently on `main` first, merge `main` back into the dev branch straight afterwards.
- To undo a bad release, open the release pull request and click **Revert**. Merge the new pull request it creates and the
  previous state is deployed. (The server also puts the old version back by itself if the new one doesn't start.)

### What to know
- **Tests are not run by this workflow.** Your pull request checks are the gate: merge only what is green (or what you have
  tested). The image build still catches TypeScript errors; the database migrations run before the new version starts.
- **A deploy takes 5-15 minutes on the one CPU** and the CRM is slower while it builds. Merges of only documentation,
  tests or workflow files don't trigger one. Because you merge into `main` only when the development branch is stable, that is naturally a batch of changes: pick a quiet hour.
- **Two deploys never overlap.** If you merge again during a deploy, the newer one waits its turn (if several are waiting,
  only the newest runs).
- **Database backup first, every time** (`/srv/crmwala/backups/db`, the last 14 days).
- **Rolling back** puts the old *code* back. Migrations only ever add tables and columns, so the old code still runs on the
  newer database. If a release really damaged data, restore the backup taken just before it (Super Admin > Backups).
- **A failed deploy sends GitHub's normal "workflow failed" email.** The log of each step is in Actions > deploy-hostinger.
- **Security:** anyone who can merge to main can run commands on your server (that is what deploying means), and the runner
  user can control Docker. Keep merge rights to people you trust, keep the repository private, and never set the tests'
  `CI_RUNNER` variable to the `crm-vps` runner, because that would run pull request code on the server.
- **Runner updates itself.** If it ever shows Offline: `cd /home/crmdeploy/<runner folder> && ./svc.sh status`.

## Everyday jobs

Most of these are buttons in Super Admin (superadmins only). The commands do the same on the server, as root.

| Job | In Super Admin | Command on the server |
|---|---|---|
| Put the newest code live | merge into `main` (automatic, see above); **Releases > Redeploy** rebuilds what is on the server | `bash /opt/crm-wala/deploy/hostinger/deploy.sh` |
| …building on your laptop instead | | on your computer: `SERVER=root@<server-ip> bash deploy/hostinger/ship-images.sh` |
| Undo the last deploy | **Releases > Roll back** | `bash /opt/crm-wala/deploy/hostinger/deploy.sh --rollback` |
| How is the server doing? | **Server** (CPU, memory, disk, charts, containers, alerts) | `bash /opt/crm-wala/deploy/hostinger/status.sh` |
| Logs | **Logs** (every container, nginx, coturn, SSH, Ubuntu, deploys) | `cd /opt/crm-wala/deploy/hostinger && docker compose -f docker-compose.prod.yml logs -f --tail 100 api worker` |
| Back up now | **Backups > Back up now** | `bash /opt/crm-wala/deploy/hostinger/backup.sh` |
| Restore a backup | **Backups > Restore** | `bash /opt/crm-wala/deploy/hostinger/restore.sh /srv/crmwala/backups/db/crm-<date>.dump` |
| Restart part of the CRM | **Server > Restart** | `docker compose -f docker-compose.prod.yml restart api` (in `deploy/hostinger`) |
| Free disk space | **Server > Free disk space** (also every Sunday) | `docker builder prune -af`, then removes images no container uses (keeps the running and `:previous` app images) |
| Run a background job now | **Background jobs > Run now** | |
| Change a setting | | edit `deploy/hostinger/.env`, then `docker compose -f docker-compose.prod.yml up -d` in that folder |

`deploy.sh` backs up the database before every release, builds one image at a time at low priority, runs the
migrations, restarts, and waits until the API and app answer. If they don't, it tells you to run `--rollback`, which
puts the previous images back (migrations only ever add tables and columns, so older code runs on the newer database).

`ship-images.sh` needs Docker and bash on your computer (Git Bash or WSL on Windows). It builds for the server's
x86-64 CPU even on an Apple Silicon Mac. It uploads about 1.1 GB (compressed) each time, so on a slow connection building on the
server can be quicker.

## The Admin panel's Server pages
Super Admin has a **Server** group, visible to superadmins only:
- **Server**: CPU, memory, swap, disk and network now and as 24-hour or 7-day charts; each container's state, CPU and
  memory with a Restart button; nginx, coturn, Docker, fail2ban, the helper and the deploy runner; the HTTPS
  certificate's expiry (with Renew); disk use by uploads, database, backups and Docker (with Free disk space); the
  biggest database tables; and a list of problems to look at.
- **Backups**: every backup with its size and whether it was checked; Back up now, Check, Download and Restore; the
  schedule (time, days kept, weekly check, weekly clean-up); the off-site copy's status.
- **Releases**: the commit that is running, when the app was built, Redeploy and Roll back, and the deploy history.
- **Logs**: the last 300 to 5,000 lines of any part, with search, "errors only", refresh every 10 seconds and Save.
- **Background jobs**: every timed job of the CRM (reminders, campaigns, billing...) with its schedule, last run,
  runs and failures in the last 24 hours, history and Run now; plus the server's own scheduled jobs.

Restore, deploy, roll back, restart, downloads and schedule changes ask for a fresh authenticator code, a restore also
asks you to type RESTORE, and each of them is written to Audit logs. A restore makes a safety backup first, and the
Admin panel stays up during it and reconnects by itself. (A restore also puts back the audit log of that day, so its own
entry disappears with it; the Backups page's history, which lives on the server's disk, still shows who restored what.)

**Alerts by email.** Every 5 minutes the CRM checks the helper's findings and emails all active superadmins (plus any
addresses in `OPS_ALERT_EMAILS` in `.env`) about new problems: a part not running, disk over 80 or 90%, memory nearly
full, heavy swapping, no backup for over a day, a failed backup or check, a certificate close to expiry, or the helper
itself stopping. Each alert is sent once, then again after 12-24 hours if it is still there. Email needs step 4's
email settings.

**How it works.** The pages can't run commands themselves. A small service on the server, `crmwala-ops`
(`deploy/hostinger/ops_agent.py`, run by systemd as root), does the work. The API only drops a request file into
`/srv/crmwala/ops/inbox`; the helper accepts only its fixed list of tasks, checks every argument again and runs the same
scripts as above, never a free command. Its results go to `/srv/crmwala/ops/out`, which the API can only read. It picks up
new code by itself after a deploy. To check on it: `systemctl status crmwala-ops` and `journalctl -u crmwala-ops -n 50`;
to reinstall it: `bash deploy/hostinger/install-ops-agent.sh`. On the Render development server these pages say the
server tools aren't available there and show only the database and job checks.

## Moving files off the server
Uploads are kept under `/srv/crmwala/uploads` with the same names the bucket will use, so moving is a copy:
1. Create an R2 bucket and an API token for it (R2 > Manage API tokens), and add it to rclone as in step 9.
2. `rclone copy /srv/crmwala/uploads r2:<bucket>` (run it again right before switching to catch new files).
3. In `.env` set `STORAGE_BACKEND=s3`, `S3_BUCKET=<bucket>`,
   `S3_ENDPOINT_URL=https://<account-id>.r2.cloudflarestorage.com`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`, then
   `docker compose -f docker-compose.prod.yml up -d api worker` in `deploy/hostinger`.
4. Open a few old files and a call recording in the CRM. Once they open, the local copies can go.

## Security notes
- Only ports 22, 80, 443 and the TURN ports are open. The app's own ports (3000, 3001, 5000) are bound to 127.0.0.1;
  Postgres and Redis aren't published at all. (Docker ignores ufw for published ports, which is why this matters.)
- After you have logged in with an SSH key at least once, you can turn off password logins: set
  `PasswordAuthentication no` in `/etc/ssh/sshd_config.d/50-cloud-init.conf` (or `sshd_config`) and
  `systemctl restart ssh`. Keep the hPanel browser terminal as your way back in.
- For extra safety on Super Admin, put your office IP in `ADMIN_ALLOWED_IPS` in `.env`, or uncomment the
  `allow`/`deny` lines for the admin site in `/etc/nginx/sites-available/crmwala.conf`.
- The app connects to Postgres as `crm_app`, which can't bypass row-level security, so each workspace only ever
  sees its own data.
- Ubuntu installs security updates by itself (unattended-upgrades). Reboot once a month or when
  `/var/run/reboot-required` exists: everything starts again by itself.

## If something goes wrong
- **`enable-https.sh` says a name points elsewhere:** the DNS record isn't there yet or still has an old value; check
  with `getent hosts crm.yourcompany.com` and wait.
- **Certificate request fails:** port 80 must be reachable from the internet (Hostinger firewall) and both names must
  point at the server.
- **"Unsafe production configuration" in the API logs:** a required setting in `.env` is missing; the message lists it.
- **A build is killed (out of memory):** set `SKIP_TYPECHECK=1` in `.env` and run `deploy.sh` again, or use
  `ship-images.sh`.
- **Calls connect on Wi-Fi but not on mobile data:** check `systemctl status coturn`, the TURN ports in both firewalls,
  and that `PUBLIC_IP` in `.env` is the server's real address.
- **Super Admin > Server says the helper isn't running or stopped answering:** `systemctl restart crmwala-ops`, then
  `journalctl -u crmwala-ops -n 50`. Nightly backups pause while it is down (and you get an email about it).
- **Uploading a call recording fails:** nginx allows 320 MB on the recording upload only; the CRM caps it at
  `CHAT_RECORDING_MAX_MB` (300).
