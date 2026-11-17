"use client";
/* Alerts on this phone or computer, even with the CRM closed (web push). The service worker (/sw.js) receives them.
   Works where the worker runs: the built app on https (not `next dev` or plain http), and on iPhone only once the CRM is
   added to the Home Screen. Without it, new alerts still pop up inside the CRM (components/shell/alert-toasts.tsx). */
import { api } from "./api";

export type PushState = "unsupported" | "needs-install" | "blocked" | "off" | "on";

function supported() {
  return typeof window !== "undefined" && window.isSecureContext && "serviceWorker" in navigator && "PushManager" in window && typeof Notification !== "undefined";
}
function isIos() {
  return /iPad|iPhone|iPod/.test(navigator.userAgent) || (/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1);
}

/** The worker's registration, or null if it isn't running (development copy, plain http, still starting after 5 s). */
async function registration(): Promise<ServiceWorkerRegistration | null> {
  if (!supported()) return null;
  const now = await navigator.serviceWorker.getRegistration("/");
  if (now?.active) return now;
  return Promise.race([navigator.serviceWorker.ready, new Promise<null>((r) => setTimeout(() => r(null), 5000))]);
}

function keyBytes(b64url: string) {
  const s = atob(b64url.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (b64url.length % 4)) % 4));
  return Uint8Array.from(s, (c) => c.charCodeAt(0));
}

/** True while this device is subscribed; the page then leaves background notifications to the worker. */
export let pushActive = false;

export async function pushState(): Promise<PushState> {
  if (!supported()) return typeof window !== "undefined" && isIos() && "serviceWorker" in navigator ? "needs-install" : "unsupported";
  if (Notification.permission === "denied") return "blocked";
  const reg = await registration();
  if (!reg) return "unsupported";
  const sub = await reg.pushManager.getSubscription();
  pushActive = !!sub && Notification.permission === "granted";
  return pushActive ? "on" : "off";
}

async function send(sub: PushSubscription) {
  const j = sub.toJSON();
  await api.post("/api/v1/push/subscribe", { endpoint: j.endpoint, keys: j.keys });
  pushActive = true;
}

/** Asks for permission (must follow a tap) and subscribes this device. */
export async function enablePush(): Promise<PushState> {
  if (!supported()) return pushState();
  const perm = await Notification.requestPermission();
  if (perm !== "granted") return perm === "denied" ? "blocked" : "off";
  const reg = await registration();
  if (!reg) return "unsupported";
  const { public_key } = await api.get<{ public_key: string }>("/api/v1/push/config");
  let sub = await reg.pushManager.getSubscription();
  // a subscription made with another server key can't receive our pushes
  if (sub && sub.options.applicationServerKey) {
    const had = new Uint8Array(sub.options.applicationServerKey);
    const want = keyBytes(public_key);
    if (had.length !== want.length || had.some((b, i) => b !== want[i])) { await sub.unsubscribe(); sub = null; }
  }
  sub ??= await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(public_key) });
  await send(sub);
  return "on";
}

/** On each visit: if this device already allowed alerts, tell the server again (it may be a new person signed in on it,
    or the browser may have renewed the subscription). Never asks for permission. */
export async function syncPush() {
  try {
    if (!supported() || Notification.permission !== "granted") return;
    const reg = await registration();
    const sub = await reg?.pushManager.getSubscription();
    if (sub) await send(sub); else await enablePush();
  } catch { /* the in-app pop-ups still work */ }
}

/** Sign-out: this device stops getting the person's alerts. */
export async function disablePush() {
  try {
    if (!supported()) return;
    const reg = await navigator.serviceWorker.getRegistration("/");
    const sub = await reg?.pushManager.getSubscription();
    if (!sub) return;
    await api.post("/api/v1/push/unsubscribe", { endpoint: sub.endpoint }).catch(() => {});
    await sub.unsubscribe();
    pushActive = false;
  } catch { /* signed out either way */ }
}
