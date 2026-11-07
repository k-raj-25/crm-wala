import { test, expect } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { authFile, settled } from "./helpers";

/**
 * The bell pop-up on a phone must sit fully inside the screen (it used to open sideways and get cut off on the left).
 * Checked on small and normal phones, light and dark, with extra-large text and in Hindi.
 */
const OUT = path.join(__dirname, "..", "screenshots", "owner");
const PHONES = { "small-320": { width: 320, height: 640 }, "pixel-7": { width: 412, height: 915 } };

for (const [phone, viewport] of Object.entries(PHONES)) {
  for (const theme of ["light", "dark"] as const) {
    for (const variant of ["normal", "xl-text", "hindi"] as const) {
      test.describe(`notifications popup · ${phone} · ${theme} · ${variant}`, () => {
        test.use({ storageState: authFile("owner"), colorScheme: theme, viewport, isMobile: true, hasTouch: true });
        test("fits inside the screen", async ({ page }, testInfo) => {
          await page.addInitScript((v) => {
            try {
              if (v === "xl-text") document.documentElement.style.fontSize = "125%";
              if (v === "hindi") document.cookie = "crm_lang=hi; path=/";
            } catch { /* storage blocked */ }
          }, variant);
          await page.goto("/app");
          await settled(page);
          // Find the bell by its icon, and the pop-up by its "all notifications" link, so it works in any language.
          await page.locator("button:has(svg.lucide-bell):visible").first().click();
          const pop = page.locator('[role="dialog"]:has(a[href="/app/notifications"])').first();
          await expect(pop).toBeVisible();
          await page.waitForTimeout(400); // entrance animation
          const box = (await pop.boundingBox())!;
          expect(box.x, "cut off on the left").toBeGreaterThanOrEqual(0);
          expect(box.x + box.width, "cut off on the right").toBeLessThanOrEqual(viewport.width + 0.5);
          const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
          expect(overflow).toBeLessThanOrEqual(1);
          fs.mkdirSync(OUT, { recursive: true });
          const file = path.join(OUT, `notifications-${phone}-${theme}-${variant}.png`);
          await page.screenshot({ path: file });
          await testInfo.attach(path.basename(file), { path: file, contentType: "image/png" });
        });
      });
    }
  }
}
