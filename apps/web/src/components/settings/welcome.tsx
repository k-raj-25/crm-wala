"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Mail, Send } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { Badge, Checkbox, EmptyState, Input, NativeSelect, PriceInput, Skeleton, Switch, Textarea, formatDate, getCurrency, useToast, WhatsAppIcon } from "@crm/ui";
import { api } from "@/lib/api";
import { useWaTemplates, type WaTemplate } from "../whatsapp/whatsapp";
import { Divided, FieldRow, SettingsSection } from "./ui";

type Tpl = Pick<WaTemplate, "name" | "language" | "body" | "body_params" | "param_names" | "header">;
type Rules = { sources: string[]; project_ids: string[]; min_budget: number | null; allow_no_budget: boolean; skip_duplicates: boolean; exclude_tags: string[]; include_imports: boolean };
type Cfg = {
  enabled: boolean; daily_limit: number; rules: Rules;
  whatsapp: { enabled: boolean; template: Tpl | null; params: string[] };
  email: { enabled: boolean; subject: string; body: string };
};
type View = { settings: Cfg; placeholders: Record<string, string>; fallbacks: Record<string, string>; sources: string[]; projects: { id: string; name: string }[] };
type Row = { id: string; lead_id: string; lead_name: string; channel: "whatsapp" | "email"; status: "pending" | "sending" | "sent" | "failed" | "skipped"; detail: string | null; created_at: string };
type Change = Partial<Omit<Cfg, "rules" | "whatsapp" | "email">> & { rules?: Partial<Rules> & { clear_min_budget?: boolean }; whatsapp?: Partial<Cfg["whatsapp"]> & { clear_template?: boolean }; email?: Partial<Cfg["email"]> };

const KEY = ["auto-welcome"];
const LIMITS = [25, 50, 100, 200, 500, 1000];
const STATUS: Record<Row["status"], { label: string; tone: "neutral" | "success" | "warning" | "danger" | "info" }> = {
  pending: { label: "Queued", tone: "info" }, sending: { label: "Sending", tone: "info" }, sent: { label: "Sent", tone: "success" }, failed: { label: "Failed", tone: "danger" }, skipped: { label: "Skipped", tone: "neutral" },
};
const tplKey = (t: Pick<Tpl, "name" | "language">) => `${t.name}|${t.language}`;
const sourceLabel = (s: string) => s.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());

/** A text box that saves when you leave it, so typing doesn't send a request per key. */
function Draft({ value, onSave, area, money, ...rest }: { value: string; onSave: (v: string) => void; area?: boolean; money?: boolean } & Omit<React.InputHTMLAttributes<HTMLInputElement>, "value" | "onChange">) {
  const [v, setV] = React.useState(value);
  React.useEffect(() => setV(value), [value]);
  const commit = () => { if (v !== value) onSave(v); };
  if (money) return <PriceInput {...rest} value={v} onValueChange={setV} onBlur={commit} onKeyDown={(e) => { if (e.key === "Enter") commit(); }} />;
  return area
    ? <Textarea rows={9} value={v} onChange={(e) => setV(e.target.value)} onBlur={commit} disabled={rest.disabled} aria-label={rest["aria-label"]} />
    : <Input {...rest} value={v} onChange={(e) => setV(e.target.value)} onBlur={commit} onKeyDown={(e) => { if (e.key === "Enter") commit(); }} />;
}

export function WelcomeSettings() {
  const qc = useQueryClient(); const toast = useToast();
  const q = useQuery({ queryKey: KEY, queryFn: () => api.get<View>("/api/v1/auto-welcome/settings") });
  const v = q.data; const s = v?.settings;
  const save = async (ch: Change) => {
    const prev = qc.getQueryData<View>(KEY);
    try { qc.setQueryData(KEY, await api.put<View>("/api/v1/auto-welcome/settings", ch)); qc.invalidateQueries({ queryKey: ["auto-welcome-log"] }); }
    catch (e) { if (prev) qc.setQueryData(KEY, prev); toast.error("Couldn't save", (e as Error).message); }
  };
  return (
    <div className="space-y-6">
      <SettingsSection title="Welcome messages" description="Greet every new lead the moment they come in, on WhatsApp and by email, in your rep's name. Only leads that arrive after you turn this on get one, and nobody gets it twice."
        actions={s && <Switch checked={s.enabled} onCheckedChange={(x) => save({ enabled: x })} aria-label="Welcome messages on" />}>
        {!s || !v ? <Skeleton className="h-72" /> : <Divided>
          <FieldRow label="Placeholders" hint="Use these in the email and in the WhatsApp variables. Blank values are filled in so a message never looks broken.">
            <ul className="grid gap-1 text-[0.8125rem] sm:grid-cols-2">{Object.entries(v.placeholders).map(([k, l]) => <li key={k}><code className="rounded-[2px] bg-bg-subtle px-1 py-0.5 text-[0.75rem]">{`{{${k}}}`}</code> <span className="text-fg-muted">{l}{v.fallbacks[k] ? ` (or “${v.fallbacks[k]}”)` : ""}</span></li>)}</ul>
          </FieldRow>
          <FieldRow label="Daily limit" hint="Most welcome messages sent in any 24 hours. Leads over the limit are skipped and listed below.">
            <NativeSelect value={String(s.daily_limit)} onChange={(e) => save({ daily_limit: Number(e.target.value) })} aria-label="Daily limit">{[...new Set([...LIMITS, s.daily_limit])].sort((a, b) => a - b).map((n) => <option key={n} value={n}>{n} a day</option>)}</NativeSelect>
          </FieldRow>
        </Divided>}
      </SettingsSection>
      {s && v && <>
        <WhatsAppCard s={s} save={save} />
        <EmailCard s={s} save={save} />
        <RulesCard v={v} s={s} save={save} />
        <WelcomeLog />
      </>}
    </div>
  );
}

function WhatsAppCard({ s, save }: { s: Cfg; save: (c: Change) => void }) {
  const wa = s.whatsapp; const templates = useWaTemplates();
  const usable = (templates.data ?? []).filter((t) => t.supported && (t.header === null || t.header === "TEXT"));
  const pick = (key: string) => {
    if (!key) return save({ whatsapp: { clear_template: true } });
    const t = usable.find((x) => tplKey(x) === key); if (!t) return;
    const guess = t.param_names.map((n, i) => (n.includes("name") ? "{{first_name}}" : n.includes("project") ? "{{project}}" : i === 0 ? "{{first_name}}" : ""));
    save({ whatsapp: { template: { name: t.name, language: t.language, body: t.body, body_params: t.body_params, param_names: t.param_names, header: t.header }, params: guess } });
  };
  const preview = wa.template ? wa.template.body.replace(/\{\{\s*(\w+)\s*\}\}/g, (m, n) => wa.params[wa.template!.param_names.indexOf(n)] || m) : "";
  return (
    <SettingsSection title="WhatsApp" description="WhatsApp only lets a business message someone first with a template Meta has approved, so choose one of your approved templates and fill its blanks."
      actions={<Switch checked={wa.enabled} disabled={!s.enabled || !wa.template} onCheckedChange={(x) => save({ whatsapp: { enabled: x } })} aria-label="Welcome on WhatsApp" />}>
      <Divided>
        <FieldRow label="Approved template" info="Templates are made in Meta: business.facebook.com → WhatsApp Manager → Message templates → Create template. Pick Marketing or Utility, write the text with {{1}} style blanks and submit. Once Meta approves it (minutes to a day) it shows up here." hint="Templates with a document or image header can't be used here.">
          {templates.isLoading ? <Skeleton className="h-10" /> : templates.isError
            ? <p className="text-[0.8125rem] text-fg-muted"><WhatsAppIcon className="mr-1 inline size-4" />{(templates.error as Error).message} <Link href="/app/integrations" className="text-primary hover:underline">Open Integrations</Link></p>
            : <NativeSelect value={wa.template ? tplKey(wa.template) : ""} onChange={(e) => pick(e.target.value)} aria-label="Approved template">
              <option value="">Choose a template…</option>
              {wa.template && !usable.some((t) => tplKey(t) === tplKey(wa.template!)) && <option value={tplKey(wa.template)}>{wa.template.name} ({wa.template.language}) · no longer approved</option>}
              {usable.map((t) => <option key={tplKey(t)} value={tplKey(t)}>{t.name} ({t.language})</option>)}
            </NativeSelect>}
        </FieldRow>
        {wa.template && wa.template.param_names.map((n, i) => (
          <FieldRow key={`${tplKey(wa.template!)}-${n}`} label={`Blank {{${n}}}`} hint={i === 0 ? "A placeholder, your own words, or both." : undefined}>
            <Draft value={wa.params[i] ?? ""} placeholder="e.g. {{first_name}}" aria-label={`Value for {{${n}}}`}
              onSave={(x) => { const p = [...wa.params]; while (p.length < wa.template!.param_names.length) p.push(""); p[i] = x; save({ whatsapp: { params: p } }); }} />
          </FieldRow>))}
        {wa.template && <FieldRow label="How it reads"><p className="whitespace-pre-wrap rounded-xl bg-bg-subtle px-3 py-2 text-[0.8125rem]">{preview || "—"}</p></FieldRow>}
      </Divided>
    </SettingsSection>
  );
}

function EmailCard({ s, save }: { s: Cfg; save: (c: Change) => void }) {
  const company = useQuery({ queryKey: ["company-email"], queryFn: () => api.get<{ status: string }>("/api/v1/emails/company") });
  const ready = company.data && company.data.status !== "not_connected";
  return (
    <SettingsSection title="Email" description="Goes out through your company email in the assigned rep's name, so replies reach them. Leads nobody is assigned to get it from you."
      actions={<Switch checked={s.email.enabled} disabled={!s.enabled} onCheckedChange={(x) => save({ email: { enabled: x } })} aria-label="Welcome by email" />}>
      {company.data && !ready && <p className="mb-2 rounded-xl bg-bg-subtle px-3 py-2 text-[0.8125rem] text-fg-muted"><Mail className="mr-1 inline size-4" />Company email isn't set up yet, so welcome emails will fail. <Link href="/app/settings/email" className="text-primary hover:underline">Set it up</Link></p>}
      <Divided>
        <FieldRow label="Subject"><Draft value={s.email.subject} onSave={(x) => save({ email: { subject: x } })} aria-label="Email subject" maxLength={300} /></FieldRow>
        <FieldRow label="Message"><Draft area value={s.email.body} onSave={(x) => save({ email: { body: x } })} aria-label="Email message" /></FieldRow>
      </Divided>
    </SettingsSection>
  );
}

function RulesCard({ v, s, save }: { v: View; s: Cfg; save: (c: Change) => void }) {
  const r = s.rules;
  const toggle = (list: string[], x: string, on: boolean) => (on ? [...new Set([...list, x])] : list.filter((y) => y !== x));
  return (
    <SettingsSection title="Which leads get one" description="Checked when the message is about to go out. Leads that don't qualify are skipped and listed below with the reason.">
      <Divided>
        <FieldRow label="Sources" hint="None ticked means every source.">
          <div className="grid gap-2 sm:grid-cols-2">{[...new Set([...v.sources, ...r.sources].map((x) => x.toLowerCase()))].map((src) => <label key={src} className="flex items-center gap-2.5 text-sm"><Checkbox checked={r.sources.includes(src)} onCheckedChange={(x) => save({ rules: { sources: toggle(r.sources, src, !!x) } })} />{sourceLabel(src)}</label>)}</div>
        </FieldRow>
        <FieldRow label="Projects" hint="None ticked means any project, or none.">
          {!v.projects.length ? <p className="text-[0.8125rem] text-fg-muted">No projects yet.</p>
            : <div className="grid max-h-48 gap-2 overflow-y-auto sm:grid-cols-2">{v.projects.map((p) => <label key={p.id} className="flex items-center gap-2.5 text-sm"><Checkbox checked={r.project_ids.includes(p.id)} onCheckedChange={(x) => save({ rules: { project_ids: toggle(r.project_ids, p.id, !!x) } })} /><span className="truncate">{p.name}</span></label>)}</div>}
        </FieldRow>
        <FieldRow label="Minimum budget" hint={`In ${getCurrency()}. Leave blank for any budget.`}>
          <div className="space-y-2.5">
            <Draft money value={r.min_budget == null ? "" : String(r.min_budget)} placeholder={getCurrency() === "INR" ? "e.g. 50,00,000" : "e.g. 500,000"} aria-label="Minimum budget"
              onSave={(x) => { const n = Number(x.replace(/[^\d.]/g, "")); save({ rules: x.trim() && n > 0 ? { min_budget: n } : { clear_min_budget: true } }); }} />
            {r.min_budget != null && <label className="flex items-center gap-2.5 text-sm"><Checkbox checked={r.allow_no_budget} onCheckedChange={(x) => save({ rules: { allow_no_budget: !!x } })} />Also send when the lead has no budget</label>}
          </div>
        </FieldRow>
        <FieldRow label="Skip">
          <div className="space-y-2.5">
            <label className="flex items-center gap-2.5 text-sm"><Checkbox checked={r.skip_duplicates} onCheckedChange={(x) => save({ rules: { skip_duplicates: !!x } })} />People already in the CRM (same mobile or email)</label>
            <label className="flex items-center gap-2.5 text-sm"><Checkbox checked={!r.include_imports} onCheckedChange={(x) => save({ rules: { include_imports: !x } })} />Leads added by importing a file</label>
          </div>
        </FieldRow>
        <FieldRow label="Never message leads tagged" hint="Comma separated. Lost and converted leads are always skipped.">
          <Draft value={r.exclude_tags.join(", ")} aria-label="Excluded tags" onSave={(x) => save({ rules: { exclude_tags: x.split(",").map((t) => t.trim()).filter(Boolean) } })} />
        </FieldRow>
      </Divided>
    </SettingsSection>
  );
}

function WelcomeLog() {
  const q = useQuery({ queryKey: ["auto-welcome-log"], refetchInterval: 15_000, queryFn: () => api.get<Row[]>("/api/v1/auto-welcome/log") });
  return (
    <SettingsSection title="Recent welcome messages" description="The last 50, with the reason when one failed or was skipped. Each one is also on the lead's timeline.">
      {q.isLoading ? <Skeleton className="h-40" /> : !q.data?.length ? <EmptyState compact icon={<Send />} title="Nothing sent yet" description="Welcome messages show up here as new leads come in." />
        : <ul className="divide-y divide-border">{q.data.map((w) => (
          <li key={w.id} className="flex items-start gap-3 py-3">
            {w.channel === "whatsapp" ? <WhatsAppIcon className="mt-0.5 size-4 shrink-0" /> : <Mail className="mt-0.5 size-4 shrink-0 text-fg-muted" />}
            <div className="min-w-0 flex-1">
              <p className="text-sm"><Link href={`/app/leads/${w.lead_id}`} className="font-medium hover:text-primary hover:underline">{w.lead_name}</Link> <Badge tone={STATUS[w.status].tone}>{STATUS[w.status].label}</Badge></p>
              {w.detail && <p className="text-[0.8125rem] text-fg-muted">{w.detail}</p>}
            </div>
            <time className="tabular shrink-0 text-xs text-fg-subtle">{formatDate(w.created_at, "datetime")}</time>
          </li>))}</ul>}
    </SettingsSection>
  );
}
