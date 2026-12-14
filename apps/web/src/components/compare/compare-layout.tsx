"use client";
import { AnimatePresence, motion } from "framer-motion";
import { Check, ChevronDown } from "lucide-react";
import * as React from "react";
import { cn } from "@crm/ui";

/** The comparison report layout shared by Flats and Societies: a dark title band, a picker panel, a dark column bar and
 *  numbered sections that fold open and shut. Colours come from the app's tokens; the two dark bands use fixed slate so
 *  they read the same in light and dark themes. */

export type CompareRow = { key: string; label: string; hint?: string; values: string[]; best: number[]; notes?: (string | null)[]; tones?: (string | null)[]; sub?: string };

/** Columns: the label column, then one per item, then an empty slot when another can still be added. */
export const gridCols = (n: number, slot: boolean) => ({ gridTemplateColumns: `minmax(7.5rem, 11rem) repeat(${n + (slot ? 1 : 0)}, minmax(10.5rem, 1fr))` });

export function CompareHero({ tag, title, subtitle, pick, actions }: { tag: string; title: React.ReactNode; subtitle: string; pick?: { name: string; score: number } | null; actions?: React.ReactNode }) {
  return (
    <section className="rounded-xl bg-slate-950 p-5 text-white shadow-sm ring-1 ring-white/10 sm:p-6">
      <div className="flex flex-col gap-5 lg:flex-row lg:items-center lg:justify-between">
        <div className="min-w-0">
          <span className="inline-flex rounded-md border border-primary/40 bg-primary/15 px-2 py-0.5 text-[0.6875rem] font-semibold uppercase tracking-wide text-indigo-200">{tag}</span>
          <h2 className="mt-3 text-xl font-semibold tracking-tight sm:text-2xl [overflow-wrap:anywhere]">{title}</h2>
          <p className="mt-1 text-sm text-slate-300">{subtitle}</p>
        </div>
        <div className="flex shrink-0 flex-col gap-2 lg:w-72">
          {pick && (
            <div className="flex items-center justify-between gap-3 rounded-lg border border-white/10 bg-white/5 px-4 py-3">
              <div className="min-w-0"><p className="text-sm font-semibold">Best overall pick</p><p className="truncate text-sm text-slate-300">{pick.name}</p></div>
              <div className="text-right"><p className="text-2xl font-bold tabular-nums text-emerald-400">{pick.score}</p><p className="text-[0.625rem] font-semibold uppercase tracking-wide text-slate-400">Score</p></div>
            </div>
          )}
          {actions && <div className="flex flex-wrap gap-2 [&>*]:flex-1">{actions}</div>}
        </div>
      </div>
    </section>
  );
}

/** The left-hand caption of a picker row: "SELECT SOCIETIES / Add up to 4 to compare". */
export function PickerLabel({ title, hint }: { title: string; hint: string }) {
  return <div className="pr-3"><p className="text-xs font-semibold uppercase tracking-wide text-fg-muted">{title}</p><p className="mt-0.5 text-xs text-fg-subtle">{hint}</p></div>;
}

/** The dark bar naming each column, with what it is compared on underneath. */
export function ParamBar({ cols, items, empty }: { cols: React.CSSProperties; items: { key: string; name: string; sub?: string | null }[]; empty?: string | null }) {
  return (
    <div className="grid items-center gap-x-4 rounded-xl bg-slate-950 px-4 py-3.5 text-white ring-1 ring-white/10" style={cols}>
      <p className="text-xs font-semibold uppercase tracking-wide">Parameter</p>
      {items.map((x) => (
        <div key={x.key} className="min-w-0"><p className="truncate text-sm font-semibold uppercase tracking-wide">{x.name}</p>{x.sub && <p className="truncate text-[0.6875rem] text-indigo-200">{x.sub}</p>}</div>
      ))}
      {empty && <p className="text-sm font-semibold uppercase tracking-wide text-slate-500">{empty}</p>}
    </div>
  );
}

/** A numbered section that folds open and shut, like "01 / Project overview". */
export function Section({ n, title, open, onToggle, children, right }: { n?: number; title: string; open: boolean; onToggle: () => void; children: React.ReactNode; right?: React.ReactNode }) {
  const id = React.useId();
  return (
    <section className="overflow-hidden rounded-xl border border-border bg-surface shadow-xs">
      <div className="flex items-center gap-3 bg-bg-subtle/60 px-4 sm:px-5">
        <button type="button" onClick={onToggle} aria-expanded={open} aria-controls={id} className="flex min-h-12 flex-1 items-center justify-between gap-3 text-left">
          <span className="text-xs font-semibold uppercase tracking-wide text-primary">{n != null && `${String(n).padStart(2, "0")} / `}{title}</span>
          <ChevronDown className={cn("size-4 shrink-0 text-fg-muted transition-transform", open && "rotate-180")} />
        </button>
        {right}
      </div>
      <AnimatePresence initial={false}>
        {open && (
          <motion.div id={id} initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} transition={{ duration: 0.2, ease: [0.2, 0, 0, 1] }} className="overflow-hidden">
            <div className="border-t border-border px-4 py-2 sm:px-5">{children}</div>
          </motion.div>
        )}
      </AnimatePresence>
    </section>
  );
}

export function SubHead({ children }: { children: React.ReactNode }) {
  return <p className="pb-1 pt-4 text-[0.6875rem] font-semibold uppercase tracking-wide text-fg-subtle">{children}</p>;
}

const TONE: Record<string, string> = { good: "text-success", warn: "text-warning", bad: "text-danger" };

/** One parameter row: label (+ hint) then a cell per column. The best value is green with a tick. */
export function ParamRow({ row, cols, cells, slot, render }: {
  row: CompareRow; cols: React.CSSProperties; cells: ({ i: number } | null)[]; slot: boolean;
  render?: (v: string, i: number) => React.ReactNode;
}) {
  return (
    <div className="grid items-start gap-x-4 border-b border-border py-3 last:border-b-0" style={cols} role="row">
      <div role="rowheader" className="min-w-0"><p className="text-sm text-fg-muted">{row.label}</p>{row.hint && <p className="mt-0.5 text-[0.6875rem] text-fg-subtle">{row.hint}</p>}</div>
      {cells.map((c, k) => {
        if (!c) return <span key={k} className="h-4 w-16 animate-pulse rounded bg-bg-subtle" />;
        const v = row.values[c.i];
        const best = row.best.includes(c.i);
        const note = row.notes?.[c.i];
        const tone = row.tones?.[c.i];
        return (
          <div key={k} role="cell" className={cn("min-w-0 text-sm [overflow-wrap:anywhere]", best && "font-semibold text-success")}>
            <span className="inline-flex max-w-full items-start gap-1">{render ? render(v, c.i) : <span className="min-w-0">{v}</span>}{best && <Check className="mt-0.5 size-3.5 shrink-0" aria-label="best" />}</span>
            {note && <p className={cn("mt-0.5 text-xs font-medium", tone ? TONE[tone] : "text-fg-muted")}>{note}</p>}
          </div>
        );
      })}
      {slot && <span className="text-sm text-fg-subtle">—</span>}
    </div>
  );
}

/** Score out of 25 as a bar: 18+ is strong (green), below is amber. */
export function ScoreBar({ label, value }: { label: string; value: number | null }) {
  const strong = value != null && value >= 18;
  return (
    <div>
      <div className="flex items-baseline justify-between gap-2 text-xs"><span className="text-fg-muted">{label}</span><span className={cn("font-semibold tabular-nums", value == null ? "text-fg-subtle" : strong ? "text-success" : "text-warning")}>{value ?? "—"}<span className="font-normal text-fg-subtle"> / 25</span></span></div>
      <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-bg-subtle"><div className={cn("h-full rounded-full", strong ? "bg-success" : "bg-warning")} style={{ width: `${((value ?? 0) / 25) * 100}%` }} /></div>
    </div>
  );
}

/** A score in a ring, for the verdict cards. */
export function ScoreRing({ value }: { value: number | null }) {
  const r = 18, c = 2 * Math.PI * r;
  return (
    <div className="relative grid size-12 shrink-0 place-items-center">
      <svg viewBox="0 0 44 44" className="absolute inset-0 -rotate-90" aria-hidden><circle cx="22" cy="22" r={r} fill="none" strokeWidth="4" className="stroke-bg-subtle" /><circle cx="22" cy="22" r={r} fill="none" strokeWidth="4" strokeLinecap="round" className="stroke-success" strokeDasharray={c} strokeDashoffset={c * (1 - (value ?? 0) / 100)} /></svg>
      <span className="text-sm font-bold tabular-nums">{value ?? "—"}</span>
    </div>
  );
}
