"use client";
import * as React from "react";

/** With a mouse or pen, moving a pressed item this far picks it up (less is still a click). */
const DRAG_START = 5;
/** On a touch screen a short press picks the item up, so a quick swipe still scrolls the row. */
export const TOUCH_HOLD_MS = 250;
/** Moving more than this before that short press ends counts as a swipe (scroll), not a pick-up. */
const MOVE_TOLERANCE = 8;
/** Near the row's edges the row scrolls by itself while dragging, faster the closer you are. */
const EDGE = 48;
const MAX_SCROLL = 14;
const SLIDE = "transform 240ms cubic-bezier(0.2, 0.8, 0.2, 1)";

type Drag = {
  id: string; pointerId: number; el: HTMLElement; touch: boolean; x: number; y: number; timer: number | null; lifted: boolean;
  startOrder: string[]; grab: number; clientX: number; raf: number | null;
};

/**
 * Drag an item left or right to a new place: with a mouse or pen just press and drag; on a touch screen press for a
 * moment (a quarter second) and drag, so a quick swipe still scrolls the row. The lifted item follows the pointer exactly, the others slide out of its way, and on letting go it glides
 * into its slot. A click or quick tap still opens the item. Items are found inside `rowRef` by their `data-reorder-id`; anything marked `data-no-drag` (like the × button)
 * never starts a hold. The row element must be `position: relative`.
 */
export function useHoldToReorder(ids: string[], onDrop: (ids: string[]) => void) {
  const rowRef = React.useRef<HTMLDivElement | null>(null);
  const [order, setOrder] = React.useState<string[] | null>(null); // only set while an item is lifted
  const [lifted, setLifted] = React.useState<string | null>(null);
  const [holding, setHolding] = React.useState<string | null>(null);
  const [flipTick, setFlipTick] = React.useState(0);
  const drag = React.useRef<Drag | null>(null);
  const before = React.useRef<Map<string, number> | null>(null);
  const orderRef = React.useRef<string[]>(ids);
  const onDropRef = React.useRef(onDrop);
  onDropRef.current = onDrop;
  React.useEffect(() => { if (!drag.current) orderRef.current = ids; }, [ids]);

  const items = () => [...(rowRef.current?.querySelectorAll<HTMLElement>("[data-reorder-id]") ?? [])];
  const item = (id: string) => rowRef.current?.querySelector<HTMLElement>(`[data-reorder-id="${CSS.escape(id)}"]`) ?? null;

  /** Remember where every item is on screen right now, so after the next re-order they can glide from there. */
  const snapshot = React.useCallback(() => {
    before.current = new Map(items().map((el) => [el.dataset.reorderId!, el.getBoundingClientRect().left]));
    setFlipTick((t) => t + 1);
  }, []);

  /** Put the lifted item exactly under the pointer (in the row's scroll coordinates, so scrolling keeps it in place). */
  const follow = React.useCallback(() => {
    const d = drag.current, row = rowRef.current; if (!d?.lifted || !row) return;
    const el = item(d.id); if (!el) return;
    const x = d.clientX - row.getBoundingClientRect().left + row.scrollLeft;
    el.style.transition = "none";
    el.style.transform = `translate3d(${x - d.grab - el.offsetLeft}px, 0, 0)`;
  }, []);

  // Other items slide from where they were to where they now belong (and a dropped item glides into its slot).
  React.useLayoutEffect(() => {
    const prev = before.current; before.current = null; if (!prev) return;
    const draggingId = drag.current?.lifted ? drag.current.id : null;
    for (const el of items()) {
      const id = el.dataset.reorderId!; if (id === draggingId) continue;
      const from = prev.get(id); if (from === undefined) continue;
      el.style.transition = "none"; el.style.transform = "";
      const delta = from - el.getBoundingClientRect().left;
      if (Math.abs(delta) < 0.5) continue;
      el.style.transform = `translate3d(${delta}px, 0, 0)`;
      void el.offsetWidth; // start the slide from the old place
      el.style.transition = SLIDE; el.style.transform = "";
    }
    follow();
  }, [flipTick, follow]);

  /** Every frame while lifted: scroll near the edges, swap places when the item's middle passes a neighbour's, follow. */
  const tick = React.useCallback(() => {
    const d = drag.current, row = rowRef.current; if (!d?.lifted || !row) return;
    const box = row.getBoundingClientRect();
    const edge = d.clientX < box.left + EDGE ? -(box.left + EDGE - d.clientX) : d.clientX > box.right - EDGE ? d.clientX - (box.right - EDGE) : 0;
    if (edge) row.scrollLeft += Math.max(-MAX_SCROLL, Math.min(MAX_SCROLL, edge / 3));
    const el = item(d.id);
    if (el) {
      const centre = d.clientX - box.left + row.scrollLeft - d.grab + el.offsetWidth / 2;
      const mid = (id: string) => { const n = item(id); return n ? n.offsetLeft + n.offsetWidth / 2 : NaN; };
      const cur = orderRef.current, i = cur.indexOf(d.id);
      let j = i;
      while (j < cur.length - 1 && centre > mid(cur[j + 1])) j++;
      if (j === i) while (j > 0 && centre < mid(cur[j - 1])) j--;
      if (j !== i) {
        const n = cur.filter((v) => v !== d.id); n.splice(j, 0, d.id); orderRef.current = n;
        snapshot(); setOrder(n);
        try { navigator.vibrate?.(8); } catch { /* not supported */ }
      }
    }
    follow();
    d.raf = requestAnimationFrame(tick);
  }, [follow, snapshot]);

  const end = React.useCallback((commit: boolean) => {
    const d = drag.current; if (!d) return;
    if (d.timer) window.clearTimeout(d.timer);
    if (d.raf) cancelAnimationFrame(d.raf);
    setHolding(null); setLifted(null);
    if (d.lifted) {
      try { d.el.releasePointerCapture(d.pointerId); } catch { /* already released */ }
      // The click that follows letting go must not also open the view.
      const stop = (e: Event) => { e.stopPropagation(); e.preventDefault(); };
      window.addEventListener("click", stop, { capture: true, once: true });
      window.setTimeout(() => window.removeEventListener("click", stop, { capture: true }), 50);
      snapshot(); // everything, the dropped item included, glides from where it is now
      drag.current = null;
      const next = orderRef.current;
      if (commit && next.join() !== d.startOrder.join()) onDropRef.current(next);
      else orderRef.current = d.startOrder;
    } else drag.current = null;
    setOrder(null);
  }, [snapshot]);

  /** Pick the item up: from here on it follows the pointer, keeping the spot where it was grabbed under it. */
  const lift = React.useCallback((d: Drag) => {
    const row = rowRef.current; if (!row || d.lifted) return;
    d.timer = null; d.lifted = true;
    d.grab = d.x - row.getBoundingClientRect().left + row.scrollLeft - d.el.offsetLeft;
    try { d.el.setPointerCapture(d.pointerId); } catch { /* pointer already gone */ }
    if (d.touch) try { navigator.vibrate?.(20); } catch { /* not supported */ }
    setHolding(null); setLifted(d.id); setOrder(orderRef.current);
    d.raf = requestAnimationFrame(tick);
  }, [tick]);

  React.useEffect(() => {
    const onMove = (e: PointerEvent) => {
      const d = drag.current; if (!d || e.pointerId !== d.pointerId) return;
      d.clientX = e.clientX;
      if (d.lifted) return;
      const moved = Math.hypot(e.clientX - d.x, e.clientY - d.y);
      if (d.touch) { if (moved > MOVE_TOLERANCE) end(false); } else if (moved > DRAG_START) lift(d);
    };
    const onUp = (e: PointerEvent) => { if (drag.current && e.pointerId === drag.current.pointerId) end(true); };
    const onCancel = (e: PointerEvent) => { if (drag.current && e.pointerId === drag.current.pointerId) end(false); };
    // Once a pill is lifted, a finger drag moves the pill instead of scrolling the page or the row.
    const onTouchMove = (e: TouchEvent) => { if (drag.current?.lifted) e.preventDefault(); };
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape" && drag.current) end(false); };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    window.addEventListener("pointercancel", onCancel);
    window.addEventListener("touchmove", onTouchMove, { passive: false });
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("pointermove", onMove); window.removeEventListener("pointerup", onUp);
      window.removeEventListener("pointercancel", onCancel); window.removeEventListener("touchmove", onTouchMove);
      window.removeEventListener("keydown", onKey);
    };
  }, [end, lift]);
  React.useEffect(() => () => { const d = drag.current; if (d?.timer) window.clearTimeout(d.timer); if (d?.raf) cancelAnimationFrame(d.raf); }, []);

  const itemProps = (id: string) => ({
    "data-reorder-id": id,
    onPointerDown: (e: React.PointerEvent<HTMLElement>) => {
      if (drag.current || (e.pointerType === "mouse" && e.button !== 0) || (e.target as HTMLElement).closest("[data-no-drag]")) return;
      const el = e.currentTarget;
      const touch = e.pointerType === "touch";
      const d: Drag = { id, pointerId: e.pointerId, el, touch, x: e.clientX, y: e.clientY, timer: null, lifted: false, startOrder: orderRef.current, grab: 0, clientX: e.clientX, raf: null };
      if (touch) d.timer = window.setTimeout(() => lift(d), TOUCH_HOLD_MS);
      drag.current = d; if (touch) setHolding(id);
    },
    // Stop the phone's long-press menu or text selection from taking over the drag.
    onContextMenu: (e: React.MouseEvent) => { if (drag.current) e.preventDefault(); },
  });

  return { rowRef, order: order ?? ids, lifted, holding, itemProps };
}
