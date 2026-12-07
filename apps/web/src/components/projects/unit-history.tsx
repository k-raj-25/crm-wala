"use client";
import { useInfiniteQuery } from "@tanstack/react-query";
import { ArrowRight, History } from "lucide-react";
import * as React from "react";
import { Button, Skeleton } from "@crm/ui";
import { api } from "@/lib/api";
import { useAccess } from "@/lib/queries";
import { STATUS, money } from "@/lib/realestate";
import type { UnitChange, UnitEvent } from "@/lib/realestate";
import { remarkStamp } from "./unit-remarks";

const SHOWN = 10; // newest 10 first, then the next 10 on each Show more

/** A status as people saw it: the owner's own name and colour when the flat used one, else the built-in one. */
function Chip({ base, label, color }: { base: UnitEvent["to_status"]; label: string | null; color: string | null }) {
  const m = base ? STATUS[base] : null;
  const name = label ?? m?.label ?? "—";
  return (
    <span className="inline-flex items-center gap-1 rounded-full border border-border bg-surface px-2 py-0.5 text-xs font-medium">
      <span className="size-2 shrink-0 rounded-full" style={{ background: color ?? m?.bg ?? "var(--fg-subtle)" }} />{name}
    </span>
  );
}

/** One value of an edited field as people read it; an empty one shows as a dash. */
function value(c: UnitChange, v: UnitChange["from"]): string {
  if (v == null || v === "") return "—";
  if (c.kind === "money") return money(Number(v));
  if (c.kind === "area") return `${Number(v).toLocaleString("en-IN")} sq ft`;
  if (c.field === "follow_up_at" && typeof v === "string" && /^\d{4}-\d{2}-\d{2}$/.test(v)) {
    return new Date(`${v}T00:00:00`).toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short", year: "numeric" });
  }
  return String(v);
}

/** "Sale price  ₹85,00,000 → ₹90,00,000", one line per field changed in one save of Edit details. */
function Changes({ list }: { list: UnitChange[] }) {
  return (
    <ul className="space-y-0.5">
      {list.map((c) => (
        <li key={c.field} className="flex flex-wrap items-baseline gap-x-1.5">
          <span className="font-medium">{c.label}</span>
          <span className="text-fg-muted line-through decoration-fg-subtle/60">{value(c, c.from)}</span>
          <ArrowRight className="size-3 shrink-0 self-center text-fg-subtle" aria-label="changed to" />
          <span>{value(c, c.to)}</span>
        </li>
      ))}
    </ul>
  );
}

/** Every change to one flat, newest first: what it was, what it became, when (date and time written out) and who did it.
    Entries are add-only on the server, so nothing here can be edited or removed. */
export function UnitHistory({ unitId }: { unitId: string }) {
  const { me } = useAccess(); const tz = me?.workspace?.timezone;
  const list = useInfiniteQuery({
    queryKey: ["unit-history", unitId], initialPageParam: 1,
    queryFn: async ({ pageParam }) => {
      const r = await api.page<UnitEvent>(`/api/v1/units/${unitId}/history`, { page: pageParam });
      const m = r.meta as { has_more?: boolean; total?: number };
      return { rows: r.data, more: !!m.has_more, total: m.total };
    },
    getNextPageParam: (last, all) => (last.more ? all.length + 1 : undefined),
  });
  const all = list.data?.pages.flatMap((p) => p.rows) ?? [];
  const total = list.data?.pages[0]?.total ?? all.length;
  const [shown, setShown] = React.useState(SHOWN);
  React.useEffect(() => setShown(SHOWN), [unitId]);
  const rows = all.slice(0, shown);
  const hidden = Math.max(0, total - rows.length);
  const more = async () => { const want = shown + SHOWN; setShown(want); if (all.length < want && list.hasNextPage) await list.fetchNextPage(); };

  return (
    <section aria-label="History">
      <h3 className="mb-2 flex items-center gap-1.5 text-sm font-semibold"><History className="size-4 text-fg-muted" /> History</h3>
      {list.isLoading ? <Skeleton className="h-20 w-full" /> : !rows.length ? <p className="text-sm text-fg-muted">Nothing yet.</p> : (
        <ol className="relative space-y-3 border-l border-border pl-4">
          {rows.map((e) => {
            const status = e.type === "status" && e.to_status;
            const dot = e.to_color ?? (e.to_status ? STATUS[e.to_status].bg : "var(--fg-subtle)");
            return (
              <li key={e.id} className="relative text-sm">
                <span className="absolute -left-[21px] top-1.5 size-2.5 rounded-full border-2 border-surface" style={{ background: dot }} />
                {status ? (
                  <p className="flex flex-wrap items-center gap-1.5">
                    {e.from_status ? <><Chip base={e.from_status} label={e.from_label} color={e.from_color} /><ArrowRight className="size-3.5 text-fg-subtle" aria-label="changed to" /></> : <span className="text-fg-muted">Marked</span>}
                    <Chip base={e.to_status} label={e.to_label} color={e.to_color} />
                  </p>
                ) : e.type === "edited" && e.changes?.length ? (
                  <><p className="mb-0.5 text-fg-muted">Edited details</p><Changes list={e.changes} /></>
                ) : <p>{e.type === "remark" ? "Remark added" : e.type === "visit" ? "Site visit" : e.type === "created" ? <>Added to inventory{e.to_status && <> as <Chip base={e.to_status} label={e.to_label} color={e.to_color} /></>}</> : e.note}</p>}
                {e.note && e.type !== "note" && <p className="mt-0.5 line-clamp-4 whitespace-pre-line text-[0.8125rem] text-fg-muted">{e.note}</p>}
                <p className="mt-0.5 text-xs text-fg-subtle">{remarkStamp(e.created_at, tz)}{e.user_name ? ` · ${e.user_name}` : ""}</p>
              </li>
            );
          })}
        </ol>
      )}
      {(all.length > shown || list.hasNextPage) && <Button className="mt-2" variant="ghost" size="sm" loading={list.isFetchingNextPage} onClick={more}>{hidden > 0 ? `Show more · ${hidden}` : "Show more"}</Button>}
      {shown > SHOWN && <Button className="mt-2" variant="ghost" size="sm" onClick={() => setShown(SHOWN)}>Show less</Button>}
    </section>
  );
}
