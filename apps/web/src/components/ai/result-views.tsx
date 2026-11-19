"use client";
import { ArrowUpRight } from "lucide-react";
import Link from "next/link";
import { Badge, cn, formatDate, formatMoneyCompact } from "@crm/ui";
import type { AiView, AiViewColumn } from "@/lib/ai";

/* What an assistant answer shows besides its words: a table, one record's details, or a row of figures.
   Used live in the voice view and again when an old voice session is opened from History. */

const pretty = (v: unknown) => String(v).replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
function cell(v: unknown, format?: AiViewColumn["format"]): string {
  if (v === null || v === undefined || v === "") return "—";
  if (format === "money") return formatMoneyCompact(Number(v));
  if (format === "percent") return `${Math.round(Number(v) * 10) / 10}%`;
  if (format === "date") return formatDate(String(v));
  if (format === "datetime") return formatDate(String(v), "datetime");
  if (format === "label") return pretty(v);
  return typeof v === "number" ? v.toLocaleString("en-IN") : String(v);
}
const PANEL = "glass rounded-2xl border border-border shadow-sm";

export function TableView({ v, onGo }: { v: Extract<AiView, { type: "table" }>; onGo: () => void }) {
  return (
    <section className={cn(PANEL, "overflow-hidden")}>
      <header className="flex items-baseline justify-between gap-3 px-4 py-3"><h3 className="text-sm font-semibold">{v.title}</h3><span className="text-xs text-fg-muted">{v.total > v.rows.length ? `Showing ${v.rows.length} of ${v.total}` : `${v.rows.length} in all`}</span></header>
      <div className="overflow-x-auto"><table className="w-full min-w-max text-left text-[0.8125rem]">
        <thead><tr className="border-y border-border text-xs text-fg-muted">{v.columns.map((c) => <th key={c.key} scope="col" className={cn("whitespace-nowrap px-4 py-2 font-medium", (c.format === "money" || c.format === "percent") && "text-right")}>{c.label}</th>)}</tr></thead>
        <tbody>{v.rows.map((r, i) => <tr key={i} className="border-b border-border last:border-0 hover:bg-surface-hover">{v.columns.map((c, k) => (
          <td key={c.key} className={cn("max-w-[22rem] truncate px-4 py-2.5", k === 0 && "font-medium", (c.format === "money" || c.format === "percent") && "tabular text-right")}>
            {k === 0 && r.url ? <Link href={r.url} onClick={onGo} className="hover:text-primary hover:underline">{cell(r[c.key], c.format)}</Link> : cell(r[c.key], c.format)}</td>))}</tr>)}</tbody>
      </table></div>
    </section>
  );
}
export function DetailView({ v, onGo }: { v: Extract<AiView, { type: "detail" }>; onGo: () => void }) {
  return (
    <section className={cn(PANEL, "p-4 sm:p-5")}>
      <header className="flex flex-wrap items-center gap-2"><h3 className="text-lg font-semibold tracking-tight">{v.title}</h3>{v.entity && <Badge>{pretty(v.entity)}</Badge>}
        {v.url && <Link href={v.url} onClick={onGo} className="ml-auto inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline">Open in CRM <ArrowUpRight className="size-3.5" /></Link>}</header>
      <dl className="mt-3 grid gap-x-6 gap-y-2.5 text-[0.8125rem] sm:grid-cols-2 lg:grid-cols-3">{v.fields.map((f) => <div key={f.label} className={cn("min-w-0", f.label === "Notes" && "sm:col-span-2 lg:col-span-3")}><dt className="text-xs text-fg-muted">{f.label}</dt><dd className="break-words font-medium">{cell(f.value, f.format)}</dd></div>)}</dl>
      {(v.activity.length > 0 || v.notes.length > 0) && <div className="mt-4 grid gap-4 border-t border-border pt-3 sm:grid-cols-2">
        {v.activity.length > 0 && <div><p className="mb-1.5 text-xs font-semibold text-fg-muted">Latest activity</p><ul className="space-y-1.5 text-[0.8125rem]">{v.activity.map((a, i) => <li key={i} className="flex justify-between gap-3"><span className="min-w-0 truncate">{a.title}</span><span className="shrink-0 text-xs text-fg-subtle">{formatDate(a.when)}</span></li>)}</ul></div>}
        {v.notes.length > 0 && <div><p className="mb-1.5 text-xs font-semibold text-fg-muted">Notes</p><ul className="space-y-1.5 text-[0.8125rem]">{v.notes.map((n, i) => <li key={i} className="line-clamp-3 whitespace-pre-wrap">{n}</li>)}</ul></div>}</div>}
    </section>
  );
}
export function StatsView({ v }: { v: Extract<AiView, { type: "stats" }> }) {
  return (
    <section><h3 className="mb-2 text-xs font-semibold text-fg-muted">{v.title}</h3>
      <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3">{v.items.map((s) => <div key={s.label} className={cn(PANEL, "px-4 py-3")}><p className="text-xs text-fg-muted">{s.label}</p><p className="tabular mt-0.5 text-xl font-semibold tracking-tight">{cell(s.value, s.format)}</p></div>)}</div>
    </section>
  );
}


/** Several views in reading order: one record, then figures, then lists. */
export function ViewList({ views, onGo }: { views?: AiView[] | null; onGo?: () => void }) {
  if (!views?.length) return null;
  const go = onGo ?? (() => undefined); const order = { detail: 0, stats: 1, table: 2 } as const;
  return <div className="space-y-3">{[...views].sort((a, b) => order[a.type] - order[b.type]).map((v, i) => v.type === "table" ? <TableView key={i} v={v} onGo={go} /> : v.type === "detail" ? <DetailView key={i} v={v} onGo={go} /> : <StatsView key={i} v={v} />)}</div>;
}
