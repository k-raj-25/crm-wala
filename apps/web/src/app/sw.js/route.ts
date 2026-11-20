// The service worker that makes the installed app open fast and show a friendly page when there's no internet.
// It is built once per deploy with that deploy's version stamped in, so phones notice a new version the next time they
// check and the app offers "Refresh" (components/pwa/pwa.tsx).
//
// What it keeps on the phone: only the app's own code, styles, fonts and icons (the same for every user), plus the
// offline page. It never stores pages, API answers, uploads, photos or anything about a lead or client: /api/* and
// every page load go straight to the network. Signing out empties the code cache too (lib/session.ts).
export const dynamic = "force-static";

const VERSION = process.env.NEXT_PUBLIC_APP_VERSION ?? "dev";

/** Most files the code cache keeps; old ones go first. A full build is ~150 files, so this holds one version plus the
    language files with room to spare, and a phone never stores more than a few MB. */
const MAX_STATIC = 400;

const worker = `/* CRM Wala service worker, version ${VERSION} */
"use strict";
const VERSION = ${JSON.stringify(VERSION)};
const SHELL = "crm-shell-" + VERSION;   // offline page + icons, fetched when this version installs
const STATIC = "crm-static-" + VERSION; // the app's code and styles, kept as they are first used
const MAX_STATIC = ${MAX_STATIC};
const SHELL_URLS = ["/offline.html", "/icons/icon-192.png", "/icons/maskable-192.png", "/manifest.webmanifest"];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(SHELL).then((c) => c.addAll(SHELL_URLS.map((u) => new Request(u, { cache: "reload" })))));
  // No skipWaiting here: a new version waits until the person taps "Refresh", so a form they're filling in is never
  // reloaded under them. The very first install takes over straight away anyway (there's nothing to wait for).
});

self.addEventListener("activate", (event) => {
  event.waitUntil((async () => {
    for (const k of await caches.keys()) if (k.startsWith("crm-") && k !== SHELL && k !== STATIC) await caches.delete(k);
    if (self.registration.navigationPreload) await self.registration.navigationPreload.enable();
    await self.clients.claim();
  })());
});

self.addEventListener("message", (event) => {
  if (event.data && event.data.type === "SKIP_WAITING") self.skipWaiting();
});

async function trim(cache) {
  const keys = await cache.keys();
  for (let i = 0; i < keys.length - MAX_STATIC; i++) await cache.delete(keys[i]);
}

/** Built files have the version in their name and never change, so a kept copy is always right. */
async function fromCacheFirst(request) {
  const cache = await caches.open(STATIC);
  const hit = await cache.match(request);
  if (hit) return hit;
  const res = await fetch(request);
  if (res.ok && res.type === "basic") { cache.put(request, res.clone()).then(() => trim(cache)); }
  return res;
}

/** Pages always come fresh from the server (they're never stored); with no internet, the offline page shows instead. */
async function page(event) {
  try {
    const pre = await event.preloadResponse;
    if (pre) return pre;
    return await fetch(event.request);
  } catch (e) {
    return (await caches.match("/offline.html", { cacheName: SHELL })) || Response.error();
  }
}

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  const p = url.pathname;
  // data, sign-in and uploads: never touched, never stored
  if (p.startsWith("/api/") || p.startsWith("/admin-api/")) return;
  if (req.mode === "navigate") { event.respondWith(page(event)); return; }
  if (p.startsWith("/_next/static/")) { event.respondWith(fromCacheFirst(req)); return; }
  if (SHELL_URLS.includes(p)) { event.respondWith(caches.match(req, { cacheName: SHELL }).then((r) => r || fetch(req))); return; }
  // everything else (page data for in-app moves, images, the society page) goes to the network as normal
});

// ---- alerts (web push) ----
// The server sends each new alert here the moment it's saved. If the CRM is open and in front, the page shows it as a
// toast at the bottom right; otherwise it becomes a phone or computer notification. Tapping it opens the right screen.
self.addEventListener("push", (event) => {
  let n = {};
  try { n = event.data ? event.data.json() : {}; } catch (e) { n = { title: event.data ? event.data.text() : "" }; }
  event.waitUntil((async () => {
    const wins = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    wins.forEach((c) => c.postMessage({ type: "crm-alert", alert: n }));
    if (wins.some((c) => c.visibilityState === "visible")) return;
    await self.registration.showNotification((n.type === "whatsapp_reply" ? String(n.title || "").replace(/^WhatsApp reply: /, "") : n.title) || "CRM Wala", {
      // team chat sends one tag per chat (or call), so a busy chat shows one notification that updates instead of a pile
      body: n.body || "", tag: n.tag || (n.id ? "crm-" + n.id : undefined), renotify: !!n.tag, requireInteraction: n.type === "team_call" || n.type === "cabin", icon: n.type === "whatsapp_reply" ? "/icons/whatsapp-192.png" : "/icons/icon-192.png", badge: "/icons/maskable-192.png",
      data: { link: n.link || "/app/notifications", id: n.id || null },
    });
  })());
});

// A new WhatsApp message points at "/app/leads/<id>?tab=whatsapp". With the CRM already open the page puts that chat in its
// floating WhatsApp window; with it closed we open the app with the same ask (the page reads ?waChat= and opens the window).
function waChatUrl(link) {
  try {
    const u = new URL(link, self.location.origin);
    const p = u.pathname.split("/").filter(Boolean);
    if (p.length !== 3 || p[0] !== "app" || (p[1] !== "leads" && p[1] !== "contacts") || u.searchParams.get("tab") !== "whatsapp") return null;
    return "/app?waChat=" + (p[1] === "leads" ? "lead" : "contact") + ":" + encodeURIComponent(p[2]);
  } catch (e) { return null; }
}

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const data = event.notification.data || {};
  const link = data.link || "/app/notifications";
  event.waitUntil((async () => {
    const wins = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    const win = wins.find((c) => new URL(c.url).origin === self.location.origin);
    if (win) {
      await win.focus();
      win.postMessage({ type: "crm-open", link: link, id: data.id || null });
      return;
    }
    await self.clients.openWindow(waChatUrl(link) || link);
  })());
});
`;

export function GET() {
  return new Response(worker, {
    headers: {
      "Content-Type": "text/javascript; charset=utf-8",
      // phones must always ask for the newest worker, or a deploy would take a day to reach them
      "Cache-Control": "no-cache, no-store, must-revalidate",
      "Service-Worker-Allowed": "/",
    },
  });
}
