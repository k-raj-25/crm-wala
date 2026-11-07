import { test as setup, expect } from "@playwright/test";
import { authFile, PASSWORD, ROLES, type Role } from "./helpers";

// Logs in once per role through the real login form and remembers the session, so the other tests start already signed in.
for (const role of Object.keys(ROLES) as Role[]) {
  setup(`sign in as ${role}`, async ({ page }) => {
    await page.goto("/login");
    await page.getByPlaceholder("you@company.com").fill(ROLES[role].email);
    await page.locator('input[autocomplete="current-password"]').fill(PASSWORD);
    await page.getByRole("button", { name: "Sign in" }).click();
    await page.waitForURL(/\/app/, { timeout: 30_000 });
    await expect(page.locator("body")).toContainText(ROLES[role].name.split(" ")[0], { timeout: 20_000 });
    await page.context().storageState({ path: authFile(role) });
  });
}
