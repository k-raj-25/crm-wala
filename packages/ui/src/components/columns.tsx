"use client";
import { Columns3, ListChecks, RotateCcw, Search } from "lucide-react";
import * as React from "react";
import { cn } from "../lib/cn";
import { Button } from "./button";
import { Popover, PopoverContent, PopoverTrigger } from "./menus";
import { Checkbox } from "./toggles";

/**
 * Show / hide table columns, remembered per person per table.
 *
 *   const cols = useColumnPrefs("leads", [{ key: "name", label: "Name", locked: true }, { key: "phone", label: "Phone" }, { key: "notes", label: "Notes", off: true }]);
 *   <ColumnsPicker prefs={cols} />
 *   <ColumnsScope prefs={cols}><Table>…<TH col="phone">Phone</TH>…<TD col="phone">…</TD></Table></ColumnsScope>
 *
 * `TH` / `TD` with a `col` key draw nothing while that column is hidden. Only the choice is stored (in this browser, under the
 * signed-in person's id), never any business data. A column added to the table later follows its own default.
 */
export type ColumnDef = {
  key: string;
  label: string;
  /** Always shown (the row's name): can't be switched off. */
  locked?: boolean;
  /** Hidden until the person turns it on. */
  off?: boolean;
};
type Saved = { on: string[]; off: string[] };
export type ColumnPrefs = {
  id: string;
  defs: ColumnDef[];
  isShown: (key: string) => boolean;
  shownCount: number;
  toggle: (key: string, on: boolean) => void;
  showAll: () => void;
  reset: () => void;
  /** True when nothing differs from the table's default columns. */
  isDefault: boolean;
};

const PREFIX = "crm:columns:v1";
const UserKeyCtx = React.createContext<string>("anon");
/** Put once near the root of an app so each person's column choice is kept apart (same browser, different people). */
export function ColumnPrefsProvider({ userKey, children }: { userKey: string | null | undefined; children: React.ReactNode }) {
  return <UserKeyCtx.Provider value={userKey || "anon"}>{children}</UserKeyCtx.Provider>;
}

const read = (k: string): Saved | null => {
  try {
    const raw = localStorage.getItem(k);
    if (!raw) return null;
    const v = JSON.parse(raw);
    return { on: Array.isArray(v?.on) ? v.on.filter((x: unknown) => typeof x === "string") : [], off: Array.isArray(v?.off) ? v.off.filter((x: unknown) => typeof x === "string") : [] };
  } catch { return null; }
};
const write = (k: string, v: Saved | null) => {
  try { if (!v || (!v.on.length && !v.off.length)) localStorage.removeItem(k); else localStorage.setItem(k, JSON.stringify(v)); } catch { /* private mode: the choice just isn't remembered */ }
};

/** `legacyKey`: an older storage key that held the list of shown column keys; read once so nobody loses their old choice. */
export function useColumnPrefs(id: string, defs: ColumnDef[], opts?: { legacyKey?: string }): ColumnPrefs {
  const user = React.useContext(UserKeyCtx);
  const storeKey = `${PREFIX}:${user}:${id}`;
  const [saved, setSaved] = React.useState<Saved>({ on: [], off: [] });
  const savedRef = React.useRef(saved); // always the latest choice, so quick clicks one after another never overwrite each other
  const defsRef = React.useRef(defs); defsRef.current = defs;
  const legacyKey = opts?.legacyKey;
  React.useEffect(() => {
    let v = read(storeKey);
    if (!v && legacyKey) {
      try {
        const old = JSON.parse(localStorage.getItem(legacyKey) ?? "null");
        if (Array.isArray(old)) {
          const d = defsRef.current;
          v = { on: d.filter((c) => c.off && old.includes(c.key)).map((c) => c.key), off: d.filter((c) => !c.off && !c.locked && !old.includes(c.key)).map((c) => c.key) };
          write(storeKey, v);
        }
      } catch { /* ignore */ }
    }
    const next = v ?? { on: [], off: [] };
    savedRef.current = next; setSaved(next);
  }, [storeKey, legacyKey]);

  const shownOf = React.useCallback((s: Saved) => {
    const out = new Set<string>();
    for (const c of defsRef.current) {
      const on = c.locked ? true : s.on.includes(c.key) ? true : s.off.includes(c.key) ? false : !c.off;
      if (on) out.add(c.key);
    }
    return out;
  }, []);
  const shown = React.useMemo(() => shownOf(saved), [saved, shownOf, defs]); // eslint-disable-line react-hooks/exhaustive-deps

  const commit = React.useCallback((next: Saved) => { savedRef.current = next; setSaved(next); write(storeKey, next); }, [storeKey]);
  const toggle = React.useCallback((key: string, on: boolean) => {
    const c = defsRef.current.find((x) => x.key === key); if (!c || c.locked) return;
    const without = (a: string[]) => a.filter((k) => k !== key);
    const cur = savedRef.current;
    const next: Saved = { on: without(cur.on), off: without(cur.off) };
    if (on && c.off) next.on.push(key); // differs from default only when it isn't the default
    if (!on && !c.off) next.off.push(key);
    commit(next);
  }, [commit]);
  const showAll = React.useCallback(() => commit({ on: defsRef.current.filter((c) => c.off && !c.locked).map((c) => c.key), off: [] }), [commit]);
  const reset = React.useCallback(() => commit({ on: [], off: [] }), [commit]);

  return {
    id, defs, toggle, showAll, reset,
    isShown: (k) => shown.has(k) || !defs.some((c) => c.key === k), // unknown keys are never hidden
    shownCount: shown.size,
    isDefault: saved.on.length === 0 && saved.off.length === 0,
  };
}

const ScopeCtx = React.createContext<ColumnPrefs | null>(null);
export function ColumnsScope({ prefs, children }: { prefs: ColumnPrefs; children: React.ReactNode }) {
  return <ScopeCtx.Provider value={prefs}>{children}</ScopeCtx.Provider>;
}
/** Used by TH / TD: false when the cell's column is hidden. */
export function useColumnShown(col?: string) {
  const p = React.useContext(ScopeCtx);
  return !col || !p || p.isShown(col);
}

/** The "Columns" button: reset, select all, Done, a search box and a scrollable checkbox list. */
export function ColumnsPicker({ prefs, className, label = "Columns", iconOnly }: { prefs: ColumnPrefs; className?: string; label?: string; iconOnly?: boolean }) {
  const [open, setOpen] = React.useState(false);
  const [q, setQ] = React.useState("");
  React.useEffect(() => { if (!open) setQ(""); }, [open]);
  const list = prefs.defs.filter((c) => c.label.toLowerCase().includes(q.trim().toLowerCase()));
  const allOn = prefs.defs.every((c) => prefs.isShown(c.key));
  const changed = !prefs.isDefault;
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button variant="secondary" size={iconOnly ? "icon" : "md"} className={className} aria-label={iconOnly ? label : undefined} data-columns-button={prefs.id}>
          <Columns3 />{!iconOnly && label}{!iconOnly && changed && <span className="size-1.5 rounded-full bg-primary" aria-hidden />}
        </Button>
      </PopoverTrigger>
      <PopoverContent align="end" collisionPadding={12} data-columns-panel={prefs.id} className="flex max-h-[var(--radix-popover-content-available-height)] w-[300px] max-w-[calc(100vw-24px)] flex-col p-0">
        <div className="flex shrink-0 items-center gap-1 border-b border-border p-2">
          <Button type="button" variant="ghost" size="icon-sm" onClick={prefs.reset} disabled={prefs.isDefault} aria-label="Reset to default columns" title="Reset to default columns"><RotateCcw /></Button>
          <Button type="button" variant="ghost" size="icon-sm" onClick={prefs.showAll} disabled={allOn} aria-label="Select all columns" title="Select all columns"><ListChecks /></Button>
          <span className="ml-auto pr-1 text-xs text-fg-subtle tabular-nums">{`${prefs.shownCount} of ${prefs.defs.length}`}</span>
          <Button type="button" size="sm" onClick={() => setOpen(false)}>Done</Button>
        </div>
        <div className="shrink-0 p-2 pb-1">
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-fg-subtle" />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search columns..." aria-label="Search columns" autoComplete="off"
              className="h-9 w-full rounded-md border border-border bg-surface pl-8 pr-2 text-sm outline-none transition-[border-color,box-shadow] placeholder:text-fg-subtle focus:border-primary focus:ring-4 focus:ring-[var(--ring)]" />
          </div>
        </div>
        <ul className="max-h-[320px] min-h-0 flex-1 overflow-y-auto p-1.5" role="group" aria-label="Columns">
          {list.length === 0 && <li className="px-2.5 py-4 text-center text-sm text-fg-muted">No columns match</li>}
          {list.map((c) => {
            const on = prefs.isShown(c.key);
            return (
              <li key={c.key}>
                <label className={cn("flex cursor-pointer items-center gap-2.5 rounded-md px-2.5 py-2 text-sm hover:bg-surface-hover", c.locked && "cursor-default opacity-70 hover:bg-transparent")}>
                  <Checkbox checked={on} disabled={c.locked} onCheckedChange={(v) => prefs.toggle(c.key, v)} aria-label={c.label} />
                  <span className="min-w-0 flex-1 truncate">{c.label}</span>
                  {c.locked && <span className="text-[0.6875rem] text-fg-subtle">Always shown</span>}
                </label>
              </li>
            );
          })}
        </ul>
      </PopoverContent>
    </Popover>
  );
}

/** Plain `<th>` / `<td>` that follow the Columns picker, for hand-built tables that don't use the styled Table parts. */
export function Th({ col, ...p }: React.ThHTMLAttributes<HTMLTableCellElement> & { col?: string }) {
  if (!useColumnShown(col)) return null;
  return <th data-col={col} {...p} />;
}
export function Td({ col, ...p }: React.TdHTMLAttributes<HTMLTableCellElement> & { col?: string }) {
  if (!useColumnShown(col)) return null;
  return <td data-col={col} {...p} />;
}

/** A table with its own Columns picker above it: `<ColumnsTable id="users" columns={[…]}>` around a `<Table>` whose `TH` / `TD` carry `col` keys. */
export function ColumnsTable({ id, columns, children, className }: { id: string; columns: ColumnDef[]; children: React.ReactNode; className?: string }) {
  const prefs = useColumnPrefs(id, columns);
  return (
    <ColumnsScope prefs={prefs}>
      <div className={cn("flex justify-end px-3 pb-2 pt-2", className)}><ColumnsPicker prefs={prefs} /></div>
      {children}
    </ColumnsScope>
  );
}
