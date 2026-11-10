"use client";
import { Check, ChevronDown, Plus, Search, X } from "lucide-react";
import * as React from "react";
import { Popover, PopoverContent, PopoverTrigger, cn } from "@crm/ui";

export type SearchOption = { value: string; hint?: string; also?: string[] };

const norm = (s: string) => s.trim().toLowerCase().replace(/\s+/g, " ");

/** Best matches first: the name starts with what was typed, then a word in it does, then it's anywhere in the name or another name. */
function rank(o: SearchOption, q: string): number {
  const v = norm(o.value);
  if (v.startsWith(q)) return 0;
  if (v.split(/[\s-]/).some((w) => w.startsWith(q))) return 1;
  if ((o.also ?? []).some((a) => norm(a).startsWith(q))) return 2;
  if (v.includes(q) || (o.also ?? []).some((a) => norm(a).includes(q))) return 3;
  return -1;
}

/** A dropdown with a search box at the top, for long lists like countries and states. `top` are shown first under their own
 *  heading (the names the company already uses). With `allowNew`, a name that isn't on the list can still be used. */
export function SearchSelect({ value, onChange, options, top = [], placeholder, searchPlaceholder, topLabel, allLabel, allowNew, invalid, id, ariaLabel }: {
  value: string; onChange: (v: string) => void; options: SearchOption[]; top?: SearchOption[]; placeholder?: string; searchPlaceholder?: string;
  topLabel?: string; allLabel?: string; allowNew?: boolean; invalid?: boolean; id?: string; ariaLabel?: string;
}) {
  const [open, setOpen] = React.useState(false);
  const [q, setQ] = React.useState("");
  const [active, setActive] = React.useState(0);
  const listRef = React.useRef<HTMLDivElement>(null);
  const listId = React.useId();
  const query = norm(q);

  const { groups, flat } = React.useMemo(() => {
    // A name at the top is often also on the full list, which knows its other names ("Bharat" for India).
    const also = new Map(options.map((o) => [norm(o.value), o.also]));
    const first = top.map((o) => (o.also ? o : { ...o, also: also.get(norm(o.value)) }));
    const seen = new Set<string>();
    const uniq = (xs: SearchOption[]) => xs.filter((o) => { const k = norm(o.value); if (!k || seen.has(k)) return false; seen.add(k); return true; });
    let gs: { label?: string; items: SearchOption[] }[];
    if (query) {
      const all = uniq([...first, ...options]);
      const hits = all.map((o) => [o, rank(o, query)] as const).filter(([, r]) => r >= 0).sort((a, b) => a[1] - b[1]).map(([o]) => o);
      gs = [{ items: hits }];
    } else {
      const t = uniq(first);
      gs = [{ label: t.length ? topLabel : undefined, items: t }, { label: t.length ? allLabel : undefined, items: uniq(options) }];
    }
    gs = gs.filter((g) => g.items.length);
    const exact = [...first, ...options].some((o) => norm(o.value) === query || (o.also ?? []).some((a) => norm(a) === query));
    const extra = allowNew && query && !exact ? q.trim().replace(/\s+/g, " ") : null;
    return { groups: gs, flat: [...gs.flatMap((g) => g.items.map((o) => o.value)), ...(extra ? [`\u0000${extra}`] : [])] };
  }, [query, q, top, options, topLabel, allLabel, allowNew]);

  React.useEffect(() => { setActive(0); }, [query]);
  React.useEffect(() => {
    if (!open) return;
    // Start on the current value, so the list opens where it was left.
    if (!query) { const i = flat.findIndex((v) => norm(v) === norm(value)); setActive(Math.max(0, i)); }
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  React.useEffect(() => { listRef.current?.querySelector<HTMLElement>(`[data-i="${active}"]`)?.scrollIntoView({ block: "nearest" }); }, [active, open]);

  const pick = (v: string) => { onChange(v.startsWith("\u0000") ? v.slice(1) : v); setOpen(false); setQ(""); };
  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === "ArrowDown") { e.preventDefault(); setActive((i) => Math.min(flat.length - 1, i + 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setActive((i) => Math.max(0, i - 1)); }
    else if (e.key === "Home" && !q) { e.preventDefault(); setActive(0); }
    else if (e.key === "End" && !q) { e.preventDefault(); setActive(flat.length - 1); }
    else if (e.key === "Enter") { e.preventDefault(); if (flat[active] !== undefined) pick(flat[active]); }
  };

  let i = -1;
  const row = (o: SearchOption) => {
    i += 1; const n = i; const on = norm(o.value) === norm(value);
    return (
      <div key={o.value} id={`${listId}-${n}`} data-i={n} role="option" aria-selected={on} onMouseMove={() => setActive(n)} onClick={() => pick(o.value)}
        className={cn("relative flex cursor-pointer select-none items-center rounded-md py-2 pl-8 pr-3 text-sm", n === active && "bg-surface-hover")}>
        {on && <Check className="absolute left-2.5 size-4 text-primary" />}
        <span className="truncate" translate="no">{o.value}</span>{o.hint && <span className="ml-auto shrink-0 pl-3 text-xs text-fg-subtle">{o.hint}</span>}
      </div>
    );
  };
  const extra = flat[flat.length - 1]?.startsWith("\u0000") ? flat[flat.length - 1].slice(1) : null;

  return (
    <Popover open={open} onOpenChange={(o) => { setOpen(o); if (!o) setQ(""); }} modal>
      <PopoverTrigger asChild>
        <button type="button" id={id} aria-label={ariaLabel} aria-haspopup="listbox" aria-expanded={open} aria-invalid={invalid || undefined}
          className={cn("flex h-9 w-full items-center justify-between gap-2 rounded-md border border-border bg-surface px-3 text-left text-sm shadow-xs transition-[border-color,box-shadow] hover:border-border-strong focus:border-primary focus:outline-none focus:ring-4 focus:ring-[var(--ring)] aria-[invalid=true]:border-danger",
            open && "border-primary ring-4 ring-[var(--ring)]")}>
          {value ? <span className="truncate" translate="no">{value}</span> : <span className="truncate text-fg-subtle">{placeholder}</span>}
          <ChevronDown className="size-4 shrink-0 text-fg-subtle" />
        </button>
      </PopoverTrigger>
      <PopoverContent align="start" sideOffset={6} className="w-[var(--radix-popover-trigger-width)] min-w-[15rem] max-w-[calc(100vw-24px)] p-0"
        onOpenAutoFocus={(e) => { e.preventDefault(); (e.currentTarget as HTMLElement).querySelector("input")?.focus(); }}>
        <div className="relative border-b border-border">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-fg-subtle" />
          <input value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={onKey} placeholder={searchPlaceholder} maxLength={80} autoComplete="off"
            role="combobox" aria-expanded aria-controls={listId} aria-activedescendant={flat.length ? `${listId}-${active}` : undefined} aria-label={searchPlaceholder}
            className="h-10 w-full bg-transparent pl-9 pr-9 text-sm text-fg placeholder:text-fg-subtle focus:outline-none" />
          {q && <button type="button" aria-label="Clear search" onClick={() => setQ("")} className="absolute right-2 top-1/2 grid size-6 -translate-y-1/2 place-items-center rounded-[2px] text-fg-subtle hover:text-fg"><X className="size-3.5" /></button>}
        </div>
        <div ref={listRef} id={listId} role="listbox" aria-label={ariaLabel} className="max-h-64 overflow-y-auto overscroll-contain p-1.5">
          {groups.map((g, gi) => (
            <div key={gi} role="group" aria-label={g.label}>
              {g.label && <p className="px-2.5 pb-1 pt-2 text-[0.6875rem] font-medium uppercase tracking-wide text-fg-subtle">{g.label}</p>}
              {g.items.map(row)}
            </div>
          ))}
          {extra !== null && (() => { i += 1; const n = i; return (
            <div key="new" id={`${listId}-${n}`} data-i={n} role="option" aria-selected={false} onMouseMove={() => setActive(n)} onClick={() => pick(`\u0000${extra}`)}
              className={cn("flex cursor-pointer select-none items-center gap-2 rounded-md py-2 pl-2.5 pr-3 text-sm text-primary", n === active && "bg-surface-hover")}>
              <Plus className="size-4 shrink-0" /><span className="shrink-0">Use</span><span className="truncate" translate="no">“{extra}”</span>
            </div>
          ); })()}
          {!flat.length && <p className="px-2.5 py-3 text-center text-[0.8125rem] text-fg-muted">No matches</p>}
        </div>
        {value && (
          <div className="border-t border-border p-1.5">
            <button type="button" onClick={() => pick("")} className="flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-[0.8125rem] text-fg-muted hover:bg-surface-hover hover:text-fg"><X className="size-3.5" />Clear</button>
          </div>
        )}
      </PopoverContent>
    </Popover>
  );
}
