"use client";
import { ArrowLeft, Building2, DoorOpen, Scale, SlidersHorizontal } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import * as React from "react";
import { Badge, cn } from "@crm/ui";
import { useCompare, useSocietyCompare } from "@/lib/compare";
import { isPropertyPage, leadReturn, leadScroller } from "@/lib/lead-return";
import { useAccess } from "@/lib/queries";

/** Property shortcuts that stay at the bottom of a lead while you scroll. Sticky rather than fixed, so the end of the page is never
 *  covered; while it is narrow it leaves the right corner to the Chats button, and on a phone it sits above the menu bar. */
export function LeadQuickBar({ id, name, tab, inWindow }: { id: string; name: string; tab: string; inWindow?: boolean }) {
  const { can } = useAccess();
  const flats = useCompare().length, societies = useSocietyCompare().length;
  const items = [
    { k: "projects", l: "Project Search", icon: <Building2 />, href: "/app/projects", show: can("projects.read") },
    { k: "compare", l: "Compare", icon: <Scale />, href: !flats && societies ? "/app/compare?tab=societies" : "/app/compare", show: can("units.read"), n: flats + societies },
    { k: "filters", l: "Advanced Search", icon: <SlidersHorizontal />, href: "/app/inventory?filters=1", show: can("units.read") },
    { k: "inventory", l: "Inventory", icon: <DoorOpen />, href: "/app/inventory", show: can("units.read") },
  ].filter((i) => i.show);
  if (!items.length) return null;
  return (
    <nav aria-label="Property shortcuts" data-quick-bar data-refract
      className={cn("glass-pop sticky z-30 mt-6 rounded-2xl border border-border p-1 shadow-lg @3xl:mx-auto @3xl:w-fit @3xl:rounded-full", inWindow ? "bottom-[calc(0.75rem+env(safe-area-inset-bottom))]" : "bottom-[calc(5.5rem+env(safe-area-inset-bottom))] mr-14 md:bottom-6")}>
      <ul className="flex">
        {items.map((i) => (
          <li key={i.k} className="min-w-0 flex-1 @3xl:flex-none">
            <Link href={i.href} data-quick={i.k} onClick={() => leadReturn.set({ id, name, tab, y: leadScroller().scrollTop, href: inWindow ? window.location.pathname + window.location.search : `/app/leads/${id}` })}
              className="relative flex h-full min-h-12 flex-col items-center justify-center gap-1 rounded-xl px-1 py-1 text-center text-[0.6875rem] font-medium leading-tight transition-colors hover:bg-surface-hover focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-[var(--ring)] @3xl:min-h-10 @3xl:flex-row @3xl:gap-2 @3xl:whitespace-nowrap @3xl:rounded-full @3xl:px-4 @3xl:text-[0.8125rem] [&>svg]:size-4 [&>svg]:shrink-0 [&>svg]:text-primary">
              {i.icon}<span>{i.l}</span>{!!i.n && <Badge tone="primary" className="tabular absolute right-1 top-0.5 px-1.5 py-0 @3xl:static @3xl:px-2 @3xl:py-0.5">{i.n}</Badge>}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}

/** On Projects, Inventory and Compare after leaving a lead through its bar: one tap back to that lead. */
export function LeadReturnLink() {
  const path = usePathname();
  const on = isPropertyPage(path);
  React.useEffect(() => { if (!on && leadReturn.get()?.href.split("?")[0] !== path) leadReturn.clear(); }, [on, path]);
  const r = on ? leadReturn.get() : null;
  if (!r) return null;
  return (
    <div className="px-4 pt-4 sm:px-8" data-lead-return>
      <Link href={r.href} className="inline-flex max-w-full items-center gap-1.5 rounded-full border border-primary/40 bg-primary-soft px-3 py-1.5 text-[0.8125rem] font-medium text-primary hover:border-primary">
        <ArrowLeft className="size-3.5 shrink-0" /><span className="truncate">{`Back to ${r.name}`}</span>
      </Link>
    </div>
  );
}
