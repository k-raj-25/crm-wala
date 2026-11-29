"use client";
import * as React from "react";

/** How long a pill must be held still before it lifts and can be dragged. */
export const HOLD_MS = 2000;
/** Moving more than this before the hold finishes counts as a scroll or swipe, not a hold. */
const MOVE_TOLERANCE = 8;
const EDGE = 36;

type Drag = { id: string; pointerId: number; el: HTMLElement; x: number; y: number; timer: number | null; lifted: boolean; startOrder: string[] };

/**
 * Press and hold an item for 2 seconds, then drag it left or right to a new place. Works with a mouse, a pen and a
 * finger. A quick tap still works as a normal click, and moving before the hold ends lets the row scroll as usual.
 * Items are found inside `rowRef` by their `data-reorder-id`; anything marked `data-no-drag` (like the × button) never
 * starts a hold. The row element must be `position: relative`.
 */
export function useHoldToReorder(ids: string[], onDrop: (ids: string[]) => void) {
  const rowRef = React.useRef<HTMLDivElement | null>(null);
  const [order, setOrder] = React.useState<string[] | null>(null); // only set while an item is held or being dragged
  const [lifted, setLifted] = React.useState<string | null>(null);
  const [holding, setHolding] = React.useState<string | null>(null);
  const drag = React.useRef<Drag | null>(null);
  const orderRef = React.useRef<string[]>(ids);
  const onDropRef = React.useRef(onDrop);
  onDropRef.current = onDrop;
  React.useEffect(() => { if (!drag.current) orderRef.current = ids; }, [ids]);

  const end = React.useCallback((commit: boolean) => {
    const d = drag.current; if (!d) return;
    if (d.timer) window.clearTimeout(d.timer);
    drag.current = null;
    setHolding(null); setLifted(null);
    if (d.lifted) {
      try { d.el.releasePointerCapture(d.pointerId); } catch { /* already released */ }
      // The click that follows letting go must not also open the view.
      const stop = (e: Event) => { e.stopPropagation(); e.preventDefault(); };
      window.addEventListener("click", stop, { capture: true, once: true });
      window.setTimeout(() => window.removeEventListener("click", stop, { capture: true }), 50);
      const next = orderRef.current;
      if (commit && next.join() !== d.startOrder.join()) onDropRef.current(next);
      else orderRef.current = d.startOrder;
    }
    setOrder(null);
  }, []);

  const move = React.useCallback((clientX: number) => {
    const d = drag.current, row = rowRef.current; if (!d?.lifted || !row) return;
    const box = row.getBoundingClientRect();
    if (clientX < box.left + EDGE) row.scrollLeft -= 10; else if (clientX > box.right - EDGE) row.scrollLeft += 10;
    // Positions in the row's own scroll coordinates (the row is `relative`, so offsetLeft is measured from it and
    // ignores the little lift animation).
    const x = clientX - box.left + row.scrollLeft;
    const cur = orderRef.current, i = cur.indexOf(d.id);
    const item = (id: string) => row.querySelector<HTMLElement>(`[data-reorder-id="${CSS.escape(id)}"]`);
    const mid = (el: HTMLElement | null) => (el ? el.offsetLeft + el.offsetWidth / 2 : NaN);
    let j = i;
    while (j < cur.length - 1 && x > mid(item(cur[j + 1]))) j++;
    if (j === i) while (j > 0 && x < mid(item(cur[j - 1]))) j--;
    if (j !== i) { const n = cur.filter((v) => v !== d.id); n.splice(j, 0, d.id); orderRef.current = n; setOrder(n); }
  }, []);

  React.useEffect(() => {
    const onMove = (e: PointerEvent) => {
      const d = drag.current; if (!d || e.pointerId !== d.pointerId) return;
      if (!d.lifted) { if (Math.hypot(e.clientX - d.x, e.clientY - d.y) > MOVE_TOLERANCE) end(false); return; }
      move(e.clientX);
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
  }, [end, move]);
  React.useEffect(() => () => { if (drag.current?.timer) window.clearTimeout(drag.current.timer); }, []);

  const itemProps = (id: string) => ({
    "data-reorder-id": id,
    onPointerDown: (e: React.PointerEvent<HTMLElement>) => {
      if (drag.current || (e.pointerType === "mouse" && e.button !== 0) || (e.target as HTMLElement).closest("[data-no-drag]")) return;
      const el = e.currentTarget;
      const d: Drag = { id, pointerId: e.pointerId, el, x: e.clientX, y: e.clientY, timer: null, lifted: false, startOrder: orderRef.current };
      d.timer = window.setTimeout(() => {
        d.timer = null; d.lifted = true;
        try { el.setPointerCapture(d.pointerId); } catch { /* pointer already gone */ }
        try { navigator.vibrate?.(30); } catch { /* not supported */ }
        setHolding(null); setLifted(id); setOrder(orderRef.current);
      }, HOLD_MS);
      drag.current = d; setHolding(id);
    },
    // Stop the phone's long-press menu or text selection from taking over the hold.
    onContextMenu: (e: React.MouseEvent) => { if (drag.current) e.preventDefault(); },
  });

  return { rowRef, order: order ?? ids, lifted, holding, itemProps };
}
