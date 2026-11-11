# Automated tests for CRM Wala

This folder is a **robot tester**. It opens a real browser (Chrome), signs in as the owner, a manager and a sales rep, clicks through the CRM the way a person would, and tells you if anything is broken. It uses a made-up database, so **it can never touch real data**.

The tool it uses is called [Playwright](https://playwright.dev). A "Playwright suite" just means this set of test scripts.

## Run everything (one command)

First time only (installs the tools, about 2 minutes):

```bash
npm install                 # the website
npm run e2e:install         # the test tools and the Chrome browser they drive
python -m venv backend/.venv && backend/.venv/bin/pip install -r backend/requirements.txt   # Windows: backend\.venv\Scripts\pip
docker compose -f docker-compose.dev.yml up -d      # the local Postgres + Redis (skip if already running)
```

Then, any time:

```bash
npm run test:all            # backend API tests, then browser tests (about 6 minutes)
```

Other handy versions:

| Command | What it does |
|---|---|
| `npm run e2e` | Browser tests only |
| `npm run test:all -- --api-only` | Backend API tests only (fast, about 1 minute) |
| `npm run test:all -- --e2e-only` | Browser tests only |
| `npm run e2e -- --project=scale` | Only the "is it still fast with lots of data?" checks |
| `npm run e2e -- --project=visual` | Only the screenshot sweep |
| `npm run e2e -- tests/leads.spec.ts` | Only one area |
| `npm run e2e -- --headed` | Watch the browser do it |
| `E2E_SKIP_BUILD=1 npm run e2e` | Skip rebuilding the website (when you have not changed the website code) |

When it ends, open the report: `npm --prefix e2e run report`. Screenshots are in `e2e/screenshots/`.

## What it does by itself

1. Creates a fresh database called **`crm_e2e`** (the script refuses to run on any database whose name does not end in `_e2e`) and fills it with the standard demo company, plus **3,000 leads, 2,000 clients and 600 deals** so long lists are tested for real.
2. Starts the API on port 5055 and the website on port 3055 (your normal dev servers on 5000 / 3000 are not used).
3. Signs in as **owner** (Aarav), **manager** (Priya) and **sales rep** (Rohit). All demo passwords are `Demo@12345`.
4. Runs three groups of tests.

## What is checked

**Functional** (`tests/*.spec.ts`): sign in and out, who is allowed to do what, leads (search, filters, pages, create, open), pipeline (board, list, new deal, moving and winning a deal), projects and inventory, attendance (team board, register, leave request and approval), calendar (day/week/month, stepping, event types), help (search, open an article, ask a question), settings (every section opens, profile saves, light/dark remembered).

**Lead at a glance** (`tests/lead-glance.spec.ts`): the lead view shows short summaries first and opens the rest with one click. Checked with a heavy lead (12 to-dos, 9 visits), an empty lead and a very long name, in glass, simple, sunlight, extra-large text and compact spacing, light and dark, on a desktop, a laptop and two phones, plus Hindi.

**Look and feel** (`tests/visual.spec.ts`): every main page, for the owner and a rep, in **light and dark**, on a **desktop and a phone** (72 screenshots). Besides taking the pictures it checks that nothing runs off the side of the screen, that dark mode really is dark, and that no page shows an error.

**Scale** (`tests/scale.spec.ts`): with the big data above it times the main lists, search, deep pages, the pipeline board and the dashboard, fires 40 requests at once, creates 25 leads at once, signs in 10 people at once, and measures how fast each page becomes usable. The time limits are generous. They exist to catch "this page just got 10 times slower". On a slow computer: `E2E_BUDGET_FACTOR=2 npm run e2e`.

**Backend API tests** (`backend/tests/`, run by pytest): the rules behind the screens. `test_lists_and_limits.py` is new: paging at scale, search, the New deal defaults, and what a sales rep may not do.

**Network** (`tests/network.spec.ts`): API 500, slow API, expired session, double-click on Create. One test is marked `fixme` (offline mid-search shows a blank page when the service worker is not running), see the comment in the file.

**Not built yet** (see the project test plan): AXE accessibility scans, Hindi/Punjabi and XL-text looks, glass/simple/sunlight themes, pixel baselines, fake WhatsApp/Exotel servers, k6 load script.

## On every pull request

`.github/workflows/tests.yml` runs the type check, the backend tests and this whole suite on every PR. If it fails, open the run, then **Artifacts > e2e-report-and-screenshots** to see exactly what broke.

## For Claude (a thread or a scheduled routine)

To check the CRM and fix what is broken:

1. Make sure Postgres and Redis are running (`docker compose -f docker-compose.dev.yml up -d`, or `service postgresql start && redis-server --daemonize yes`). The Postgres admin login (default `postgres` / `postgres`) lets the seed script create `crm_e2e`; otherwise set `E2E_ADMIN_URL`.
2. `npm run test:all`. A failure prints the test name, what it expected and a screenshot path under `e2e/results/`. Open that PNG to see what the page looked like.
3. Decide: **is the app wrong or is the test out of date?** If a button was deliberately renamed, update the test. If the app is wrong, fix the app, then re-run only that file (`npm run e2e -- tests/leads.spec.ts`) and finally the whole suite.
4. Never skip, delete or loosen a test just to get green. Loosen a time limit only with a reason in the commit message.
5. Open a PR (CI re-runs everything). A routine can do this on a schedule: run `npm run test:all`, and if anything fails, fix on a branch and open a PR that quotes the failing test names.

## Adding a test

Copy a file in `tests/`, keep the test name a plain sentence ("a rep cannot approve their own leave"). `tests/helpers.ts` has `api()` (call the API the way the browser does), `watchErrors()` (fail the test if the page throws), `uniq()` (a unique name so reruns never clash) and the three logins. When you add a feature, add its test in the same PR, as you update the flow map and the Help guide.

## Files

```
e2e/
  playwright.config.ts   how it starts everything
  seed/prepare_db.py     builds the crm_e2e database (demo data + big lists)
  serve-web.mjs          builds and starts the website for the tests
  run-all.mjs            "npm run test:all"
  tests/                 the tests
```
