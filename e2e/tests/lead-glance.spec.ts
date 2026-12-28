import fs from "node:fs";
import path from "node:path";
import { test, expect, devices, type Page } from "@playwright/test";
import { api, authFile, settled, uniq, uniquePhone, watchErrors } from "./helpers";

/**
 * The lead view "at a glance": only what matters shows first, the rest is one click or a scroll away.
 *  - the profile card has two read-only tabs, Lead Profile and Requirements; Edit details opens the form
 *  - a long list of areas shows three and a "+N more" count
 *  - Follow-up shows the next one big, then three more to-dos; Visits starts closed with one line of what is inside; flats that fit sit in the Matches tab
 *  - what a person keeps open is remembered on their device
 *  - it holds up with a heavy lead, an empty lead, a very long name, on a phone, and in every look, text size and spacing
 */
const OUT = path.join(__dirname, "..", "screenshots", "lead-glance");
const VIEW = '[data-lead-view="page"]';
const AREAS = ["Baner, Pune", "Golf Course Extension Road, Gurgaon", "New Gurgaon", "Sector 67, Gurgaon", "Sector 67A, Gurgaon", "Dwarka Expressway", "Sohna Road", "Wakad, Pune"];
const TAGS = ["nri", "investor", "urgent", "loan-ready", "second-home", "referral"];
const NOTE = "Met at the property expo. Wants a corner flat on a high floor, east facing, close to a school.\nHusband works in Dubai and visits in December.\nThird line that must stay hidden in the summary.";

async function makeLead(page: Page, extra: Record<string, unknown> = {}) {
  const first = uniq("Glance");
  const r = await api(page, "POST", "/api/v1/leads", { first_name: first, last_name: "Tester", phone: uniquePhone(), source: "website", ...extra });
  expect(r.status, JSON.stringify(r.json)).toBe(201);
  return { id: r.data.id as string, first, full: `${first} Tester` };
}
const remove = (page: Page, id: string) => api(page, "DELETE", `/api/v1/leads/${id}`);
const at = (days: number, hour = 11) => { const d = new Date(); d.setDate(d.getDate() + days); d.setHours(hour, 0, 0, 0); return d; };

async function addTasks(page: Page, leadId: string, n: number) {
  for (let i = 0; i < n; i++) expect((await api(page, "POST", "/api/v1/tasks", { title: `Glance to-do ${i + 1}`, lead_id: leadId, kind: "follow_up", due_at: at(i + 1).toISOString() })).status).toBe(201);
}
async function addVisits(page: Page, leadId: string, past: number, coming: number) {
  for (let i = 0; i < past + coming; i++) {
    const start = i < past ? at(-(i + 1) * 3, 16) : at((i - past + 1) * 2, 17);
    const r = await api(page, "POST", "/api/v1/meetings", { title: `Site visit ${i + 1} with a very long title that has to be cut short`, kind: "site_visit", lead_id: leadId, starts_at: start.toISOString(), ends_at: new Date(+start + 3600e3).toISOString(), status: i < past ? "completed" : "scheduled" });
    expect(r.status, JSON.stringify(r.json)).toBe(201);
  }
}
async function openLead(page: Page, id: string) {
  await page.goto(`/app/leads/${id}`);
  await expect(page.locator(VIEW)).toBeVisible();
  await expect(page.locator('[data-card="lead-profile"]')).toBeVisible();
}
const card = (page: Page, name: string) => page.locator(`[data-card="${name}"]`);
async function noSideScroll(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow, "the page is wider than the screen").toBeLessThanOrEqual(1);
  // no card pokes out of the lead view either
  const out = await page.evaluate(() => {
    const view = document.querySelector("[data-lead-view]")!.getBoundingClientRect();
    return [...document.querySelectorAll<HTMLElement>("[data-lead-view] [data-card]")].filter((c) => { const b = c.getBoundingClientRect(); return b.width > 0 && (b.right > view.right + 1 || b.left < view.left - 1); }).map((c) => c.dataset.card);
  });
  expect(out, "cards running off the side").toEqual([]);
}

test.describe("lead at a glance (owner)", () => {
  test.use({ storageState: authFile("owner") });

  test("two tabs, read only: contact details in order, then requirements with three areas and a count; tags and the note are not on the card", async ({ page }) => {
    const errors = watchErrors(page);
    const alt = uniquePhone();
    const lead = await makeLead(page, { email: "glance@example.test", alternate_phone: alt, bhk: "3 BHK", intent: "buy", property_type: "apartment", budget_min: 9000000, budget_max: 12500000, locations: AREAS, tags: TAGS, description: NOTE });
    try {
      await openLead(page, lead.id);
      const c = card(page, "lead-profile");
      await expect(c.getByRole("tab")).toHaveText(["Lead Profile", "Requirements"]);
      expect((await c.locator("dt").allTextContents()).slice(0, 4)).toEqual(["Name", "Primary phone", "Alternate phone", "Email"]);
      await expect(c.locator('[data-row="alternate_phone"]')).toContainText(alt.slice(-4));
      await expect(c).toContainText("glance@example.test");
      await c.getByRole("tab", { name: "Requirements" }).click();
      await expect(c.locator("dt")).toHaveText(["Looking for", "Interested in", "Budget", "Preferred areas", "Property type", "Size"]);
      await expect(c.locator('[data-row="looking"]')).toContainText("Buy");
      await expect(c.locator('[data-row="budget"]')).toContainText(/₹90,00,000 – ₹1,25,00,000/);
      await expect(c.locator('[data-row="type"]')).toContainText("Flat / apartment");
      await expect(page.locator("[data-band]")).toContainText("3 BHK · Buy");                  // and in short in the header
      await expect(c.locator("[data-areas] > span")).toHaveCount(3);
      await c.getByRole("button", { name: "+5 more" }).click();
      for (const a of AREAS) await expect(c.getByText(a, { exact: true })).toBeVisible();
      await expect(c.locator("input, textarea")).toHaveCount(0);                               // nothing to edit until Edit details
      for (const t of ["investor", "Met at the property expo"]) await expect(page.locator(VIEW).getByText(t)).toHaveCount(0);
      // the note saved with the lead is kept, in the Notes tab
      await page.getByRole("tab", { name: "Notes", exact: true }).click();
      await expect(page.locator("[data-lead-note]")).toContainText("Husband works in Dubai");
      expect(errors).toEqual([]);
    } finally { await remove(page, lead.id); }
  });

  test("Edit details changes the alternate phone and the budget, and keeps tags and the note in More", async ({ page }) => {
    const lead = await makeLead(page, { bhk: "2 BHK", intent: "rent", budget_max: 60000, tags: ["hot"], description: "Keep me" });
    try {
      await openLead(page, lead.id);
      const c = card(page, "lead-profile");
      await c.getByRole("button", { name: "Edit details" }).click();
      const drawer = page.getByRole("dialog").filter({ hasText: /Edit lead/ });
      const alt = uniquePhone();
      await drawer.getByLabel("Alternate phone").fill(alt.slice(-10));
      await drawer.getByRole("tab", { name: "Requirements" }).click();
      await drawer.getByLabel("Budget from (₹)").fill("40000");
      await drawer.getByRole("tab", { name: "More" }).click();
      await expect(drawer.getByText("hot", { exact: true })).toBeVisible();
      await drawer.getByRole("button", { name: "Save changes" }).click();
      await expect(drawer).toBeHidden();
      await expect(c.locator('[data-row="alternate_phone"]')).toContainText(alt.slice(-4));
      await c.getByRole("tab", { name: "Requirements" }).click();
      await expect(c).toContainText("₹40,000 – ₹60,000");
      const saved = (await api(page, "GET", `/api/v1/leads/${lead.id}`)).data;
      expect(saved.tags).toEqual(["hot"]); expect(saved.description).toBe("Keep me");
    } finally { await remove(page, lead.id); }
  });

  test("the follow-up card: overdue, reschedule, pick a time, mark done", async ({ page }) => {
    const errors = watchErrors(page);
    const lead = await makeLead(page, { status: "contacted", next_follow_up_at: at(-2).toISOString() });
    // the CRM adds its own first-call to-do to a new lead; out of the way here
    for (const t of (await api(page, "GET", `/api/v1/tasks?lead_id=${lead.id}`)).data as { id: string }[]) await api(page, "DELETE", `/api/v1/tasks/${t.id}`);
    const due = async () => (await api(page, "GET", `/api/v1/leads/${lead.id}`)).data.next_follow_up_at as string | null;
    try {
      await openLead(page, lead.id);
      const box = card(page, "follow-ups").locator("[data-next-follow-up]");
      await expect(box).toHaveAttribute("data-next-follow-up", "overdue");
      await expect(box).toContainText("Overdue");
      await box.getByRole("button", { name: "Reschedule" }).click();
      await page.getByRole("menuitem", { name: /In 3 days/ }).click();
      await expect(box).toHaveAttribute("data-next-follow-up", "upcoming");
      expect(new Date((await due())!).toDateString()).toBe(at(3).toDateString());
      await box.getByRole("button", { name: "Reschedule" }).click();
      await page.getByRole("menuitem", { name: "Pick a date and time" }).click();
      const day = at(9); const pad = (n: number) => String(n).padStart(2, "0");
      await box.getByLabel("Follow-up date and time").fill(`${day.getFullYear()}-${pad(day.getMonth() + 1)}-${pad(day.getDate())}T16:30`);
      await box.getByRole("button", { name: "Save" }).click();
      await expect(box).toContainText(/4:30/);
      // a follow-up to-do that comes sooner takes its place; done, the lead's own date is next again
      expect((await api(page, "POST", "/api/v1/tasks", { title: "Sooner call", lead_id: lead.id, kind: "follow_up", due_at: at(2).toISOString() })).status).toBe(201);
      await page.reload();
      await expect(box).toContainText("Sooner call");
      await expect(card(page, "follow-ups")).toContainText(/Then: .*4:30/);
      await box.getByRole("button", { name: "Mark done" }).click();
      await expect(box).toContainText(/4:30/);
      await box.getByRole("button", { name: "Mark done" }).click();
      await expect.poll(due).toBeNull();
      await expect(box).not.toContainText(/4:30/);
      expect(errors).toEqual([]);
    } finally { await remove(page, lead.id); }
  });

  test("lead age: days since added, and working days once contacted, on the page and in the list", async ({ page }) => {
    const lead = await makeLead(page);
    try {
      await openLead(page, lead.id);
      await expect(page.locator('[data-meta="age"]')).toContainText("Added today");
      await expect(page.locator('[data-meta="contacted"]')).toContainText("Not contacted yet");
      await page.locator('[data-action="status"]').click();
      await page.getByRole("menuitem", { name: "Interested", exact: true }).first().click();
      await expect(page.locator('[data-meta="contacted"]')).toContainText("First contacted today");
      await page.goto("/app/leads");
      await page.getByPlaceholder("Search leads by name, phone or email…").fill(lead.first);
      await expect(page).toHaveURL(/[?&]q=/);
      await expect(page.locator("tr", { hasText: lead.first }).first().locator('td[data-col="age"]')).toContainText(/0 days.*0 working days/);
    } finally { await remove(page, lead.id); }
  });

  test("Visits starts closed and says what is inside; flats that fit are in the Matches tab", async ({ page }) => {
    const errors = watchErrors(page);
    const lead = await makeLead(page, { bhk: "2 BHK", intent: "buy", budget_max: 9000000 });
    try {
      await addVisits(page, lead.id, 1, 0);
      await openLead(page, lead.id);
      await expect(card(page, "visits").locator("button[aria-expanded]")).toHaveAttribute("aria-expanded", "false");
      await expect(card(page, "visits")).toContainText(/Last: .* · Completed/i);
      await expect(card(page, "visits")).toContainText("(1)");
      await expect(card(page, "visits").locator("li")).toHaveCount(0);
      await card(page, "visits").locator("button[aria-expanded]").click();
      await expect(card(page, "visits").locator("li")).toHaveCount(1);
      await page.getByRole("tab", { name: /matches/i }).click();
      await expect(card(page, "flats")).toContainText(/Based on their budget|Nothing in your inventory|best 3/);
      await page.getByRole("tab", { name: /activities/i }).click();
      // the buttons on a closed card still work
      await card(page, "visits").locator("button[aria-expanded]").click();
      await card(page, "visits").getByRole("button", { name: "New visit" }).click();
      await expect(page.getByRole("dialog").last()).toBeVisible();
      await page.keyboard.press("Escape");
      // the follow-up is never hidden
      await expect(card(page, "follow-ups")).toBeVisible();
      await expect(card(page, "follow-ups").getByRole("button", { name: "New follow-up" })).toBeVisible();
      expect(errors).toEqual([]);
    } finally { await remove(page, lead.id); }
  });

  test("the profile card always starts on Lead Profile; other blocks stay as the person left them", async ({ page }) => {
    const a = await makeLead(page, { bhk: "2 BHK" }); const b = await makeLead(page, { bhk: "4 BHK" });
    try {
      await openLead(page, a.id);
      await card(page, "lead-profile").getByRole("tab", { name: "Requirements" }).click();
      await card(page, "visits").locator("button[aria-expanded]").click();
      await openLead(page, b.id);
      await expect(card(page, "lead-profile").getByRole("tab", { name: "Lead Profile" })).toHaveAttribute("aria-selected", "true");
      await expect(card(page, "visits").locator("button[aria-expanded]")).toHaveAttribute("aria-expanded", "true");
      await page.reload();
      await expect(card(page, "lead-profile").getByRole("tab", { name: "Lead Profile" })).toHaveAttribute("aria-selected", "true");
    } finally { await remove(page, a.id); await remove(page, b.id); }
  });

  test("a heavy lead: 12 to-dos and 9 visits show the next three and the visit coming up, the rest is one click away", async ({ page }) => {
    const errors = watchErrors(page);
    const lead = await makeLead(page, { locations: AREAS, tags: TAGS });
    try {
      await addTasks(page, lead.id, 12);
      await addVisits(page, lead.id, 6, 3);
      for (let i = 0; i < 15; i++) await api(page, "POST", "/api/v1/notes", { body: `Glance note ${i + 1}`, lead_id: lead.id });
      const t0 = Date.now();
      await openLead(page, lead.id);
      const fu = card(page, "follow-ups"); const visits = card(page, "visits");
      await expect(fu.locator("[data-tasks] li")).toHaveCount(3);
      expect(Date.now() - t0, "a heavy lead took too long to show").toBeLessThan(8000);
      // the CRM may add its own first-call to-do to a new lead, so count what is really open
      const open = ((await api(page, "GET", `/api/v1/tasks?lead_id=${lead.id}&per_page=50`)).data as { status: string }[]).filter((t) => t.status !== "completed").length;
      expect(open).toBeGreaterThanOrEqual(12);
      await expect(visits).toContainText("(9)");
      await expect(visits).toContainText(/Next: /);                                           // the visit coming up, without opening anything
      await visits.locator("button[aria-expanded]").click();
      await expect(visits.locator("li")).toHaveCount(4);
      await noSideScroll(page);
      await visits.getByRole("button", { name: "See all 9" }).click();
      await expect(page.getByRole("tab", { name: /site visits/i })).toHaveAttribute("aria-selected", "true");
      await fu.getByRole("button", { name: `+${open - 4} more in the Tasks tab` }).click();
      await expect(page.getByRole("tab", { name: /tasks/i })).toHaveAttribute("aria-selected", "true");
      expect(errors).toEqual([]);
    } finally { await remove(page, lead.id); }
  });

  test("an empty lead says so plainly and offers to add the details", async ({ page }) => {
    const errors = watchErrors(page);
    const first = uniq("Bare");
    const r = await api(page, "POST", "/api/v1/leads", { first_name: first, phone: uniquePhone() });
    expect(r.status).toBe(201);
    try {
      await openLead(page, r.data.id);
      const req = card(page, "lead-profile");
      await expect(req.locator('[data-row="alternate_phone"]')).toContainText("—");
      await expect(card(page, "visits")).toContainText("No visits scheduled");
      await expect(card(page, "visits")).toContainText("(0)");
      await noSideScroll(page);
      expect(errors).toEqual([]);
    } finally { await remove(page, r.data.id); }
  });

  test("the lead page shows the same summaries", async ({ page }) => {
    const lead = await makeLead(page, { bhk: "3 BHK", locations: AREAS });
    try {
      await page.goto("/app/leads");
      await page.getByPlaceholder("Search leads by name, phone or email…").fill(lead.first);
      await expect(page).toHaveURL(/[?&]q=/);
      await page.getByRole("link", { name: new RegExp(lead.first) }).first().click();
      const panel = page.locator("[data-lead-view]");
      await panel.locator('[data-card="lead-profile"]').getByRole("tab", { name: "Requirements" }).click();
      await expect(panel.locator('[data-card="visits"] button[aria-expanded]')).toHaveAttribute("aria-expanded", "false");
      await panel.locator('[data-card="lead-profile"]').getByRole("button", { name: "+5 more" }).click();
      await expect(panel.getByText("Sohna Road", { exact: true })).toBeVisible();
    } finally { await remove(page, lead.id); }
  });
});

test.describe("Do this next uses icons, not red dots (owner)", () => {
  test.use({ storageState: authFile("owner") });

  /** Nothing in the block may be painted with the danger (red) or warning (amber) colour. */
  const alarming = (el: Element) => [el, ...Array.from(el.querySelectorAll("*"))].filter((n) => /(^|\s)(bg|border|text|ring)-(danger|warning)/.test((n as HTMLElement).className?.toString?.() ?? "")).length;

  test("the leads list shows a small icon for the kind of step instead of a coloured dot", async ({ page }) => {
    const errors = watchErrors(page);
    const lead = await makeLead(page);                                       // a fresh lead: the step is "Call ... now"
    try {
      await page.goto("/app/leads");
      await page.getByPlaceholder("Search leads by name, phone or email…").fill(lead.first);
      await expect(page).toHaveURL(/[?&]q=/);
      const row = page.locator("tr", { hasText: lead.first }).first();
      await expect(row).toBeVisible();
      const cell = row.locator('td[data-col="next_action"]');
      await expect(cell.locator('[data-action-icon="call"]')).toBeVisible();
      expect(await cell.locator('[data-action-icon="call"]').evaluate((el) => (el as SVGElement).tagName.toLowerCase())).toBe("svg");
      expect(await cell.evaluate(alarming), "the Do next cell should not use red or amber").toBe(0);
      const dots = await cell.evaluate((el) => Array.from(el.querySelectorAll("span")).filter((s) => { const b = s.getBoundingClientRect(); return b.width > 0 && b.width <= 10 && b.height <= 10 && getComputedStyle(s).borderRadius !== "0px" && getComputedStyle(s).backgroundColor !== "rgba(0, 0, 0, 0)"; }).length);
      expect(dots, "no little dots").toBe(0);
      expect(errors).toEqual([]);
    } finally { await remove(page, lead.id); }
  });

  test("the lead page card has an icon for the step and no red border, red chip or red dot", async ({ page }) => {
    const lead = await makeLead(page);
    try {
      await addVisits(page, lead.id, 1, 0);                                  // a visit that nobody followed up on gives an overdue-style step
      await openLead(page, lead.id);
      const next = card(page, "next");
      await expect(next).toBeVisible();
      await expect(next.locator("[data-action-icon]").first()).toBeVisible();
      await expect(next.getByText(/^Do this next · (Now|Overdue|Today|Soon|Planned|On track)$/i)).toBeVisible();   // the word still says how soon
      expect(await next.evaluate(alarming), "the card should not use red or amber").toBe(0);
      const border = await next.evaluate((el) => getComputedStyle(el).borderTopColor);
      expect(border).not.toMatch(/^rgba?\(2[0-9]{2}, [0-9]{1,2}, [0-9]{1,2}/);                    // not a red border
    } finally { await remove(page, lead.id); }
  });

  test("a to-do the rep wrote gets the icon of what it says: Call... shows a phone, not the to-do tick list", async ({ page }) => {
    const errors = watchErrors(page);
    const cases: [string, string][] = [["Call {n} within the hour", "call"], ["Ring {n} and confirm the budget", "call"], ["WhatsApp {n} the floor plan", "whatsapp"], ["Email {n} the price sheet", "email"],
      ["Take {n} for a site visit", "visit"], ["Send brochure and price sheet to {n}", "task"]];
    for (const [pattern, icon] of cases) {
      const lead = await makeLead(page, { status: "contacted" });          // not "new", so the first-call step does not come first
      try {
        const title = pattern.replace("{n}", lead.first);
        expect((await api(page, "POST", "/api/v1/tasks", { title, lead_id: lead.id, kind: "task", due_at: at(-1).toISOString() })).status).toBe(201);
        await openLead(page, lead.id);
        const next = card(page, "next");
        await expect(next).toContainText(title);
        await expect(next.locator("[data-action-icon]").first(), `"${title}" should show the ${icon} icon`).toHaveAttribute("data-action-icon", icon);
        if (icon === "call" && pattern.startsWith("Call")) { fs.mkdirSync(OUT, { recursive: true }); await next.screenshot({ path: path.join(OUT, "next-call-todo-lead.png") }); }
        if (icon === "call") {                                              // and the leads list agrees
          await page.goto("/app/leads");
          await page.getByPlaceholder("Search leads by name, phone or email…").fill(lead.first);
          await expect(page).toHaveURL(/[?&]q=/);
          await expect(page.locator("tr", { hasText: lead.first }).first().locator('td[data-col="next_action"] [data-action-icon]')).toHaveAttribute("data-action-icon", "call");
          if (pattern.startsWith("Call")) await page.screenshot({ path: path.join(OUT, "next-call-todo-list.png"), clip: { x: 280, y: 280, width: 700, height: 300 } });
        }
      } finally { await remove(page, lead.id); }
    }
    expect(errors).toEqual([]);
  });

  test("Home's Do this next has an icon per step and no dots", async ({ page }) => {
    await page.goto("/app");
    const home = page.locator('[data-tour="do-this-next"]');
    await expect(home.locator("[data-action-icon]").first()).toBeVisible();
    expect(await home.evaluate(alarming), "Home's card should not use red or amber").toBe(0);
    const kinds = await home.locator("[data-action-icon]").evaluateAll((els) => [...new Set(els.map((e) => e.getAttribute("data-action-icon")))]);
    expect(kinds.length).toBeGreaterThan(0);
  });
});

test.describe("lead at a glance (Hindi)", () => {
  test.use({ storageState: authFile("owner") });
  test("the new words are translated", async ({ page }) => {
    const lead = await makeLead(page, { bhk: "3 BHK", locations: AREAS });
    try {
      // show this one browser Hindi without saving a language on the shared demo account (other tests read English)
      await page.route("**/api/v1/auth/me", async (route) => {
        const res = await route.fetch(); const json = await res.json();
        json.data.language = { ...(json.data.language ?? {}), effective: "hi", mine: "hi" };
        await route.fulfill({ response: res, json });
      });
      await openLead(page, lead.id);
      const req = card(page, "lead-profile");
      await expect(req.getByRole("tab")).toHaveText(["लीड की प्रोफ़ाइल", "ज़रूरतें"]);     // Lead Profile, Requirements
      await expect(req.locator('[data-action="edit-details"]')).not.toContainText("Edit");
      await req.getByRole("tab").nth(1).click();
      await expect(page.locator('[data-action="status"]')).toContainText("स्टेज");      // Stage: …
      await expect(req.locator("[data-areas]")).toContainText("+5 और");                // +5 more
      await expect(req.getByText("Baner, Pune")).toBeVisible();                        // what people typed is left alone
      fs.mkdirSync(OUT, { recursive: true });
      await page.screenshot({ path: path.join(OUT, "hindi-desktop.png") });
    } finally { await remove(page, lead.id); }
  });
});

test.describe("lead at a glance (sales rep)", () => {
  test.use({ storageState: authFile("rep") });
  test("a rep sees the same summaries, with the phone number still private", async ({ page }) => {
    const errors = watchErrors(page);
    await page.goto("/app/leads");
    await settled(page);
    // not a lead another test just made (and may delete a moment later): the newest ones sit at the top of the list
    await page.locator("a[href^='/app/leads/']").filter({ hasNotText: /Glance|Panel|Look|Bare|Compare|Test/ }).first().click();
    const panel = page.locator("[data-lead-view]");
    await expect(panel.locator('[data-card="lead-profile"]')).toBeVisible();
    await expect(panel.locator('[data-card="visits"] button[aria-expanded]')).toHaveAttribute("aria-expanded", "false");
    await expect(panel.locator("[data-band]")).not.toContainText(/\b\d{10}\b/);                 // the Call button shows the number masked
    await expect(panel.locator('[data-card="lead-profile"]')).not.toContainText(/\b\d{10}\b/);
    expect(errors).toEqual([]);
  });
});

// ── every look, text size and spacing, light and dark, computer and phone ─────────────────────────────────────────
const SCREENS = {
  desktop: { viewport: { width: 1440, height: 900 }, isMobile: false, hasTouch: false },
  laptop: { viewport: { width: 1180, height: 800 }, isMobile: false, hasTouch: false },
  phone: { viewport: devices["Pixel 7"].viewport, isMobile: true, hasTouch: true, userAgent: devices["Pixel 7"].userAgent, deviceScaleFactor: 1 },
  "small-phone": { viewport: { width: 320, height: 640 }, isMobile: true, hasTouch: true, deviceScaleFactor: 1 },
} as const;
const LOOKS: { name: string; attrs: Record<string, string> }[] = [
  { name: "glass", attrs: { "data-look": "glass" } },
  { name: "simple", attrs: { "data-look": "simple" } },
  { name: "sunlight", attrs: { "data-look": "simple", "data-contrast": "high" } },
  { name: "xl-text-roomy", attrs: { "data-look": "glass", "data-text": "xl", "data-density": "roomy", "data-bold": "on" } },
  { name: "compact", attrs: { "data-look": "simple", "data-density": "compact" } },
];
const LONG = "Venkata Subramanian Balasubramaniam Krishnamoorthy-Raghunathan";

for (const look of LOOKS) {
  for (const theme of ["light", "dark"] as const) {
    for (const [screen, opts] of Object.entries(SCREENS)) {
      test.describe(`glance look · ${look.name} · ${theme} · ${screen}`, () => {
        test.use({ storageState: authFile("owner"), colorScheme: theme, ...opts });
        test("a full lead with a very long name fits the screen, closed and opened up", async ({ page }, testInfo) => {
          const errors = watchErrors(page);
          const first = uniq("Look");
          const r = await api(page, "POST", "/api/v1/leads", { first_name: first, last_name: LONG, phone: uniquePhone(), email: `${first.toLowerCase()}.a-very-long-mailbox-name-for-testing@subdomain.example-company.test`, source: "website",
            bhk: "3 BHK", intent: "buy", budget_min: 9000000, budget_max: 12500000, locations: AREAS, tags: TAGS, description: NOTE, next_follow_up_at: at(-2).toISOString() });
          expect(r.status, JSON.stringify(r.json)).toBe(201);
          const id = r.data.id as string;
          try {
            await addTasks(page, id, 5);
            await addVisits(page, id, 3, 1);
            await openLead(page, id);
            await page.evaluate((attrs) => { for (const [k, v] of Object.entries(attrs)) document.documentElement.setAttribute(k, v); }, look.attrs);
            await settled(page);
            await noSideScroll(page);
            fs.mkdirSync(OUT, { recursive: true });
            const shot = async (suffix: string) => { const file = path.join(OUT, `${look.name}-${theme}-${screen}${suffix}.png`); await page.evaluate(() => window.scrollTo(0, 0)); await page.screenshot({ path: file }); await testInfo.attach(path.basename(file), { path: file, contentType: "image/png" }); };
            expect(await card(page, "next").evaluate((el) => [el, ...Array.from(el.querySelectorAll("*"))].filter((n) => /(^|\s)(bg|border|text)-(danger|warning)/.test((n as HTMLElement).className?.toString?.() ?? "")).length), "Do this next should not be red or amber").toBe(0);
            await shot("");
            // open everything: still nothing runs off the side
            await card(page, "lead-profile").getByRole("tab", { name: "Requirements" }).click();
            await card(page, "visits").locator("button[aria-expanded]").click();
            await page.locator('[data-action="lead-actions"]').click();                       // the Lead actions menu fits too
            await expect(page.getByRole("menuitem", { name: "Refresh" })).toBeVisible();
            await page.keyboard.press("Escape");
            await settled(page);
            await noSideScroll(page);
            await shot("-open");
            expect(errors).toEqual([]);
          } finally { await remove(page, id); }
        });
      });
    }
  }
}

// ── Do this next, shown on the leads list, Home and a lead: icons only ────────────────────────────────────────────
for (const look of LOOKS.slice(0, 4)) {
  for (const theme of ["light", "dark"] as const) {
    test.describe(`do-next icons · ${look.name} · ${theme}`, () => {
      test.use({ storageState: authFile("owner"), colorScheme: theme, viewport: { width: 1440, height: 900 } });
      test("list, Home and the lead card show icons, never red dots", async ({ page }, testInfo) => {
        const set = () => page.evaluate((attrs) => { for (const [k, v] of Object.entries(attrs)) document.documentElement.setAttribute(k, v); }, look.attrs);
        fs.mkdirSync(OUT, { recursive: true });
        const save = async (name: string, shot: Promise<Buffer>) => { const file = path.join(OUT, `next-${look.name}-${theme}-${name}.png`); fs.writeFileSync(file, await shot); await testInfo.attach(path.basename(file), { path: file, contentType: "image/png" }); };
        await page.goto("/app/leads");
        await expect(page.locator('td[data-col="next_action"] [data-action-icon]').first()).toBeVisible();
        await set(); await settled(page);
        await save("list", page.screenshot({ clip: { x: 280, y: 280, width: 1160, height: 560 } }));
        await page.goto("/app");
        await expect(page.locator('[data-tour="do-this-next"] [data-action-icon]').first()).toBeVisible();
        await set(); await settled(page);
        await save("home", page.locator('[data-tour="do-this-next"]').screenshot());
        const lead = await makeLead(page);
        try {
          await addVisits(page, lead.id, 1, 0);
          await openLead(page, lead.id); await set(); await settled(page);
          await save("lead", card(page, "next").screenshot());
        } finally { await remove(page, lead.id); }
      });
    });
  }
}
