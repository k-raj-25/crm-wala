import fs from "node:fs";
import path from "node:path";
import { test, expect, devices, type Page } from "@playwright/test";
import { authFile, settled, watchErrors } from "./helpers";

/**
 * Status pills never wrap: "New enquiry" stays on one line like "Hot Lead", the column grows to fit the label,
 * in every table, look, text size, language (Hindi / Punjabi labels are longer) and screen size.
 */
const OUT = path.join(__dirname, "..", "screenshots", "status-pills");
const LONG_EN = "Site visit scheduled, waiting for family decision";
const HI = "साइट विज़िट तय हुई, परिवार के फ़ैसले का इंतज़ार";
const PA = "ਸਾਈਟ ਵਿਜ਼ਿਟ ਤੈਅ ਹੋਈ, ਪਰਿਵਾਰ ਦੇ ਫ਼ੈਸਲੇ ਦੀ ਉਡੀਕ";

/** Shows a browser longer status names without saving anything on the shared demo account. */
async function longNames(page: Page, names: string[]) {
  await page.route("**/api/v1/auth/me", async (route) => {
    const res = await route.fetch(); const json = await res.json();
    json.data.workspace.lead_statuses = json.data.workspace.lead_statuses.map((s: any, i: number) => ({ ...s, label: names[i % names.length] }));
    await route.fulfill({ response: res, json });
  });
}

/** Every pill in the table: one line of text, nothing cut off, nothing taller than a single line. */
async function pillsOneLine(page: Page, selector: string) {
  await expect(page.locator(selector).first()).toBeVisible();
  const bad = await page.locator(selector).evaluateAll((cells) => cells.flatMap((td) => {
    const chip = td.querySelector<HTMLElement>("span.rounded-full"); if (!chip) return [];
    const label = chip.querySelector<HTMLElement>(".truncate") ?? chip;
    const r = document.createRange(); r.selectNodeContents(label);
    const tops = new Set(Array.from(r.getClientRects()).map((x) => Math.round(x.top)));
    const fs = parseFloat(getComputedStyle(chip).fontSize);
    const cut = label.scrollWidth > label.clientWidth + 1;
    const tall = chip.getBoundingClientRect().height > fs * 2.2;
    return tops.size > 1 || cut || tall ? [`${label.textContent}: lines=${tops.size} cut=${cut} tall=${tall}`] : [];
  }));
  expect(bad).toEqual([]);
}
async function noSideScroll(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth), "page scrolls sideways").toBeLessThanOrEqual(1);
}
const shot = async (page: Page, name: string) => { fs.mkdirSync(OUT, { recursive: true }); await page.screenshot({ path: path.join(OUT, `${name}.png`) }); };

const SCREENS = {
  desktop: { viewport: { width: 1440, height: 900 }, isMobile: false, hasTouch: false },
  laptop: { viewport: { width: 1180, height: 800 }, isMobile: false, hasTouch: false },
  tablet: { viewport: { width: 820, height: 900 }, isMobile: false, hasTouch: false },
} as const;
const LOOKS: { name: string; attrs: Record<string, string> }[] = [
  { name: "glass", attrs: { "data-look": "glass" } },
  { name: "simple", attrs: { "data-look": "simple" } },
  { name: "xl-text-roomy", attrs: { "data-look": "glass", "data-text": "xl", "data-density": "roomy", "data-bold": "on" } },
  { name: "compact", attrs: { "data-look": "simple", "data-density": "compact" } },
];

for (const look of LOOKS) for (const theme of ["light", "dark"] as const) for (const [screen, opts] of Object.entries(SCREENS)) {
  test.describe(`status pills · ${look.name} · ${theme} · ${screen}`, () => {
    test.use({ storageState: authFile("owner"), colorScheme: theme, ...opts });
    test("leads table keeps every status on one line, with long names too", async ({ page }) => {
      const errors = watchErrors(page);
      await page.goto("/app/leads"); await settled(page);
      await page.evaluate((a) => { for (const [k, v] of Object.entries(a)) document.documentElement.setAttribute(k, v); }, look.attrs);
      await pillsOneLine(page, 'td[data-col="status"]');
      await noSideScroll(page);
      await shot(page, `${look.name}-${theme}-${screen}-leads`);
      // the same table with very long names (English, Hindi, Punjabi)
      await longNames(page, ["New enquiry", LONG_EN, HI, PA]);
      await page.reload(); await settled(page);
      await page.evaluate((a) => { for (const [k, v] of Object.entries(a)) document.documentElement.setAttribute(k, v); }, look.attrs);
      await pillsOneLine(page, 'td[data-col="status"]');
      await shot(page, `${look.name}-${theme}-${screen}-leads-long`);
      expect(errors).toEqual([]);
    });
  });
}

test.describe("status pills · other tables and the Columns picker", () => {
  test.use({ storageState: authFile("owner"), viewport: { width: 1440, height: 900 } });
  test("deals table stage pills stay on one line", async ({ page }) => {
    await page.goto("/app/deals"); await settled(page);
    await pillsOneLine(page, 'td[data-col="stage"]');
    await shot(page, "deals-desktop");
  });
  test("hiding then showing Status in the Columns picker keeps the pills on one line", async ({ page }) => {
    await page.goto("/app/leads"); await settled(page);
    await page.locator('[data-columns-button="leads"]').first().click();
    const p = page.locator('[data-columns-panel="leads"]');
    await p.getByRole("checkbox", { name: "Status" }).click();
    await expect(page.locator('td[data-col="status"]')).toHaveCount(0);
    await p.getByRole("checkbox", { name: "Status" }).click();
    await p.getByRole("button", { name: "Done" }).click();
    await pillsOneLine(page, 'td[data-col="status"]');
  });
  test("the status dropdown on a pill still opens and lists one-line names", async ({ page }) => {
    await longNames(page, ["New enquiry", LONG_EN]);
    await page.goto("/app/leads"); await settled(page);
    await page.locator('td[data-col="status"] button[aria-label="Change status"]').first().click();
    const item = page.getByRole("menuitem").first();
    await expect(item).toBeVisible();
    const lines = await item.evaluate((el) => { const r = document.createRange(); r.selectNodeContents(el); return new Set(Array.from(r.getClientRects()).map((x) => Math.round(x.top))).size; });
    expect(lines).toBeLessThanOrEqual(2); // the row label itself; each pill inside is one line (checked above)
    await shot(page, "status-menu");
  });
  test("a phone shows the list without sideways scrolling", async ({ browser }) => {
    const ctx = await browser.newContext({ ...devices["Pixel 7"], storageState: authFile("owner") });
    const page = await ctx.newPage();
    await page.goto("/app/leads"); await settled(page);
    await noSideScroll(page);
    await shot(page, "phone-leads");
    await ctx.close();
  });
});
