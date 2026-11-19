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

test.describe("already signed in", () => {
  test.use({ storageState: authFile("owner") });

  test("opening Sign in goes straight to the dashboard", async ({ page }) => {
    await page.goto("/login");
    await expect(page).toHaveURL(/\/app$/);
    await expect(page.getByRole("button", { name: "Sign in" })).toHaveCount(0);
  });

  test("Sign up and Forgot password go to the dashboard too", async ({ page }) => {
    await page.goto("/signup");
    await expect(page).toHaveURL(/\/app$/);
    await page.goto("/forgot-password");
    await expect(page).toHaveURL(/\/app$/);
  });

  test("a ?next= on this site is followed, one to another site is not", async ({ page }) => {
    await page.goto("/login?next=%2Fapp%2Fleads");
    await expect(page).toHaveURL(/\/app\/leads$/);
    await page.goto("/login?next=%2F%2Fexample.com");
    await expect(page).toHaveURL(/localhost:\d+\/app$/);
  });
});

// These sign in fresh, so refreshing or signing out never spends the shared owner session the other tests use.
async function freshOwner(browser: import("@playwright/test").Browser) {
  const ctx = await browser.newContext();
  const page = await ctx.newPage();
  const r = await page.request.post("/api/v1/auth/login", { data: { email: ROLES.owner.email, password: PASSWORD } });
  expect(r.ok()).toBeTruthy();
  return { ctx, page };
}

test.describe("signed in with only the refresh cookie left, or signed out", () => {
  test("after the 15-minute access cookie lapses, Sign in still goes to the dashboard", async ({ browser }) => {
    const { ctx, page } = await freshOwner(browser);
    await ctx.clearCookies({ name: "crm_access" });
    await page.goto("/login");
    await expect(page).toHaveURL(/\/app$/, { timeout: 15_000 });
    await ctx.close();
  });

  test("Sign out lands on the sign-in form and stays there", async ({ browser }) => {
    const { ctx, page } = await freshOwner(browser);
    await page.goto("/app");
    await expect(page).toHaveURL(/\/app$/);
    // where the Sign out button sends you: never bounced back, even if the sign-out call had not reached the server
    await page.goto("/login?signed_out=1");
    await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
    await api(page, "POST", "/api/v1/auth/logout");
    await page.goto("/login");
    await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
    await page.waitForTimeout(1500);
    await expect(page).toHaveURL(/\/login$/);
    await ctx.close();
  });

  test("a stale session cookie shows the form instead of bouncing between pages", async ({ browser }) => {
    const ctx = await browser.newContext();
    await ctx.addCookies([{ name: "crm_access", value: "not-a-real-token", url: test.info().project.use.baseURL ?? "http://localhost:3055" }, { name: "crm_csrf", value: "x", url: test.info().project.use.baseURL ?? "http://localhost:3055" }]);
    const page = await ctx.newPage();
    await page.goto("/app/leads");
    await page.waitForURL(/\/login/);
    await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
    await page.waitForTimeout(1500);
    await expect(page).toHaveURL(/\/login/);
    await ctx.close();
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
      // The menu folds into sections (Work, Sales, Properties...) and only one is open at a time, so open each section to see its pages.
      const menu: [section: string | null, items: string[]][] = [[null, ["Home"]], ["Work", ["Calendar", "Attendance"]], ["Sales", ["Leads", "Pipeline"]], ["Properties", ["Projects", "Inventory"]]];
      const nav = page.getByRole("navigation", { name: "Main" });
      for (const [section, items] of menu) {
        if (section) {
          const header = nav.getByRole("group", { name: section }).getByRole("button", { name: section });
          if ((await header.getAttribute("aria-expanded")) !== "true") await header.click();
          await expect(header).toHaveAttribute("aria-expanded", "true");
        }
        for (const item of items) await expect(nav.getByRole("link", { name: item, exact: true })).toBeVisible();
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
