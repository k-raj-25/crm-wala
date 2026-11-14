"use client";
import { ChevronDown } from "lucide-react";
import * as React from "react";
import { Input, Switch, cn } from "@crm/ui";
import { InlineField } from "./inline-field";
import { isMasked } from "./phone-field";

export function InlineTitle({ value, onSave }: { value: string; onSave: (v: string | null) => Promise<unknown> }) {
  const [edit, setEdit] = React.useState(false); const [v, setV] = React.useState(value);
  React.useEffect(() => setV(value), [value]);
  if (!edit) return <button onClick={() => setEdit(true)} className="-mx-2 max-w-full rounded-lg px-2 text-left transition-colors hover:bg-bg-subtle" aria-label="Edit name">{value}</button>;
  return <Input autoFocus value={v} onChange={(e) => setV(e.target.value)} onBlur={async () => { setEdit(false); if (v.trim() && v !== value) await onSave(v.trim()).catch(() => setV(value)); else setV(value); }} onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); if (e.key === "Escape") { setV(value); setEdit(false); } }} className="h-11 text-2xl font-semibold" />;
}
export const Row = ({ label, children }: { label: string; children: React.ReactNode }) => <div className="grid grid-cols-[110px_1fr] items-center gap-3 py-2 text-sm"><dt className="text-[0.8125rem] text-fg-muted">{label}</dt><dd className="min-w-0">{children}</dd></div>;

export function CustomRow({ def, value, canEdit, onSave }: { def: { label: string; field_type: string; options: string[]; key: string }; value: unknown; canEdit: boolean; onSave: (v: unknown) => Promise<unknown> }) {
  const t = def.field_type;
  if (t === "checkbox") return <Row label={def.label}><Switch checked={!!value} onCheckedChange={(c) => onSave(c)} disabled={!canEdit} aria-label={def.label} /></Row>;
  if (t === "multi_select") { const cur = (value as string[]) ?? []; return <Row label={def.label}><div className="flex flex-wrap gap-1.5">{def.options.map((o) => <button key={o} disabled={!canEdit} onClick={() => onSave(cur.includes(o) ? cur.filter((x) => x !== o) : [...cur, o])} className={cn("rounded-full border px-2.5 py-0.5 text-xs", cur.includes(o) ? "border-primary bg-primary-soft text-primary" : "border-border text-fg-subtle")}>{o}</button>)}</div></Row>; }
  const type = { number: "number", currency: "number", date: "date", url: "url", email: "email", phone: "tel" }[t] ?? "text";
  return <InlineField label={def.label} type={type} value={value as string} options={t === "dropdown" ? def.options.map((o) => [o, o]) : undefined} onSave={(v) => onSave(v === null ? null : type === "number" ? Number(v) : v)} editable={canEdit && !(t === "phone" && isMasked(value))} />;
}

/** Whether a block of the lead page is opened. Each person's choice is kept in their browser, so a rep who likes a block open finds it open on the next lead too. */
export function useFold(key: string, def = false) {
  const [open, setOpen] = React.useState(def);
  React.useEffect(() => { try { const v = localStorage.getItem(`fold:${key}`); if (v === "1" || v === "0") setOpen(v === "1"); } catch { /* private window: just not remembered */ } }, [key]);
  const set = React.useCallback((o: boolean) => { setOpen(o); try { localStorage.setItem(`fold:${key}`, o ? "1" : "0"); } catch { /* not remembered */ } }, [key]);
  return [open, set] as const;
}

/** A card that starts closed and shows one line of what is inside (`peek`); the header opens it. Buttons in `actions` stay usable while it is closed. */
export function FoldCard({ fold, card, title, icon, count, peek, actions, defaultOpen = false, bare, children }: {
  fold: string; card?: string; title: React.ReactNode; icon?: React.ReactNode; count?: number; peek?: React.ReactNode; actions?: React.ReactNode; defaultOpen?: boolean;
  /** always open, with no fold button (when it already sits in its own tab) */ bare?: boolean; children: React.ReactNode;
}) {
  const [open, setOpen] = useFold(fold, defaultOpen); const body = React.useId();
  if (bare) return (
    <section className="rounded-xl border border-border bg-surface shadow-xs" data-card={card ?? fold} data-open="">
      <div className="flex items-center gap-2.5 px-4 py-2.5">
        {icon && <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-primary-soft text-primary [&>svg]:size-4">{icon}</span>}
        <h3 className="flex min-w-0 flex-1 items-center gap-1.5 text-[0.9375rem] font-semibold leading-tight"><span className="truncate">{title}</span>{count !== undefined && <span className="font-normal text-fg-subtle">({count})</span>}</h3>
        {actions}
      </div>
      <div className="border-t border-border/60 px-4 pb-3 pt-3">{children}</div>
    </section>
  );
  return (
    <section className="rounded-xl border border-border bg-surface shadow-xs" data-card={card ?? fold} data-open={open ? "" : undefined}>
      <div className="flex items-center gap-2 py-2 pl-2 pr-3">
        <button type="button" aria-expanded={open} aria-controls={body} onClick={() => setOpen(!open)} className="flex min-w-0 flex-1 items-center gap-2.5 rounded-lg px-2 py-1.5 text-left transition-colors hover:bg-surface-hover">
          {icon && <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-primary-soft text-primary [&>svg]:size-4">{icon}</span>}
          <span className="min-w-0 flex-1">
            <span className="flex items-center gap-1.5 text-[0.9375rem] font-semibold leading-tight"><span className="truncate">{title}</span>{count !== undefined && <span className="font-normal text-fg-subtle">({count})</span>}</span>
            {!open && peek && <span className="mt-0.5 block truncate text-xs text-fg-muted">{peek}</span>}
          </span>
          <ChevronDown className={cn("size-4 shrink-0 text-fg-subtle transition-transform", open && "rotate-180")} />
        </button>
        {actions}
      </div>
      {open && <div id={body} className="border-t border-border/60 px-4 pb-3 pt-3">{children}</div>}
    </section>
  );
}

/** One fact of a summary card: a small label over its value. */
export const Fact = ({ label, children, wide }: { label: string; children: React.ReactNode; wide?: boolean }) => (
  <div className={cn("min-w-0", wide && "col-span-2")}><dt className="text-xs text-fg-subtle">{label}</dt><dd className="mt-0.5 min-w-0 break-words text-sm font-medium">{children}</dd></div>
);

/** A card that shows a short summary first; "Show all" swaps it for every field, ready to edit, and "Show less" folds it back. */
export function Glance({ fold, title, icon, actions, summary, empty, more = "Show all", children }: {
  fold: string; title: string; icon: React.ReactNode; actions?: React.ReactNode; summary: React.ReactNode; empty?: boolean; more?: string; children: React.ReactNode;
}) {
  const [all, setAll] = useFold(fold); const body = React.useId();
  return (
    <section className="rounded-xl border border-border bg-surface shadow-xs" data-card={fold} data-open={all ? "" : undefined}>
      <div className="flex items-center gap-2.5 px-4 py-2.5">
        <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-primary-soft text-primary [&>svg]:size-4">{icon}</span>
        <h3 className="min-w-0 flex-1 truncate text-[0.9375rem] font-semibold">{title}</h3>
        {actions}
      </div>
      <div id={body} className={cn("border-t border-border/60 px-4", all ? "pb-2 pt-1" : "py-3")}>{all ? children : summary}</div>
      <button type="button" aria-expanded={all} aria-controls={body} onClick={() => setAll(!all)} data-more className="flex w-full items-center justify-center gap-1 rounded-b-xl border-t border-border/60 px-4 py-2 text-xs font-medium text-primary transition-colors hover:bg-surface-hover">
        {all ? "Show less" : empty ? "Add details" : more}<ChevronDown className={cn("size-3.5 transition-transform", all && "rotate-180")} />
      </button>
    </section>
  );
}
