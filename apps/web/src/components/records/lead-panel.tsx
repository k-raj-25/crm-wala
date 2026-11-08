"use client";
import { useRouter } from "next/navigation";
import * as React from "react";
import { cn } from "@crm/ui";
import { RecordPage } from "./record-page";

/** Where the page content starts (right of the sidebar), so the panel covers the list and not the menu. */
function useContentLeft() {
  const [left, setLeft] = React.useState(0);
  React.useLayoutEffect(() => {
    const main = document.getElementById("main"); if (!main) return;
    const measure = () => setLeft(window.matchMedia("(min-width: 768px)").matches ? Math.round(main.getBoundingClientRect().left) : 0);
    measure();
    const ro = new ResizeObserver(measure); ro.observe(main); window.addEventListener("resize", measure);
    return () => { ro.disconnect(); window.removeEventListener("resize", measure); };
  }, []);
  return left;
}

/** A lead opened from inside the app: slides in from the left over whatever page you were on (the list stays where it was).
    Close with ✕, Esc, or the browser's back button. A refresh or a pasted link shows the full lead page instead. */
export function LeadPanel() {
  const router = useRouter(); const left = useContentLeft();
  const ref = React.useRef<HTMLDivElement>(null);
  const close = React.useCallback(() => router.back(), [router]);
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
    <div className="fixed inset-y-0 right-0 z-40 flex" style={{ left }} data-lead-panel>
      <button type="button" tabIndex={-1} aria-hidden onClick={close} className="absolute inset-0 bg-[var(--overlay)]" />
      <div ref={ref} role="dialog" aria-label="Lead" tabIndex={-1}
        className={cn("anim-panel relative h-full w-full overflow-hidden bg-bg shadow-lg outline-none md:w-[calc(100%-12px)]")}>
        <RecordPage entity="lead" panel onClose={close} />
      </div>
    </div>
  );
}
