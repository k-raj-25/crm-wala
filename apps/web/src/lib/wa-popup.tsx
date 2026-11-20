"use client";
import { usePathname, useRouter } from "next/navigation";
import * as React from "react";
import type { WaChatRef } from "./wa-chat";

/** The floating Chats window. It has two sides, opened by their own round buttons: Team (colleague chats, with a list of all of them) and
    WhatsApp (customer chats). Below, the WhatsApp side: which chats are open in it, which one is showing, whether it is folded away, and how many
    new messages each chat has had while you weren't looking. It lives above every page, so chats stay open as you move
    around the CRM, and it is kept in this tab's session storage so a refresh doesn't close them. */
export type PopupChat = WaChatRef & { name: string; unread: number };
/** A team chat open as a tab: its conversation id and the title last seen (so the tab has a name before the list loads). */
export type TeamTab = { id: string; title: string };
export type PopupMode = "team" | "wa";
type State = {
  chats: PopupChat[]; active: string | null; minimized: boolean;
  /** Which side is showing. */
  mode: PopupMode;
  teams: TeamTab[];
  /** The team chat showing, or null for the list of all team chats. */
  teamActive: string | null;
  /** The window was opened on the team list with no chat yet. */
  home: boolean;
};
type OpenArg = WaChatRef & { name?: string };

export const popupKey = (c: WaChatRef) => `${c.entity}:${c.id}`;
const STORE = "crm-wa-popup";
/** More chats than this and the oldest one that isn't showing is closed. Every open chat keeps a draft and a scroll position. */
export const MAX_POPUP_CHATS = 6;
export const MAX_TEAM_TABS = 6;
const EMPTY: State = { chats: [], active: null, minimized: false, mode: "team", teams: [], teamActive: null, home: false };
/** Is the window on screen at all (expanded or folded into the pill)? */
export const windowOpen = (s: State) => s.chats.length > 0 || s.teams.length > 0 || s.home;

type Api = {
  state: State;
  open: (c: OpenArg) => void;
  select: (key: string) => void;
  close: (key: string) => void;
  closeAll: () => void;
  setMinimized: (b: boolean) => void;
  setMode: (m: PopupMode) => void;
  /** Open the Team side: on a colleague chat when given, else on the list of chats. */
  openTeam: (t?: { id: string; title?: string }) => void;
  selectTeam: (id: string | null) => void;
  closeTeam: (id: string) => void;
  /** Close the whole window (every chat on both sides). */
  closeWindow: () => void;
  /** The team chat that is on screen right now (so its messages need no toast), or null. */
  visibleTeamChat: () => string | null;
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
    const teams = (d?.teams ?? []).filter((t) => typeof t?.id === "string" && t.id).slice(0, MAX_TEAM_TABS).map((t) => ({ id: t.id, title: typeof t.title === "string" ? t.title : "" }));
    const teamActive = teams.some((t) => t.id === d?.teamActive) ? d!.teamActive : null;
    const home = !!d?.home && !chats.length && !teams.length;
    const mode: PopupMode = d?.mode === "wa" && chats.length ? "wa" : d?.mode === "team" && (teams.length || home) ? "team" : chats.length && !teams.length && !home ? "wa" : "team";
    return { chats, active, minimized: !!d?.minimized && (chats.length > 0 || teams.length > 0 || home), mode, teams, teamActive, home };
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
    return { ...s, chats, active: k, minimized: false, mode: "wa" };
  }), [update]);
  const select = React.useCallback((k: string) => update((s) => ({ ...s, chats: s.chats.map((c) => (popupKey(c) === k ? { ...c, unread: 0 } : c)), active: k, minimized: false, mode: "wa" })), [update]);
  const close = React.useCallback((k: string) => update((s) => {
    const i = s.chats.findIndex((c) => popupKey(c) === k); if (i < 0) return s;
    const chats = s.chats.filter((_, j) => j !== i);
    // the last WhatsApp chat closing leaves the Team side (or the whole window when nothing else is open)
    if (!chats.length) { const left = s.teams.length > 0 || s.home; return left ? { ...s, chats, active: null, mode: "team" } : EMPTY; }
    return { ...s, chats, active: s.active === k ? popupKey(chats[Math.min(i, chats.length - 1)]) : s.active };
  }), [update]);
  const closeAll = React.useCallback(() => update(() => EMPTY), [update]);
  const setMode = React.useCallback((m: PopupMode) => update((s) => (s.mode === m ? s : { ...s, mode: m })), [update]);
  const openTeam = React.useCallback((t?: { id: string; title?: string }) => update((s) => {
    if (!t) return { ...s, mode: "team", minimized: false, home: s.teams.length ? s.home : true, teamActive: null };
    let teams = s.teams.some((x) => x.id === t.id) ? s.teams.map((x) => (x.id === t.id ? { ...x, title: t.title || x.title } : x)) : [...s.teams, { id: t.id, title: t.title ?? "" }];
    if (teams.length > MAX_TEAM_TABS) { const i = teams.findIndex((x) => x.id !== t.id && x.id !== s.teamActive); teams = teams.filter((_, j) => j !== i); }
    return { ...s, teams, teamActive: t.id, mode: "team", minimized: false, home: false };
  }), [update]);
  const selectTeam = React.useCallback((id: string | null) => update((s) => ({ ...s, teamActive: id, mode: "team", minimized: false })), [update]);
  const closeTeam = React.useCallback((id: string) => update((s) => {
    const i = s.teams.findIndex((x) => x.id === id); if (i < 0) return s;
    const teams = s.teams.filter((_, j) => j !== i);
    const teamActive = s.teamActive === id ? null : s.teamActive;
    // the list stays up after the last team tab closes, unless WhatsApp chats are open (then the window carries on with those)
    return { ...s, teams, teamActive, home: !teams.length && !s.chats.length ? false : s.home, mode: !teams.length && s.chats.length ? "wa" : s.mode };
  }), [update]);
  const closeWindow = closeAll;
  const visibleTeamChat = React.useCallback(() => {
    const s = ref.current;
    return windowOpen(s) && !s.minimized && s.mode === "team" && document.visibilityState === "visible" ? s.teamActive : null;
  }, []);
  const setMinimized = React.useCallback((b: boolean) => update((s) => ({ ...s, minimized: b })), [update]);
  const noteIncoming = React.useCallback((c: WaChatRef) => {
    const s = ref.current; const k = popupKey(c);
    if (!s.chats.some((x) => popupKey(x) === k)) return false;
    const viewing = !s.minimized && s.mode === "wa" && s.active === k && document.visibilityState === "visible";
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
    try { if (windowOpen(state)) sessionStorage.setItem(STORE, JSON.stringify(state)); else sessionStorage.removeItem(STORE); } catch { /* storage full or blocked: chats just don't survive a refresh */ }
  }, [state, ready]);

  // Looking at the chat that is showing reads it.
  React.useEffect(() => {
    const clear = () => { const s = ref.current; if (s.minimized || s.mode !== "wa" || document.visibilityState !== "visible" || !s.chats.some((c) => popupKey(c) === s.active && c.unread)) return; update((t) => ({ ...t, chats: t.chats.map((c) => (popupKey(c) === t.active ? { ...c, unread: 0 } : c)) })); };
    clear(); document.addEventListener("visibilitychange", clear); return () => document.removeEventListener("visibilitychange", clear);
  }, [state, update]);

  const value = React.useMemo<Api>(() => ({ state, open, select, close, closeAll, setMinimized, noteIncoming, setMode, openTeam, selectTeam, closeTeam, closeWindow, visibleTeamChat }), [state, open, select, close, closeAll, setMinimized, noteIncoming, setMode, openTeam, selectTeam, closeTeam, closeWindow, visibleTeamChat]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

/** Open a colleague chat from anywhere: in the floating window over the current page, except on the Chats page itself (and on
    a phone's chat pages), where the page already is the chat and just moves to it. Without the window (outside the app shell) it goes to the page. */
export function useOpenTeamChat() {
  const pop = useWaPopup(); const router = useRouter(); const pathname = usePathname();
  const onPage = pathname.startsWith("/app/chat");
  return React.useCallback((id: string | null, title?: string) => {
    if (!pop || onPage) { router.push(id ? `/app/chat/${id}` : "/app/chat"); return; }
    if (id) pop.openTeam({ id, title }); else pop.openTeam();
  }, [pop, router, onPage]);
}
