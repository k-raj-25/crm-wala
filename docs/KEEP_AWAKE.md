# Keeping the free Render servers awake (ping workaround)

Render's free web services go to sleep after ~15 minutes without traffic, and the first visit afterwards takes 30-60 seconds. A free uptime monitor that opens a page every 5 minutes keeps them awake.

## Addresses to ping

Replace the hosts with your real Render URLs (shown on each service's page in Render).

| Service | URL to ping | What it does |
|---|---|---|
| Backend (`crmwala-api`) | `https://<your-api>.onrender.com/ping` | Instant `{"status":"ok"}`, no database, no login |
| Backend, deeper check (optional) | `https://<your-api>.onrender.com/healthz` | Same, plus a tiny `select 1` on the database |
| Frontend (`crmwala-web`) | `https://<your-web>.onrender.com/ping` | Instant `ok`, no login |
| Admin console (`crmwala-admin`), if you use it | `https://<your-admin>.onrender.com/ping` | Instant `ok`, no login |

All of these are public, need no login or cookies, and answer in milliseconds once the service is awake.

## Set it up with UptimeRobot (free)

1. Sign up at uptimerobot.com (free plan, checks every 5 minutes).
2. **Add New Monitor** > Monitor Type **HTTP(s)**.
3. Friendly name `CRM API`, URL = the backend `/ping` address above, Monitoring interval **5 minutes**. Create.
4. Repeat for the frontend (`CRM Web`), and for the admin console if needed.
5. Optional: add your email under alert contacts to be told if a service goes down.

## Or with cron-job.org (free)

1. Sign up at cron-job.org, then **Create cronjob**.
2. Title `CRM API ping`, URL = the backend `/ping` address.
3. Schedule: **Every 5 minutes**. Save. Repeat for the frontend (and admin).

Use 5 minutes, not longer: Render sleeps at ~15 minutes idle, so 5 leaves room for a missed ping.

## Things to know

- **Free hours may run out.** Render gives about 750 free instance hours per workspace per month. One always-on service uses ~720 hours (24 x 30), so keeping two or three services awake can use up the allowance, after which Render suspends the services until the next month. Keep only the services you really need awake (usually the backend and the frontend).
- **The free database still expires.** Render's free Postgres is deleted after 30 days, and pings do not change that. Upgrade it or move to another Postgres (see `docs/DEPLOY_RENDER.md`, "Keeping data longer").
- A sleeping service that gets pinged wakes up in 30-60 seconds, so the first one or two pings after a cold start may time out. That is normal.
- Pings keep the servers awake but do not make the free instances any faster or bigger (512 MB RAM).
