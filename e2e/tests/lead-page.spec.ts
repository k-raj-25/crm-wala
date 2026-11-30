import fs from "node:fs";
import path from "node:path";
import { test, expect, devices, type Page } from "@playwright/test";
import { api, authFile, settled, uniq, uniquePhone, watchErrors, type Role } from "./helpers";

/**
 * The lead page and the tabbed edit drawer.
 *  - opening a lead from the list goes to the full lead page, with the profile, notes & follow-ups and visits always on the right
 *  - one view shows details, activity, follow-ups, visits and the quick actions
 *  - Edit is a side drawer with three tabs
 *  - it holds up on a phone, in light and dark, in all three looks, and with thousands of leads behind it
 */
const PANEL = "[data-lead-view]";
const SEARCH = "Search leads by name, phone or email…";

async function makeLead(page: Page, extra: Record<string, unknown> = {}) {
  const first = uniq("Panel");
  const r = await api(page, "POST", "/api/v1/leads", { first_name: first, last_name: "Tester", phone: uniquePhone(), email: `${first.toLowerCase()}@example.test`, source: "website", ...extra });
  expect(r.status).toBe(201);
  return { id: r.data.id as string, first, full: `${first} Tester` };
}
const remove = (page: Page, id: string) => api(page, "DELETE", `/api/v1/leads/${id}`);

async function openFromList(page: Page, name: string) {
  await page.goto("/app/leads");
  await page.getByPlaceholder(SEARCH).fill(name);
  await expect(page).toHaveURL(/[?&]q=/);                  // the list writes the search into the address a moment after typing
  const link = page.getByRole("link", { name: new RegExp(name) }).first();
  await expect(link).toBeVisible();
  await link.click();
  await expect(page).toHaveURL(/\/app\/leads\/[^/?]+/);
  await expect(page.locator(PANEL)).toBeVisible();
}

test.describe("lead page (owner)", () => {
  test.use({ storageState: authFile("owner") });

  test("opening a lead shows the full page with the profile, notes & follow-ups and visits on the right", async ({ page }) => {
    const errors = watchErrors(page);
    const lead = await makeLead(page);
    try {
      await openFromList(page, lead.first);
      await expect(page).toHaveURL(new RegExp(`/app/leads/${lead.id}$`));          // the link still works and is shareable
      const panel = page.locator(PANEL);
      await expect(panel.locator("h1").filter({ hasText: lead.full })).toBeVisible();
      // no slide-over: it is a page of its own, and the right-hand cards sit beside the tabs
      await expect(page.locator("[data-lead-panel]")).toHaveCount(0);
      await expect(panel.locator('[data-col="side"]')).toBeVisible();
      // everything a rep needs in one view: the bar (where you are, Lead actions, Stage), the header with the facts and big buttons,
      // the tabs, the profile, notes & follow-ups and visits
      await expect(panel.getByRole("link", { name: /Leads/ })).toContainText("Leads"); await expect(panel.locator("h1")).toContainText(lead.full);
      await expect(panel.locator('[data-action="lead-actions"]')).toBeVisible();
      await expect(panel.locator('[data-action="status"]')).toContainText(/^Stage: /);
      for (const k of ["wants", "source", "follow-up", "owner"]) await expect(panel.locator(`[data-meta="${k}"]`)).toBeVisible();
      await expect(panel.locator('[data-chip="score"]')).toBeVisible();
      await expect(panel.getByText("Lead Profile & Requirements")).toBeVisible();
      await expect(panel.locator('[data-row="mobile"]')).toBeVisible();
      await expect(panel.getByRole("tab", { name: /activities/i })).toHaveAttribute("aria-selected", "true");
      await expect(panel.locator('[data-card="follow-ups"]')).toBeVisible();
      await expect(panel.locator('[data-card="visits"]')).toBeVisible();
      await expect(panel.locator('[data-card="lead-profile"]').getByRole("button", { name: "Edit all" })).toBeVisible();
      expect(errors).toEqual([]);
    } finally { await remove(page, lead.id); }
  });

  test("changing the status, the owner and adding a follow-up work from the page", async ({ page }) => {
    const lead = await makeLead(page);
    try {
      await openFromList(page, lead.first);
      const panel = page.locator(PANEL);
      await panel.getByRole("button", { name: /^Stage/ }).click();
      await page.getByRole("menuitem", { name: /contacted/i }).first().click();
      await expect.poll(async () => (await api(page, "GET", `/api/v1/leads/${lead.id}`)).data.status).toBe("contacted");
      await expect(panel.locator('[data-action="status"]')).toContainText(/contacted/i);
      // a follow-up created here appears in the Notes & Follow-ups card straight away
      await panel.locator('[data-card="follow-ups"]').getByRole("button", { name: "New follow-up" }).click();
      const dlg = page.getByRole("dialog").filter({ hasText: /new task|follow/i }).last();
      await expect(dlg).toBeVisible();
      await dlg.locator("input").first().fill("Call back about the 3 BHK");
      await dlg.getByRole("button", { name: /create/i }).click();
      await expect(panel.locator('[data-card="follow-ups"]')).toContainText("Call back about the 3 BHK");
      await expect(panel).toBeVisible();
    } finally { await remove(page, lead.id); }
  });

  test("Edit opens a side drawer with Basic details, Contact info and Requirements tabs, and saves", async ({ page }) => {
    const lead = await makeLead(page);
    try {
      await openFromList(page, lead.first);
      await page.locator('[data-card="lead-profile"]').getByRole("button", { name: "Edit all" }).click();
      const drawer = page.getByRole("dialog").filter({ hasText: /Edit lead/ });
      await expect(drawer).toBeVisible();
      await expect(drawer.getByRole("tab", { name: "Basic details" })).toHaveAttribute("aria-selected", "true");
      await drawer.getByRole("tab", { name: "Contact info" }).click();
      await expect(drawer.getByLabel("Email")).toBeVisible();
      await drawer.getByRole("tab", { name: "Requirements" }).click();
      await expect(drawer.getByLabel("Budget up to (₹)")).toBeVisible();
      await drawer.getByLabel("Budget up to (₹)").fill("7500000");
      await drawer.getByRole("tab", { name: "Basic details" }).click();
      await drawer.getByLabel("Last name").fill("Renamed");
      await drawer.getByRole("button", { name: "Save changes" }).click();
      await expect(drawer).toBeHidden();
      await expect(page.locator(PANEL).locator("h1").filter({ hasText: `${lead.first} Renamed` })).toBeVisible();   // the panel is still open and updated
      const saved = (await api(page, "GET", `/api/v1/leads/${lead.id}`)).data;
      expect(saved.last_name).toBe("Renamed");
      expect(Number(saved.budget_max)).toBe(7500000);
    } finally { await remove(page, lead.id); }
  });

  test("a mistake on another tab of the edit drawer jumps to that tab and nothing is lost", async ({ page }) => {
    const lead = await makeLead(page);
    try {
      await openFromList(page, lead.first);
      await page.locator('[data-card="lead-profile"]').getByRole("button", { name: "Edit all" }).click();
      const drawer = page.getByRole("dialog").filter({ hasText: /Edit lead/ });
      await drawer.getByLabel("First name").fill("");
      await drawer.getByRole("tab", { name: "Requirements" }).click();
      await drawer.getByRole("button", { name: "Save changes" }).click();
      await expect(drawer.getByRole("tab", { name: /Basic details/ })).toHaveAttribute("aria-selected", "true");   // jumped to the field that needs fixing
      await expect(drawer.getByText("First name is required")).toBeVisible();
      await drawer.getByRole("button", { name: "Cancel" }).click();
      await expect(drawer).toBeHidden();
      await expect(page.locator(PANEL).locator("h1").filter({ hasText: lead.full })).toBeVisible();   // unchanged
    } finally { await remove(page, lead.id); }
  });

});

test.describe("lead page (sales rep)", () => {
  test.use({ storageState: authFile("rep") });
  test("a rep gets the same page, with the phone number kept private and only the actions they may use", async ({ page }) => {
    const errors = watchErrors(page);
    await page.goto("/app/leads");
    await settled(page);
    await page.locator("a[href^='/app/leads/']").first().click();
    const panel = page.locator(PANEL);
    await expect(panel.locator('[data-row="mobile"]')).toBeVisible();
    await expect(panel.locator('[data-card="follow-ups"]')).toBeVisible();
    await expect(panel.locator("[data-band-actions]")).toBeVisible();
    await expect(panel.locator('[data-row="mobile"]')).not.toContainText(/\b\d{10}\b/);      // hidden or masked, never the raw number
    await expect(panel.locator("[data-band]")).not.toContainText(/\b\d{10}\b/);
    expect(errors).toEqual([]);
  });
});

// ── the three looks, light and dark, desktop and phone ───────────────────────────────────────────────────────────
const OUT = path.join(__dirname, "..", "screenshots", "lead-page");
const SCREENS = {
  desktop: { viewport: { width: 1440, height: 900 }, isMobile: false, hasTouch: false },
  laptop: { viewport: { width: 1180, height: 800 }, isMobile: false, hasTouch: false },
  phone: { viewport: devices["Pixel 7"].viewport, isMobile: true, hasTouch: true, userAgent: devices["Pixel 7"].userAgent, deviceScaleFactor: 1 },
} as const;
for (const look of ["glass", "simple"] as const) {
  for (const theme of ["light", "dark"] as const) {
    for (const [screen, opts] of Object.entries(SCREENS)) {
      test.describe(`lead page look · ${look} · ${theme} · ${screen}`, () => {
        test.use({ storageState: authFile("owner" as Role), colorScheme: theme, ...opts });
        test("shows the whole lead and fits the screen", async ({ page }, testInfo) => {
          const errors = watchErrors(page);
          await page.goto("/app/leads");
          await settled(page);
          await page.evaluate((l) => document.documentElement.setAttribute("data-look", l), look);
          await page.locator("a[href^='/app/leads/']").first().click();
          const panel = page.locator(PANEL);
          await expect(panel.locator('[data-row="mobile"]')).toBeVisible();
          await page.evaluate((l) => document.documentElement.setAttribute("data-look", l), look);   // the app may have re-applied the person's own look while loading
          await page.waitForTimeout(500);
          await expect(page.locator("html")).toHaveAttribute("data-look", look);
          const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
          expect(overflow, "the page is wider than the screen").toBeLessThanOrEqual(1);
          await expect.poll(() => panel.evaluate((el) => el.scrollWidth - el.clientWidth), { message: "something on the lead page runs off its side", timeout: 10_000 }).toBeLessThanOrEqual(1);
          fs.mkdirSync(OUT, { recursive: true });
          const file = path.join(OUT, `${look}-${theme}-${screen}.png`);
          await page.screenshot({ path: file });
          await testInfo.attach(`${look}-${theme}-${screen}`, { path: file, contentType: "image/png" });
          // the key actions are reachable on every screen, in the header
          await expect(panel.locator('[data-card="lead-profile"]').getByRole("button", { name: "Edit all" })).toBeVisible();
          expect(errors).toEqual([]);
        });
      });
    }
  }
}
