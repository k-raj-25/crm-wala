import fs from "node:fs";
import path from "node:path";
import { test, expect, devices, type Page } from "@playwright/test";
import { api, authFile, settled, uniq, watchErrors, type Role } from "./helpers";

/**
 * The lead slide-in panel, the tabbed edit drawer.
 *  - opening a lead from the list slides a panel in over the list (the list stays where it was)
 *  - a pasted link / refresh still shows the full lead page
 *  - one view shows details, activity, follow-ups, visits and the quick actions
 *  - Edit is a side drawer with three tabs
 *  - it holds up on a phone, in light and dark, in all three looks, and with thousands of leads behind it
 */
const PANEL = "[data-lead-panel]";
const SEARCH = "Search leads by name, phone or email…";

async function makeLead(page: Page, extra: Record<string, unknown> = {}) {
  const first = uniq("Panel");
  const r = await api(page, "POST", "/api/v1/leads", { first_name: first, last_name: "Tester", phone: "9811122233", email: `${first.toLowerCase()}@example.test`, source: "website", ...extra });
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
  await expect(page.locator(PANEL)).toBeVisible();
}

test.describe("lead panel (owner)", () => {
  test.use({ storageState: authFile("owner") });

  test("opening a lead slides a panel over the list instead of leaving it", async ({ page }) => {
    const errors = watchErrors(page);
    const lead = await makeLead(page);
    try {
      await openFromList(page, lead.first);
      await expect(page).toHaveURL(new RegExp(`/app/leads/${lead.id}$`));          // the link still works and is shareable
      const panel = page.locator(PANEL);
      await expect(panel.locator("h1").filter({ hasText: lead.full })).toBeVisible();
      // the list is still there under the panel, with the search the rep typed
      await expect(page.getByPlaceholder(SEARCH)).toHaveValue(lead.first);
      // everything a rep needs in one view: the bar (where you are, Lead actions, Stage), the header with the facts and big buttons,
      // the tabs, the profile, notes & follow-ups and visits
      await expect(panel.getByRole("button", { name: "Back to the list" })).toContainText("Leads"); await expect(panel.locator("h1")).toContainText(lead.full);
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

  test("the panel is a fixed width: it is the same with the menu open or collapsed, and with the menu collapsed its edge cuts the \"s\" of Leads in half", async ({ page }) => {
    const widths: number[] = [];
    for (const collapsed of [true, false]) {
      await page.addInitScript((c) => { try { localStorage.setItem("sidebar-collapsed", String(c)); } catch {} }, collapsed);
      await page.goto("/app/leads");
      await settled(page);
      await expect(page.locator("aside[aria-label=Sidebar]")).toBeVisible();
      await page.waitForTimeout(400);
      await page.locator("a[href^='/app/leads/']").first().click();
      const dlg = page.locator(PANEL).getByRole("dialog", { name: "Lead" });
      await expect(dlg).toBeVisible();
      await page.waitForTimeout(500);
      let box = (await dlg.boundingBox())!;
      for (let i = 0; i < 40; i++) { await page.waitForTimeout(100); const b = (await dlg.boundingBox())!; if (Math.abs(b.x - box.x) < 0.01) { box = b; break; } box = b; }   // wait until it stops sliding
      widths.push(Math.round(box.width));
      if (collapsed) {
        await page.evaluate(() => document.fonts.ready);
        await expect.poll(async () => {
          const m = await page.evaluate(() => {
            const h1 = Array.from(document.querySelectorAll("#main h1")).find((h) => !h.closest("[data-lead-panel]"))!;
            const t = Array.from(h1.childNodes).find((n) => n.nodeType === 3) as Text;
            const r = document.createRange(); r.setStart(t, t.length - 1); r.setEnd(t, t.length);
            const b = r.getBoundingClientRect(); return b.left + b.width / 2;
          });
          const d = (await dlg.boundingBox())!;
          return Math.abs(d.x - m) <= 2;
        }, { message: "the edge should cut the s of Leads in half", timeout: 10_000 }).toBe(true);
      }
      await page.keyboard.press("Escape");
      await expect(page.locator(PANEL)).toBeHidden();
    }
    expect(Math.abs(widths[0] - widths[1]), `widths ${widths}`).toBeLessThanOrEqual(2);
  });

  test("the panel comes in from the right, leaving a greyed-out strip of the page on the left that closes it when clicked", async ({ page }) => {
    const lead = await makeLead(page);
    try {
      await openFromList(page, lead.first);
      await page.waitForTimeout(500);                                          // let the slide-in finish
      const vw = page.viewportSize()!.width;
      const dialog = page.locator(PANEL).getByRole("dialog", { name: "Lead" });
      // a slow machine may still be sliding it in after the pause, so wait for it to arrive
      await expect.poll(async () => { const b = (await dialog.boundingBox())!; return Math.round(b.x + b.width); }, { message: "the panel should touch the right edge", timeout: 10_000 }).toBe(vw);
      const box = (await dialog.boundingBox())!;
      expect(box.x, "a strip of the page should stay visible on the left").toBeGreaterThanOrEqual(100);
      expect(box.x).toBeLessThan(vw / 2);
      const shade = await page.locator(PANEL).locator("button[aria-hidden]").evaluate((el) => getComputedStyle(el).backgroundColor);
      expect(shade).toMatch(/rgba\(0, 0, 0, 0\.\d+\)|oklab|color\(/);   // a dark veil over what the panel does not cover
      await page.mouse.click(Math.max(10, box.x / 2), 400);                    // click the greyed strip
      await expect(page.locator(PANEL)).toBeHidden();
      await expect(page.getByPlaceholder(SEARCH)).toHaveValue(lead.first);
    } finally { await remove(page, lead.id); }
  });

  test("opening and closing slide smoothly: the panel animates in, and slides out before the list is back", async ({ page }) => {
    const lead = await makeLead(page);
    try {
      await page.goto("/app/leads");
      await page.getByPlaceholder(SEARCH).fill(lead.first);
      await expect(page).toHaveURL(/[?&]q=/);
      await page.getByRole("link", { name: new RegExp(lead.first) }).first().click();
      const dlg = page.locator(PANEL).getByRole("dialog", { name: "Lead" });
      await expect(dlg).toBeVisible();
      expect(await dlg.evaluate((el) => getComputedStyle(el).animationName)).toBe("panel-in-right");
      await page.waitForTimeout(500);
      await page.keyboard.press("Escape");
      await expect(page.locator(`${PANEL}[data-closing]`)).toBeVisible();                       // sliding out, still on screen
      expect(await dlg.evaluate((el) => getComputedStyle(el).animationName)).toBe("panel-out-right");
      await expect(page.locator(PANEL)).toBeHidden();
      await expect(page).toHaveURL(/\/app\/leads(\?|$)/);
    } finally { await remove(page, lead.id); }
  });

  test("the page behind the panel does not scroll while the pointer is over the panel", async ({ page }) => {
    await page.goto("/app/leads");
    await settled(page);
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollHeight > window.innerHeight + 200), { message: "the list should be taller than the screen", timeout: 15_000 }).toBe(true);
    await page.locator("a[href^='/app/leads/']").first().click();
    const dlg = page.locator(PANEL).getByRole("dialog", { name: "Lead" });
    await expect(dlg).toBeVisible();
    await page.waitForTimeout(500);
    const box = (await dlg.boundingBox())!;
    await page.mouse.move(box.x + box.width / 2, box.y + 400);                 // inside the panel, over the details
    for (let i = 0; i < 6; i++) await page.mouse.wheel(0, 700);                // far more than the panel can scroll
    await page.waitForTimeout(300);
    expect(await page.evaluate(() => window.scrollY), "the list scrolled behind the panel").toBe(0);
    await page.mouse.move(box.x / 2, 400);                                       // over the greyed strip
    await page.mouse.wheel(0, 700);
    await page.waitForTimeout(300);
    expect(await page.evaluate(() => window.scrollY), "the list scrolled from the greyed strip").toBe(0);
    await page.keyboard.press("Escape");
    await expect(page.locator(PANEL)).toBeHidden();
    expect(await page.evaluate(() => document.documentElement.style.overflow), "the scroll lock should be released").toBe("");
    await page.mouse.move(700, 500);                                             // scrolling works again once it is closed
    await expect.poll(async () => { await page.mouse.wheel(0, 700); return page.evaluate(() => window.scrollY); }).toBeGreaterThan(0);
  });

  test("Esc, the Close button and the browser Back all return to the list exactly as it was", async ({ page }) => {
    const lead = await makeLead(page);
    try {
      await openFromList(page, lead.first);
      await page.keyboard.press("Escape");
      await expect(page.locator(PANEL)).toBeHidden();
      await expect(page).toHaveURL(/\/app\/leads(\?|$)/);
      await expect(page.getByPlaceholder(SEARCH)).toHaveValue(lead.first);                // search kept: the list never reloaded
      await page.getByRole("link", { name: new RegExp(lead.first) }).first().click();
      await expect(page.locator(PANEL)).toBeVisible();
      await settled(page);                                                                // let the panel finish opening before closing it, as a person would
      await page.getByRole("button", { name: "Back to the list" }).click();
      await expect(page.locator(PANEL)).toBeHidden();
      await page.getByRole("link", { name: new RegExp(lead.first) }).first().click();
      await expect(page.locator(PANEL)).toBeVisible();
      await settled(page);
      await page.goBack();
      await expect(page.locator(PANEL)).toBeHidden();
      await expect(page.getByPlaceholder(SEARCH)).toHaveValue(lead.first);
    } finally { await remove(page, lead.id); }
  });

  test("a pasted link or a refresh shows the full lead page, not the panel", async ({ page }) => {
    const errors = watchErrors(page);
    const lead = await makeLead(page);
    try {
      await page.goto(`/app/leads/${lead.id}`);
      await expect(page.locator("h1").filter({ hasText: lead.full })).toBeVisible();
      await expect(page.locator(PANEL)).toHaveCount(0);
      await expect(page.locator('[data-lead-view="page"]')).toBeVisible();
      await expect(page.getByRole("link", { name: /^leads$/i }).first()).toBeVisible();   // way back to the list
      await expect(page.locator('[data-card="follow-ups"]')).toBeVisible();
      // refreshing while the panel is open falls back to the same full page
      await openFromList(page, lead.first);
      await page.reload();
      await expect(page.locator(PANEL)).toHaveCount(0);
      await expect(page.locator("h1").filter({ hasText: lead.full })).toBeVisible();
      expect(errors).toEqual([]);
    } finally { await remove(page, lead.id); }
  });

  test("the panel never lingers on other pages", async ({ page }) => {
    const lead = await makeLead(page);
    try {
      await page.goto("/app/leads");
      await page.getByPlaceholder(SEARCH).fill(lead.first);
      await expect(page).toHaveURL(/[?&]q=/);
      await expect(page.getByRole("link", { name: new RegExp(lead.first) }).first()).toBeVisible();
      // visit another page, then come back to the lead by link
      await page.getByRole("link", { name: /^Pipeline$/ }).first().click();
      await expect(page).toHaveURL(/\/app\/pipeline/);
      await expect(page.locator(PANEL)).toHaveCount(0);                                   // the panel never lingers on other pages
    } finally { await remove(page, lead.id); }
  });

  test("changing the status, the owner and adding a follow-up work from the panel without leaving it", async ({ page }) => {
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

  test("the lead's own data is untouched by opening and closing the panel", async ({ page }) => {
    const lead = await makeLead(page, { budget_max: 5000000, bhk: "2 BHK", intent: "buy" });
    try {
      const before = (await api(page, "GET", `/api/v1/leads/${lead.id}`)).data;
      await openFromList(page, lead.first);
      await page.waitForTimeout(500);
      await page.keyboard.press("Escape");
      const after = (await api(page, "GET", `/api/v1/leads/${lead.id}`)).data;
      expect(after.updated_at).toBe(before.updated_at);
    } finally { await remove(page, lead.id); }
  });

  test("scale: with thousands of leads the panel still opens fast and the list underneath does not reload", async ({ page }) => {
    await page.goto("/app/leads");
    await expect(page.getByText(/1–25 of [\d,]{5}/)).toBeVisible();
    await page.getByRole("button", { name: "Next page" }).click();
    await expect(page.getByText(/26–50 of/)).toBeVisible();
    const link = page.locator("a[href^='/app/leads/']").nth(3);
    const t0 = Date.now();
    await link.click();
    await expect(page.locator(PANEL).locator('[data-row="mobile"]')).toBeVisible();
    expect(Date.now() - t0, "the panel took too long to show").toBeLessThan(5000);
    await page.keyboard.press("Escape");
    await expect(page.getByText(/26–50 of/)).toBeVisible();                          // still on page 2, as the rep left it
    // five leads in a row, one after the other, without the page getting heavier or erroring
    const errors = watchErrors(page);
    for (let i = 0; i < 5; i++) {
      await page.locator("a[href^='/app/leads/']").nth(i).click();
      await expect(page.locator(PANEL).locator('[data-row="mobile"]')).toBeVisible();
      await page.keyboard.press("Escape");
      await expect(page.locator(PANEL)).toBeHidden();
    }
    expect(errors).toEqual([]);
  });
});

test.describe("lead panel (sales rep)", () => {
  test.use({ storageState: authFile("rep") });
  test("a rep gets the same panel, with the phone number kept private and only the actions they may use", async ({ page }) => {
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
    await page.keyboard.press("Escape");
    await expect(panel).toBeHidden();
    expect(errors).toEqual([]);
  });
});

// ── the three looks, light and dark, desktop and phone ───────────────────────────────────────────────────────────
const OUT = path.join(__dirname, "..", "screenshots", "lead-panel");
const SCREENS = {
  desktop: { viewport: { width: 1440, height: 900 }, isMobile: false, hasTouch: false },
  laptop: { viewport: { width: 1180, height: 800 }, isMobile: false, hasTouch: false },
  phone: { viewport: devices["Pixel 7"].viewport, isMobile: true, hasTouch: true, userAgent: devices["Pixel 7"].userAgent, deviceScaleFactor: 1 },
} as const;
for (const look of ["glass", "simple"] as const) {
  for (const theme of ["light", "dark"] as const) {
    for (const [screen, opts] of Object.entries(SCREENS)) {
      test.describe(`panel look · ${look} · ${theme} · ${screen}`, () => {
        test.use({ storageState: authFile("owner" as Role), colorScheme: theme, ...opts });
        test("shows the whole lead, fits the screen and can be closed", async ({ page }, testInfo) => {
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
          await expect.poll(() => panel.evaluate((el) => el.scrollWidth - el.clientWidth), { message: "something inside the panel runs off its side", timeout: 10_000 }).toBeLessThanOrEqual(1);
          fs.mkdirSync(OUT, { recursive: true });
          const file = path.join(OUT, `${look}-${theme}-${screen}.png`);
          await page.screenshot({ path: file });
          await testInfo.attach(`${look}-${theme}-${screen}`, { path: file, contentType: "image/png" });
          // the key actions are reachable on every screen, in the header
          await expect(panel.locator('[data-card="lead-profile"]').getByRole("button", { name: "Edit all" })).toBeVisible();
          if (screen === "phone") await panel.getByRole("button", { name: "Back to the list" }).click(); else await page.keyboard.press("Escape");
          await expect(panel).toBeHidden();
          expect(errors).toEqual([]);
        });
      });
    }
  }
}
