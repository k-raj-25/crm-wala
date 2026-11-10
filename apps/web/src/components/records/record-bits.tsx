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

/** A titled block of a record that folds away (native <details>, so it works without script and keeps its state while the page stays open). */
export function Collapse({ title, children, actions, defaultOpen = true, count }: { title: React.ReactNode; children: React.ReactNode; actions?: React.ReactNode; defaultOpen?: boolean; count?: number }) {
  return (
    <details open={defaultOpen} className="group/c rounded-xl border border-border bg-surface shadow-xs">
      <summary className="flex cursor-pointer list-none items-center justify-between gap-2 rounded-xl px-4 py-3 [&::-webkit-details-marker]:hidden">
        <span className="flex min-w-0 items-center gap-1.5 text-[0.9375rem] font-semibold"><span className="truncate">{title}</span>{count !== undefined && <span className="text-fg-subtle">({count})</span>}<ChevronDown className="size-4 shrink-0 text-fg-subtle transition-transform group-open/c:rotate-180" /></span>
        {actions && <span onClick={(e) => e.stopPropagation()}>{actions}</span>}
      </summary>
      <div className="border-t border-border/60 px-4 pb-3 pt-1">{children}</div>
    </details>
  );
}
