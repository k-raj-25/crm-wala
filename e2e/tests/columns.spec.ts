import { test, expect, type Locator, type Page } from "@playwright/test";
import { authFile, settled, watchErrors } from "./helpers";

/**
 * The "Columns" picker on every table: show / hide columns, search, reset, select all, remembered per person per table.
 * Nothing it does may change business data, so every test also watches for writes to the API.
 */

const button = (page: Page, id: string) => page.locator(`[data-columns-button="${id}"]`).first();
const panel = (page: Page, id: string) => page.locator(`[data-columns-panel="${id}"]`);
const header = (page: Page, key: string) => page.locator(`th[data-col="${key}"]`);
const row = (p: Locator, label: string | RegExp) => p.getByRole("listitem").filter({ hasText: label });
const stored = (page: Page, id: string) => page.evaluate((i) => Object.entries(localStorage).filter(([k]) => k.startsWith("crm:columns:v1:") && k.endsWith(`:${i}`)).map(([k, v]) => ({ k, v })), id);

/** Records any write (POST / PATCH / PUT / DELETE) the page sends to the API. */
function watchWrites(page: Page) {
  const writes: string[] = [];
  page.on("request", (r) => { if (r.url().includes("/api/") && r.method() !== "GET") writes.push(`${r.method()} ${new URL(r.url()).pathname}`); });
  return writes;
}

async function openPicker(page: Page, id: string) {
  await button(page, id).click();
  await expect(panel(page, id)).toBeVisible();
  return panel(page, id);
}

test.use({ storageState: authFile("owner") });

test.describe("Columns picker on the leads table", () => {
  test("the panel has reset, select all, Done, a search box and a checkbox for every column", async ({ page }) => {
    const errors = watchErrors(page); const writes = watchWrites(page);
    await page.goto("/app/leads"); await settled(page);
    const p = await openPicker(page, "leads");
    await expect(p.getByRole("button", { name: "Reset to default columns" })).toBeVisible();
    await expect(p.getByRole("button", { name: "Select all columns" })).toBeVisible();
    await expect(p.getByRole("button", { name: "Done" })).toBeVisible();
    await expect(p.getByPlaceholder("Search columns...")).toBeVisible();
    for (const c of ["Name", "Status", "Source", "Score", "Tags", "Phone", "Location"]) await expect(row(p, c).first()).toBeVisible();
    await expect(p.getByText(/\d+ of \d+/)).toBeVisible();
    expect(errors).toEqual([]);
    expect(writes).toEqual([]);
  });

  test("hiding a column removes its header and cells, showing it brings it back, Done closes", async ({ page }) => {
    await page.goto("/app/leads"); await settled(page);
    await expect(header(page, "status")).toHaveCount(1);
    const cells = await page.locator('td[data-col="status"]').count();
    expect(cells).toBeGreaterThanOrEqual(20);
    const p = await openPicker(page, "leads");
    await p.getByRole("checkbox", { name: "Status" }).click();
    await expect(header(page, "status")).toHaveCount(0);
    await expect(page.locator('td[data-col="status"]')).toHaveCount(0);
    await expect(header(page, "name")).toHaveCount(1); // the rest stays
    await p.getByRole("checkbox", { name: "Status" }).click();
    await expect(header(page, "status")).toHaveCount(1);
    await expect(page.locator('td[data-col="status"]')).toHaveCount(cells);
    await p.getByRole("button", { name: "Done" }).click();
    await expect(p).toBeHidden();
  });

  test("a column that is off by default (Phone) can be turned on", async ({ page }) => {
    await page.goto("/app/leads"); await settled(page);
    await expect(header(page, "phone")).toHaveCount(0);
    const p = await openPicker(page, "leads");
    await p.getByRole("checkbox", { name: "Phone" }).click();
    await expect(header(page, "phone")).toHaveCount(1);
    await expect(page.locator('td[data-col="phone"]').first()).toBeVisible();
  });

  test("the name column is always shown and cannot be switched off", async ({ page }) => {
    await page.goto("/app/leads"); await settled(page);
    const p = await openPicker(page, "leads");
    await expect(p.getByRole("checkbox", { name: "Name" })).toBeDisabled();
    await expect(p.getByText("Always shown")).toBeVisible();
    await p.getByRole("button", { name: "Select all columns" }).click();
    await expect(header(page, "name")).toHaveCount(1);
  });

  test("search narrows the list of columns and says so when nothing matches", async ({ page }) => {
    await page.goto("/app/leads"); await settled(page);
    const p = await openPicker(page, "leads");
    const search = p.getByPlaceholder("Search columns...");
    await search.fill("follow");
    await expect(p.getByRole("checkbox", { name: "Next follow-up" })).toBeVisible();
    await expect(p.getByRole("checkbox", { name: "Status" })).toHaveCount(0);
    await search.fill("zzzz-no-column");
    await expect(p.getByText("No columns match")).toBeVisible();
    await search.fill("");
    await expect(p.getByRole("checkbox", { name: "Status" })).toBeVisible();
  });

  test("select all shows every column, reset goes back to the default ones", async ({ page }) => {
    await page.goto("/app/leads"); await settled(page);
    await expect(page.locator("thead th[data-col]").first()).toBeVisible(); // wait for the table before counting (slow runners)
    const defaults = await page.locator("thead th[data-col]").count();
    const p = await openPicker(page, "leads");
    await expect(p.getByRole("button", { name: "Reset to default columns" })).toBeDisabled(); // nothing changed yet
    await p.getByRole("button", { name: "Select all columns" }).click();
    const total = await p.getByRole("checkbox").count();
    await expect(page.locator("thead th[data-col]")).toHaveCount(total);
    expect(total).toBeGreaterThan(defaults);
    await expect(p.getByRole("button", { name: "Select all columns" })).toBeDisabled();
    await p.getByRole("button", { name: "Reset to default columns" }).click();
    await expect(page.locator("thead th[data-col]")).toHaveCount(defaults);
  });

  test("the choice is remembered after a reload and kept under this person's own key", async ({ page }) => {
    await page.goto("/app/leads"); await settled(page);
    const p = await openPicker(page, "leads");
    await p.getByRole("checkbox", { name: "Source" }).click();
    await p.getByRole("checkbox", { name: "Location" }).click();
    await expect(header(page, "source")).toHaveCount(0);
    await page.reload(); await settled(page);
    await expect(header(page, "source")).toHaveCount(0);
    await expect(header(page, "location")).toHaveCount(1);
    await expect(header(page, "status")).toHaveCount(1);
    const keys = await stored(page, "leads");
    expect(keys).toHaveLength(1);
    expect(keys[0].k).toMatch(/^crm:columns:v1:[0-9a-f-]{36}:leads$/); // person id, then table
    expect(JSON.parse(keys[0].v)).toEqual({ on: ["location"], off: ["source"] }); // only the choice, no data
    // put it back so later tests start from the default
    const p2 = await openPicker(page, "leads");
    await p2.getByRole("button", { name: "Reset to default columns" }).click();
    expect(await stored(page, "leads")).toHaveLength(0);
  });

  test("each table keeps its own choice", async ({ page }) => {
    await page.goto("/app/leads"); await settled(page);
    await (await openPicker(page, "leads")).getByRole("checkbox", { name: "Score" }).click();
    await expect(header(page, "score")).toHaveCount(0);
    await page.goto("/app/contacts"); await settled(page);
    await expect(header(page, "email")).toHaveCount(1); // Clients is untouched
    await page.goto("/app/leads"); await settled(page);
    await expect(header(page, "score")).toHaveCount(0);
    await (await openPicker(page, "leads")).getByRole("button", { name: "Reset to default columns" }).click();
  });

  test("an old saved choice from before the picker existed is still honoured", async ({ page }) => {
    await page.goto("/app/leads"); await settled(page);
    await page.evaluate(() => localStorage.setItem("cols-leads", JSON.stringify(["name", "status"])));
    await page.reload(); await settled(page);
    await expect(header(page, "status")).toHaveCount(1);
    await expect(header(page, "source")).toHaveCount(0);
    await expect(header(page, "score")).toHaveCount(0);
    await (await openPicker(page, "leads")).getByRole("button", { name: "Reset to default columns" }).click();
  });

  test("a corrupt saved value never breaks the page", async ({ page }) => {
    const errors = watchErrors(page);
    await page.goto("/app/leads"); await settled(page);
    const key = (await page.evaluate(() => Object.keys(localStorage).find((k) => k.startsWith("crm:columns:v1:")) ?? null))
      ?? await page.evaluate(() => { const k = "crm:columns:v1:x:leads"; return k; });
    await page.evaluate(() => { for (const u of Object.keys(localStorage)) if (u.startsWith("crm:columns:v1:")) localStorage.removeItem(u); });
    const me = await page.evaluate(async () => (await (await fetch("/api/v1/auth/me", { credentials: "include" })).json())?.data?.user?.id ?? null);
    if (me) await page.evaluate(([k]) => localStorage.setItem(k, "{not json"), [`crm:columns:v1:${me}:leads`]);
    await page.reload(); await settled(page);
    await expect(header(page, "name")).toHaveCount(1);
    await expect(header(page, "status")).toHaveCount(1);
    expect(errors).toEqual([]);
    void key;
  });

  test("hiding and showing columns on 100 rows is instant", async ({ page }) => {
    await page.goto("/app/leads?per_page=100"); await settled(page);
    await expect(page.locator("tbody tr")).toHaveCount(100);
    const p = await openPicker(page, "leads");
    await p.getByRole("button", { name: "Select all columns" }).click();
    const ms = await page.evaluate(async () => {
      const t0 = performance.now();
      const boxes = [...document.querySelectorAll<HTMLElement>('[data-columns-panel="leads"] [role=checkbox]:not([disabled])')];
      for (const b of boxes) b.click();
      await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
      return performance.now() - t0;
    });
    expect(ms).toBeLessThan(3000); // ~15 toggles, each re-drawing 100 rows
    await expect(page.locator("thead th[data-col]")).toHaveCount(1); // only the always-shown Name is left
    await p.getByRole("button", { name: "Reset to default columns" }).click();
  });
});

test.describe("Columns picker on every other table", () => {
  const entityPages = [
    { url: "/app/contacts", id: "contacts" },
    { url: "/app/companies", id: "companies" },
    { url: "/app/deals", id: "deals" },
    { url: "/app/inventory", id: "inventory" },
  ];
  for (const { url, id } of entityPages) {
    test(`${id} list: hide, show, reset`, async ({ page }) => {
      const errors = watchErrors(page); const writes = watchWrites(page);
      await page.goto(url); await settled(page);
      const before = await page.locator("thead th[data-col]").count();
      const p = await openPicker(page, id);
      const boxes = p.getByRole("checkbox");
      // switch off the first column the person is allowed to switch off
      const n = await boxes.count(); let key: string | null = null;
      for (let i = 0; i < n; i++) { const b = boxes.nth(i); if ((await b.isEnabled()) && (await b.getAttribute("aria-checked")) === "true") { await b.click(); key = i.toString(); break; } }
      expect(key).not.toBeNull();
      await expect(page.locator("thead th[data-col]")).toHaveCount(before - 1);
      await p.getByRole("button", { name: "Reset to default columns" }).click();
      await expect(page.locator("thead th[data-col]")).toHaveCount(before);
      expect(errors).toEqual([]); expect(writes).toEqual([]);
    });
  }

  const simple: { name: string; url: string; id: string; tab?: string; pick?: number }[] = [
    { name: "team members (Settings)", url: "/app/settings/team", id: "settings-members" },
    { name: "training progress (Settings)", url: "/app/settings/training", id: "training-team" },
    { name: "monthly attendance register", url: "/app/attendance", id: "attendance-register", tab: "Monthly register", pick: 2 }, // 2 = Present (the Daily marks column holds a header per day)
  ];
  for (const t of simple) {
    test(`${t.name}: hide, show, reset`, async ({ page }) => {
      const errors = watchErrors(page); const writes = watchWrites(page);
      await page.goto(t.url); await settled(page);
      if (t.tab) { await page.getByRole("tab", { name: t.tab }).click(); await settled(page); }
      await expect(button(page, t.id)).toBeVisible();
      const heads = page.locator(`table:has(th[data-col]) thead th[data-col]`);
      const before = await heads.count();
      expect(before).toBeGreaterThan(1);
      const p = await openPicker(page, t.id);
      const boxes = p.getByRole("checkbox"); const n = await boxes.count();
      expect(n).toBeGreaterThanOrEqual(3);
      await expect(boxes.first()).toBeDisabled(); // first column is the person / name
      const pick = t.pick ?? 1;
      await boxes.nth(pick).click();
      await expect(heads).toHaveCount(before - 1);
      await p.getByRole("button", { name: "Select all columns" }).click(); // brings back the one just hidden
      await expect(heads).toHaveCount(before);
      await boxes.nth(pick).click();
      await expect(heads).toHaveCount(before - 1);
      await p.getByRole("button", { name: "Reset to default columns" }).click();
      await expect(heads).toHaveCount(before);
      await p.getByRole("button", { name: "Done" }).click();
      expect(errors).toEqual([]); expect(writes).toEqual([]);
    });
  }

  test("project flats list (List view)", async ({ page }) => {
    const errors = watchErrors(page);
    await page.goto("/app/projects"); await settled(page);
    await page.getByRole("link", { name: /Ireo Victory Valley/ }).first().click();
    await page.waitForURL(/\/app\/projects\/[0-9a-f-]{36}/); await settled(page);
    await page.getByRole("tab", { name: "List" }).click();
    await expect(page.locator('th[data-col="facing"]')).toHaveCount(1);
    const p = await openPicker(page, "project-flats");
    await p.getByRole("checkbox", { name: "Facing" }).click();
    await expect(page.locator('th[data-col="facing"]')).toHaveCount(0);
    await expect(page.locator('td[data-col="facing"]')).toHaveCount(0);
    await expect(page.getByText(/\d+ flats?/).first()).toBeVisible(); // the count stays
    await p.getByRole("button", { name: "Reset to default columns" }).click();
    await expect(page.locator('th[data-col="facing"]')).toHaveCount(1);
    expect(errors).toEqual([]);
  });

  test("reports table view has its own columns per report", async ({ page }) => {
    const errors = watchErrors(page);
    await page.goto("/app/reports"); await settled(page);
    await page.getByRole("tab", { name: "Table" }).or(page.getByRole("button", { name: "Table" })).first().click();
    const btn = page.locator('[data-columns-button^="report-"]').first();
    await expect(btn).toBeVisible();
    const id = (await btn.getAttribute("data-columns-button"))!;
    const heads = page.locator("table thead th[data-col]");
    const before = await heads.count();
    expect(before).toBeGreaterThan(1);
    const p = await openPicker(page, id);
    await p.getByRole("checkbox").nth(1).click();
    await expect(heads).toHaveCount(before - 1);
    await p.getByRole("button", { name: "Reset to default columns" }).click();
    await expect(heads).toHaveCount(before);
    expect(errors).toEqual([]);
  });
});

test.describe("looks and screens", () => {
  for (const scheme of ["light", "dark"] as const) {
    for (const look of ["glass", "simple"] as const) {
      test(`the picker is readable in ${look} · ${scheme}`, async ({ browser }) => {
        const ctx = await browser.newContext({ storageState: authFile("owner"), colorScheme: scheme, viewport: { width: 1440, height: 900 } });
        const page = await ctx.newPage();
        await page.goto("/app/leads"); await settled(page);
        await page.evaluate((l) => { document.documentElement.dataset.look = l; }, look);
        const p = await openPicker(page, "leads");
        const box = (await p.boundingBox())!;
        expect(box.x).toBeGreaterThanOrEqual(0);
        expect(box.x + box.width).toBeLessThanOrEqual(1440);
        // the panel text must not be the same colour as the panel (a washed-out panel in one look)
        const { bg, fg } = await p.evaluate((el) => { const s = getComputedStyle(el); const t = getComputedStyle(el.querySelector("li span.truncate")!); return { bg: s.backgroundColor, fg: t.color }; });
        expect(bg).not.toBe(fg);
        await page.screenshot({ path: `screenshots/columns-${look}-${scheme}-desktop.png` });
        await ctx.close();
      });
    }
  }

  test("on a phone the picker fits the screen and the page never scrolls sideways", async ({ browser }) => {
    const ctx = await browser.newContext({ storageState: authFile("owner"), viewport: { width: 390, height: 780 }, isMobile: true, hasTouch: true });
    const page = await ctx.newPage();
    for (const [url, id, tab] of [["/app/settings/team", "settings-members", ""], ["/app/attendance", "attendance-register", "Monthly register"]] as const) {
      await page.goto(url); await settled(page);
      if (tab) { await page.getByRole("tab", { name: tab }).click(); await settled(page); }
      const p = await openPicker(page, id);
      const box = (await p.boundingBox())!;
      expect(box.x).toBeGreaterThanOrEqual(0);
      expect(box.x + box.width).toBeLessThanOrEqual(390);
      expect(box.y + box.height).toBeLessThanOrEqual(780);
      await p.getByRole("checkbox").nth(1).tap();
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
      await page.screenshot({ path: `screenshots/columns-${id}-mobile.png` });
      await p.getByRole("button", { name: "Done" }).tap();
      await expect(p).toBeHidden();
      await button(page, id).tap(); await p.getByRole("button", { name: "Reset to default columns" }).tap();
    }
    await ctx.close();
  });

  test("on a phone the leads list stays a card list (no table, so no Columns button)", async ({ browser }) => {
    const ctx = await browser.newContext({ storageState: authFile("owner"), viewport: { width: 390, height: 780 }, isMobile: true });
    const page = await ctx.newPage();
    await page.goto("/app/leads"); await settled(page);
    await expect(page.locator("table")).toHaveCount(0);
    await expect(button(page, "leads")).toHaveCount(0);
    await ctx.close();
  });

  test("in Hindi the picker labels are translated", async ({ browser }) => {
    const ctx = await browser.newContext({ storageState: authFile("owner"), viewport: { width: 1440, height: 900 } });
    const page = await ctx.newPage();
    await ctx.addCookies([{ name: "crm_lang", value: "hi", url: "http://localhost:3055" }]);
    await page.goto("/app/leads"); await settled(page);
    // the translation arrives a moment after the page, longer on a slow computer: wait for it instead of guessing a delay
    await expect.poll(async () => (await button(page, "leads").innerText()).trim(), { message: "the Columns button should be in Hindi" }).not.toBe("Columns");
    await ctx.close();
  });
});

test.describe("the rep sees the picker too, with their own choice", () => {
  test.use({ storageState: authFile("rep") });
  test("rep: hide a column on leads and it stays hidden for them only", async ({ page }) => {
    await page.goto("/app/leads"); await settled(page);
    await (await openPicker(page, "leads")).getByRole("checkbox", { name: "Status" }).click();
    await expect(header(page, "status")).toHaveCount(0);
    await page.reload(); await settled(page);
    await expect(header(page, "status")).toHaveCount(0);
    await (await openPicker(page, "leads")).getByRole("button", { name: "Reset to default columns" }).click();
    await expect(header(page, "status")).toHaveCount(1);
  });
});
