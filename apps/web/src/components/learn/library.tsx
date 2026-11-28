"use client";
import { BookOpen, Building2, Globe, Handshake, Scale } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Skeleton, cn } from "@crm/ui";
import type { useLearnItems } from "@/lib/learn";
import { LearnSectionPage } from "./learn";

/** The four parts of Real Estate Learning; the owner can add more categories of their own. */
export const LIBRARY_CATEGORIES: { name: string; icon: LucideIcon; blurb: string }[] = [
  { name: "Sales training", icon: Handshake, blurb: "First calls, site visits, objections, follow-ups and closing" },
  { name: "Property knowledge", icon: Building2, blurb: "Areas, floor plans, floors and facing, quality checks" },
  { name: "Real estate information", icon: Scale, blurb: "RERA, documents, costs, home loans, taxes and terms" },
  { name: "Useful resources", icon: Globe, blurb: "Official websites and tools worth bookmarking" },
];
export const categoryIcon = (name: string) => LIBRARY_CATEGORIES.find((c) => c.name === name)?.icon ?? BookOpen;

/** /app/learn/library: pick a part (Sales training, Property knowledge, Real estate information, Useful resources), then read. */
export function LibraryPage() {
  const params = useSearchParams(); const router = useRouter(); const path = usePathname();
  const cat = params.get("cat");
  const setCat = (c: string | null) => router.replace(c ? `${path}?cat=${encodeURIComponent(c)}` : path, { scroll: false });
  return <LearnSectionPage section="library" cat={cat} onCat={setCat} intro={(q) => <Tiles q={q} cat={cat} setCat={setCat} />} />;
}

function Tiles({ q, cat, setCat }: { q: ReturnType<typeof useLearnItems>; cat: string | null; setCat: (c: string | null) => void }) {
  if (!q.data) return <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">{LIBRARY_CATEGORIES.map((c) => <Skeleton key={c.name} className="h-28 rounded-2xl" />)}</div>;
  const items = q.data.items;
  const extra = [...new Set(items.map((i) => i.category ?? "Other"))].filter((c) => !LIBRARY_CATEGORIES.some((x) => x.name === c));
  const tiles = [...LIBRARY_CATEGORIES, ...extra.map((name) => ({ name, icon: BookOpen, blurb: "" }))]
    .map((c) => ({ ...c, rows: items.filter((i) => (i.category ?? "Other") === c.name) }))
    .filter((c) => c.rows.length || LIBRARY_CATEGORIES.some((x) => x.name === c.name));
  return (
    <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
      {tiles.map((c) => {
        const on = cat === c.name; const done = c.rows.filter((i) => i.done).length;
        return (
          <button key={c.name} type="button" aria-pressed={on} onClick={() => setCat(on ? null : c.name)}
            className={cn("flex flex-col rounded-2xl border p-3.5 text-left transition-colors sm:p-4", on ? "border-primary/50 bg-primary-soft/60" : "border-border bg-surface hover:border-border-strong hover:bg-surface-hover")}>
            <span className="flex items-center justify-between gap-2">
              <span className={cn("flex size-9 items-center justify-center rounded-xl", on ? "bg-primary text-primary-fg" : "bg-primary-soft text-primary")}><c.icon className="size-[18px]" /></span>
              <span className="text-xs tabular-nums text-fg-subtle">{c.rows.length ? `${done}/${c.rows.length}` : "0"}</span>
            </span>
            <span className="mt-2.5 text-sm font-semibold leading-snug">{c.name}</span>
            {c.blurb && <span className="mt-0.5 hidden text-xs text-fg-muted sm:block">{c.blurb}</span>}
            {c.rows.length > 0 && <span className="mt-2.5 h-1 overflow-hidden rounded-full bg-border"><span className="block h-full rounded-full bg-success" style={{ width: `${(done / c.rows.length) * 100}%` }} /></span>}
          </button>
        );
      })}
    </div>
  );
}
