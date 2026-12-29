import { test, expect, type Page } from "@playwright/test";
import { api, authFile, open, uniq, uniquePhone, watchErrors } from "./helpers";

// Starter mode: a brand-new workspace shows only the basics; add-on packs stay hidden until we turn them on from the admin panel.
const OFF = "Not turned on for your workspace";
const BASIC = ["/app", "/app/tasks", "/app/attendance", "/app/leads", "/app/contacts", "/app/pipeline", "/app/projects", "/app/inventory", "/app/database", "/app/settings/custom-fields"];
const ADDONS = ["/app/campaigns", "/app/reports", "/app/ai", "/app/rentals", "/app/map", "/app/automations", "/app/settings/reminders"];

/** Signs up a new owner (a new workspace, nothing turned on) and returns a lead id. */
async function newWorkspace(page: Page) {
  await page.goto("/login");
  const r = await api(page, "POST", "/api/v1/auth/signup", { name: "New Owner", email: `${uniq("starter")}@example.com`, password: "Sup3rSecret!x", company_name: "Fresh Realty", company_size: "2-10", industry: "Real estate", role: "Founder" });
  expect(r.status, JSON.stringify(r.json)).toBeLessThan(300);
  await api(page, "POST", "/api/v1/workspace/onboarding", { complete: true });
  return (await api(page, "POST", "/api/v1/leads", { first_name: "Ravi", last_name: "K", phone: uniquePhone() })).data.id as string;
}

async function checkStarter(page: Page, menu: boolean) {
  const errors = watchErrors(page);
  const lead = await newWorkspace(page);
  for (const url of BASIC) {
    await open(page, url);
    await expect(page.locator("body"), url).not.toContainText(OFF);
  }
  for (const url of ADDONS) {
    await open(page, url);
    await expect(page.locator("body"), url).toContainText(OFF);
  }
  if (menu) {
    const nav = page.getByRole("navigation", { name: "Main" });
    for (const g of ["Insights", "Learn & Grow", "Tools"]) await expect(nav.getByRole("group", { name: g })).toHaveCount(0);
  }
  await open(page, `/app/leads/${lead}`);
  await expect(page.getByRole("tab", { name: "Overview" }).first()).toBeVisible();
  await expect(page.getByRole("tab", { name: /Emails/ })).toHaveCount(0);
  expect(errors).toEqual([]);
}

test("a new workspace starts in Starter mode on a computer", async ({ page }) => {
  await checkStarter(page, true);
});

test.describe("on a phone", () => {
  test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  test("a new workspace starts in Starter mode on a phone", async ({ page }) => {
    await checkStarter(page, false);
  });
});

test.describe("everything on", () => {
  test.use({ storageState: authFile("owner") });
  test("the demo workspace keeps every add-on", async ({ page }) => {
    for (const url of ADDONS) {
      await open(page, url);
      await expect(page.locator("body"), url).not.toContainText(OFF);
    }
    await expect(page.getByRole("navigation", { name: "Main" }).getByRole("group", { name: "Tools" })).toHaveCount(1);
  });
});
