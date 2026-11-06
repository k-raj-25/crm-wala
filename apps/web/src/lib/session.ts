"use client";
import { api } from "./api";
import { clearAppCaches } from "./pwa";

/** What this browser remembers about the signed-in person's work (not their look or language). Cleared at sign-out so the
 *  next person on a shared phone starts clean. */
const WORK_KEYS = ["crm-compare", "crm-compare-societies", "pipeline-id"];

export async function clearDeviceData() {
  try { WORK_KEYS.forEach((k) => localStorage.removeItem(k)); sessionStorage.clear(); } catch { /* private mode */ }
  await clearAppCaches();
}

/** Signs out and lands on the sign-in page. Everything the app held in memory goes with the full page load. */
export async function signOut(to = "/login") {
  try { await api.post("/api/v1/auth/logout"); } catch { /* signed out on this device either way */ }
  await clearDeviceData();
  window.location.href = to;
}
