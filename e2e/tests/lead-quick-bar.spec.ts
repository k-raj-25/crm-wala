import { test, expect, devices, type Page } from "@playwright/test";
import { api, authFile, settled, uniq, uniquePhone, watchErrors } from "./helpers";

/** The bar at the bottom of a lead: Project Search, Compare, Advanced Search, Inventory, and the way back to the same lead. */
const BAR = "[data-quick-bar]";

async function makeLead(page: Page) {
  const first = uniq("Quick");
  const r = await api(page, "POST", "/api/v1/leads", { first_name: first, last_name: "Bar", phone: uniquePhone(), source: "website" });
  expect(r.status).toBe(201);
  return { id: r.data.id as string, name: `${first} Bar` };
}
const inView = async (page: Page) => {
  const box = (await page.locator(BAR).boundingBox())!; const vp = page.viewportSize()!;
  expect(box.y).toBeGreaterThan(vp.height / 2); expect(box.y + box.height).toBeLessThanOrEqual(vp.height); expect(box.x).toBeGreaterThanOrEqual(0); expect(box.x + box.width).toBeLessThanOrEqual(vp.width);
  return box;
};

test.use({ storageState: authFile("owner") });

for (const [size, use] of [["desktop", {}], ["tablet", { viewport: { width: 800, height: 800 } }], ["phone", { viewport: devices["iPhone 13"].viewport, hasTouch: true }]] as const) {
  test.describe(size, () => {
    test.use(use);

    test("stays in view while scrolling, opens each page and comes back to the same tab and place", async ({ page }) => {
      const errors = watchErrors(page);
      await page.goto("/app/leads"); const lead = await makeLead(page);
      await page.goto(`/app/leads/${lead.id}`);
      const bar = page.locator(BAR); await expect(bar.getByRole("link")).toHaveCount(4);
      await settled(page); await inView(page);
      await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight)); await page.waitForTimeout(200);
      const box = await inView(page);
      const chats = await page.locator("[data-float-chats]").boundingBox();
      if (chats) expect(box.x + box.width <= chats.x || box.y >= chats.y + chats.height || box.y + box.height <= chats.y).toBe(true);

      await page.getByRole("tab", { name: "Activities" }).click(); await settled(page);
      await page.evaluate(() => window.scrollTo(0, 220)); await page.waitForTimeout(200);
      const y = await page.evaluate(() => window.scrollY); expect(y).toBeGreaterThan(50);

      for (const [k, url] of [["projects", /\/app\/projects$/], ["compare", /\/app\/compare$/], ["filters", /\/app\/inventory$/], ["inventory", /\/app\/inventory$/]] as const) {
        await bar.locator(`[data-quick="${k}"]`).click();
        await expect(page).toHaveURL(url);
        const panel = page.getByTestId("filter-grid");
        if (k === "filters") { await expect(panel).toBeVisible(); await expect.poll(async () => { const b = (await panel.boundingBox())!; return b.x >= 0 && b.x + b.width <= page.viewportSize()!.width; }).toBe(true); await page.keyboard.press("Escape"); }
        else { await settled(page); await expect(panel).toHaveCount(0); }
        await page.getByRole("link", { name: `Back to ${lead.name}` }).click();
        await expect(page).toHaveURL(new RegExp(`/app/leads/${lead.id}$`));
        await expect(page.getByRole("tab", { name: "Activities" })).toHaveAttribute("aria-selected", "true");
        await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(y - 5);
        await settled(page);
      }
      // the browser's own Back works too, and going elsewhere forgets the lead
      await bar.locator('[data-quick="inventory"]').click(); await expect(page).toHaveURL(/inventory/); await page.goBack();
      await expect(page.getByRole("tab", { name: "Activities" })).toHaveAttribute("aria-selected", "true");
      await bar.locator('[data-quick="inventory"]').click(); await expect(page.locator("[data-lead-return]")).toBeVisible();
      await page.goto("/app/tasks"); await settled(page); await page.goto("/app/inventory"); await settled(page);
      await expect(page.locator("[data-lead-return]")).toHaveCount(0);
      expect(errors).toEqual([]);
      await api(page, "DELETE", `/api/v1/leads/${lead.id}`);
    });

    test("from the lead window it comes back to the same window, tab and place", async ({ page }) => {
      await page.goto("/app/leads"); const lead = await makeLead(page);
      await page.goto(`/app/leads?q=${lead.name.split(" ")[0]}&lead=${lead.id}`);
      const box = page.locator("[data-lead-scroll]"); const bar = page.locator(BAR); await expect(bar.getByRole("link")).toHaveCount(4);
      await settled(page); await inView(page);
      await page.getByRole("navigation", { name: "Overview sections" }).getByRole("button", { name: /^Files/ }).click(); await page.waitForTimeout(900);
      const y = await box.evaluate((e) => e.scrollTop); expect(y).toBeGreaterThan(50);
      await bar.locator('[data-quick="projects"]').click(); await expect(page).toHaveURL(/\/app\/projects$/);
      await page.getByRole("link", { name: `Back to ${lead.name}` }).click();
      await expect(page).toHaveURL(new RegExp(`/app/leads\\?.*lead=${lead.id}`));
      await expect.poll(() => box.evaluate((e) => e.scrollTop)).toBeGreaterThan(y - 5);
      await page.locator("[data-lead-window]").getByRole("button", { name: "Close" }).click();
      await expect(page).toHaveURL(/\/app\/leads\?q=/);
      await api(page, "DELETE", `/api/v1/leads/${lead.id}`);
    });

    test("a way back saved before the lead window existed still works", async ({ page }) => {
      const errors = watchErrors(page);
      await page.goto("/app/projects"); const lead = await makeLead(page);
      const old = () => page.evaluate((l) => sessionStorage.setItem("crm-lead-return", JSON.stringify({ id: l.id, name: l.name, tab: "overview", y: 0 })), lead); // no href
      await settled(page); await old(); await page.reload();   // seeded here because the leads list clears it while loading
      await expect(page.getByRole("link", { name: `Back to ${lead.name}` })).toHaveAttribute("href", `/app/leads/${lead.id}`);
      await old(); await page.goto("/app/tasks"); await settled(page);
      expect(await page.evaluate(() => sessionStorage.getItem("crm-lead-return"))).toBeNull();
      expect(errors).toEqual([]);
      await api(page, "DELETE", `/api/v1/leads/${lead.id}`);
    });

    test("Compare shows how many are picked, and the floating compare strip stays off the lead", async ({ page }) => {
      await page.goto("/app/leads"); const lead = await makeLead(page);
      const units = (await api(page, "GET", "/api/v1/units?per_page=2")).data as { id: string; number: string }[];
      await page.evaluate((u) => localStorage.setItem("crm-compare", JSON.stringify(u.map((x) => ({ id: x.id, number: x.number, where: "" })))), units);
      await page.goto(`/app/leads/${lead.id}`);
      await expect(page.locator(`${BAR} [data-quick="compare"]`)).toContainText("2");
      await expect(page.getByRole("region", { name: "To compare" })).toHaveCount(0);
      await page.locator(`${BAR} [data-quick="projects"]`).click();
      await expect(page.getByRole("region", { name: "To compare" })).toBeVisible();
      await api(page, "DELETE", `/api/v1/leads/${lead.id}`);
    });
  });
}
