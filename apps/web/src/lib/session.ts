"use client";
import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { api } from "./api";
import { homeFor } from "./home";
import { keys } from "./queries";
import { clearAppCaches } from "./pwa";
import { disablePush } from "./push";
import type { Me } from "./types";

/** What this browser remembers about the signed-in person's work (not their look or language). Cleared at sign-out so the
 *  next person on a shared phone starts clean. */
const WORK_KEYS = ["crm-compare", "crm-compare-societies", "pipeline-id", "crm-dialled"];

export async function clearDeviceData() {
  try { WORK_KEYS.forEach((k) => localStorage.removeItem(k)); sessionStorage.clear(); } catch { /* private mode */ }
  await clearAppCaches();
}

/** Signs out and lands on the sign-in page. Everything the app held in memory goes with the full page load.
 *  `?signed_out=1` tells the sign-in page not to bounce back to the dashboard, even if the sign-out call didn't reach the server. */
export async function signOut(to = "/login?signed_out=1") {
  await disablePush(); // before the sign-out call, while the server still knows who this is
  try { await api.post("/api/v1/auth/logout"); } catch { /* signed out on this device either way */ }
  await clearDeviceData();
  window.location.href = to;
}

/** Sign in, Sign up and Forgot password: someone who is already signed in goes to their dashboard instead.
 *  The server (src/proxy.ts) catches most cases before the form shows; this covers the one it can't see, when the
 *  15-minute access cookie has lapsed but the sign-in itself is still good (the API client refreshes it here).
 *  A signed-out browser keeps only a leftover crm_csrf cookie or nothing, so the check fails quietly and the form stays. */
export function useRedirectIfSignedIn() {
  const router = useRouter();
  const qc = useQueryClient();
  useEffect(() => {
    const sp = new URLSearchParams(window.location.search);
    if (sp.has("signed_out") || !document.cookie.split("; ").some((c) => c.startsWith("crm_csrf="))) return;
    let live = true;
    api.get<Me>("/api/v1/auth/me").then((me) => {
      if (!live || !me?.user) return;
      qc.setQueryData(keys.me, me);
      router.replace(homeFor(me, window.location.pathname === "/login" ? sp.get("next") : null));
    }).catch(() => { /* not signed in: show the form */ });
    return () => { live = false; };
  }, [router, qc]);
}
