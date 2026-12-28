import { test, expect, devices } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { authFile, settled, type Role } from "./helpers";

/**
 * Screenshot sweep: every main page, for the owner and a rep, in light and dark, on a desktop and on a phone.
 * 2 roles x 9 pages x 2 themes x 2 screens = 72 pictures in e2e/screenshots/.
 * It also checks what a picture cannot: nothing runs off the side of the screen, the theme really switched, and no page shows an error.
 * (Pictures are for people and for Claude to look at. They are not compared pixel by pixel, because demo dates change every day.)
 */
const PAGES: [string, string][] = [
  ["home", "/app"], ["leads", "/app/leads"], ["pipeline", "/app/pipeline"], ["deals-board", "/app/pipeline/deals"], ["projects", "/app/projects"], ["inventory", "/app/inventory"],
  ["attendance", "/app/attendance"], ["calendar", "/app/calendar"], ["help", "/app/help"], ["settings", "/app/settings/profile"],
];
const SCREENS = {
  desktop: { viewport: { width: 1280, height: 800 }, isMobile: false, hasTouch: false },
  phone: { viewport: devices["Pixel 7"].viewport, isMobile: true, hasTouch: true, userAgent: devices["Pixel 7"].userAgent, deviceScaleFactor: 1 },
} as const;
const OUT = path.join(__dirname, "..", "screenshots");

for (const role of ["owner", "rep"] as Role[]) {
  for (const theme of ["light", "dark"] as const) {
    for (const [screen, opts] of Object.entries(SCREENS)) {
      test.describe(`${role} · ${theme} · ${screen}`, () => {
        test.use({ storageState: authFile(role), colorScheme: theme, ...opts });
        for (const [name, url] of PAGES) {
          test(name, async ({ page }, testInfo) => {
            const errors: string[] = [];
            page.on("pageerror", (e) => errors.push(e.message));
            page.on("response", (r) => { if (r.url().includes("/api/") && r.status() >= 500) errors.push(`HTTP ${r.status()} ${new URL(r.url()).pathname}`); });
            await page.goto(url);
            await settled(page);
            await page.waitForTimeout(500); // let entrance animations finish

            await expect(page.locator("html")).toHaveClass(theme === "dark" ? /dark/ : /^(?!.*\bdark\b).*$/);
            await expect(page.locator("body")).not.toContainText(/Application error|something went wrong|Page not found/i);
            const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
            expect(overflow, "the page is wider than the screen").toBeLessThanOrEqual(1);
            expect(errors).toEqual([]);

            const dir = path.join(OUT, role);
            fs.mkdirSync(dir, { recursive: true });
            const file = path.join(dir, `${name}-${theme}-${screen}.png`);
            await page.screenshot({ path: file, fullPage: false });
            await testInfo.attach(`${name}-${theme}-${screen}`, { path: file, contentType: "image/png" });
          });
        }
      });
    }
  }
}
