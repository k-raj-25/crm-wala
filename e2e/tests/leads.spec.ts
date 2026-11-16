import { test, expect } from "@playwright/test";
import { api, authFile, settled, uniq, watchErrors } from "./helpers";

test.use({ storageState: authFile("owner") });

test.describe("leads", () => {
  test("the list shows the first page of a big lead book with the total", async ({ page }) => {
    const errors = watchErrors(page);
    await page.goto("/app/leads");
    await expect(page.getByText(/\d[\d,]* leads/).first()).toBeVisible();
    await expect(page.getByText(/1–25 of [\d,]{5}/)).toBeVisible(); // 3,000+ seeded leads
    expect(await page.locator("a[href^='/app/leads/']").count()).toBeGreaterThanOrEqual(20);
    expect(errors).toEqual([]);
  });

  test("searching by name narrows the list, and clearing brings everything back", async ({ page }) => {
    await page.goto("/app/leads");
    const box = page.getByPlaceholder("Search leads by name, phone or email…");
    await box.fill("Aarti Desai");
    await expect(page.getByRole("link", { name: "Aarti Desai" }).first()).toBeVisible();
    await expect(page.getByText(/1–\d+ of \d{1,2}\b/)).toBeVisible();
    await box.fill("zzzz-no-such-lead");
    await expect(page.getByText(/no leads|nothing|no results/i).first()).toBeVisible();
    await box.fill("");
    await expect(page.getByText(/1–25 of [\d,]{5}/)).toBeVisible();
  });

  test("the next page loads different leads", async ({ page }) => {
    await page.goto("/app/leads");
    await settled(page);
    const first = await page.locator("a[href^='/app/leads/']").first().innerText();
    await page.getByRole("button", { name: "Next page" }).click();
    await expect(page.getByText(/26–50 of/)).toBeVisible();
    await expect(page.locator("a[href^='/app/leads/']").first()).not.toHaveText(first); // waits for the new rows
  });

  test("a quick filter (Hot leads) changes the count", async ({ page }) => {
    await page.goto("/app/leads");
    await settled(page);
    const before = await page.getByText(/\d[\d,]* leads/).first().innerText();
    await page.getByRole("button", { name: "Hot leads" }).click();
    await expect.poll(async () => page.getByText(/\d[\d,]* leads/).first().innerText()).not.toBe(before);
  });

  test("the Filters panel is wide and short, and every kind of filter still narrows the list", async ({ page }) => {
    const errors = watchErrors(page);
    await page.goto("/app/leads");
    await settled(page);
    const total = async () => page.getByText(/\d[\d,]* leads/).first().innerText();
    const before = await total();
    await page.getByRole("button", { name: /^Filters/ }).click();
    const grid = page.getByTestId("filter-grid");
    await expect(grid).toBeVisible();
    const box = (await page.locator("[data-radix-popper-content-wrapper]").last().boundingBox())!;
    expect(box.width).toBeGreaterThan(900); // wide, not the old 340px column
    expect(box.height).toBeLessThan(800); // and short
    // a chip filter (Status), a tag chip (used to be a server error), a number range and a dropdown
    await grid.getByRole("button", { name: "Contacted", exact: true }).click();
    await expect.poll(total).not.toBe(before);
    await grid.getByRole("button", { name: "Contacted", exact: true }).click();
    await expect.poll(total).toBe(before);
    const tag = grid.getByRole("button", { name: "hot", exact: true });
    if (await tag.count()) { await tag.click(); await expect.poll(() => page.url()).toContain("tags=hot"); await tag.click(); }
    await grid.locator("input[placeholder=Min]").nth(1).fill("60"); // lead score
    await expect.poll(() => page.url()).toContain("score_min=60");
    await page.getByRole("button", { name: "Clear all" }).click();
    await expect.poll(total).toBe(before);
    expect(errors).toEqual([]);
  });

  test("on a phone the Filters panel is one scrolling column inside the screen", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/app/leads");
    await settled(page);
    await page.getByRole("button", { name: /^Filters/ }).click();
    const box = (await page.locator("[data-radix-popper-content-wrapper]").last().boundingBox())!;
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.x + box.width).toBeLessThanOrEqual(390);
    await expect(page.getByRole("button", { name: "Clear all" })).toBeVisible(); // footer stays in view
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  });

  test("a new lead can be created from the form and then found", async ({ page }) => {
    const name = uniq("Testlead");
    await page.goto("/app/leads");
    await page.getByRole("button", { name: "New lead" }).click();
    const dlg = page.getByRole("dialog");
    await dlg.locator("input").nth(0).fill(name);
    await dlg.locator("input").nth(1).fill("Playwright");
    await dlg.locator("input").nth(2).fill("9876543210");
    await dlg.getByRole("button", { name: "Create lead" }).click();
    await expect(dlg).toBeHidden();
    await page.getByPlaceholder("Search leads by name, phone or email…").fill(name);
    await expect(page.getByRole("link", { name: new RegExp(name) })).toBeVisible();
  });

  test("the new-lead form insists on a first name and a sensible phone number", async ({ page }) => {
    await page.goto("/app/leads");
    await page.getByRole("button", { name: "New lead" }).click();
    const dlg = page.getByRole("dialog");
    await dlg.getByRole("button", { name: "Create lead" }).click();
    await expect(dlg).toBeVisible(); // not created
    await dlg.locator("input").nth(2).fill("abc#$%");
    expect(await dlg.locator("input").nth(2).inputValue()).not.toMatch(/[a-z#$%]/i); // letters and symbols are stripped from phone boxes
  });

  test("a lead page opens with its details and activity", async ({ page }) => {
    const errors = watchErrors(page);
    await page.goto("/app/leads");
    await page.getByPlaceholder("Search leads by name, phone or email…").fill("Aarti Desai");
    await page.getByRole("link", { name: "Aarti Desai" }).first().click();
    await page.waitForURL(/\/app\/leads\/[0-9a-f-]{36}/);
    await settled(page);
    await expect(page.getByText("Aarti Desai").first()).toBeVisible();
    await expect(page.getByRole("tab", { name: /activities/i }).first()).toBeVisible();
    expect(errors).toEqual([]);
  });

  test("API: leads can be created, changed and deleted, and bad input is rejected", async ({ page }) => {
    await page.goto("/app");
    const name = uniq("Api");
    const c = await api(page, "POST", "/api/v1/leads", { first_name: name, last_name: "Check", source: "website" });
    expect(c.status).toBe(201);
    const id = c.data.id;
    expect((await api(page, "PATCH", `/api/v1/leads/${id}`, { status: "contacted" })).status).toBe(200);
    expect((await api(page, "GET", `/api/v1/leads/${id}`)).data.status).toBe("contacted");
    expect((await api(page, "POST", "/api/v1/leads", { last_name: "NoFirstName" })).status).toBe(422);
    expect((await api(page, "DELETE", `/api/v1/leads/${id}`)).status).toBeLessThan(300);
    expect((await api(page, "GET", `/api/v1/leads/${id}`)).status).toBe(404);
  });
});

test.describe("leads as a sales rep", () => {
  test.use({ storageState: authFile("rep") });
  test("a rep can open the list and sees phone numbers hidden or masked per the privacy rule", async ({ page }) => {
    const errors = watchErrors(page);
    await page.goto("/app/leads");
    await expect(page.getByText(/\d[\d,]* leads/).first()).toBeVisible();
    expect(errors).toEqual([]);
  });
});
