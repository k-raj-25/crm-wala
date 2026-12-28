import { test, expect, devices, type Page } from "@playwright/test";
import { api, authFile, settled, uniq, uniquePhone, watchErrors } from "./helpers";

/** The Communication tab on a lead: Call, WhatsApp and Email, above one history of all three. */
async function makeLead(page: Page) {
  await page.goto("/app/leads"); const phone = uniquePhone();
  const r = await api(page, "POST", "/api/v1/leads", { first_name: uniq("Comm"), last_name: "Test", phone, email: "comm@example.com", source: "website" });
  expect(r.status).toBe(201);
  const id = r.data.id as string;
  expect((await api(page, "POST", "/api/v1/calls", { lead_id: id, direction: "outbound", status: "completed", outcome: "interested", notes: "Wants a corner flat", occurred_at: new Date().toISOString() })).status).toBe(201);
  // email isn't connected in the test workspace, so this one is saved as Failed: it shows under Emails, not in the history of what was said
  expect((await api(page, "POST", "/api/v1/emails/send", { lead_id: id, to: ["comm@example.com"], subject: "Floor plan attached", body: "Here it is" })).status).toBeLessThan(300);
  expect((await api(page, "POST", "/api/v1/notes", { lead_id: id, body: "Internal note, not a conversation" })).status).toBe(201);
  return { id, phone };
}
const box = (page: Page) => page.locator("[data-communication]");
const actions = (page: Page) => page.locator("[data-comm-actions]");

for (const [size, use] of [["desktop", {}], ["phone", { viewport: devices["iPhone 13"].viewport, hasTouch: true }]] as const) {
  test.describe(size, () => {
    test.use({ ...use, storageState: authFile("owner") });

    test("one history without the notes, each channel on its own too, and outside apps when nothing is connected", async ({ page }) => {
      const errors = watchErrors(page); const lead = await makeLead(page);
      await page.goto(`/app/leads/${lead.id}`);
      await expect(page.getByRole("tab", { name: /^(WhatsApp|Emails|Calls)/ })).toHaveCount(0);
      await page.getByRole("tab", { name: /^Communication/ }).click();
      await expect(box(page)).toContainText("Wants a corner flat");
      await expect(box(page)).not.toContainText("Internal note");

      await expect(actions(page).getByRole("link", { name: "Call" })).toHaveAttribute("href", new RegExp(`^tel:.*${lead.phone}$`));
      await expect(actions(page).getByRole("link", { name: "WhatsApp" })).toHaveAttribute("href", `https://wa.me/91${lead.phone}`);
      await expect(actions(page).getByRole("link", { name: "Email" })).toHaveAttribute("href", "mailto:comm@example.com");
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);

      await box(page).getByRole("tab", { name: "Calls" }).click();
      await expect(box(page)).toContainText("Wants a corner flat"); await expect(box(page)).not.toContainText("Floor plan attached");
      await expect(page.getByRole("tab", { name: /^Communication/ })).toHaveAttribute("aria-selected", "true");
      await box(page).getByRole("tab", { name: "Emails" }).click();
      await expect(box(page)).toContainText("Floor plan attached"); await expect(box(page)).not.toContainText("corner flat");
      expect(errors).toEqual([]);
      await api(page, "DELETE", `/api/v1/leads/${lead.id}`);
    });

    test("with WhatsApp and email connected, both open inside the CRM, and old chat links still land on the chat", async ({ page }) => {
      const lead = await makeLead(page);
      await page.route("**/api/v1/whatsapp/conversation*", (r) => r.fulfill({ json: { data: { phone: `+91${lead.phone}`, connected: true, window_open: true, messages: [], has_more: false } } }));
      await page.route("**/api/v1/emails/sender", (r) => r.fulfill({ json: { data: { mode: "company", address: "demo@demo.crmwala.dev", verified: true } } }));
      await page.goto(`/app/leads/${lead.id}?tab=whatsapp&text=Hello`);
      await expect(page.getByRole("tab", { name: /^Communication/ })).toHaveAttribute("aria-selected", "true");
      await expect(box(page).getByRole("tab", { name: "WhatsApp" })).toHaveAttribute("aria-selected", "true");
      await expect(box(page).locator("textarea")).toHaveValue("Hello");
      await box(page).getByRole("tab", { name: "All", exact: true }).click(); await settled(page);
      await actions(page).getByRole("button", { name: "WhatsApp" }).click();
      await expect(box(page).locator("textarea")).toBeVisible();
      await actions(page).getByRole("button", { name: "Email" }).click();
      await expect(page.getByRole("dialog").getByText("New email")).toBeVisible();
      await api(page, "DELETE", `/api/v1/leads/${lead.id}`);
    });
  });
}

test.describe("rep who can't see numbers", () => {
  test.use({ storageState: authFile("rep") });
  test("never gets the number in a link", async ({ page }) => {
    await page.goto("/app/leads");
    const lead = (await api(page, "GET", "/api/v1/leads?per_page=50")).data.find((l: { phone?: string }) => l.phone?.includes("•"));
    expect(lead).toBeTruthy();
    await page.goto(`/app/leads/${lead.id}`);
    await page.getByRole("tab", { name: /^Communication/ }).click();
    await expect(actions(page).getByRole("button", { name: "Log a call" })).toBeVisible();
    await expect(box(page).locator('a[href^="tel:"], a[href*="wa.me"]')).toHaveCount(0);
  });
});
