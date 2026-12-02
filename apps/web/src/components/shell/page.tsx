"use client";
import { motion } from "framer-motion";
import { MoreHorizontal } from "lucide-react";
import * as React from "react";
import { createPortal } from "react-dom";
import { Button, cn, useMediaQuery } from "@crm/ui";
import { AiMarkBadge } from "@/components/ai/ai-mark";
import { AiStatus } from "./ai-shell";
import type { AiMark } from "@/lib/ai";

/** On phones the secondary header buttons fold into one three-dots button so the header stays short. The panel stays
 *  mounted (only hidden) so a dialog a button opens is not torn down when the panel closes. */
function MoreMenu({ children }: { children: React.ReactNode }) {
  const [open, setOpen] = React.useState(false);
  const [pos, setPos] = React.useState<{ left: number; top?: number; bottom?: number; maxH: number }>({ left: 12, top: 0, maxH: 400 });
  const ref = React.useRef<HTMLDivElement>(null);
  const panel = React.useRef<HTMLDivElement>(null);
  // The panel is drawn on <body> at a fixed spot under the button, so no card, blur or transform on the page can cover or clip it.
  const place = React.useCallback(() => {
    const r = ref.current?.getBoundingClientRect(); if (!r) return;
    const vw = window.innerWidth, vh = window.innerHeight, M = 12, BAR = 96;
    const w = Math.min(240, vw - 2 * M);
    // Right edges line up with the button; if that would push the panel off the left, line up the left edges instead. Always clamped inside the screen.
    const left = Math.min(Math.max(M, r.right - w >= M ? r.right - w : r.left), vw - w - M);
    const below = vh - (r.bottom + 8) - BAR, above = r.top - 8 - M;
    if (below >= 200 || below >= above) setPos({ left, top: r.bottom + 8, maxH: Math.max(160, below) });
    else setPos({ left, bottom: vh - r.top + 8, maxH: Math.max(120, above) });
  }, []);
  React.useEffect(() => {
    if (!open) return;
    place();
    const away = (e: PointerEvent) => { const t = e.target as Node; if (!ref.current?.contains(t) && !panel.current?.contains(t)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("pointerdown", away); document.addEventListener("keydown", esc);
    window.addEventListener("resize", place); window.addEventListener("scroll", place, true);
    return () => { document.removeEventListener("pointerdown", away); document.removeEventListener("keydown", esc); window.removeEventListener("resize", place); window.removeEventListener("scroll", place, true); };
  }, [open, place]);
  const menu = (
    <div ref={panel} role="menu" data-more-menu style={{ left: pos.left, top: pos.top, bottom: pos.bottom, maxHeight: pos.maxH }} onClick={(e) => { if ((e.target as HTMLElement).closest("button,a")) setOpen(false); }}
      className={cn(open ? "flex" : "hidden", "glass-pop fixed z-[60] w-[min(15rem,calc(100vw-24px))] flex-col gap-1 overflow-y-auto overscroll-contain rounded-lg border border-border p-1.5 shadow-lg [&_a]:h-11 [&_a]:w-full [&_a]:justify-start [&_button]:h-11 [&_button]:w-full [&_button]:justify-start")}>
      {children}
    </div>
  );
  return (
    <div ref={ref} data-testid="header-more" className="relative">
      <Button variant="secondary" size="icon" aria-label="More actions" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((o) => !o)}><MoreHorizontal /></Button>
      {typeof document !== "undefined" ? createPortal(menu, document.body) : menu}
    </div>
  );
}

/** `actions`: the main button(s), always visible. `more`: the secondary buttons, shown inline on desktop and inside a three-dots menu on phones. */
export function PageHeader({ title, description, actions, more, tabs, className, back, ai }: { ai?: AiMark | null; more?: React.ReactNode; title: React.ReactNode; description?: React.ReactNode; actions?: React.ReactNode; tabs?: React.ReactNode; className?: string; back?: React.ReactNode }) {
  const phone = useMediaQuery("(max-width: 767px)");
  return (
    <div className={cn("relative isolate mb-6", className)}>
      {/* the page's name again, huge and faint behind the header, like the reference's watermark headings */}
      {typeof title === "string" && <span aria-hidden className="display-word absolute -left-1 -top-12 -z-10 hidden max-w-full overflow-hidden text-[104px] [mask-image:linear-gradient(180deg,#000_35%,transparent_92%)] sm:block">{title}</span>}
      {back}
      <AiStatus />
      <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
        <div className="min-w-0"><div className="flex min-w-0 items-center gap-3"><h1 className="truncate text-2xl font-semibold tracking-tight sm:text-[28px] ai:sm:text-[34px]">{title}<span aria-hidden className="ai-caret hidden ai:inline-block" /></h1>{ai && <AiMarkBadge ai={ai} />}</div>{description && <p className="mt-1 text-[0.9375rem] text-fg-muted">{description}</p>}</div>
        {(actions || more) && <div className="flex flex-wrap items-center gap-2">{more && (phone ? <MoreMenu>{more}</MoreMenu> : more)}{actions}</div>}
      </div>
      {tabs && <div className="mt-5">{tabs}</div>}
    </div>
  );
}

/** Every app page uses the whole width of the screen, with no width cap. Pages that hold forms or reading text keep
 *  their own comfortable column inside (Settings forms, for example), but the page area itself always fills the screen. */
export function PageContainer({ children, className }: { children: React.ReactNode; className?: string }) {
  return <div data-page-width="full" className={cn("w-full max-w-none px-4 py-6 sm:px-8 sm:py-8", className)}>{children}</div>;
}

export function Stagger({ children, className }: { children: React.ReactNode; className?: string }) {
  return <motion.div className={className} initial="hidden" animate="show" variants={{ show: { transition: { staggerChildren: 0.05 } } }}>{children}</motion.div>;
}
export const StaggerItem = ({ children, className }: { children: React.ReactNode; className?: string }) => (
  <motion.div className={className} variants={{ hidden: { opacity: 0, y: 10 }, show: { opacity: 1, y: 0, transition: { duration: 0.3, ease: [0.16, 1, 0.3, 1] } } }}>{children}</motion.div>
);
