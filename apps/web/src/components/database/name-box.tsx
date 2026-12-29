"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import * as React from "react";
import { Input, Popover, PopoverAnchor, PopoverContent, Spinner, cn, useDebounce, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { databaseProjectQuery } from "@/lib/database";
import type { DatabaseProject, DatabaseRow } from "@/lib/database";

/** The project's name, with matching projects from the Database under it. Typing a new name works as in any box. */
export function DatabaseNameBox({ value, onChange, onPick, ...field }: { value: string; onChange: (v: string) => void; onPick: (p: DatabaseProject) => void } & Omit<React.ComponentProps<typeof Input>, "value" | "onChange">) {
  const qc = useQueryClient(); const toast = useToast(); const listId = React.useId();
  const [typing, setTyping] = React.useState(false); // only typing opens the list, not a name that was filled in
  const [active, setActive] = React.useState(-1);
  const [busy, setBusy] = React.useState<string | null>(null);
  const q = useDebounce(value.trim(), 350);
  const found = useQuery({ queryKey: ["database", "suggest", q], enabled: typing && q.length > 1, staleTime: 5 * 60_000, queryFn: () => api.get<DatabaseRow[]>("/api/v1/database/projects", { q, suggest: 1 }) }).data ?? [];
  const open = typing && q.length > 1 && found.length > 0;
  React.useEffect(() => setActive(-1), [q]);

  const pick = async (row: DatabaseRow) => {
    setBusy(row.id);
    try { onPick(await qc.fetchQuery(databaseProjectQuery(row.id))); setTyping(false); } catch (e) { toast.error("Couldn't fill in the details", (e as Error).message); } finally { setBusy(null); }
  };
  const onKey = (e: React.KeyboardEvent) => {
    if (!open) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); setActive((i) => (i + (e.key === "ArrowDown" ? 1 : i < 0 ? 0 : -1) + found.length) % found.length); }
    else if (e.key === "Enter" && found[active]) { e.preventDefault(); void pick(found[active]); }
    else if (e.key === "Tab") setTyping(false);
  };
  return (
    <Popover open={open} onOpenChange={(o) => !o && setTyping(false)}>
      <PopoverAnchor asChild><div>
        <Input {...field} value={value} onChange={(e) => { setTyping(true); onChange(e.target.value); }} onKeyDown={onKey} autoComplete="off"
          role="combobox" aria-expanded={open} aria-controls={listId} aria-autocomplete="list" aria-activedescendant={open && active >= 0 ? `${listId}-${active}` : undefined} />
      </div></PopoverAnchor>
      <PopoverContent sideOffset={6} className="w-[var(--radix-popover-trigger-width)] p-1.5" onOpenAutoFocus={(e) => e.preventDefault()}>
        <p className="px-2.5 pb-1 pt-1.5 text-xs text-fg-muted">In the Database. Pick one to fill in its details.</p>
        <ul id={listId} role="listbox" aria-label="Projects in the Database">
          {found.map((p, i) => (
            <li key={p.id} id={`${listId}-${i}`} role="option" aria-selected={i === active} onMouseMove={() => setActive(i)} onMouseDown={(e) => e.preventDefault()} onClick={() => !busy && pick(p)}
              className={cn("flex cursor-pointer select-none items-center gap-2 rounded-md px-2.5 py-2", i === active && "bg-surface-hover")}>
              <span className="min-w-0 flex-1" translate="no"><span className="block truncate text-sm font-medium">{p.name}</span><span className="block truncate text-xs text-fg-muted">{[p.sector, p.developer].filter(Boolean).join(" · ") || p.market}</span></span>
              {busy === p.id && <Spinner />}
            </li>
          ))}
        </ul>
      </PopoverContent>
    </Popover>
  );
}
