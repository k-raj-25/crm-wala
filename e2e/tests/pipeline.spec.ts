import { test, expect } from "@playwright/test";
import { api, authFile, settled, uniq, watchErrors } from "./helpers";

test.use({ storageState: authFile("owner") });

test.describe("pipeline", () => {
  test("the board shows every stage as a column and caps big columns", async ({ page }) => {
    const errors = watchErrors(page);
    await page.goto("/app/pipeline");
    for (const stage of ["Enquiry", "Site Visit", "Shortlisted", "Negotiation", "Token Paid"]) {
      await expect(page.getByRole("heading", { name: new RegExp(`^${stage}`) })).toBeVisible();
    }
    await expect(page.getByRole("heading", { name: /^Enquiry\s*40\+/ })).toBeVisible(); // 600 seeded deals: column loads a page and says "40+"
    expect(errors).toEqual([]);
  });

  test("switching to List shows deals as rows and back to Board works", async ({ page }) => {
    await page.goto("/app/pipeline");
    await page.getByRole("tab", { name: "List" }).click();
    await expect(page.getByText(/\d[\d,]* open deals/).first()).toBeVisible();
    await expect(page.getByRole("columnheader", { name: /deal/i }).first()).toBeVisible();
    await expect(page.getByText(/Bulk deal \d{4}/).first()).toBeVisible();
    await page.getByRole("tab", { name: "Board" }).click();
    await expect(page.getByRole("heading", { name: /^Enquiry/ })).toBeVisible();
  });

  test("a new deal can be created and appears on the board", async ({ page }) => {
    const name = uniq("Deal");
    await page.goto("/app/pipeline");
    await page.getByRole("button", { name: "New deal" }).click();
    const dlg = page.getByRole("dialog");
    await dlg.locator("input").first().fill(name);
    await dlg.getByRole("button", { name: /create deal|save|create/i }).last().click();
    await expect(dlg).toBeHidden();
    await page.getByPlaceholder("Search deals…").fill(name);
    await expect(page.getByText(name).first()).toBeVisible(); // the Enquiry column already holds 40+ deals, so look it up
  });

  test("API: moving a deal to another stage updates its stage; winning it closes it", async ({ page }) => {
    await page.goto("/app");
    const p = (await api(page, "GET", "/api/v1/pipelines")).data[0];
    const board = (await api(page, "GET", `/api/v1/pipelines/${p.id}/board`)).data.columns;
    const first = board[0].stage, won = board.find((c: any) => c.stage.kind === "won").stage;
    const d = await api(page, "POST", "/api/v1/deals", { name: uniq("Move"), pipeline_id: p.id, stage_id: first.id, value: 1500000 });
    expect(d.status).toBe(201);
    const mv = await api(page, "POST", `/api/v1/deals/${d.data.id}/move`, { stage_id: won.id });
    expect(mv.data.status).toBe("won");
    expect((await api(page, "POST", "/api/v1/deals", { pipeline_id: p.id })).status).toBe(422); // name is required
  });
});

test.describe("pipeline on a phone", () => {
  test.use({ viewport: { width: 390, height: 844 } });
  test("the board scrolls sideways instead of breaking the page", async ({ page }) => {
    await page.goto("/app/pipeline");
    await settled(page);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow).toBeLessThanOrEqual(1);
  });
});
