import { test, expect } from "@playwright/test";
import { authFile, settled } from "./helpers";

test.use({ storageState: authFile("owner") });

test.describe("when the network or the server misbehaves", () => {
  test("a failing leads API shows a friendly message, not a blank or crashed page", async ({ page }) => {
    await page.route("**/api/v1/leads?*", (r) => r.fulfill({ status: 500, contentType: "application/json", body: '{"error":{"code":"server_error","message":"boom"}}' }));
    await page.goto("/app/leads");
    await settled(page);
    await expect(page.getByRole("heading", { name: "Leads" })).toBeVisible();
    await expect(page.locator("body")).not.toContainText("Application error");
  });

  // KNOWN GAP: with the service worker blocked (as in every test here) going offline mid-search leaves a blank white page. The real offline
  // page needs the service worker; Layer 4 of the test plan covers it. Remove .fixme when that test exists.
  test.fixme("going offline and back: the app stays up and recovers on reconnect", async ({ page, context }) => {
    await page.goto("/app/leads");
    await expect(page.getByText(/\d[\d,]* leads/).first()).toBeVisible();
    await context.setOffline(true);
    await page.getByPlaceholder("Search leads by name, phone or email…").fill("Aarti");
    await page.waitForTimeout(1200);
    await expect(page.getByRole("heading", { name: "Leads" })).toBeVisible();
    await context.setOffline(false);
    await page.getByPlaceholder("Search leads by name, phone or email…").fill("Aarti Desai");
    await expect(page.getByRole("link", { name: "Aarti Desai" }).first()).toBeVisible({ timeout: 20_000 });
  });

  test("a slow API still ends with the data on screen", async ({ page }) => {
    await page.route("**/api/v1/leads?*", async (r) => { await new Promise((x) => setTimeout(x, 2500)); await r.continue(); });
    await page.goto("/app/leads");
    await expect(page.getByText(/1–25 of/)).toBeVisible({ timeout: 20_000 });
  });

  test("a session that has expired sends the person to sign in", async ({ browser }) => {
    const ctx = await browser.newContext({ storageState: { cookies: [], origins: [] } }); // no cookies at all
    const p = await ctx.newPage();
    await p.goto("/app/pipeline");
    await p.waitForURL(/\/login/);
    await ctx.close();
  });

  test("double-clicking Create lead makes only one lead", async ({ page }) => {
    const name = `Dbl${Date.now().toString(36)}`;
    await page.goto("/app/leads");
    await page.getByRole("button", { name: "New lead" }).click();
    const dlg = page.getByRole("dialog");
    await dlg.locator("input").nth(0).fill(name);
    await dlg.getByRole("button", { name: "Create lead" }).dblclick();
    await expect(dlg).toBeHidden();
    await page.getByPlaceholder("Search leads by name, phone or email…").fill(name);
    await expect(page.getByRole("link", { name: new RegExp(name) })).toHaveCount(1);
  });
});
