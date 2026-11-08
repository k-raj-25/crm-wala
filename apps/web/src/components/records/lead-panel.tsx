"use client";
import { useRouter } from "next/navigation";
import * as React from "react";
import { cn } from "@crm/ui";
import { RecordPage } from "./record-page";

/** A lead opened from inside the app: slides in from the right over whatever page you were on. A strip of the page stays visible on the left, greyed out.
    Close with ✕, Esc, or the browser's back button. A refresh or a pasted link shows the full lead page instead. */
export function LeadPanel() {
  const router = useRouter();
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
    <div className="fixed inset-0 z-40 flex" data-lead-panel>
      <button type="button" tabIndex={-1} aria-hidden onClick={close} className="absolute inset-0 cursor-default bg-black/45" />
      <div ref={ref} role="dialog" aria-label="Lead" tabIndex={-1}
        className={cn("anim-panel relative ml-auto h-full w-full overflow-hidden border-l border-border bg-bg shadow-lg outline-none md:w-[calc(100%-120px)] lg:w-[calc(100%-360px)] lg:max-w-[1320px]")}>
        <RecordPage entity="lead" panel onClose={close} />
      </div>
    </div>
  );
}
