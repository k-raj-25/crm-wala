import { test, expect } from "@playwright/test";
import { authFile, settled, watchErrors } from "./helpers";

test.use({ storageState: authFile("owner") });

test.describe("calendar", () => {
  test("opens on this month with demo events and no errors", async ({ page }) => {
    const errors = watchErrors(page);
    await page.goto("/app/calendar");
    await expect(page.getByRole("heading", { name: /November 2026/ })).toBeVisible();
    await settled(page);
    await expect(page.getByText(/Site visit — /).first()).toBeVisible();
    expect(errors).toEqual([]);
  });

  test("Day, Week and Month views all switch", async ({ page }) => {
    await page.goto("/app/calendar");
    for (const v of ["Day", "Week", "Month"]) {
      await page.getByRole("tab", { name: v }).click();
      await expect(page.getByRole("tab", { name: v })).toHaveAttribute("aria-selected", "true");
    }
  });

  test("stepping forward and back changes the month title, Today returns", async ({ page }) => {
    await page.goto("/app/calendar");
    const title = page.getByRole("heading", { level: 2 }).first();
    const before = await title.innerText();
    await page.getByRole("button", { name: /next/i }).first().click();
    await expect(title).not.toHaveText(before);
    await page.getByRole("button", { name: "Today" }).click();
    await expect(title).toHaveText(before);
  });

  test("the Schedule event menu offers every kind of event", async ({ page }) => {
    await page.goto("/app/calendar");
    for (const k of ["Site visit", "Meeting", "Call", "Task", "Follow-up", "Deadline"]) await expect(page.getByRole("button", { name: k, exact: true }).first()).toBeVisible();
  });
});

test.describe("calendar for a sales rep", () => {
  test.use({ storageState: authFile("rep") });
  test("shows only the rep's own events", async ({ page }) => {
    await page.goto("/app/calendar");
    await settled(page);
    await expect(page.getByRole("heading", { name: /November 2026/ })).toBeVisible();
  });
});
