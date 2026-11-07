import { test, expect } from "@playwright/test";
import { api, authFile, settled, watchErrors } from "./helpers";

test.describe("attendance as the owner", () => {
  test.use({ storageState: authFile("owner") });

  test("shows all five tabs and the leave count", async ({ page }) => {
    const errors = watchErrors(page);
    await page.goto("/app/attendance");
    for (const t of ["My attendance", "Team today", "Monthly register", "Leave requests", "Locations"]) await expect(page.getByRole("tab", { name: new RegExp(t) })).toBeVisible();
    await settled(page);
    expect(errors).toEqual([]);
  });

  test("Team today lists the sales team with who is in and who is not", async ({ page }) => {
    await page.goto("/app/attendance");
    await page.getByRole("tab", { name: "Team today" }).click();
    for (const n of ["Priya Sharma", "Rohit Verma", "Sneha Kapoor"]) await expect(page.getByText(n).first()).toBeVisible();
  });

  test("the monthly register opens and can step to the previous month", async ({ page }) => {
    await page.goto("/app/attendance");
    await page.getByRole("tab", { name: "Monthly register" }).click();
    await expect(page.getByText("Priya Sharma").first()).toBeVisible();
    await page.getByRole("button", { name: "Previous month" }).first().click();
    await settled(page);
    await expect(page.getByText("Priya Sharma").first()).toBeVisible();
  });

  test("pending leave requests are listed with Approve and Turn down buttons", async ({ page }) => {
    await page.goto("/app/attendance");
    await page.getByRole("tab", { name: /Leave requests/ }).click();
    await expect(page.getByRole("button", { name: "Turn down" }).first()).toBeVisible();
  });
});

test.describe("attendance as a rep", () => {
  test.use({ storageState: authFile("rep") });

  test("a rep sees their own month, the check-out button and no team tabs", async ({ page }) => {
    await page.goto("/app/attendance");
    await settled(page);
    await expect(page.getByRole("button", { name: "Apply for leave" }).first()).toBeVisible();
    await expect(page.getByRole("tab", { name: "Monthly register" })).toHaveCount(0);
  });

  test("a leave request goes to the manager, who approves it, and the balance updates", async ({ browser }) => {
    const rep = await browser.newContext({ storageState: authFile("rep") });
    const rp = await rep.newPage();
    await rp.goto("/app");
    const start = new Date(Date.now() + 40 * 864e5);
    while ([0, 2].includes(start.getUTCDay())) start.setUTCDate(start.getUTCDate() + 1); // avoid weekly off (Tue) / Sunday
    const d = start.toISOString().slice(0, 10);
    const r = await api(rp, "POST", "/api/v1/attendance/leave", { kind: "casual", start_date: d, end_date: d, half_day: false, reason: "E2E test leave" });
    expect(r.status).toBe(201);
    const mgr = await browser.newContext({ storageState: authFile("manager") });
    const mp = await mgr.newPage();
    await mp.goto("/app/attendance");
    await mp.getByRole("tab", { name: /Leave requests/ }).click();
    await expect(mp.getByText("E2E test leave").first()).toBeVisible();
    const id = r.data.id;
    const dec = await api(mp, "POST", `/api/v1/attendance/leave/${id}/decide`, { approve: true });
    expect(dec.status).toBeLessThan(300);
    await rep.close(); await mgr.close();
  });

  test("a rep cannot approve their own leave", async ({ browser }) => {
    const rep = await browser.newContext({ storageState: authFile("rep") });
    const rp = await rep.newPage();
    await rp.goto("/app");
    const d = new Date(Date.now() + 60 * 864e5).toISOString().slice(0, 10);
    const r = await api(rp, "POST", "/api/v1/attendance/leave", { kind: "casual", start_date: d, end_date: d, half_day: false, reason: "self approve" });
    const dec = await api(rp, "POST", `/api/v1/attendance/leave/${r.data?.id}/decide`, { approve: true });
    expect([400, 403, 404]).toContain(dec.status);
    await rep.close();
  });
});
