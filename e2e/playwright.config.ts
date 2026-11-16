import { defineConfig, devices } from "@playwright/test";
import path from "node:path";

/**
 * CRM Wala end-to-end tests. Read e2e/README.md first.
 *
 * `npx playwright test` (or `npm run e2e` from the repo root) does everything itself:
 *   1. builds a throwaway database called crm_e2e and fills it with demo + big-list data   (seed/prepare_db.py)
 *   2. starts the API on :5055 and the website on :3055
 *   3. logs in as owner, manager and rep and remembers the logins                           (tests/auth.setup.ts)
 *   4. runs the functional tests, the light/dark + desktop/mobile screenshot sweep, and the scale checks.
 * Nothing here ever touches a real or development database: the seed script refuses any name not ending in `_e2e`.
 */
const ROOT = path.resolve(__dirname, "..");
const API_PORT = Number(process.env.E2E_API_PORT ?? 5055);
const WEB_PORT = Number(process.env.E2E_WEB_PORT ?? 3055);
const API = `http://localhost:${API_PORT}`;
const WEB = `http://localhost:${WEB_PORT}`;
const DB_URL = process.env.E2E_DATABASE_URL ?? "postgresql+psycopg://crm_app:crm_app_dev@localhost:5432/crm_e2e";
const PY = process.env.E2E_PYTHON ?? (process.platform === "win32" ? "backend\\.venv\\Scripts\\python" : "backend/.venv/bin/python");
const FLASK = process.env.E2E_FLASK ?? (process.platform === "win32" ? "backend\\.venv\\Scripts\\flask" : "backend/.venv/bin/flask");

export const AUTH_DIR = path.join(__dirname, ".auth");

export default defineConfig({
  testDir: "./tests",
  outputDir: "./results",
  timeout: 60_000,
  expect: { timeout: 10_000 },
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  workers: process.env.CI ? 2 : undefined,
  reporter: [["list"], ["html", { open: "never", outputFolder: "./report" }], ["json", { outputFile: "./results.json" }]],
  use: {
    baseURL: WEB,
    // Optional: drive an already-installed browser ("msedge" or "chrome") instead of the downloaded Chromium (used by the Windows CI runner).
    channel: process.env.E2E_BROWSER_CHANNEL || undefined,
    trace: "off",
    screenshot: "only-on-failure",
    video: "off",
    serviceWorkers: "block",
  },
  projects: [
    { name: "setup", testMatch: /auth\.setup\.ts/ },
    { name: "functional", testMatch: /.*\.spec\.ts/, testIgnore: [/visual\.spec\.ts/, /scale\.spec\.ts/], dependencies: ["setup"], use: { ...devices["Desktop Chrome"] } },
    { name: "visual", testMatch: /visual\.spec\.ts/, dependencies: ["setup"], use: { ...devices["Desktop Chrome"] } },
    { name: "scale", testMatch: /scale\.spec\.ts/, dependencies: ["setup"], fullyParallel: false, use: { ...devices["Desktop Chrome"] } },
  ],
  webServer: [
    {
      // Build the fake database, then start the API. Ready when /healthz answers.
      command: `${PY} e2e/seed/prepare_db.py && ${FLASK} --app backend/wsgi.py run -p ${API_PORT}`,
      cwd: ROOT,
      url: `${API}/healthz`,
      timeout: 240_000,
      reuseExistingServer: !process.env.CI,
      stdout: "ignore", stderr: "pipe",
      env: {
        DATABASE_URL: DB_URL,
        APP_ENV: "development",
        RATELIMIT_ENABLED: "false", // tests log in many times from one address
        REDIS_URL: process.env.REDIS_URL ?? "redis://localhost:6379/15", // separate Redis database number
        EMAIL_PROVIDER: "console",
        BILLING_PROVIDER: "mock",
        WEB_ORIGIN: WEB,
        PYTHONPATH: path.join(ROOT, "backend"),
      },
    },
    {
      // Production build of the website pointing at the test API (skipped when E2E_SKIP_BUILD=1 and a build exists).
      command: `node e2e/serve-web.mjs`,
      cwd: ROOT,
      url: `${WEB}/login`,
      timeout: 600_000,
      reuseExistingServer: !process.env.CI,
      stdout: "ignore", stderr: "pipe",
      env: { API_URL: API, E2E_WEB_PORT: String(WEB_PORT), SKIP_TYPECHECK: "1", NEXT_TELEMETRY_DISABLED: "1" },
    },
  ],
});
