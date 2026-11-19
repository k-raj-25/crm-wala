"use client";
import * as React from "react";

/** The installable-app plumbing shared by every screen: the service worker (public worker at /sw.js), Android/desktop's
 *  "install" offer, and whether this window is already the installed app. One small store, read with usePwa(). */

type InstallEvent = Event & { prompt: () => Promise<void>; userChoice: Promise<{ outcome: "accepted" | "dismissed" }> };
export type Platform = "ios" | "android" | "desktop";
type State = { installEvent: InstallEvent | null; installed: boolean; standalone: boolean; updateReady: boolean; version: string | null };

const VERSION = process.env.NEXT_PUBLIC_APP_VERSION ?? null;
let state: State = { installEvent: null, installed: false, standalone: false, updateReady: false, version: VERSION };
const subs = new Set<() => void>();
const set = (p: Partial<State>) => { state = { ...state, ...p }; subs.forEach((f) => f()); };
const APPLIED_KEY = "crm-applied-version";
let pendingVersion: string | null = null;
const lsGet = (k: string) => { try { return localStorage.getItem(k); } catch { return null; } };
const lsSet = (k: string, v: string) => { try { localStorage.setItem(k, v); } catch { /* private mode */ } };
const SERVER: State = { installEvent: null, installed: false, standalone: false, updateReady: false, version: VERSION };

export function isStandalone() {
  if (typeof window === "undefined") return false;
  return matchMedia("(display-mode: standalone)").matches || matchMedia("(display-mode: minimal-ui)").matches || (navigator as Navigator & { standalone?: boolean }).standalone === true;
}
export function platform(): Platform {
  if (typeof navigator === "undefined") return "desktop";
  const ua = navigator.userAgent;
  // iPadOS reports itself as a Mac; touch gives it away
  if (/iPad|iPhone|iPod/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1)) return "ios";
  return /Android/.test(ua) ? "android" : "desktop";
}

let reg: ServiceWorkerRegistration | null = null;
let registering: Promise<ServiceWorkerRegistration | null> | null = null;
let reloading = false;
const DEV = process.env.NODE_ENV !== "production" && process.env.NEXT_PUBLIC_PWA_DEV !== "1";

if (typeof window !== "undefined") {
  state = { ...state, standalone: isStandalone() };
  // Chrome, Edge and Samsung Internet offer installing; keep the offer so our own button can show it later
  window.addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); set({ installEvent: e as InstallEvent }); });
  window.addEventListener("appinstalled", () => set({ installEvent: null, installed: true }));
  matchMedia("(display-mode: standalone)").addEventListener?.("change", () => set({ standalone: isStandalone() }));
}

/** Registers the worker once per page load. Only in built apps: in `next dev` code changes on every save, and a worker
 *  holding old copies would only get in the way. NEXT_PUBLIC_PWA_DEV=1 turns it on in dev for testing. */
export function registerServiceWorker() {
  if (typeof window === "undefined" || !("serviceWorker" in navigator) || registering) return;
  if (DEV) return;
  // a worker only runs on https (or localhost); an http IP would just throw
  if (!window.isSecureContext) return;
  registering = navigator.serviceWorker.register("/sw.js", { scope: "/", updateViaCache: "none" }).then((r) => {
    reg = r;
    const watch = (w: ServiceWorker | null) => w?.addEventListener("statechange", () => { if (w.state === "installed" && navigator.serviceWorker.controller) void markReady(); });
    // a new version that finished downloading earlier but wasn't applied yet
    if (r.waiting && navigator.serviceWorker.controller) void markReady();
    watch(r.installing);
    r.addEventListener("updatefound", () => watch(r.installing));
    // look for a new deploy when the app comes back to the front, and every 30 minutes while it's open
    const check = () => { if (document.visibilityState === "visible") r.update().catch(() => {}); };
    document.addEventListener("visibilitychange", check);
    setInterval(check, 30 * 60_000);
    return r;
  }).catch(() => null /* no worker: the site still works, just not offline */);
  navigator.serviceWorker.addEventListener("controllerchange", () => { if (reloading) window.location.reload(); });
}

/** Shows "update ready" only for a genuinely newer deploy: not when the server's version is the one this page already
 *  runs, and not for a version the person already refreshed to (so the banner can't come back right after Refresh). */
async function markReady() {
  try {
    const live = await serverVersion();
    if (live) {
      if (live === VERSION || live === lsGet(APPLIED_KEY)) return;
      pendingVersion = live;
    }
  } catch { /* can't tell: trust the worker */ }
  set({ updateReady: true });
}

/** Switches to the downloaded version and reloads once it has taken over. */
export function applyUpdate() {
  if (pendingVersion) lsSet(APPLIED_KEY, pendingVersion);
  const w = reg?.waiting;
  if (!w) { window.location.reload(); return; }
  reloading = true;
  w.postMessage({ type: "SKIP_WAITING" });
  setTimeout(() => window.location.reload(), 3000); // in case the switch-over message never arrives
}

/** The version the server is handing out right now, read from the worker file's first line (it is never cached).
 *  Throws when the server can't be reached. */
async function serverVersion(): Promise<string | null> {
  const res = await fetch("/sw.js", { cache: "no-store" });
  if (!res.ok) throw new Error(String(res.status));
  return (await res.text()).match(/service worker, version (\S+) \*\//)?.[1] ?? null;
}

/** Asks the server for a newer version now (Settings → Install the app → Check for updates).
 *  "ready": a newer version is waiting (Refresh applies it). "latest": nothing newer. "offline": the server couldn't be
 *  reached. "dev": a development copy (`next dev`), which reloads itself on every code change, so there's nothing to check.
 *  Works without the worker too (plain http, an older browser, or the worker still starting): then it compares the
 *  server's version with this page's, and Refresh simply reloads. */
export async function checkForUpdate(): Promise<"ready" | "latest" | "offline" | "dev"> {
  if (DEV) return "dev";
  if (typeof navigator !== "undefined" && navigator.onLine === false) return "offline";
  const r = reg ?? (registering ? await registering : null); // the page may have opened straight on Settings
  if (r) {
    try {
      await r.update();
      await new Promise((ok) => setTimeout(ok, 1500)); // give a found update a moment to download
      if (r.waiting || state.updateReady) { await markReady(); return state.updateReady ? "ready" : "latest"; }
      return "latest";
    } catch { /* the worker's own check failed: ask the server directly below, which tells offline from a newer version */ }
  }
  let live: string | null;
  try { live = await serverVersion(); } catch { return "offline"; }
  if (live && VERSION && live !== VERSION && live !== lsGet(APPLIED_KEY)) { pendingVersion = live; set({ updateReady: true }); return "ready"; }
  return "latest";
}

/** Shows the browser's own "Install CRM Wala?" box. Resolves true when they said yes. */
export async function promptInstall(): Promise<boolean> {
  const e = state.installEvent;
  if (!e) return false;
  await e.prompt();
  const { outcome } = await e.userChoice;
  set({ installEvent: null, installed: outcome === "accepted" });
  return outcome === "accepted";
}

/** Empties every copy the worker kept (it keeps only the app's code and icons, never data), leaving the offline page.
 *  Waits at most 1.5 s so signing out is never slowed down. */
export async function clearAppCaches() {
  if (typeof window === "undefined" || !("caches" in window)) return;
  const work = (async () => {
    for (const k of await caches.keys()) if (k.startsWith("crm-") && !k.startsWith("crm-shell-")) await caches.delete(k);
  })();
  await Promise.race([work.catch(() => {}), new Promise((r) => setTimeout(r, 1500))]);
}

export function usePwa() {
  const s = React.useSyncExternalStore((f) => { subs.add(f); return () => { subs.delete(f); }; }, () => state, () => SERVER);
  return { ...s, canInstall: !!s.installEvent };
}
