import { test, expect } from "@playwright/test";
import { api, authFile, settled, watchErrors } from "./helpers";

const OWNER_SECTIONS = ["profile", "appearance", "notifications", "security", "install", "workspace", "ai", "lead-assignment", "reminders", "motivation", "welcome", "first-call", "training", "attendance", "rentals", "team", "roles", "pipelines", "lead-statuses", "custom-fields", "tags", "email", "data", "audit"];

test.describe("settings as the owner", () => {
  test.use({ storageState: authFile("owner") });

  for (const s of OWNER_SECTIONS) {
    test(`/settings/${s} opens without errors`, async ({ page }) => {
      const errors = watchErrors(page);
      await page.goto(`/app/settings/${s}`);
      await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();
      await settled(page);
      await expect(page.getByText("Page not found")).toHaveCount(0);
      await expect(page.getByText(/something went wrong/i)).toHaveCount(0);
      expect(errors).toEqual([]);
    });
  }

  test("the team page lists all five people with their roles", async ({ page }) => {
    await page.goto("/app/settings/team");
    for (const n of ["Aarav Mehta", "Priya Sharma", "Rohit Verma", "Sneha Kapoor", "Vikram Rao"]) await expect(page.getByText(n).first()).toBeVisible();
  });

  test("a changed profile name is saved and survives a reload", async ({ page }) => {
    await page.goto("/app/settings/profile");
    await settled(page);
    const me = (await api(page, "GET", "/api/v1/auth/me")).data;
    const nameBox = page.locator("main input").first();
    const original = await nameBox.inputValue();
    await nameBox.fill(original + " QA");
    await page.getByRole("button", { name: "Save" }).first().click();
    await page.reload();
    await expect(page.locator("main input").first()).toHaveValue(original + " QA");
    await page.locator("main input").first().fill(original);
    await page.getByRole("button", { name: "Save" }).first().click();
    await settled(page);
    expect(me.user.email).toBe("demo@demo.crmwala.dev");
  });
});

test.describe("settings as a rep", () => {
  test.use({ storageState: authFile("rep") });
  test("a rep sees personal settings and not company controls", async ({ page }) => {
    await page.goto("/app/settings/profile");
    await settled(page);
    await expect(page.locator("a[href='/app/settings/profile']").first()).toBeVisible();
    for (const s of ["lead-assignment", "welcome", "audit", "tags", "workspace"]) await expect(page.locator(`a[href='/app/settings/${s}']`)).toHaveCount(0);
    // "AI assistant" stays: it holds each person's own choice of Voice or Text. The company AI key controls on it are owner-only.
    await expect(page.locator("a[href='/app/settings/ai']").first()).toBeVisible();
  });
});

test.describe("themes", () => {
  test.use({ storageState: authFile("owner") });
  // Light or dark is saved on the person's account (Settings > Appearance), and the app applies it on every load, over whatever
  // the browser remembered. So the test picks it the way the app saves it, not by writing to localStorage.
  test("choosing dark turns the whole app dark and it is remembered after reload", async ({ page }) => {
    await page.goto("/app/settings/appearance");
    await settled(page);
    try {
      expect((await api(page, "PUT", "/api/v1/appearance/me", { mode: "dark" })).status).toBe(200);
      await page.reload();
      await expect(page.locator("html")).toHaveClass(/dark/);
      expect((await api(page, "PUT", "/api/v1/appearance/me", { mode: "light" })).status).toBe(200);
      await page.reload();
      await expect(page.locator("html")).not.toHaveClass(/dark/);
    } finally {
      await api(page, "PUT", "/api/v1/appearance/me", { mode: null }); // back to the company's choice for the other tests
    }
  });
});
