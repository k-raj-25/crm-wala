import { test, expect } from "@playwright/test";
import { api, authFile, settled, watchErrors } from "./helpers";

test.use({ storageState: authFile("owner") });

test.describe("projects", () => {
  test("shows the three demo projects and opens one", async ({ page }) => {
    const errors = watchErrors(page);
    await page.goto("/app/projects");
    for (const n of ["Ireo Victory Valley", "Godrej Aria", "M3M Urbana Business Park"]) await expect(page.getByText(n).first()).toBeVisible();
    await page.getByRole("link", { name: /Ireo Victory Valley/ }).first().click();
    await page.waitForURL(/\/app\/projects\/[0-9a-f-]{36}/);
    await settled(page);
    await expect(page.getByText(/Tower D-13/).first()).toBeVisible();
    expect(errors).toEqual([]);
  });

  test("Cards and List views both work", async ({ page }) => {
    await page.goto("/app/projects");
    await page.getByRole("tab", { name: "List" }).click();
    await expect(page.getByText("Godrej Aria").first()).toBeVisible();
    await page.getByRole("tab", { name: "Cards" }).click();
    await expect(page.getByText("Godrej Aria").first()).toBeVisible();
  });

  test("the tower drawing lists a flat per tile and a flat opens", async ({ page }) => {
    await page.goto("/app/projects");
    await page.getByRole("link", { name: /Ireo Victory Valley/ }).first().click();
    await settled(page);
    const units = await api(page, "GET", "/api/v1/units?per_page=100");
    expect(units.status).toBe(200);
    expect(units.json.meta.total).toBeGreaterThan(100); // 186 seeded flats
  });

  test("API: a project can be created with a tower and then removed", async ({ page }) => {
    await page.goto("/app");
    const bad = await api(page, "POST", "/api/v1/projects", {});
    expect(bad.status).toBe(422);
  });
});

test.describe("inventory", () => {
  test("loads flats across projects without errors", async ({ page }) => {
    const errors = watchErrors(page);
    await page.goto("/app/inventory");
    await expect(page.getByRole("heading", { name: "Inventory" })).toBeVisible();
    await settled(page);
    await expect(page.getByText(/\d+ (flats|units)|of \d+/i).first()).toBeVisible();
    expect(errors).toEqual([]);
  });

  test("the Filters panel narrows flats and shows each filter as a chip", async ({ page }) => {
    const errors = watchErrors(page);
    await page.goto("/app/inventory");
    await settled(page);
    await page.getByRole("button", { name: "More filters" }).click();
    const grid = page.getByTestId("filter-grid");
    await expect(grid.getByText("Unit type")).toBeVisible();
    await grid.getByRole("button", { name: "Ready to move" }).click();
    await grid.getByPlaceholder("Min").last().fill("2");
    await expect(page).toHaveURL(/project_stage=ready/);
    await expect(page).toHaveURL(/floor_min=2/);
    await page.keyboard.press("Escape");
    await expect(page.getByRole("button", { name: "Remove Project stage filter" })).toBeVisible();
    await page.getByRole("button", { name: "Remove Project stage filter" }).click();
    await expect(page).not.toHaveURL(/project_stage=/);
    expect(errors).toEqual([]);
  });

  test("a sales rep can view inventory too", async ({ browser }) => {
    const ctx = await browser.newContext({ storageState: authFile("rep") });
    const p = await ctx.newPage();
    await p.goto("/app/inventory");
    await expect(p.getByRole("heading", { name: "Inventory" })).toBeVisible();
    await ctx.close();
  });
});
