import { test, expect } from "@playwright/test";
import { api, authFile, PASSWORD, ROLES, settled, watchErrors } from "./helpers";

test.describe("signing in", () => {
  test("a visitor who is not signed in is sent to the login page", async ({ page }) => {
    await page.goto("/app/leads");
    await page.waitForURL(/\/login/);
    await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
  });

  test("a wrong password shows a clear error and does not sign in", async ({ page }) => {
    await page.goto("/login");
    await page.getByPlaceholder("you@company.com").fill(ROLES.owner.email);
    await page.locator('input[autocomplete="current-password"]').fill("not-the-password");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByRole("alert")).toBeVisible();
    await expect(page).toHaveURL(/\/login/);
  });

  test("empty form is not submitted", async ({ page }) => {
    await page.goto("/login");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page).toHaveURL(/\/login/);
  });

  test("the password box hides what is typed", async ({ page }) => {
    await page.goto("/login");
    const pw = page.locator('input[autocomplete="current-password"]');
    await pw.fill(PASSWORD);
    await expect(pw).toHaveAttribute("type", "password");
  });
});

for (const role of ["owner", "manager", "rep"] as const) {
  test.describe(`${role} after sign in`, () => {
    test.use({ storageState: authFile(role) });

    test("lands on a home page that greets them by name and has no errors", async ({ page }) => {
      const errors = watchErrors(page);
      await page.goto("/app");
      await expect(page.getByText(ROLES[role].name.split(" ")[0]).first()).toBeVisible();
      await settled(page);
      expect(errors).toEqual([]);
    });

    test("sees every main menu item", async ({ page }) => {
      await page.goto("/app");
      for (const item of ["Home", "Projects", "Inventory", "Leads", "Pipeline", "Calendar", "Attendance"]) {
        await expect(page.getByRole("link", { name: item, exact: true }).first()).toBeVisible();
      }
    });
  });
}

test.describe("who is allowed to do what", () => {
  test("a sales rep cannot invite people or create roles", async ({ browser }) => {
    const rep = await browser.newContext({ storageState: authFile("rep") });
    const rp = await rep.newPage();
    await rp.goto("/app");
    const invite = await api(rp, "POST", "/api/v1/team/invitations", { email: "nobody@example.test", role: "sales_rep" });
    expect([401, 403]).toContain(invite.status);
    const role = await api(rp, "POST", "/api/v1/roles", { name: "Sneaky", permissions: ["*"] });
    expect([401, 403]).toContain(role.status);
    await rep.close();
  });

  test("a sales rep cannot read the audit log", async ({ browser }) => {
    const rep = await browser.newContext({ storageState: authFile("rep") });
    const rp = await rep.newPage();
    await rp.goto("/app");
    expect([401, 403]).toContain((await api(rp, "GET", "/api/v1/audit-logs")).status);
    await rep.close();
  });

  test("the owner can read the audit log", async ({ browser }) => {
    const ctx = await browser.newContext({ storageState: authFile("owner") });
    const p = await ctx.newPage();
    await p.goto("/app");
    expect((await api(p, "GET", "/api/v1/audit-logs")).status).toBe(200);
    await ctx.close();
  });

  test("the API refuses a change that has no CSRF token", async ({ browser }) => {
    const ctx = await browser.newContext({ storageState: authFile("owner") });
    const p = await ctx.newPage();
    await p.goto("/app");
    const r = await p.request.post("/api/v1/leads", { data: { first_name: "No", last_name: "Token" } });
    expect([400, 401, 403]).toContain(r.status());
    await ctx.close();
  });

  test("owner-only Settings pages are not offered to a sales rep", async ({ browser }) => {
    const ctx = await browser.newContext({ storageState: authFile("rep") });
    const p = await ctx.newPage();
    await p.goto("/app/settings/profile");
    await settled(p);
    await expect(p.locator("a[href='/app/settings/lead-assignment']")).toHaveCount(0);
    await expect(p.locator("a[href='/app/settings/audit']")).toHaveCount(0);
    await ctx.close();
  });
});
