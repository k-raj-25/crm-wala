"use client";
import * as React from "react";
import type { WaChatRef } from "./wa-chat";

/** The floating WhatsApp window: which chats are open in it, which one is showing, whether it is folded away, and how many
    new messages each chat has had while you weren't looking. It lives above every page, so chats stay open as you move
    around the CRM, and it is kept in this tab's session storage so a refresh doesn't close them. */
export type PopupChat = WaChatRef & { name: string; unread: number };
type State = { chats: PopupChat[]; active: string | null; minimized: boolean };
type OpenArg = WaChatRef & { name?: string };

export const popupKey = (c: WaChatRef) => `${c.entity}:${c.id}`;
const STORE = "crm-wa-popup";
/** More chats than this and the oldest one that isn't showing is closed. Every open chat keeps a draft and a scroll position. */
export const MAX_POPUP_CHATS = 6;
const EMPTY: State = { chats: [], active: null, minimized: false };

type Api = {
  state: State;
  open: (c: OpenArg) => void;
  select: (key: string) => void;
  close: (key: string) => void;
  closeAll: () => void;
  setMinimized: (b: boolean) => void;
  /** A new WhatsApp message arrived for this chat. Returns true when you are looking at it right now (no alert needed). */
  noteIncoming: (c: WaChatRef) => boolean;
};
const Ctx = React.createContext<Api | null>(null);
/** Null outside the app shell, so a WhatsApp chat shown anywhere else simply has no pop-out button. */
export const useWaPopup = () => React.useContext(Ctx);

const parse = (raw: string | null): State => {
  try {
    const d = JSON.parse(raw ?? "null") as State | null;
    const chats = (d?.chats ?? []).filter((c) => (c.entity === "lead" || c.entity === "contact") && typeof c.id === "string").slice(0, MAX_POPUP_CHATS).map((c) => ({ entity: c.entity, id: c.id, name: typeof c.name === "string" ? c.name : "", unread: Number(c.unread) > 0 ? Number(c.unread) : 0 }));
    const active = chats.some((c) => popupKey(c) === d?.active) ? d!.active : chats[0] ? popupKey(chats[0]) : null;
    return { chats, active, minimized: !!d?.minimized && chats.length > 0 };
  } catch { return EMPTY; }
};

export function WaPopupProvider({ children }: { children: React.ReactNode }) {
  const [state, setState] = React.useState<State>(EMPTY);
  const ref = React.useRef(state);
  const [ready, setReady] = React.useState(false);
  const update = React.useCallback((fn: (s: State) => State) => { const next = fn(ref.current); ref.current = next; setState(next); }, []);

  const open = React.useCallback((t: OpenArg) => update((s) => {
    const k = popupKey(t);
    let chats = s.chats.some((c) => popupKey(c) === k)
      ? s.chats.map((c) => (popupKey(c) === k ? { ...c, name: t.name || c.name, unread: 0 } : c))
      : [...s.chats, { entity: t.entity, id: t.id, name: t.name ?? "", unread: 0 }];
    if (chats.length > MAX_POPUP_CHATS) {
      const i = chats.findIndex((c) => popupKey(c) !== k && popupKey(c) !== s.active);
      chats = chats.filter((_, j) => j !== i);
    }
    return { chats, active: k, minimized: false };
  }), [update]);
  const select = React.useCallback((k: string) => update((s) => ({ chats: s.chats.map((c) => (popupKey(c) === k ? { ...c, unread: 0 } : c)), active: k, minimized: false })), [update]);
  const close = React.useCallback((k: string) => update((s) => {
    const i = s.chats.findIndex((c) => popupKey(c) === k); if (i < 0) return s;
    const chats = s.chats.filter((_, j) => j !== i);
    if (!chats.length) return EMPTY;
    return { chats, active: s.active === k ? popupKey(chats[Math.min(i, chats.length - 1)]) : s.active, minimized: s.minimized };
  }), [update]);
  const closeAll = React.useCallback(() => update(() => EMPTY), [update]);
  const setMinimized = React.useCallback((b: boolean) => update((s) => ({ ...s, minimized: b })), [update]);
  const noteIncoming = React.useCallback((c: WaChatRef) => {
    const s = ref.current; const k = popupKey(c);
    if (!s.chats.some((x) => popupKey(x) === k)) return false;
    const viewing = !s.minimized && s.active === k && document.visibilityState === "visible";
    if (!viewing) update((t) => ({ ...t, chats: t.chats.map((x) => (popupKey(x) === k ? { ...x, unread: x.unread + 1 } : x)) }));
    return viewing;
  }, [update]);

  // Restore after a refresh, and open the chat a closed-app push notification asked for (/app?waChat=lead:<id>).
  const started = React.useRef(false);
  React.useEffect(() => {
    if (started.current) return; started.current = true; // once, even where React runs effects twice
    let s = EMPTY;
    try { s = parse(sessionStorage.getItem(STORE)); } catch { /* private mode: starts empty */ }
    ref.current = s; setState(s);
    try {
      const u = new URL(window.location.href); const w = u.searchParams.get("waChat");
      if (w) {
        u.searchParams.delete("waChat"); window.history.replaceState(window.history.state, "", u.pathname + u.search + u.hash);
        const [entity, id] = w.split(":");
        if ((entity === "lead" || entity === "contact") && id) open({ entity, id });
      }
    } catch { /* ignore a malformed link */ }
    setReady(true);
  }, [open]);
  React.useEffect(() => {
    if (!ready) return;
    try { if (state.chats.length) sessionStorage.setItem(STORE, JSON.stringify(state)); else sessionStorage.removeItem(STORE); } catch { /* storage full or blocked: chats just don't survive a refresh */ }
  }, [state, ready]);

  // Looking at the chat that is showing reads it.
  React.useEffect(() => {
    const clear = () => { const s = ref.current; if (s.minimized || document.visibilityState !== "visible" || !s.chats.some((c) => popupKey(c) === s.active && c.unread)) return; update((t) => ({ ...t, chats: t.chats.map((c) => (popupKey(c) === t.active ? { ...c, unread: 0 } : c)) })); };
    clear(); document.addEventListener("visibilitychange", clear); return () => document.removeEventListener("visibilitychange", clear);
  }, [state, update]);

  const value = React.useMemo<Api>(() => ({ state, open, select, close, closeAll, setMinimized, noteIncoming }), [state, open, select, close, closeAll, setMinimized, noteIncoming]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
