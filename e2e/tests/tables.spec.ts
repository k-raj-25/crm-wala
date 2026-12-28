import fs from "node:fs";
import path from "node:path";
import { test, expect, devices, type Page } from "@playwright/test";
import { api, authFile, settled, uniq, uniquePhone, watchErrors } from "./helpers";

/**
 * Tables use the whole width of the screen, and each row is as short as it can be without looking cramped.
 *  - list pages (leads, clients, builders, inventory, projects list, reports) and the table sections of Settings have no width cap
 *  - rows are shorter than before (leads were 65px, inventory 60px at 1920 wide) but keep at least 6px above and below the text
 *  - nothing is clipped inside a cell, and the page never scrolls sideways, in every look, text size and spacing, light and dark,
 *    on a big screen, a laptop and a phone
 *  - the Columns picker: every column on scrolls inside the table, few columns still fill the width
 *  - a very long name is cut short instead of making its row taller; an empty search keeps the full-width card
 */
const OUT = path.join(__dirname, "..", "screenshots", "tables");
test.use({ storageState: authFile("owner") });

/** The page area, and the table (or table-like list) on it: where they sit, and how tall the body rows are. */
async function measure(page: Page, selector = "table") {
  return page.evaluate((sel) => {
    const box = document.querySelector<HTMLElement>("[data-page-width]")!;
    const cs = getComputedStyle(box);
    const b = box.getBoundingClientRect();
    const t = document.querySelector<HTMLElement>(sel);
    const tb = t?.getBoundingClientRect();
    const rows = t ? [...t.querySelectorAll<HTMLElement>(sel === "table" ? "tbody tr" : "[data-row]")].map((r) => r.getBoundingClientRect().height).filter((h) => h > 0) : [];
    return {
      width: box.dataset.pageWidth, boxW: b.width, parentW: box.parentElement!.getBoundingClientRect().width,
      innerLeft: b.left + parseFloat(cs.paddingLeft), innerRight: b.right - parseFloat(cs.paddingRight),
      tLeft: tb?.left ?? 0, tRight: tb?.right ?? 0, tW: tb?.width ?? 0, rows,
    };
  }, selector);
}
async function noSideScroll(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow, "the page is wider than the screen").toBeLessThanOrEqual(1);
}
/** No cell cuts its own content off at the top or bottom (a sign the row got too short). */
async function nothingClipped(page: Page) {
  const clipped = await page.evaluate(() => [...document.querySelectorAll<HTMLElement>("tbody td, [data-row] > *")].filter((c) => c.offsetHeight > 0 && c.scrollHeight > c.clientHeight + 2 && getComputedStyle(c).overflowY !== "visible").map((c) => c.textContent?.slice(0, 40)));
  expect(clipped, "cells with clipped content").toEqual([]);
}
/** Each body row keeps at least 6px between its content and its edges. */
async function breathingRoom(page: Page) {
  const tight = await page.evaluate(() => [...document.querySelectorAll<HTMLElement>("tbody td")].filter((c) => c.offsetHeight > 0 && parseFloat(getComputedStyle(c).paddingTop) < 6 && c.closest("table")!.querySelector("thead")).length);
  expect(tight, "cells with almost no padding").toBe(0);
}

const LIST_PAGES = [
  { url: "/app/leads", sel: "table", maxRow: 56 },
  { url: "/app/contacts", sel: "table", maxRow: 52 },
  { url: "/app/companies", sel: "table", maxRow: 52 },
  { url: "/app/inventory", sel: "[data-table='inventory']", maxRow: 44 },
  { url: "/app/projects", sel: "[data-table='projects']", maxRow: 56 },
];

test.describe("tables fill the page width", () => {
  for (const width of [1280, 1920, 2560]) {
    test(`list pages use the whole width at ${width}px, with shorter rows`, async ({ page }) => {
      const errors = watchErrors(page);
      await page.setViewportSize({ width, height: 1000 });
      await page.addInitScript(() => { try { localStorage.setItem("projects-view", "list"); } catch { /* private window */ } });
      for (const p of LIST_PAGES) {
        await page.goto(p.url); await settled(page);
        await expect(page.locator(p.sel).first()).toBeVisible();
        const m = await measure(page, p.sel);
        expect(m.width, p.url).toBe("full");
        expect(Math.abs(m.boxW - m.parentW), `${p.url}: the page area is capped`).toBeLessThanOrEqual(1);
        expect(m.tLeft, `${p.url}: table starts late`).toBeLessThanOrEqual(m.innerLeft + 2);
        expect(m.tRight, `${p.url}: table stops short of the right edge`).toBeGreaterThanOrEqual(m.innerRight - 2);
        expect(m.rows.length, `${p.url}: no rows`).toBeGreaterThan(0);
        expect(Math.max(...m.rows), `${p.url}: rows too tall`).toBeLessThanOrEqual(p.maxRow);
        expect(Math.min(...m.rows), `${p.url}: rows squashed`).toBeGreaterThanOrEqual(32);
        await nothingClipped(page);
        await noSideScroll(page);
      }
      expect(errors).toEqual([]);
    });
  }

  test("Projects cards keep their size on a wide screen; extra room makes more cards in a row instead of stretching them", async ({ page }) => {
    await page.addInitScript(() => { try { localStorage.setItem("projects-view", "grid"); } catch { /* private window */ } });
    const widths: Record<number, number[]> = {};
    for (const width of [1440, 1920, 2560]) {
      await page.setViewportSize({ width, height: 1000 });
      await page.goto("/app/projects"); await settled(page);
      const cards = page.locator("[data-page-width] a[href^='/app/projects/']");
      await expect(cards.first()).toBeVisible();
      widths[width] = await cards.evaluateAll((els) => els.map((e) => Math.round(e.getBoundingClientRect().width)));
      expect(Math.max(...widths[width]), `cards stretched at ${width}px`).toBeLessThanOrEqual(381);
      expect(Math.min(...widths[width])).toBeGreaterThanOrEqual(330);
      await noSideScroll(page);
    }
    // on a screen wide enough for more than one row's worth, all demo projects sit in a single row
    const tops = await page.locator("[data-page-width] a[href^='/app/projects/']").evaluateAll((els) => new Set(els.map((e) => Math.round(e.getBoundingClientRect().top))).size);
    expect(tops, "cards should share one row at 2560px").toBe(1);
  });

  test("the team table in Settings uses the whole width; Settings forms keep their reading width and the menu stays put", async ({ page }) => {
    await page.setViewportSize({ width: 1920, height: 1000 });
    await page.goto("/app/settings/team"); await settled(page);
    const nav = await page.getByRole("navigation", { name: "Settings" }).boundingBox();
    const m = await measure(page);
    expect(m.width).toBe("full");
    expect(m.tRight).toBeGreaterThanOrEqual(m.innerRight - 2);
    expect(Math.max(...m.rows)).toBeLessThanOrEqual(56);
    await breathingRoom(page);
    await page.goto("/app/settings/profile"); await settled(page);
    const nav2 = await page.getByRole("navigation", { name: "Settings" }).boundingBox();
    expect(Math.abs(nav2!.x - nav!.x), "the settings menu jumped sideways").toBeLessThanOrEqual(1);
    const form = await page.locator("[data-page-width] .min-w-0").first().boundingBox();
    expect(form!.width, "forms should not stretch across a wide screen").toBeLessThanOrEqual(961);
  });

  test("the reports table, the flats table on a project and the attendance register fill their cards", async ({ page }) => {
    await page.setViewportSize({ width: 1920, height: 1000 });
    await page.goto("/app/reports?r=sales_by_agent"); await settled(page);
    expect((await measure(page, "body")).width).toBe("full");
    await page.goto("/app/attendance"); await settled(page);
    expect((await measure(page, "body")).width).toBe("full");
    await page.getByRole("tab", { name: "Monthly register" }).click(); await settled(page);
    const reg = await page.locator("table").first().boundingBox();
    const m = await measure(page, "body");
    expect(reg!.x + reg!.width).toBeGreaterThanOrEqual(m.innerRight - 40); // inside its card's padding
    await noSideScroll(page);
  });
});

/** Every other app page, and its loading placeholder, uses the whole width too: none stops at 1280 or 1600px. */
const OTHER_PAGES = ["/app", "/app/tasks", "/app/calendar", "/app/inbox", "/app/activities", "/app/notifications", "/app/pipeline", "/app/pipeline/deals", "/app/rentals",
  "/app/campaigns", "/app/campaigns/templates", "/app/automations", "/app/integrations", "/app/billing", "/app/help", "/app/training", "/app/ai", "/app/compare"];

test.describe("every page fills the width", () => {
  test("all other app pages use the whole width at 2560px, without scrolling sideways", async ({ page }) => {
    await page.setViewportSize({ width: 2560, height: 1000 });
    const capped: string[] = [];
    for (const url of OTHER_PAGES) {
      await page.goto(url); await settled(page);
      const box = page.locator("[data-page-width]").first();
      await expect(box, url).toBeVisible();
      const m = await measure(page, "body");
      if (m.width !== "full" || Math.abs(m.boxW - m.parentW) > 1) capped.push(`${url} (${Math.round(m.boxW)} of ${Math.round(m.parentW)}px)`);
      await noSideScroll(page);
      await page.screenshot({ path: path.join(OUT, "full-width", `${url.replace(/^\/app\/?/, "").replace(/\//g, "-") || "home"}.png`) });
    }
    expect(capped, "pages that still stop short of the screen edge").toEqual([]);
  });

  test("a lead, a client and a project page fill the width, and so do their loading placeholders", async ({ page }) => {
    await page.setViewportSize({ width: 2560, height: 1000 });
    for (const list of ["/app/leads", "/app/contacts", "/app/projects"]) {
      await page.goto(list); await settled(page);
      const href = await page.locator(`[data-page-width] a[href^='${list}/']`).first().getAttribute("href");
      // hold the page's data back so its loading placeholder stays on screen long enough to measure
      await page.route("**/api/v1/**", async (r) => { await new Promise((res) => setTimeout(res, 1500)); await r.continue().catch(() => {}); });
      await page.goto(href!);
      const ph = page.locator("[role=status][aria-busy] [data-page-width]").first();
      if (await ph.isVisible().catch(() => false)) expect(await ph.evaluate((e) => Math.abs(e.getBoundingClientRect().width - e.parentElement!.parentElement!.getBoundingClientRect().width) <= 1), `${href}: placeholder capped`).toBe(true);
      await page.unroute("**/api/v1/**");
      await settled(page);
      const m = await measure(page, "body");
      expect(m.width, href!).toBe("full");
      expect(Math.abs(m.boxW - m.parentW), `${href}: the page area is capped`).toBeLessThanOrEqual(1);
      await noSideScroll(page);
    }
  });
});

test.describe("tables with odd data", () => {
  test("a very long name and location are cut short; the row does not grow and the page does not scroll sideways", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    const first = uniq("Tbl");
    const r = await api(page, "POST", "/api/v1/leads", { first_name: first, last_name: "Venkata Subramanian Balasubramaniam Krishnamoorthy-Raghunathan", phone: uniquePhone(), source: "website", bhk: "3 BHK", intent: "buy",
      locations: ["Golf Course Extension Road, Sector 65, Gurgaon, Haryana, India — near the very long named landmark"], budget_min: 9000000, budget_max: 12500000 });
    expect(r.status, JSON.stringify(r.json)).toBe(201);
    try {
      await page.goto(`/app/leads?q=${first}`); await settled(page);
      const row = page.locator("tbody tr").filter({ hasText: first });
      await expect(row).toHaveCount(1);
      expect((await row.boundingBox())!.height).toBeLessThanOrEqual(56);
      const name = await row.locator('td[data-col="name"] div').first().boundingBox();
      expect(name!.width).toBeLessThanOrEqual(321);
      await nothingClipped(page);
      await noSideScroll(page);
    } finally { await api(page, "DELETE", `/api/v1/leads/${r.data.id}`); }
  });

  test("Looking for starts with a capital letter (Buy, Rent, Invest), not buy / rent", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/app/leads?per_page=100"); await settled(page);
    const cells = await page.locator('tbody td[data-col="wants"] > div > div:first-child').allInnerTexts();
    expect(cells.length).toBeGreaterThan(10);
    expect(cells.filter((t) => /^[a-z]/.test(t)), "lowercase values").toEqual([]);
    expect(cells.some((t) => /^(Buy|Rent|Invest)\b/.test(t))).toBe(true);
  });

  test("a search with no results keeps the full-width card and shows the empty message", async ({ page }) => {
    await page.setViewportSize({ width: 1920, height: 1000 });
    await page.goto("/app/leads?q=zzzz-nothing-matches-this"); await settled(page);
    await expect(page.locator("tbody tr")).toHaveCount(0);
    await expect(page.getByText(/no leads|nothing|no results|no match/i).first()).toBeVisible();
    expect((await measure(page, "body")).width).toBe("full");
    await page.goto("/app/inventory?q=zzzz-nothing"); await settled(page);
    await expect(page.locator("[data-table='inventory'] [data-row]")).toHaveCount(0);
    await noSideScroll(page);
  });

  test("100 rows a page: every row is the same short height and the page still opens quickly", async ({ page }) => {
    await page.setViewportSize({ width: 1920, height: 1000 });
    const t0 = Date.now();
    await page.goto("/app/leads?per_page=100"); await expect(page.locator("tbody tr")).toHaveCount(100, { timeout: 15_000 });
    const took = Date.now() - t0;
    const m = await measure(page);
    expect(Math.max(...m.rows) - Math.min(...m.rows), "row heights vary").toBeLessThanOrEqual(8); // a row with a wrapped chip may be a few px taller
    expect(Math.max(...m.rows)).toBeLessThanOrEqual(56);
    expect(took).toBeLessThan(10_000 * Number(process.env.E2E_BUDGET_FACTOR ?? 1));
  });

  test("Columns picker: every column on scrolls inside the table; only a few columns still fill the width", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/app/leads"); await settled(page);
    await page.locator('[data-columns-button="leads"]').first().click();
    const p = page.locator('[data-columns-panel="leads"]');
    await p.getByRole("button", { name: "Select all columns" }).click();
    await page.keyboard.press("Escape");
    await settled(page);
    await noSideScroll(page);
    const scroller = await page.evaluate(() => { const t = document.querySelector("table")!; const s = t.parentElement!; return { sw: s.scrollWidth, cw: s.clientWidth, ox: getComputedStyle(s).overflowX }; });
    expect(scroller.sw).toBeGreaterThan(scroller.cw); // many columns: wider than the screen…
    expect(["auto", "scroll"]).toContain(scroller.ox); // …so it scrolls inside its card
    expect(Math.max(...(await measure(page)).rows)).toBeLessThanOrEqual(56);
    // now only a few
    await page.locator('[data-columns-button="leads"]').first().click();
    const boxes = p.getByRole("checkbox", { checked: true });
    for (let i = await boxes.count() - 1; i >= 0; i--) { const b = boxes.nth(i); const label = await b.getAttribute("aria-label"); if (!(await b.isDisabled()) && !["Status", "Budget"].includes(label ?? "")) await b.click(); }
    await page.keyboard.press("Escape"); await settled(page);
    const m = await measure(page);
    expect(m.tRight).toBeGreaterThanOrEqual(m.innerRight - 2);
    await nothingClipped(page);
    await page.locator('[data-columns-button="leads"]').first().click();
    await p.getByRole("button", { name: "Reset to default columns" }).click();
  });
});

// ── every look, text size and spacing, light and dark, big screen, laptop and phone ─────────────────────────────
const SCREENS = {
  wide: { viewport: { width: 1920, height: 1000 }, isMobile: false, hasTouch: false },
  laptop: { viewport: { width: 1180, height: 800 }, isMobile: false, hasTouch: false },
  phone: { viewport: devices["Pixel 7"].viewport, isMobile: true, hasTouch: true, userAgent: devices["Pixel 7"].userAgent, deviceScaleFactor: 1 },
} as const;
const LOOKS: { name: string; attrs: Record<string, string> }[] = [
  { name: "glass", attrs: { "data-look": "glass" } },
  { name: "simple", attrs: { "data-look": "simple" } },
  { name: "sunlight", attrs: { "data-look": "simple", "data-contrast": "high" } },
  { name: "xl-text-roomy", attrs: { "data-look": "glass", "data-text": "xl", "data-density": "roomy", "data-bold": "on" } },
  { name: "compact", attrs: { "data-look": "simple", "data-density": "compact" } },
];
const SHOT_PAGES = [["leads", "/app/leads"], ["inventory", "/app/inventory"], ["team", "/app/settings/team"]] as const;

for (const look of LOOKS) {
  for (const theme of ["light", "dark"] as const) {
    for (const [screen, opts] of Object.entries(SCREENS)) {
      test.describe(`tables look · ${look.name} · ${theme} · ${screen}`, () => {
        test.use({ colorScheme: theme, ...opts });
        test("tables fit, nothing is clipped, rows keep their breathing room", async ({ page }, testInfo) => {
          const errors = watchErrors(page);
          for (const [name, url] of SHOT_PAGES) {
            await page.goto(url); await settled(page);
            await page.evaluate((attrs) => { for (const [k, v] of Object.entries(attrs)) document.documentElement.setAttribute(k, v); }, look.attrs);
            await settled(page);
            await noSideScroll(page);
            await nothingClipped(page);
            await breathingRoom(page);
            fs.mkdirSync(OUT, { recursive: true });
            const file = path.join(OUT, `${name}-${look.name}-${theme}-${screen}.png`);
            await page.screenshot({ path: file });
            await testInfo.attach(path.basename(file), { path: file, contentType: "image/png" });
          }
          expect(errors).toEqual([]);
        });
      });
    }
  }
}
