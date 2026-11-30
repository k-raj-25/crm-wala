import { expect, type Page } from "@playwright/test";
import path from "node:path";

export const PASSWORD = "Demo@12345";
export const ROLES = {
  owner: { email: "demo@demo.crmwala.dev", name: "Aarav Mehta" },
  manager: { email: "priya@demo.crmwala.dev", name: "Priya Sharma" },
  rep: { email: "rohit@demo.crmwala.dev", name: "Rohit Verma" },
} as const;
export type Role = keyof typeof ROLES;
export const authFile = (role: Role) => path.join(__dirname, "..", ".auth", `${role}.json`);

/** Collects browser errors so a test can assert the page ran clean. Call before page.goto. */
export function watchErrors(page: Page) {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("response", (r) => {
    if (r.url().includes("/api/") && r.status() >= 500) errors.push(`HTTP ${r.status()} ${r.request().method()} ${new URL(r.url()).pathname}`);
  });
  return errors;
}

/** Opens a page and waits until the app has finished its first loading. */
export async function open(page: Page, url: string) {
  await page.goto(url);
  await page.waitForLoadState("networkidle").catch(() => {});
  await expect(page.locator("body")).not.toContainText("Application error");
}

/** Calls the CRM API the way the browser does (session cookie + CSRF header). Use for setup and for checking what the screen shows. */
export async function api(page: Page, method: "GET" | "POST" | "PATCH" | "PUT" | "DELETE", url: string, body?: unknown) {
  const cookies = await page.context().cookies();
  const csrf = cookies.find((c) => c.name === "crm_csrf")?.value ?? "";
  const res = await page.request.fetch(url, {
    method,
    headers: { "X-CSRF-Token": csrf, "Content-Type": "application/json" },
    data: body === undefined ? undefined : JSON.stringify(body),
  });
  let json: any = null;
  try { json = await res.json(); } catch { /* not JSON */ }
  return { status: res.status(), json, data: json?.data };
}

/** A name that is unique per run, so repeated runs against a kept database never clash. */
/** A phone number nobody has used yet: a phone number can belong to only one lead. */
export const uniquePhone = () => `9${Math.floor(Math.random() * 1e9).toString().padStart(9, "0")}`;
export const uniq = (prefix: string) => `${prefix}-${Date.now().toString(36)}${Math.floor(Math.random() * 1e3)}`;

/** Wait for the loading skeletons to go away. */
export async function settled(page: Page) {
  await page.waitForLoadState("networkidle").catch(() => {});
  await page.waitForTimeout(300);
}
