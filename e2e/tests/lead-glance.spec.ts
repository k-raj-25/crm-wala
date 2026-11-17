import fs from "node:fs";
import path from "node:path";
import { test, expect, devices, type Page } from "@playwright/test";
import { api, authFile, settled, uniq, watchErrors } from "./helpers";

/**
 * The lead view "at a glance": only what matters shows first, the rest is one click or a scroll away.
 *  - Lead Profile & Requirements is a short summary; Show more opens every field to edit, Show less folds it back
 *  - long lists of areas and tags show three and a "+N more" count
 *  - Notes & Follow-ups shows the next three; Visits starts closed with one line of what is inside; flats that fit sit in the Matches tab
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
  const r = await api(page, "POST", "/api/v1/leads", { first_name: first, last_name: "Tester", phone: "9811122233", source: "website", ...extra });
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

  test("details and requirements open as short summaries; long lists of areas and tags are cut to three with a count", async ({ page }) => {
    const errors = watchErrors(page);
    const lead = await makeLead(page, { email: "glance@example.test", bhk: "3 BHK", intent: "buy", budget_min: 9000000, budget_max: 12500000, locations: AREAS, tags: TAGS, description: NOTE });
    try {
      await openLead(page, lead.id);
      const req = card(page, "lead-profile"); const det = req;
      // requirements: the facts in words, three areas and how many more
      await expect(req).toContainText("3 BHK");
      await expect(req).toContainText("Buy");
      await expect(req).toContainText(/₹90,00,000 – ₹1,25,00,000/);
      await expect(page.locator("[data-band]")).toContainText("3 BHK · Buy");                  // and in short in the header
      await expect(req.locator("[data-areas] > span")).toHaveCount(4);                       // 3 areas + the count
      await expect(req.locator("[data-areas]")).toContainText("+5 more");
      await expect(req.getByText("Sohna Road")).toHaveCount(0);
      await expect(req.getByRole("button", { name: /^Edit (?!all$)/ })).toHaveCount(0);       // no field to click-edit until it is opened (the header's Edit all opens the drawer)
      // email, tags cut to three, the note cut to two lines; source is not repeated (it is in the header)
      await expect(det).toContainText("glance@example.test");
      await expect(det).toContainText("+3 more");
      await expect(det.getByText("referral")).toHaveCount(0);
      await expect(det).not.toContainText("Source");
      const note = det.getByText(/Met at the property expo/);
      const lines = await note.evaluate((el) => Math.round(el.getBoundingClientRect().height / parseFloat(getComputedStyle(el).lineHeight)));
      expect(lines, "the note should be cut to two lines").toBeLessThanOrEqual(2);
      // one click shows everything, ready to edit
      await req.getByRole("button", { name: "Show more" }).click();
      for (const a of AREAS) await expect(req.getByText(a, { exact: true })).toBeVisible();
      await expect(req.getByRole("button", { name: "Edit Budget up to" })).toBeVisible();
      await expect(det.getByRole("button", { name: "Edit Email" })).toBeVisible();
      await expect(det.getByText("referral")).toBeVisible();
      // and one click folds it back
      await req.getByRole("button", { name: "Show less" }).click();
      await expect(req.getByText("Sohna Road")).toHaveCount(0);
      await expect(req.locator("[data-areas]")).toContainText("+5 more");
      expect(errors).toEqual([]);
    } finally { await remove(page, lead.id); }
  });

  test("a value changed after Show more is saved and shows in the summary", async ({ page }) => {
    const lead = await makeLead(page, { bhk: "2 BHK", intent: "rent", budget_max: 60000 });
    try {
      await openLead(page, lead.id);
      const req = card(page, "lead-profile");
      await expect(req).toContainText("Up to ₹60,000");
      await req.getByRole("button", { name: "Show more" }).click();
      await req.getByRole("button", { name: "Edit Budget from" }).click();
      await req.locator("input[type=number]").fill("40000");
      await req.getByRole("button", { name: "Save" }).click();
      await expect.poll(async () => Number((await api(page, "GET", `/api/v1/leads/${lead.id}`)).data.budget_min)).toBe(40000);
      await req.getByRole("button", { name: "Show less" }).click();
      await expect(req).toContainText("₹40,000 – ₹60,000");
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
      // Notes & Follow-ups is never hidden
      await expect(card(page, "follow-ups")).toBeVisible();
      await expect(card(page, "follow-ups").getByRole("button", { name: "New follow-up" })).toBeVisible();
      expect(errors).toEqual([]);
    } finally { await remove(page, lead.id); }
  });

  test("what a person opens stays open on the next lead and after a refresh", async ({ page }) => {
    const a = await makeLead(page, { bhk: "2 BHK" }); const b = await makeLead(page, { bhk: "4 BHK" });
    try {
      await openLead(page, a.id);
      await card(page, "lead-profile").getByRole("button", { name: "Show more" }).click();
      await card(page, "visits").locator("button[aria-expanded]").click();
      await openLead(page, b.id);
      await expect(card(page, "lead-profile").getByRole("button", { name: "Show less" })).toBeVisible();
      await expect(card(page, "visits").locator("button[aria-expanded]")).toHaveAttribute("aria-expanded", "true");
      await page.reload();
      await expect(card(page, "lead-profile").getByRole("button", { name: "Show less" })).toBeVisible();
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
      await expect(fu).toContainText(`(${open})`);
      await expect(visits).toContainText("(9)");
      await expect(visits).toContainText(/Next: /);                                           // the visit coming up, without opening anything
      await visits.locator("button[aria-expanded]").click();
      await expect(visits.locator("li")).toHaveCount(4);
      await noSideScroll(page);
      await visits.getByRole("button", { name: "See all 9" }).click();
      await expect(page.getByRole("tab", { name: /site visits/i })).toHaveAttribute("aria-selected", "true");
      await fu.getByRole("button", { name: `+${open - 3} more in the Tasks tab` }).click();
      await expect(page.getByRole("tab", { name: /tasks/i })).toHaveAttribute("aria-selected", "true");
      expect(errors).toEqual([]);
    } finally { await remove(page, lead.id); }
  });

  test("an empty lead says so plainly and offers to add the details", async ({ page }) => {
    const errors = watchErrors(page);
    const first = uniq("Bare");
    const r = await api(page, "POST", "/api/v1/leads", { first_name: first, phone: "9811100000" });
    expect(r.status).toBe(201);
    try {
      await openLead(page, r.data.id);
      const req = card(page, "lead-profile");
      await expect(req).toContainText("Nothing noted yet");
      await expect(card(page, "visits")).toContainText("No visits scheduled");
      await expect(card(page, "visits")).toContainText("(0)");
      await req.getByRole("button", { name: "Add details" }).click();
      await expect(req.getByRole("button", { name: "Edit Size" })).toBeVisible();
      await noSideScroll(page);
      expect(errors).toEqual([]);
    } finally { await remove(page, r.data.id); }
  });

  test("the slide-in panel shows the same summaries", async ({ page }) => {
    const lead = await makeLead(page, { bhk: "3 BHK", locations: AREAS });
    try {
      await page.goto("/app/leads");
      await page.getByPlaceholder("Search leads by name, phone or email…").fill(lead.first);
      await expect(page).toHaveURL(/[?&]q=/);
      await page.getByRole("link", { name: new RegExp(lead.first) }).first().click();
      const panel = page.locator("[data-lead-panel]");
      await expect(panel.locator('[data-card="lead-profile"] [data-areas]')).toContainText("+5 more");
      await expect(panel.locator('[data-card="visits"] button[aria-expanded]')).toHaveAttribute("aria-expanded", "false");
      await panel.locator('[data-card="lead-profile"]').getByRole("button", { name: "Show more" }).click();
      await expect(panel.getByText("Sohna Road", { exact: true })).toBeVisible();
      await page.keyboard.press("Escape");
      await expect(panel).toBeHidden();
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
      await expect(req.getByRole("heading")).toHaveText("लीड की जानकारी और ज़रूरतें");     // Lead Profile & Requirements
      await expect(req.locator("[data-more]")).toContainText("और दिखाएँ");            // Show more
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
    const panel = page.locator("[data-lead-panel]");
    await expect(panel.locator('[data-card="lead-profile"]')).toBeVisible();
    await expect(panel.locator('[data-card="visits"] button[aria-expanded]')).toHaveAttribute("aria-expanded", "false");
    await expect(panel.locator("[data-band]")).not.toContainText(/\b\d{10}\b/);                 // the Call button shows the number masked
    await panel.locator('[data-card="lead-profile"] [data-more]').click();
    await expect(panel.locator('[data-card="lead-profile"]')).not.toContainText(/\b\d{10}\b/);   // opened up, the number is still masked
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
          const r = await api(page, "POST", "/api/v1/leads", { first_name: first, last_name: LONG, phone: "9811122233", email: `${first.toLowerCase()}.a-very-long-mailbox-name-for-testing@subdomain.example-company.test`, source: "website",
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
            await card(page, "lead-profile").locator("[data-more]").click();
            await card(page, "visits").locator("button[aria-expanded]").click();
            await page.locator('[data-action="lead-actions"]').click();                       // the Lead actions menu fits too
            await expect(page.getByRole("menuitem", { name: "Edit all fields" })).toBeVisible();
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
