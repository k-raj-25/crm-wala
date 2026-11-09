"use client";
import { useRouter } from "next/navigation";
import * as React from "react";
import { cn } from "@crm/ui";
import { RecordPage } from "./record-page";

/** The panel's left edge: on the last letter of the page title behind it ("Leads" -> the "s"), so it covers as much as it can
    and still shows where you were. Falls back to a fixed gap when there is no title. Phones get the whole screen. */
function useLeftEdge() {
  const [left, setLeft] = React.useState<number | null>(null);
  React.useLayoutEffect(() => {
    const measure = () => {
      if (!window.matchMedia("(min-width: 768px)").matches) { setLeft(0); return; }
      const h1 = Array.from(document.querySelectorAll<HTMLElement>("#main h1")).find((h) => !h.closest("[data-lead-panel]"));
      const text = h1 && Array.from(h1.childNodes).find((n) => n.nodeType === Node.TEXT_NODE && (n.textContent ?? "").trim());
      if (!text) { setLeft(window.innerWidth >= 1024 ? 360 : 120); return; }
      const t = text as Text; const end = (t.textContent ?? "").replace(/\s+$/, "").length;
      const r = document.createRange(); r.setStart(t, end - 1); r.setEnd(t, end);
      const box = r.getBoundingClientRect();
      // the middle of the last letter, never closer to the left than the menu's edge or wider than the screen allows
      // Static size: measured as if the menu were collapsed (68px), so an open menu does not change how wide the panel is.
      const side = document.querySelector<HTMLElement>("aside[aria-label=Sidebar]"); const extra = side ? Math.max(0, side.getBoundingClientRect().width - 68) : 0;
      setLeft(Math.round(Math.min(window.innerWidth - 480, Math.max(160, box.left + box.width * 0.5 - extra))));
    };
    measure();
    window.addEventListener("resize", measure);
    const ro = new ResizeObserver(measure); const main = document.getElementById("main"); if (main) ro.observe(main);
    return () => { window.removeEventListener("resize", measure); ro.disconnect(); };
  }, []);
  return left;
}

/** A lead opened from inside the app: slides in from the right over whatever page you were on. A strip of the page stays visible on the left, greyed out.
    Close with ✕, Esc, or the browser's back button. A refresh or a pasted link shows the full lead page instead. */
export function LeadPanel() {
  const router = useRouter(); const [closing, setClosing] = React.useState(false); const left = useLeftEdge();
  const ref = React.useRef<HTMLDivElement>(null);
  // The page behind must not scroll while the panel is open (mouse wheel, trackpad or touch over the panel). Hiding its
  // scrollbar would shift the layout, so the width it took is kept as padding.
  React.useLayoutEffect(() => {
    const root = document.documentElement; const prev = { overflow: root.style.overflow, pad: root.style.paddingRight };
    const bar = window.innerWidth - root.clientWidth;
    root.style.overflow = "hidden"; if (bar > 0) root.style.paddingRight = `${bar}px`;
    return () => { root.style.overflow = prev.overflow; root.style.paddingRight = prev.pad; };
  }, []);
  // slide out first, then leave the route (the browser's own Back button closes at once)
  const close = React.useCallback(() => {
    if (closing) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches || document.documentElement.dataset.motion === "reduced") { router.back(); return; }
    setClosing(true); window.setTimeout(() => router.back(), 230);
  }, [router, closing]);
  React.useEffect(() => {
    const prev = document.activeElement as HTMLElement | null;
    ref.current?.focus({ preventScroll: true });
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented) return;
      // an open menu, pop-up or the edit drawer closes first
      if (document.querySelector("[role=menu], [role=listbox], [role=alertdialog], [role=dialog][data-state=open], [data-radix-popper-content-wrapper]")) return;
      close();
    };
    window.addEventListener("keydown", onKey);
    return () => { window.removeEventListener("keydown", onKey); if (prev?.isConnected) prev.focus({ preventScroll: true }); };
  }, [close]);
  return (
    <div className="fixed inset-0 z-40 flex" data-lead-panel data-closing={closing ? "" : undefined}>
      <button type="button" tabIndex={-1} aria-hidden onClick={close} className="anim-panel-veil absolute inset-0 cursor-default bg-black/45" />
      <div ref={ref} role="dialog" aria-label="Lead" tabIndex={-1}
        className={cn("anim-panel overscroll-contain relative ml-auto h-full w-full overflow-hidden border-l border-border bg-bg shadow-lg outline-none ")}
        style={left ? { width: `calc(100% - ${left}px)` } : undefined}>
        <RecordPage entity="lead" panel onClose={close} />
      </div>
    </div>
  );
}
