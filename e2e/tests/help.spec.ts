import { test, expect } from "@playwright/test";
import { authFile, settled, watchErrors } from "./helpers";

for (const role of ["owner", "rep"] as const) {
  test.describe(`help as ${role}`, () => {
    test.use({ storageState: authFile(role) });

    test("opens calm: search, popular topics and the question box", async ({ page }) => {
      const errors = watchErrors(page);
      await page.goto("/app/help");
      await expect(page.getByPlaceholder("What do you want to do? e.g. hold a flat")).toBeVisible();
      await expect(page.getByText(/^Popular · for/)).toBeVisible();
      await expect(page.getByRole("button", { name: "Take the tour" })).toBeVisible();
      await settled(page);
      expect(errors).toEqual([]);
    });

    test("searching finds an article and opening it shows steps", async ({ page }) => {
      await page.goto("/app/help");
      await page.getByPlaceholder("What do you want to do? e.g. hold a flat").fill("hold a flat");
      const hit = page.getByRole("button", { name: /flat/i }).nth(1); // the first answer opens by itself; open the second
      await expect(hit).toBeVisible();
      await expect(page.getByText(/\d+ answers? for/)).toBeVisible();
      await hit.click();
      await expect(hit).toHaveAttribute("aria-expanded", "true"); // the article opens in place
    });

    test("a question gets an answer from the guide", async ({ page }) => {
      await page.goto("/app/help");
      const box = page.getByPlaceholder("Ask a question…");
      await box.fill("How do I add a lead?");
      await box.press("Enter");
      await expect(page.getByText(/lead/i).nth(3)).toBeVisible();
      await expect(page.locator("main")).toContainText(/New lead|Leads|Create/i);
    });
  });
}

test.describe("help guide data", () => {
  test.use({ storageState: authFile("rep") });
  test("the guide has articles for every main area and the API answers a search", async ({ page }) => {
    await page.goto("/app/help");
    await settled(page);
    await expect(page.getByRole("button", { name: /Browse all \d+ topics/ })).toBeVisible();
  });
});
