"use client";
/**
 * Where the floating AI assistant button sits. Press and hold it (about a third of a second) to pick it up, drag it anywhere,
 * and let go: it snaps to the nearer side (left or right) and stays at that height, between the top bar and the bottom bar
 * (the bottom of the screen on a computer). The spot is remembered per person on this device.
 *
 * It also keeps clear of anything marked `data-fab-avoid` (the team chat's message box), so it never covers a Send button:
 * when it would overlap, it rides just above that box instead.
 */
import * as React from "react";

export type FabSpot = { side: "left" | "right"; at: number }; // at: 0 = top of the free band, 1 = bottom
const DEFAULT: FabSpot = { side: "right", at: 1 };
const SIZE = 48;
const HOLD_MS = 350;
const MOVE_CANCEL = 10; // moving further than this before the hold ends counts as a scroll or a tap, not a pick-up

const keyFor = (user?: string | null) => `ai-fab:${user ?? "anon"}`;
function load(user?: string | null): FabSpot {
  try {
    const v = JSON.parse(localStorage.getItem(keyFor(user)) ?? "null") as FabSpot | null;
    if (v && (v.side === "left" || v.side === "right") && typeof v.at === "number") return { side: v.side, at: Math.min(1, Math.max(0, v.at)) };
  } catch { /* private window or blocked storage: use the default */ }
  return DEFAULT;
}
function save(user: string | null | undefined, v: FabSpot) { try { localStorage.setItem(keyFor(user), JSON.stringify(v)); } catch { /* not kept, still works */ } }

/** The band the button may sit in, in screen pixels (top edge of the button). */
function band() {
  const vh = window.visualViewport?.height ?? window.innerHeight;
  const desktop = window.matchMedia("(min-width: 768px)").matches;
  const top = (document.querySelector("[data-fab-top]")?.getBoundingClientRect().bottom ?? 72) + 12;
  const nav = desktop ? null : document.querySelector("[data-fab-bottom]")?.getBoundingClientRect();
  let bottom = (nav && nav.height ? nav.top : vh - (desktop ? 12 : 0)) - 12 - SIZE;
  const avoid = document.querySelector("[data-fab-avoid]")?.getBoundingClientRect();
  return { top: Math.max(8, top), bottom: Math.max(top, bottom), avoid: avoid && avoid.height ? avoid : null, gap: desktop ? 24 : 16, desktop };
}

export function useFabPosition(user: string | null | undefined, path: string, onTap: () => void) {
  const [spot, setSpot] = React.useState<FabSpot>(DEFAULT);
  const [, force] = React.useReducer((n: number) => n + 1, 0);
  const [drag, setDrag] = React.useState<{ x: number; y: number } | null>(null);
  const hold = React.useRef<{ timer: number; x: number; y: number; id: number; picked: boolean; moved: boolean } | null>(null);
  const tap = React.useRef(onTap); tap.current = onTap;

  React.useEffect(() => { setSpot(load(user)); }, [user]);
  // keep the spot right when the screen changes size, the keyboard opens, or a page with a message box appears
  React.useEffect(() => {
    const f = () => force();
    window.addEventListener("resize", f); window.visualViewport?.addEventListener("resize", f);
    const t = window.setInterval(f, 1500);
    const late = window.setTimeout(f, 400);
    return () => { window.removeEventListener("resize", f); window.visualViewport?.removeEventListener("resize", f); window.clearInterval(t); window.clearTimeout(late); };
  }, [path]);

  let style: React.CSSProperties;
  if (drag) {
    style = { left: drag.x - SIZE / 2, top: drag.y - SIZE / 2, transition: "none" };
  } else if (typeof window === "undefined") {
    style = { right: 16, bottom: 96 };
  } else {
    const b = band();
    let top = b.top + (b.bottom - b.top) * spot.at;
    // ride above the message box rather than cover its buttons
    if (b.avoid) {
      const left = spot.side === "left" ? b.gap : window.innerWidth - b.gap - SIZE;
      const overlapsX = left < b.avoid.right && left + SIZE > b.avoid.left;
      if (overlapsX && top + SIZE > b.avoid.top - 8 && top < b.avoid.bottom) top = Math.max(b.top, b.avoid.top - 8 - SIZE);
    }
    style = { top, [spot.side]: b.gap };
  }

  const end = (e: React.PointerEvent<HTMLButtonElement>) => {
    const h = hold.current; hold.current = null;
    if (!h) return;
    window.clearTimeout(h.timer);
    try { e.currentTarget.releasePointerCapture(h.id); } catch { /* already released */ }
    if (h.picked) {
      const b = band();
      const side: FabSpot["side"] = e.clientX < window.innerWidth / 2 ? "left" : "right";
      const y = Math.min(b.bottom, Math.max(b.top, e.clientY - SIZE / 2));
      const next = { side, at: b.bottom > b.top ? (y - b.top) / (b.bottom - b.top) : 1 };
      setSpot(next); save(user, next); setDrag(null);
    } else if (!h.moved && e.type === "pointerup") {
      tap.current();
    }
  };

  const handlers = {
    onPointerDown: (e: React.PointerEvent<HTMLButtonElement>) => {
      if (e.button !== 0) return;
      const id = e.pointerId; const x = e.clientX, y = e.clientY;
      const timer = window.setTimeout(() => {
        if (!hold.current) return;
        hold.current.picked = true;
        try { navigator.vibrate?.(12); } catch { /* not on this device */ }
        setDrag({ x: hold.current.x, y: hold.current.y });
      }, HOLD_MS);
      hold.current = { timer, x, y, id, picked: false, moved: false };
      try { e.currentTarget.setPointerCapture(id); } catch { /* fine without it */ }
    },
    onPointerMove: (e: React.PointerEvent<HTMLButtonElement>) => {
      const h = hold.current; if (!h) return;
      if (h.picked) { e.preventDefault(); setDrag({ x: e.clientX, y: e.clientY }); return; }
      if (Math.hypot(e.clientX - h.x, e.clientY - h.y) > MOVE_CANCEL) { h.moved = true; window.clearTimeout(h.timer); }
    },
    onPointerUp: end,
    onPointerCancel: end,
    // the tap is handled on pointer up, so a drag never also opens the assistant; Enter and Space still work
    onClick: (e: React.MouseEvent) => { if (e.detail !== 0) e.preventDefault(); else tap.current(); },
    onContextMenu: (e: React.MouseEvent) => e.preventDefault(), // a long press on a phone would otherwise open the browser menu
  };
  return { style, side: drag ? (drag.x < (typeof window === "undefined" ? 0 : window.innerWidth / 2) ? "left" : "right") : spot.side, dragging: !!drag, handlers };
}
