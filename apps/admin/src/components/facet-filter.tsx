"use client";
import { CalendarDays, Check, ChevronDown, Search, X } from "lucide-react";
import * as React from "react";
import { Popover, PopoverContent, PopoverTrigger, cn } from "@crm/ui";

export type FacetOption = { value: string; label: string; hint?: string | null; count?: number; group?: string };

const MAX_ROWS = 200;
const norm = (s: string) => s.toLowerCase().trim();

/** Filter chip that opens a searchable list. Dashed "+ Label" while unused; solid with the picked value(s) and an × once set. */
export function FacetFilter({ label, icon, options, selected, onChange, single, searchPlaceholder, loading, width = 300 }: {
  label: string; icon?: React.ReactNode; options: FacetOption[]; selected: string[]; onChange: (v: string[]) => void; single?: boolean;
  searchPlaceholder?: string; loading?: boolean; width?: number;
}) {
  const [open, setOpen] = React.useState(false);
  const [q, setQ] = React.useState("");
  const [active, setActive] = React.useState(0);
  const listRef = React.useRef<HTMLDivElement>(null);
  const byValue = React.useMemo(() => new Map(options.map((o) => [o.value, o])), [options]);
  const query = norm(q);

  // Picked ones first (so they're easy to untick), then matches; grouped when options carry a group.
  const rows = React.useMemo(() => {
    const hit = (o: FacetOption) => !query || norm(o.label).includes(query) || norm(o.hint ?? "").includes(query) || norm(o.value).includes(query) || norm(o.group ?? "").includes(query);
    const picked = selected.map((v) => byValue.get(v) ?? { value: v, label: v }).filter(hit);
    const rest = options.filter((o) => !selected.includes(o.value) && hit(o)).slice(0, MAX_ROWS);
    return { picked, rest };
  }, [options, selected, query, byValue]);
  const flat = React.useMemo(() => [...rows.picked, ...rows.rest], [rows]);

  React.useEffect(() => setActive(0), [query, open]);
  React.useEffect(() => { listRef.current?.querySelector<HTMLElement>(`[data-i="${active}"]`)?.scrollIntoView({ block: "nearest" }); }, [active]);

  const toggle = (v: string) => {
    if (single) { onChange(selected[0] === v ? [] : [v]); setOpen(false); return; }
    onChange(selected.includes(v) ? selected.filter((x) => x !== v) : [...selected, v]);
  };
  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === "ArrowDown") { e.preventDefault(); setActive((i) => Math.min(flat.length - 1, i + 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setActive((i) => Math.max(0, i - 1)); }
    else if (e.key === "Enter" && flat[active]) { e.preventDefault(); toggle(flat[active].value); }
  };

  const first = selected[0] ? (byValue.get(selected[0])?.label ?? selected[0]) : "";
  const summary = selected.length === 0 ? null : selected.length === 1 ? first : `${selected.length} selected`;

  let i = -1;
  const row = (o: FacetOption) => {
    i += 1; const n = i; const on = selected.includes(o.value);
    return (
      <div key={o.value} data-i={n} role="option" aria-selected={on} onMouseMove={() => setActive(n)} onClick={() => toggle(o.value)}
        className={cn("flex cursor-pointer select-none items-center gap-2.5 rounded-md px-2 py-1.5 text-sm", n === active && "bg-surface-hover")}>
        <span className={cn("grid size-4 shrink-0 place-items-center border", single ? "rounded-full" : "rounded", on ? "border-primary bg-primary text-primary-fg" : "border-border-strong")}>
          {on && <Check className="size-3" strokeWidth={3} />}
        </span>
        <span className="min-w-0 flex-1"><span className="block truncate">{o.label}</span>{o.hint && o.hint !== o.label && <span className="block truncate text-xs text-fg-subtle">{o.hint}</span>}</span>
        {o.count !== undefined && <span className="tabular shrink-0 text-xs text-fg-subtle">{o.count.toLocaleString()}</span>}
      </div>
    );
  };
  const grouped = (xs: FacetOption[]) => {
    if (!xs.some((o) => o.group)) return xs.map(row);
    const out: React.ReactNode[] = []; let g: string | undefined;
    for (const o of xs) {
      if (o.group !== g) { g = o.group; out.push(<p key={`g-${g}`} className="px-2 pb-1 pt-2.5 text-[11px] font-medium uppercase tracking-wide text-fg-subtle">{g}</p>); }
      out.push(row(o));
    }
    return out;
  };

  return (
    <Popover open={open} onOpenChange={(o) => { setOpen(o); if (!o) setQ(""); }}>
      <div className={cn("inline-flex h-8 items-center rounded-full border text-[13px] transition-colors",
        summary ? "border-primary/40 bg-primary/10 text-fg" : "border-dashed border-border-strong text-fg-muted hover:border-fg-subtle hover:text-fg")}>
        <PopoverTrigger asChild>
          <button type="button" className={cn("inline-flex h-full items-center gap-1.5 pl-3 outline-none", summary ? "pr-1.5" : "pr-3")} aria-label={`${label} filter`}>
            {icon && <span className="[&_svg]:size-3.5">{icon}</span>}
            <span className={cn(summary && "text-fg-muted")}>{label}</span>
            {summary && <><span className="h-3.5 w-px bg-border-strong" /><span className="max-w-[180px] truncate font-medium">{summary}</span></>}
            {!summary && <ChevronDown className="size-3.5 opacity-60" />}
          </button>
        </PopoverTrigger>
        {summary && <button type="button" onClick={() => onChange([])} className="mr-1 grid size-6 place-items-center rounded-full text-fg-subtle hover:bg-surface-hover hover:text-fg" aria-label={`Clear ${label}`}><X className="size-3.5" /></button>}
      </div>
      <PopoverContent className="flex flex-col p-0" style={{ width }} align="start" onOpenAutoFocus={(e) => e.preventDefault()}>
        <div className="flex items-center gap-2 border-b border-border px-3">
          <Search className="size-4 shrink-0 text-fg-subtle" />
          <input autoFocus value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={onKey} placeholder={searchPlaceholder ?? `Search ${label.toLowerCase()}…`}
            className="h-10 w-full bg-transparent text-sm outline-none placeholder:text-fg-subtle" aria-label={`Search ${label}`} />
        </div>
        <div ref={listRef} role="listbox" aria-multiselectable={!single} className="max-h-80 overflow-y-auto p-1.5">
          {loading ? <p className="px-2 py-6 text-center text-sm text-fg-subtle">Loading…</p>
            : !flat.length ? <p className="px-2 py-6 text-center text-sm text-fg-subtle">No matches</p>
            : <>{grouped(rows.picked)}{rows.picked.length > 0 && rows.rest.length > 0 && <div className="-mx-1.5 my-1.5 h-px bg-border" />}{grouped(rows.rest)}</>}
        </div>
        {selected.length > 0 && !single && (
          <div className="flex items-center justify-between border-t border-border px-3 py-2 text-xs">
            <span className="text-fg-muted">{selected.length} selected</span>
            <button type="button" className="font-medium text-primary hover:underline" onClick={() => onChange([])}>Clear</button>
          </div>
        )}
      </PopoverContent>
    </Popover>
  );
}

/* ---------- Date range ---------- */
export type DateRange = { from: string; to: string };
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const daysAgo = (n: number) => { const d = new Date(); d.setDate(d.getDate() - n); return d; };
const PRESETS: { key: string; label: string; range: () => DateRange }[] = [
  { key: "today", label: "Today", range: () => ({ from: iso(new Date()), to: iso(new Date()) }) },
  { key: "yesterday", label: "Yesterday", range: () => ({ from: iso(daysAgo(1)), to: iso(daysAgo(1)) }) },
  { key: "7d", label: "Last 7 days", range: () => ({ from: iso(daysAgo(6)), to: iso(new Date()) }) },
  { key: "30d", label: "Last 30 days", range: () => ({ from: iso(daysAgo(29)), to: iso(new Date()) }) },
  { key: "month", label: "This month", range: () => { const d = new Date(); return { from: iso(new Date(d.getFullYear(), d.getMonth(), 1)), to: iso(d) }; } },
  { key: "90d", label: "Last 90 days", range: () => ({ from: iso(daysAgo(89)), to: iso(new Date()) }) },
];
const fmt = (s: string) => new Date(`${s}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });

export function DateFilter({ value, onChange }: { value: DateRange; onChange: (v: DateRange) => void }) {
  const [open, setOpen] = React.useState(false);
  const preset = PRESETS.find((p) => { const r = p.range(); return r.from === value.from && r.to === value.to; });
  const summary = !value.from && !value.to ? null : preset ? preset.label
    : value.from && value.to ? (value.from === value.to ? fmt(value.from) : `${fmt(value.from)} – ${fmt(value.to)}`) : value.from ? `From ${fmt(value.from)}` : `Until ${fmt(value.to)}`;
  const dateBox = "h-9 w-full rounded-md border border-border bg-surface px-2.5 text-sm text-fg outline-none focus:border-primary [color-scheme:light] dark:[color-scheme:dark]";
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <div className={cn("inline-flex h-8 items-center rounded-full border text-[13px] transition-colors",
        summary ? "border-primary/40 bg-primary/10 text-fg" : "border-dashed border-border-strong text-fg-muted hover:border-fg-subtle hover:text-fg")}>
        <PopoverTrigger asChild>
          <button type="button" className={cn("inline-flex h-full items-center gap-1.5 pl-3 outline-none", summary ? "pr-1.5" : "pr-3")} aria-label="Date filter">
            <CalendarDays className="size-3.5" /><span className={cn(summary && "text-fg-muted")}>Date</span>
            {summary ? <><span className="h-3.5 w-px bg-border-strong" /><span className="font-medium">{summary}</span></> : <ChevronDown className="size-3.5 opacity-60" />}
          </button>
        </PopoverTrigger>
        {summary && <button type="button" onClick={() => onChange({ from: "", to: "" })} className="mr-1 grid size-6 place-items-center rounded-full text-fg-subtle hover:bg-surface-hover hover:text-fg" aria-label="Clear date"><X className="size-3.5" /></button>}
      </div>
      <PopoverContent className="w-[300px] p-3" align="start">
        <div className="grid grid-cols-2 gap-1.5">
          {PRESETS.map((p) => (
            <button key={p.key} type="button" onClick={() => { onChange(p.range()); setOpen(false); }}
              className={cn("rounded-md border px-2.5 py-1.5 text-left text-sm transition-colors", preset?.key === p.key ? "border-primary bg-primary/10 font-medium" : "border-border hover:bg-surface-hover")}>{p.label}</button>
          ))}
        </div>
        <p className="mb-1.5 mt-3.5 text-[11px] font-medium uppercase tracking-wide text-fg-subtle">Custom range</p>
        <div className="grid grid-cols-2 gap-2">
          <label className="text-xs text-fg-muted">From<input type="date" className={cn(dateBox, "mt-1")} value={value.from} max={value.to || undefined} onChange={(e) => onChange({ ...value, from: e.target.value })} /></label>
          <label className="text-xs text-fg-muted">To<input type="date" className={cn(dateBox, "mt-1")} value={value.to} min={value.from || undefined} onChange={(e) => onChange({ ...value, to: e.target.value })} /></label>
        </div>
      </PopoverContent>
    </Popover>
  );
}
