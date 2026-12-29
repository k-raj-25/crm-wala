import { test, expect } from "@playwright/test";
import { api, authFile, settled, uniq, watchErrors } from "./helpers";

test.use({ storageState: authFile("owner") });

test.describe("deals board", () => {
  test("the board shows every stage as a column and caps big columns", async ({ page }) => {
    const errors = watchErrors(page);
    await page.goto("/app/pipeline/deals");
    for (const stage of ["Enquiry", "Site Visit", "Shortlisted", "Negotiation", "Token Paid"]) {
      await expect(page.getByRole("heading", { name: new RegExp(`^${stage}`) })).toBeVisible();
    }
    await expect(page.getByRole("heading", { name: /^Enquiry\s*40\+/ })).toBeVisible(); // 600 seeded deals: column loads a page and says "40+"
    expect(errors).toEqual([]);
  });

  test("switching to List shows deals as rows and back to Board works", async ({ page }) => {
    await page.goto("/app/pipeline/deals");
    await page.getByRole("tab", { name: "List" }).click();
    await expect(page.getByText(/1–25 of/)).toBeVisible();
    await expect(page.getByRole("columnheader", { name: /deal/i }).first()).toBeVisible();
    await expect(page.getByText(/Bulk deal \d{4}/).first()).toBeVisible();
    await page.getByRole("tab", { name: "Board" }).click();
    await expect(page.getByRole("heading", { name: /^Enquiry/ })).toBeVisible();
  });

  test("a new deal can be created and appears on the board", async ({ page }) => {
    const name = uniq("Deal");
    await page.goto("/app/pipeline/deals");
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

test.describe("deals board on a phone", () => {
  test.use({ viewport: { width: 390, height: 844 } });
  test("the board scrolls sideways instead of breaking the page", async ({ page }) => {
    await page.goto("/app/pipeline/deals");
    await settled(page);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow).toBeLessThanOrEqual(1);
  });
});

test.describe("lead pipeline", () => {
  const card = (page: any, name: string) => page.locator("[data-lead-card]", { hasText: name });
  const pill = (page: any, name: string) => page.locator("[data-pipeline-filters]").getByRole("button", { name: new RegExp(`^${name}`) });

  test("a lead moves from first enquiry to a deal, dies with a reason and is reopened", async ({ page }) => {
    const errors = watchErrors(page);
    await page.goto("/app");
    const name = uniq("Journey"), phone = `9${String(Date.now()).slice(-9)}`;
    const made = await api(page, "POST", "/api/v1/leads", { first_name: name, phone });
    expect(made.status).toBe(201);
    await page.goto("/app/pipeline");
    await expect(pill(page, "All leads")).toHaveAttribute("aria-pressed", "true");
    await page.getByLabel("Search Leads").fill(phone); // found by phone number
    await expect(page.locator("[data-lead-card]")).toHaveCount(1);
    await expect(card(page, name)).toHaveAttribute("data-lead-card", "not_connected");
    await expect(pill(page, "Not connected")).toContainText("1");

    const move = async (to: string) => { await page.getByRole("button", { name: `Move lead ${name}` }).click(); await page.getByRole("menuitem", { name: to }).click(); };
    await move("Follow-up");
    await expect(card(page, name)).toHaveAttribute("data-lead-card", "follow_up");
    await expect(pill(page, "Connected")).toContainText("1");
    await move("Negotiation");
    await page.getByRole("button", { name: "Start deal" }).click();
    await expect(card(page, name)).toHaveAttribute("data-lead-card", "negotiation");
    await move("Token paid"); // moves the deal it now has
    await expect(card(page, name)).toHaveAttribute("data-lead-card", "token_paid");
    await move("Dead lead");
    await page.getByRole("dialog").getByRole("textbox").fill("Bought elsewhere");
    await page.getByRole("button", { name: "Mark as dead" }).click();
    await expect(page.locator("[data-lead-card]")).toHaveCount(0);
    await pill(page, "Dead leads").click();
    await expect(card(page, name)).toContainText("Bought elsewhere");
    await card(page, name).getByRole("button", { name: "Reopen" }).click();
    await expect(page.locator("[data-lead-card]")).toHaveCount(0);
    await pill(page, "All leads").click();
    await expect(card(page, name)).toHaveAttribute("data-lead-card", "follow_up");
    await card(page, name).click({ position: { x: 120, y: 100 } }); // anywhere on the card opens the lead
    await page.waitForURL(new RegExp(`/app/pipeline\\?.*lead=${made.data.id}`));
    expect(errors).toEqual([]);
  });

  test("on the board a lead is dragged from column to column, and only where it can go", async ({ page }) => {
    const errors = watchErrors(page);
    await page.goto("/app");
    const name = uniq("Drag");
    const made = await api(page, "POST", "/api/v1/leads", { first_name: name, phone: `9${String(Date.now()).slice(-9)}` });
    await page.goto(`/app/pipeline?q=${name}`);
    const column = (k: string) => page.locator(`[data-column="${k}"]`);
    const drag = async (to: string) => {
      await expect(page.locator("[data-column] [inert]")).toHaveCount(0); // the last move is saved
      await (to === "lost" ? card(page, name) : column(to)).scrollIntoViewIfNeeded();
      const a = (await card(page, name).boundingBox())!;
      await page.mouse.move(a.x + 60, a.y + 60); await page.mouse.down();
      await page.mouse.move(a.x + 90, a.y + 70, { steps: 4 });
      const b = (await column(to).boundingBox())!; // the dead lead box only shows while dragging
      await page.mouse.move(b.x + b.width / 2, b.y + 120, { steps: 12 });
      const held = (await page.locator("[data-dragged]").boundingBox())!; // the card stays under the pointer
      expect(Math.abs(held.x + 60 - (b.x + b.width / 2))).toBeLessThan(30);
      await page.mouse.up();
    };
    await expect(column("not_connected").locator("[data-lead-card]")).toHaveCount(1);
    await drag("follow_up");
    await expect(column("follow_up")).toContainText(name);
    await expect(column("not_connected")).not.toContainText(name);
    expect((await api(page, "GET", `/api/v1/leads/${made.data.id}`)).data.status).toBe("qualified");
    await drag("not_connected");
    await expect(page.getByText("Can't move to Not connected").first()).toBeVisible();
    await expect(column("follow_up")).toContainText(name);
    await drag("negotiation");
    await page.getByRole("button", { name: "Start deal" }).click();
    await expect(column("negotiation")).toContainText(name);
    await drag("follow_up"); // a mistake can be dragged back
    await expect(column("follow_up")).toContainText(name);
    await drag("lost");
    await page.getByRole("dialog").getByRole("textbox").fill("Bought elsewhere");
    await page.getByRole("button", { name: "Mark as dead" }).click();
    await expect(card(page, name)).toHaveCount(0);
    expect(page.url()).toContain("/app/pipeline"); // dropping a card never opens it
    expect(errors).toEqual([]);
  });

  test("filters stay on screen while scrolling, and a stage box shows only its leads", async ({ page }) => {
    await page.goto("/app/pipeline");
    await expect(page.locator("[data-column]")).toHaveCount(6);
    await page.getByRole("tab", { name: "Cards" }).click();
    await expect(page.locator("[data-lead-card]").first()).toBeVisible();
    await page.mouse.wheel(0, 1500);
    await expect(pill(page, "Hot leads")).toBeInViewport();
    await pill(page, "Connected").click();
    await page.locator('[data-stage="follow_up"]').click();
    await expect(page.locator('[data-lead-card]:not([data-lead-card="follow_up"])')).toHaveCount(0);
    await expect(page.locator('[data-lead-card="follow_up"]').first()).toBeVisible();
  });

  test("on a phone nothing runs off the side and every filter shows", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/app/pipeline");
    await settled(page);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(1);
    for (const f of ["All leads", "Connected", "Not connected", "Potential leads", "Hot leads", "Dead leads"]) await expect(pill(page, f)).toBeInViewport({ ratio: 1 });
  });
});
