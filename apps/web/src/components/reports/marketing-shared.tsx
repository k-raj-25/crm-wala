"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Download, FileSpreadsheet, UploadCloud, XCircle } from "lucide-react";
import * as React from "react";
import { Button, Dialog, DialogContent, DialogFooter, Field, Input, NativeSelect, PriceInput, Switch, Textarea, cn, formatMoney, formatNumber, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { label as sourceLabel, SOURCES } from "@/lib/constants";

export type FeedState = { provider: string; status: string; last_synced_at?: string | null; last_error?: string | null; account?: string | null } | null;
export type Platform = {
  id: string; key: string; name: string; kind: string; kind_label: string; lead_sources: string[]; active: boolean; position: number; builtin: boolean;
  spend_feed: FeedState; lead_feed: FeedState;
};
export type Spend = {
  id: string; platform_id: string; platform: string; start_date: string; end_date: string; campaign: string; amount: number | null; impressions: number | null;
  clicks: number | null; messages: number | null; platform_leads: number | null; origin: string; note: string | null; import_batch: string | null;
};
export type Budget = { id: string; platform_id: string; platform: string; start_date: string; end_date: string; amount: number; note: string | null };
export type MarketingSettings = { revenue_basis: "deal_value" | "commission"; commission_pct: number };

export const KIND_OPTIONS = [["ads", "Online ads"], ["portal", "Property portal"], ["seo", "SEO & website"], ["social", "Social media"], ["offline", "Offline (print, hoardings, events)"], ["other", "Other"]] as const;
export const ORIGIN: Record<string, string> = { manual: "Typed in", import: "Imported", meta_ads: "Meta Ads (automatic)", google_analytics: "Google Analytics (automatic)" };

export const usePlatforms = () => useQuery({ queryKey: ["marketing", "platforms"], queryFn: () => api.get<{ platforms: Platform[]; kinds: Record<string, string> }>("/api/v1/marketing/platforms"), staleTime: 60_000 });

/** A platform keeps its colour wherever it appears: its place in the full list picks one of the eight series colours. */
export function platformColor(platforms: { key: string }[] | undefined, key: string) {
  const i = Math.max(platforms?.findIndex((p) => p.key === key) ?? 0, 0);
  return `var(--series-${(i % 8) + 1})`;
}

export const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
export const lastOfMonth = (d: Date) => new Date(d.getFullYear(), d.getMonth() + 1, 0);
export const dayLabel = (s: string) => new Date(`${s}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
export const rangeLabel = (a: string, b: string) => {
  if (a === b) return dayLabel(a);
  const da = new Date(`${a}T00:00:00`), db = new Date(`${b}T00:00:00`);
  if (da.getFullYear() !== db.getFullYear()) return `${dayLabel(a)} → ${dayLabel(b)}`;
  const tail = dayLabel(b);
  return da.getMonth() === db.getMonth() ? `${da.getDate()}–${tail}` : `${da.toLocaleDateString("en-IN", { day: "numeric", month: "short" })} – ${tail}`;
};
export const num = (v: number | null | undefined) => (v == null ? "—" : formatNumber(v));

export function useInvalidateMarketing() {
  const qc = useQueryClient();
  return () => qc.invalidateQueries({ queryKey: ["marketing"] });
}

const numOrNull = (s: string) => (s.trim() === "" ? null : Number(s.replace(/[^\d.]/g, "")));

/** Type in what a platform cost and showed for one day, or for a longer stretch such as a monthly portal package. */
export function SpendDialog({ open, onOpenChange, platforms, initial, currency }: {
  open: boolean; onOpenChange: (o: boolean) => void; platforms: Platform[]; initial?: Partial<Spend> | null; currency: string;
}) {
  const toast = useToast(); const refresh = useInvalidateMarketing();
  const today = iso(new Date());
  const blank = { platform_id: platforms.find((p) => p.active)?.id ?? "", start_date: today, end_date: "", campaign: "", amount: "", impressions: "", clicks: "", messages: "", platform_leads: "", note: "" };
  const [f, setF] = React.useState(blank); const [period, setPeriod] = React.useState(false);
  const [busy, setBusy] = React.useState(false); const [err, setErr] = React.useState<string | null>(null);
  React.useEffect(() => {
    if (!open) return;
    setErr(null);
    if (initial) {
      const s = (v: unknown) => (v == null ? "" : String(v));
      setF({ ...blank, ...Object.fromEntries(Object.entries(initial).map(([k, v]) => [k, s(v)])), end_date: initial.end_date && initial.end_date !== initial.start_date ? initial.end_date : "" });
      setPeriod(!!initial.end_date && initial.end_date !== initial.start_date);
    } else { setF(blank); setPeriod(false); }
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const set = (k: keyof typeof blank) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setF((x) => ({ ...x, [k]: e.target.value }));
  const editing = !!initial?.id;
  const save = async () => {
    setBusy(true); setErr(null);
    const body = { platform_id: f.platform_id, start_date: f.start_date, end_date: period && f.end_date ? f.end_date : null, campaign: f.campaign || null, amount: numOrNull(f.amount),
      impressions: numOrNull(f.impressions), clicks: numOrNull(f.clicks), messages: numOrNull(f.messages), platform_leads: numOrNull(f.platform_leads), note: f.note || null };
    try {
      const r = editing ? await api.patch<Spend>(`/api/v1/marketing/spend/${initial!.id}`, body) : await api.post<Spend & { updated_existing?: boolean }>("/api/v1/marketing/spend", body);
      refresh(); onOpenChange(false);
      toast.success((r as { updated_existing?: boolean }).updated_existing ? "Updated the entry for those dates" : editing ? "Entry saved" : "Spend added", r.amount != null ? formatMoney(r.amount, currency) : undefined);
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent size="md" title={editing ? "Change spend" : "Add spend"} description="Fill in only what you know. Anything left empty shows as “Not added” in Reports, never as zero.">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Platform" className="sm:col-span-2"><NativeSelect value={f.platform_id} onChange={set("platform_id")}>{platforms.filter((p) => p.active || p.id === f.platform_id).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</NativeSelect></Field>
          <div className="flex items-center justify-between gap-3 sm:col-span-2"><span className="text-sm text-fg-muted">{period ? "For a period, such as a monthly package" : "For one day"}</span><label className="flex items-center gap-2 text-sm"><Switch checked={period} onCheckedChange={setPeriod} aria-label="For a period" /> Period</label></div>
          <Field label={period ? "From" : "Date"}><Input type="date" value={f.start_date} onChange={set("start_date")} /></Field>
          {period ? <Field label="To"><Input type="date" value={f.end_date} min={f.start_date} onChange={set("end_date")} /></Field> : <div className="hidden sm:block" />}
          <Field label="Money spent" hint={currency === "INR" ? "In rupees" : undefined}><PriceInput value={f.amount} onValueChange={(v) => setF((x) => ({ ...x, amount: v }))} placeholder="Not added" /></Field>
          <Field label="Campaign or package" hint="Optional"><Input value={f.campaign} onChange={set("campaign")} placeholder="Diwali 2 BHK launch" maxLength={200} /></Field>
          <Field label="Impressions / views"><Input inputMode="numeric" value={f.impressions} onChange={set("impressions")} placeholder="Not added" /></Field>
          <Field label="Clicks"><Input inputMode="numeric" value={f.clicks} onChange={set("clicks")} placeholder="Not added" /></Field>
          <Field label="Messages from the ad" hint="WhatsApp or Messenger chats started"><Input inputMode="numeric" value={f.messages} onChange={set("messages")} placeholder="Not added" /></Field>
          <Field label="Leads the platform counted" hint="Your CRM counts its own leads too"><Input inputMode="numeric" value={f.platform_leads} onChange={set("platform_leads")} placeholder="Not added" /></Field>
          <Field label="Note" className="sm:col-span-2"><Textarea rows={2} value={f.note} onChange={set("note")} maxLength={300} /></Field>
        </div>
        {err && <p role="alert" className="mt-3 text-sm text-danger">{err}</p>}
        <DialogFooter><Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button><Button onClick={save} loading={busy} disabled={!f.platform_id || !f.start_date}>Save</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export function BudgetDialog({ open, onOpenChange, platforms, initial }: { open: boolean; onOpenChange: (o: boolean) => void; platforms: Platform[]; initial?: Budget | null }) {
  const toast = useToast(); const refresh = useInvalidateMarketing();
  const now = new Date(); const first = iso(new Date(now.getFullYear(), now.getMonth(), 1)); const last = iso(lastOfMonth(now));
  const [f, setF] = React.useState({ platform_id: "", start_date: first, end_date: last, amount: "", note: "" });
  const [busy, setBusy] = React.useState(false); const [err, setErr] = React.useState<string | null>(null);
  React.useEffect(() => { if (open) { setErr(null); setF(initial ? { platform_id: initial.platform_id, start_date: initial.start_date, end_date: initial.end_date, amount: String(initial.amount), note: initial.note ?? "" } : { platform_id: platforms.find((p) => p.active)?.id ?? "", start_date: first, end_date: last, amount: "", note: "" }); } }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const month = f.start_date.slice(0, 7);
  const pickMonth = (m: string) => { if (!m) return; const [y, mo] = m.split("-").map(Number); setF((x) => ({ ...x, start_date: iso(new Date(y, mo - 1, 1)), end_date: iso(new Date(y, mo, 0)) })); };
  const save = async () => {
    setBusy(true); setErr(null);
    try {
      const body = { ...f, amount: Number(f.amount), note: f.note || null };
      if (initial) await api.patch(`/api/v1/marketing/budgets/${initial.id}`, body); else await api.post("/api/v1/marketing/budgets", body);
      refresh(); onOpenChange(false); toast.success(initial ? "Budget saved" : "Budget added");
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent size="sm" title={initial ? "Change budget" : "Set a budget"} description="How much you plan to spend on one platform. Reports show what's spent and what's left.">
        <div className="space-y-4">
          <Field label="Platform"><NativeSelect value={f.platform_id} onChange={(e) => setF({ ...f, platform_id: e.target.value })}>{platforms.filter((p) => p.active || p.id === f.platform_id).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</NativeSelect></Field>
          <Field label="Month" hint="Or pick exact dates below"><Input type="month" value={month} onChange={(e) => pickMonth(e.target.value)} /></Field>
          <div className="grid grid-cols-2 gap-3"><Field label="From"><Input type="date" value={f.start_date} onChange={(e) => setF({ ...f, start_date: e.target.value })} /></Field><Field label="To"><Input type="date" value={f.end_date} min={f.start_date} onChange={(e) => setF({ ...f, end_date: e.target.value })} /></Field></div>
          <Field label="Budget"><PriceInput value={f.amount} onValueChange={(v) => setF({ ...f, amount: v })} placeholder="50,000" /></Field>
          <Field label="Note"><Input value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} maxLength={300} /></Field>
        </div>
        {err && <p role="alert" className="mt-3 text-sm text-danger">{err}</p>}
        <DialogFooter><Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button><Button onClick={save} loading={busy} disabled={!f.platform_id || !Number(f.amount) || !f.start_date || !f.end_date}>Save</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

type ImportResult = { ok: boolean; columns: Record<string, string>; labels?: Record<string, string>; errors: { row: number; message: string }[]; rows: number; created: number; updated: number;
  preview: Record<string, string | number | null>[]; batch: string | null };
const FIELD_NAMES: Record<string, string> = { start_date: "Date", end_date: "End date", month: "Month", platform: "Platform", campaign: "Campaign", amount: "Money spent", impressions: "Impressions", clicks: "Clicks", messages: "Messages", platform_leads: "Leads (platform)", note: "Note" };

/** Upload an ad or portal report (CSV or Excel): see what will be read first, then import. Re-importing the same file updates, never doubles. */
export function ImportDialog({ open, onOpenChange, platforms, currency }: { open: boolean; onOpenChange: (o: boolean) => void; platforms: Platform[]; currency: string }) {
  const toast = useToast(); const refresh = useInvalidateMarketing();
  const [file, setFile] = React.useState<File | null>(null); const [pid, setPid] = React.useState("");
  const [check, setCheck] = React.useState<ImportResult | null>(null); const [busy, setBusy] = React.useState(false); const [err, setErr] = React.useState<string | null>(null);
  const input = React.useRef<HTMLInputElement>(null);
  React.useEffect(() => { if (open) { setFile(null); setPid(""); setCheck(null); setErr(null); } }, [open]);
  const send = async (dry: boolean, f = file, p = pid) => {
    if (!f) return;
    setBusy(true); setErr(null);
    const fd = new FormData(); fd.append("file", f); if (p) fd.append("platform_id", p); if (dry) fd.append("dry_run", "1");
    try {
      const r = await api.upload<ImportResult>("/api/v1/marketing/spend/import", fd);
      if (dry) { setCheck(r); return; }
      refresh(); onOpenChange(false);
      const undo = r.batch ? () => api.delete(`/api/v1/marketing/spend?batch=${r.batch}`).then(refresh) : undefined;
      toast.toast({ tone: "success", title: `Imported ${formatNumber(r.rows)} row${r.rows === 1 ? "" : "s"}`, description: `${r.created} new, ${r.updated} updated${r.errors.length ? `, ${r.errors.length} skipped` : ""}.`, ...(undo ? { action: { label: "Undo", onClick: undo } } : {}) });
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const pick = (f: File | null) => { setFile(f); setCheck(null); if (f) void send(true, f, pid); };
  const cell = (k: string, v: string | number | null) => (v == null || v === "" ? <span className="text-fg-subtle">—</span> : k === "amount" ? formatMoney(Number(v), currency, { decimals: Number.isInteger(Number(v)) ? 0 : 2 }) : typeof v === "number" ? formatNumber(v) : v);
  const shown = check ? ["platform", "start_date", "end_date", "campaign", "amount", "impressions", "clicks", "messages", "platform_leads"].filter((k) => k === "platform" || k === "start_date" || check.preview.some((r) => r[k] != null && r[k] !== "")) : [];
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent size="lg" title="Import an ad or portal report" description="Download the report from Meta Ads Manager, Google Ads, 99acres, MagicBricks or your own sheet, as CSV or Excel. We read the date, platform, campaign, spend, impressions, clicks, messages and leads.">
        <div className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-[1fr_auto] sm:items-end">
            <Field label="Platform this file is from" hint="Leave as “From the file” if it has a Platform column"><NativeSelect value={pid} onChange={(e) => { setPid(e.target.value); if (file) void send(true, file, e.target.value); }}><option value="">From the file</option>{platforms.filter((p) => p.active).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</NativeSelect></Field>
            <Button variant="ghost" size="sm" onClick={async () => { const res = await api.raw("GET", "/api/v1/marketing/spend/template.csv"); const u = URL.createObjectURL(await res.blob()); const a = document.createElement("a"); a.href = u; a.download = "marketing-spend-template.csv"; a.click(); URL.revokeObjectURL(u); }}><Download /> Sample sheet</Button>
          </div>
          <button type="button" onClick={() => input.current?.click()} onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); pick(e.dataTransfer.files?.[0] ?? null); }}
            className="flex w-full flex-col items-center gap-2 rounded-xl border-2 border-dashed border-border-strong bg-bg-subtle/40 px-4 py-6 text-center transition-colors hover:border-primary hover:bg-primary-soft/40">
            {file ? <FileSpreadsheet className="size-7 text-primary" /> : <UploadCloud className="size-7 text-fg-subtle" />}
            <span className="text-sm font-medium">{file ? file.name : "Choose a CSV or Excel file, or drop it here"}</span>
            <span className="text-xs text-fg-subtle">Up to 5,000 rows. Totals at the bottom of an export are skipped.</span>
          </button>
          <input ref={input} type="file" accept=".csv,.xlsx,.xlsm,text/csv" className="hidden" onChange={(e) => pick(e.target.files?.[0] ?? null)} />
          {check && (
            <div className="space-y-3">
              <div className={cn("flex items-start gap-2 rounded-lg p-3 text-sm", check.ok && check.rows ? "bg-success-soft text-success" : "bg-danger-soft text-danger")}>
                {check.ok && check.rows ? <CheckCircle2 className="mt-0.5 size-4 shrink-0" /> : <XCircle className="mt-0.5 size-4 shrink-0" />}
                <span>{check.ok ? (check.rows ? `${formatNumber(check.rows)} row${check.rows === 1 ? "" : "s"} ready: ${check.created} new, ${check.updated} will update an entry you already have.` : "Nothing to import: no row had a date and a figure.") : "This file can't be read yet."}</span>
              </div>
              {Object.keys(check.columns).length > 0 && <p className="text-xs text-fg-muted">Reading: {Object.entries(check.columns).map(([k, v]) => <span key={k} className="mr-2 inline-block"><span className="font-medium text-fg">{FIELD_NAMES[k] ?? k}</span> ← “{v}”</span>)}</p>}
              {check.preview.length > 0 && (
                <div className="max-h-56 overflow-auto rounded-lg border border-border"><table className="w-full text-[0.8125rem]"><thead className="sticky top-0 bg-surface-solid text-left text-xs text-fg-subtle"><tr>{shown.map((k) => <th key={k} className="px-2.5 py-1.5 font-medium">{FIELD_NAMES[k]}</th>)}</tr></thead>
                  <tbody>{check.preview.map((r, i) => <tr key={i} className="border-t border-border">{shown.map((k) => <td key={k} className="tabular whitespace-nowrap px-2.5 py-1.5">{cell(k, r[k])}</td>)}</tr>)}</tbody></table></div>
              )}
              {check.errors.length > 0 && <ul className="max-h-32 space-y-1 overflow-auto text-xs text-danger">{check.errors.map((e, i) => <li key={i}>Row {e.row}: {e.message}</li>)}</ul>}
            </div>
          )}
          {err && <p role="alert" className="text-sm text-danger">{err}</p>}
        </div>
        <DialogFooter><Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button><Button onClick={() => send(false)} loading={busy} disabled={!file || !check?.ok || !check.rows}>Import {check?.rows ? formatNumber(check.rows) : ""} row{check?.rows === 1 ? "" : "s"}</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** Add or change a platform: its name, what kind it is, and which lead sources are its leads. */
export function PlatformDialog({ open, onOpenChange, initial, taken }: { open: boolean; onOpenChange: (o: boolean) => void; initial?: Platform | null; taken: Record<string, string> }) {
  const toast = useToast(); const refresh = useInvalidateMarketing();
  const [f, setF] = React.useState({ name: "", kind: "other", lead_sources: [] as string[], active: true });
  const [extra, setExtra] = React.useState(""); const [busy, setBusy] = React.useState(false); const [err, setErr] = React.useState<string | null>(null);
  React.useEffect(() => { if (open) { setErr(null); setExtra(""); setF(initial ? { name: initial.name, kind: initial.kind, lead_sources: initial.lead_sources, active: initial.active } : { name: "", kind: "other", lead_sources: [], active: true }); } }, [open, initial]);
  const toggle = (s: string) => setF((x) => ({ ...x, lead_sources: x.lead_sources.includes(s) ? x.lead_sources.filter((y) => y !== s) : [...x.lead_sources, s] }));
  const options = Array.from(new Set([...SOURCES, ...f.lead_sources]));
  const save = async () => {
    setBusy(true); setErr(null);
    const body = { ...f, lead_sources: [...f.lead_sources, ...extra.split(",").map((s) => s.trim()).filter(Boolean)] };
    try {
      if (initial) await api.patch(`/api/v1/marketing/platforms/${initial.id}`, body); else await api.post("/api/v1/marketing/platforms", body);
      refresh(); onOpenChange(false); toast.success(initial ? "Platform saved" : "Platform added");
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent size="md" title={initial ? `Change ${initial.name}` : "Add a platform"} description="A platform is anywhere you pay for (or work on) to get enquiries. Its leads are the ones whose Source you tick here.">
        <div className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Name"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="Newspaper ads" maxLength={80} /></Field>
            <Field label="Kind"><NativeSelect value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>{KIND_OPTIONS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</NativeSelect></Field>
          </div>
          <Field label="Leads with these sources count for it" hint="A source can belong to one platform only, so no lead is counted twice.">
            <div className="flex flex-wrap gap-1.5">
              {options.map((s) => {
                const on = f.lead_sources.includes(s); const owner = taken[s] && taken[s] !== initial?.id;
                return <button key={s} type="button" disabled={!!owner && !on} title={owner ? "Already counts for another platform" : undefined} onClick={() => toggle(s)} aria-pressed={on}
                  className={cn("rounded-full border px-2.5 py-1 text-[0.8125rem] transition-colors disabled:cursor-not-allowed disabled:opacity-40", on ? "border-primary bg-primary-soft text-primary" : "border-border bg-surface text-fg-muted hover:text-fg")}>{sourceLabel(s)}</button>;
              })}
            </div>
          </Field>
          <Field label="Other source names" hint="Comma separated, as they appear on your leads"><Input value={extra} onChange={(e) => setExtra(e.target.value)} placeholder="newspaper, hoarding" /></Field>
          <label className="flex items-center justify-between gap-3 text-sm"><span>Show it in Reports</span><Switch checked={f.active} onCheckedChange={(v) => setF({ ...f, active: v })} aria-label="Show in Reports" /></label>
        </div>
        {err && <p role="alert" className="mt-3 text-sm text-danger">{err}</p>}
        <DialogFooter><Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button><Button onClick={save} loading={busy} disabled={!f.name.trim()}>Save</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
