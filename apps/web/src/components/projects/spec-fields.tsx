"use client";
import { useQuery } from "@tanstack/react-query";
import { ChevronDown } from "lucide-react";
import * as React from "react";
import { Input, Textarea, cn } from "@crm/ui";
import { api } from "@/lib/api";

export type SpecCatalog = {
  sections: { id: string; num: string; title: string; desc: string; fields: { key: string; label: string; hint?: string }[] }[];
  notes: { key: string; label: string; hint?: string }[];
};

/** The fields shared by the project form, the details popup and the comparison PDF (kept on the server so they can't drift apart). */
export const useSpecCatalog = () =>
  useQuery({ queryKey: ["project-spec-fields"], staleTime: 60 * 60_000, queryFn: () => api.get<SpecCatalog>("/api/v1/projects/spec-fields") });

export const filledSpecs = (specs: Record<string, string> | undefined) => Object.values(specs ?? {}).filter((x) => x?.trim()).length;

/** Distances, charges, lifestyle and investment outlook, plus pros and cons. Every box is optional; empty ones are left out of the comparison. */
export function SpecFields({ specs, onChange }: { specs: Record<string, string>; onChange: (s: Record<string, string>) => void }) {
  const cat = useSpecCatalog();
  const [open, setOpen] = React.useState<string | null>(null);
  const set = (k: string, v: string) => onChange({ ...specs, [k]: v });
  if (cat.isLoading) return <p className="text-xs text-fg-muted">Loading comparison fields…</p>;
  if (!cat.data) return <p className="text-xs text-danger">Couldn’t load the comparison fields. Reload the page to try again.</p>;
  const count = (ids: string[]) => ids.filter((k) => specs[k]?.trim()).length;
  return (
    <div className="space-y-2">
      {cat.data.sections.map((s) => {
        const n = count(s.fields.map((f) => f.key));
        const isOpen = open === s.id;
        return (
          <div key={s.id} className="rounded-lg border border-border">
            <button type="button" aria-expanded={isOpen} onClick={() => setOpen(isOpen ? null : s.id)} className="flex w-full items-center gap-3 px-3 py-2.5 text-left">
              <span className="min-w-0 flex-1"><span className="block text-sm font-medium">{s.title}</span><span className="block truncate text-xs text-fg-muted">{s.desc}</span></span>
              <span className={cn("shrink-0 rounded-full px-2 py-0.5 text-xs tabular-nums", n ? "bg-primary-soft text-primary" : "bg-bg-subtle text-fg-subtle")}>{n} of {s.fields.length}</span>
              <ChevronDown className={cn("size-4 shrink-0 text-fg-subtle transition-transform", isOpen && "rotate-180")} />
            </button>
            {isOpen && (
              <div className="grid gap-3 border-t border-border p-3 sm:grid-cols-2">
                {s.fields.map((f) => (
                  <label key={f.key} className="block">
                    <span className="mb-1 block text-xs font-medium text-fg-muted">{f.label}</span>
                    <Input value={specs[f.key] ?? ""} onChange={(e) => set(f.key, e.target.value)} maxLength={200} placeholder={f.hint} />
                  </label>
                ))}
              </div>
            )}
          </div>
        );
      })}
      <div className="grid gap-3 sm:grid-cols-2">
        {cat.data.notes.map((f) => (
          <label key={f.key} className="block">
            <span className="mb-1 block text-xs font-medium text-fg-muted">{f.label}</span>
            <Textarea rows={3} value={specs[f.key] ?? ""} onChange={(e) => set(f.key, e.target.value)} maxLength={1000} placeholder={f.hint} />
          </label>
        ))}
      </div>
    </div>
  );
}

/** Read-only view of what has been filled in, for the project's details popup. */
export function SpecList({ specs }: { specs: Record<string, string> | undefined }) {
  const cat = useSpecCatalog();
  if (!cat.data || !filledSpecs(specs)) return null;
  const blocks = cat.data.sections.map((s) => ({ ...s, rows: s.fields.filter((f) => specs?.[f.key]?.trim()) })).filter((s) => s.rows.length);
  const notes = cat.data.notes.filter((f) => specs?.[f.key]?.trim());
  return (
    <>
      {blocks.map((s) => (
        <div key={s.id}>
          <h2 className="mb-2 text-xs font-medium uppercase tracking-wide text-fg-muted">{s.title}</h2>
          <dl className="grid gap-x-6 gap-y-2 sm:grid-cols-2">
            {s.rows.map((f) => <div key={f.key} className="flex items-baseline justify-between gap-3 border-b border-border/60 pb-1.5 text-sm"><dt className="text-fg-muted">{f.label}</dt><dd className="text-right font-medium [overflow-wrap:anywhere]">{specs![f.key]}</dd></div>)}
          </dl>
        </div>
      ))}
      {notes.length > 0 && (
        <div className="grid gap-3 sm:grid-cols-2">
          {notes.map((f) => <div key={f.key}><h2 className="mb-1 text-xs font-medium uppercase tracking-wide text-fg-muted">{f.label}</h2><p className="whitespace-pre-line text-sm [overflow-wrap:anywhere]">{specs![f.key]}</p></div>)}
        </div>
      )}
    </>
  );
}
