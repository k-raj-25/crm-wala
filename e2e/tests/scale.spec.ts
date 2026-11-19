import { test, expect } from "@playwright/test";
import path from "node:path";
import { api, PASSWORD, ROLES, uniq } from "./helpers";

/**
 * Scalability checks against the big demo book (3,000+ leads, 2,000+ clients, 600+ deals).
 * Budgets are deliberately generous (a laptop or a small CI machine must pass); they exist to catch a page that suddenly gets 10x slower.
 * Loosen on slow machines:  E2E_BUDGET_FACTOR=2 npm run e2e
 */
const F = Number(process.env.E2E_BUDGET_FACTOR ?? 1);
const ms = (n: number) => n * F;
// A fresh sign-in of its own: these checks run last, after the functional tests have used (and rotated) the owner's saved
// session, so the login saved at setup can no longer be refreshed by the time they start.
const SCALE_AUTH = path.join(__dirname, "..", ".auth", "owner-scale.json");
test.beforeAll(async ({ playwright, baseURL }) => {
  const ctx = await playwright.request.newContext({ baseURL, storageState: { cookies: [], origins: [] } }); // not the file below: it is written here
  const r = await ctx.post("/api/v1/auth/login", { data: { email: ROLES.owner.email, password: PASSWORD } });
  expect(r.ok(), `owner sign-in for the scale checks: HTTP ${r.status()}`).toBeTruthy();
  await ctx.storageState({ path: SCALE_AUTH });
  await ctx.dispose();
});
test.use({ storageState: SCALE_AUTH });
test.describe.configure({ mode: "serial" });

async function timed(fn: () => Promise<unknown>) { const t = Date.now(); await fn(); return Date.now() - t; }
async function p95(fn: () => Promise<unknown>, n = 12) {
  const all: number[] = [];
  for (let i = 0; i < n; i++) all.push(await timed(fn));
  all.sort((a, b) => a - b);
  return { median: all[Math.floor(n / 2)], p95: all[Math.ceil(n * 0.95) - 1], all };
}

test.describe("API speed with a big book of data", () => {
  const LISTS: [string, string, number][] = [
    ["leads, first page", "/api/v1/leads?per_page=25", 1500],
    ["leads, 100 rows", "/api/v1/leads?per_page=100", 2500],
    ["leads, search by name", "/api/v1/leads?q=Sharma&per_page=25", 2000],
    ["leads, filtered by status", "/api/v1/leads?status=new&per_page=25", 1500],
    ["leads, deep page", "/api/v1/leads?per_page=25&page=100", 2000],
    ["clients, first page", "/api/v1/contacts?per_page=25", 1500],
    ["deals, first page", "/api/v1/deals?per_page=25", 1500],
    ["dashboard", "/api/v1/dashboard?days=30", 4000],
    ["units (all flats)", "/api/v1/units?per_page=100", 2500],
    ["global search", "/api/v1/search?q=Aarti", 2500],
  ];
  for (const [label, url, budget] of LISTS) {
    test(`${label} answers in under ${budget} ms (95th percentile)`, async ({ page }) => {
      await page.goto("/app");
      await page.waitForLoadState("networkidle").catch(() => {});   // the saved login may be older than the access token's lifetime on a long run; let the app refresh it before calling the API directly
      const r = await p95(async () => { const x = await api(page, "GET", url); expect(x.status).toBe(200); });
      console.log(`${label}: median ${r.median} ms, p95 ${r.p95} ms`);
      expect(r.p95).toBeLessThan(ms(budget));
    });
  }

  test("the pipeline board (600+ deals) loads in time", async ({ page }) => {
    await page.goto("/app");
    const p = (await api(page, "GET", "/api/v1/pipelines")).data[0];
    const r = await p95(async () => { expect((await api(page, "GET", `/api/v1/pipelines/${p.id}/board`)).status).toBe(200); }, 8);
    console.log(`board: median ${r.median} ms, p95 ${r.p95} ms`);
    expect(r.p95).toBeLessThan(ms(4000));
  });

  test("lists report an honest total and the last page is not empty", async ({ page }) => {
    await page.goto("/app");
    const first = await api(page, "GET", "/api/v1/leads?per_page=25");
    const { total, pages } = first.json.meta;
    expect(total).toBeGreaterThanOrEqual(3000);
    const last = await api(page, "GET", `/api/v1/leads?per_page=25&page=${pages}`);
    expect(last.data.length).toBeGreaterThan(0);
    expect((await api(page, "GET", `/api/v1/leads?per_page=25&page=${pages + 5}`)).data.length).toBe(0);
  });

  test("an absurd page size is capped, not obeyed", async ({ page }) => {
    await page.goto("/app");
    const r = await api(page, "GET", "/api/v1/leads?per_page=100000");
    expect([200, 422]).toContain(r.status);
    if (r.status === 200) expect(r.data.length).toBeLessThanOrEqual(100);
  });
});

test.describe("many people at once", () => {
  test("40 requests at the same time: none fail, none take too long", async ({ page }) => {
    await page.goto("/app");
    const urls = ["/api/v1/leads?per_page=25", "/api/v1/deals?per_page=25", "/api/v1/contacts?per_page=25", "/api/v1/dashboard?days=30"];
    const t = Date.now();
    const res = await Promise.all(Array.from({ length: 40 }, (_, i) => api(page, "GET", urls[i % urls.length])));
    const took = Date.now() - t;
    console.log(`40 parallel requests: ${took} ms`);
    expect(res.filter((r) => r.status >= 500)).toHaveLength(0);
    expect(res.every((r) => r.status === 200)).toBeTruthy();
    expect(took).toBeLessThan(ms(30_000));
  });

  test("25 leads created at the same time all land, with no duplicates or failures", async ({ page }) => {
    await page.goto("/app");
    const before = (await api(page, "GET", "/api/v1/leads?per_page=1")).json.meta.total;
    const tag = uniq("burst");
    const res = await Promise.all(Array.from({ length: 25 }, (_, i) => api(page, "POST", "/api/v1/leads", { first_name: `${tag}`, last_name: `n${i}`, source: "website" })));
    expect(res.map((r) => r.status)).toEqual(Array(25).fill(201));
    expect(new Set(res.map((r) => r.data.id)).size).toBe(25);
    const after = (await api(page, "GET", "/api/v1/leads?per_page=1")).json.meta.total;
    expect(after - before).toBe(25);
    for (const r of res) await api(page, "DELETE", `/api/v1/leads/${r.data.id}`);
  });

  test("10 people signing in at once all get in", async ({ browser }) => {
    const ctxs = await Promise.all(Array.from({ length: 10 }, () => browser.newContext({ storageState: { cookies: [], origins: [] } })) /* signed out: a signed-in browser is sent away from /login */);
    const pages = await Promise.all(ctxs.map((c) => c.newPage()));
    await Promise.all(pages.map(async (p) => {
      await p.goto("/login");
      await p.getByPlaceholder("you@company.com").fill("priya@demo.crmwala.dev");
      await p.locator('input[autocomplete="current-password"]').fill("Demo@12345");
      await p.getByRole("button", { name: "Sign in" }).click();
      await p.waitForURL(/\/app/, { timeout: 30_000 });
    }));
    await Promise.all(ctxs.map((c) => c.close()));
  });
});

test.describe("page speed in the browser", () => {
  const PAGES: [string, string, number][] = [
    ["Leads (3,000+ leads)", "/app/leads", 6000],
    ["Pipeline board (600+ deals)", "/app/pipeline", 7000],
    ["Projects", "/app/projects", 5000],
    ["Inventory", "/app/inventory", 5000],
    ["Calendar", "/app/calendar", 5000],
    ["Home dashboard", "/app", 7000],
  ];
  for (const [label, url, budget] of PAGES) {
    test(`${label} is usable within ${budget} ms`, async ({ page }) => {
      const t = Date.now();
      await page.goto(url, { waitUntil: "domcontentloaded" });
      await page.locator("main h1, main h2").first().waitFor();
      await page.waitForLoadState("networkidle");
      const took = Date.now() - t;
      console.log(`${label}: ${took} ms`);
      expect(took).toBeLessThan(ms(budget));
    });
  }

  test("a 3,000-lead page does not bloat the screen (DOM stays small)", async ({ page }) => {
    await page.goto("/app/leads");
    await page.waitForLoadState("networkidle");
    const nodes = await page.evaluate(() => document.querySelectorAll("*").length);
    console.log(`leads page DOM nodes: ${nodes}`);
    expect(nodes).toBeLessThan(8000);
  });

  test("typing in search fires one tidy request, not one per key", async ({ page }) => {
    await page.goto("/app/leads");
    await page.waitForLoadState("networkidle");
    let calls = 0;
    page.on("request", (r) => { if (r.url().includes("/api/v1/leads?") && r.url().includes("q=")) calls++; });
    await page.getByPlaceholder("Search leads by name, phone or email…").pressSequentially("Aarti Desai", { delay: 40 });
    await page.waitForLoadState("networkidle");
    await page.waitForTimeout(800);
    console.log(`search requests for 11 keystrokes: ${calls}`);
    expect(calls).toBeLessThanOrEqual(3);
  });
});
