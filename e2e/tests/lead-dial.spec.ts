import { test, expect, devices, type Page } from "@playwright/test";
import { api, authFile, uniq, uniquePhone, watchErrors } from "./helpers";

/** Call on a lead opens the person's own phone app; the first press is the first contact; back in the CRM, logging the call is optional. */
const calls = async (page: Page, id: string) => (await api(page, "GET", `/api/v1/calls?lead_id=${id}`)).data as { status: string; outcome: string | null; notes: string | null }[];
const back = (page: Page) => page.evaluate(() => window.dispatchEvent(new Event("focus"))); // what the browser says when they return from the phone app

for (const [size, use] of [["desktop", {}], ["phone", { viewport: devices["iPhone 13"].viewport, hasTouch: true }]] as const) {
  test.describe(size, () => {
    test.use({ ...use, storageState: authFile("owner") });
    test("Call dials, counts as the first contact, and asks to log the call afterwards", async ({ page }) => {
      const errors = watchErrors(page); await page.goto("/app/leads"); const phone = uniquePhone();
      const id = (await api(page, "POST", "/api/v1/leads", { first_name: uniq("Dial"), phone, source: "website" })).data.id as string;
      const lead = async () => (await api(page, "GET", `/api/v1/leads/${id}`)).data;
      const ask = page.getByRole("dialog").filter({ hasText: "Log this call?" });
      const call = page.locator("[data-band-actions]").getByRole("link", { name: /^Call / });
      try {
        await page.goto(`/app/leads/${id}`);
        await expect(call).toHaveAttribute("href", new RegExp(`^tel:\\+?\\d*${phone}$`));
        await call.click();
        await expect.poll(async () => (await calls(page, id)).map((c) => c.status)).toEqual(["dialled"]);
        expect((await lead()).status).toBe("contacted"); expect((await lead()).last_contacted_at).toBeTruthy(); expect((await lead()).contacted_days).toBe(0);
        await expect(page.locator('[data-meta="contacted"]')).toContainText("First contacted today");
        // skipping is fine: nothing more is written, and it doesn't ask again
        await back(page); await expect(ask).toBeVisible();
        await ask.getByRole("button", { name: "Skip" }).click(); await expect(ask).toBeHidden();
        await page.reload(); await expect(call).toBeVisible(); await back(page); await expect(ask).toBeHidden();
        expect((await calls(page, id)).map((c) => c.status)).toEqual(["dialled"]);
        // it can still be logged later, on the same call
        await page.getByRole("tab", { name: /^Communication/ }).click();
        await page.locator("[data-communication]").getByRole("tab", { name: "Calls" }).click();
        await page.getByRole("button", { name: "Log it" }).click();
        const form = page.getByRole("dialog").filter({ hasText: "Log call" });
        await form.getByLabel("Call notes").fill("Wants a visit"); await form.getByRole("button", { name: "Log call" }).click();
        await expect.poll(async () => (await calls(page, id)).map((c) => [c.status, c.notes])).toEqual([["completed", "Wants a visit"]]);
        // a later press adds a call only when it is logged; the question survives the phone closing the page
        await call.click(); await page.reload();
        await expect(ask).toBeVisible(); expect(await calls(page, id)).toHaveLength(1);
        await ask.getByRole("button", { name: "Log call" }).click();
        await form.getByLabel("Call notes").fill("Second call"); await form.getByRole("button", { name: "Log call" }).click();
        await expect.poll(async () => (await calls(page, id)).length).toBe(2);
        expect(errors).toEqual([]);
      } finally { await api(page, "DELETE", `/api/v1/leads/${id}`); }
    });
  });
}
