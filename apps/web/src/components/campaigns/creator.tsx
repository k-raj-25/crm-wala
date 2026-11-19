"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, CalendarClock, Check, FileText, Megaphone, Plus, Rocket, Send, ShieldCheck, Trash2, UploadCloud, UserPlus, Users } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import * as React from "react";
import {
  ApiError, Button, Card, CardBody, CardHeader, ConfirmDialog, EmptyState, Field, Input, NativeSelect, Segmented, Skeleton, Switch, cn, formatDate, useDebounce, useToast,
} from "@crm/ui";
import { TagInput, fromLocalInput, toLocalInput } from "@/components/forms/fields";
import { PageContainer, PageHeader } from "@/components/shell/page";
import { api } from "@/lib/api";
import {
  EXCLUDED, MultiPick, PhonePreview, SAMPLE, fillBody, hourLabel, nf, rupees, tplLabel, useCampaignTemplates, useOverview, withSamples,
  type ApprovedTemplate, type Audience, type Campaign, type Preview,
} from "./shared";
import { AddedSummary, ListUpload, PeoplePicker } from "./recipients-extra";
import { useFlows } from "./flows";
import { TemplateEditor } from "./templates";

type Options = {
  statuses: { key: string; label: string }[]; sources: string[]; projects: { id: string; name: string }[]; areas: string[]; tags: string[]; team: { id: string; name: string }[];
  intents: string[]; bhks: string[]; default_exclude_tags: string[];
};
const tKey = (t: { name: string; language: string }) => `${t.name}|${t.language}`;
const cap = (s: string) => s.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

function Step({ n, title, description, children, done }: { n: number; title: string; description?: string; children: React.ReactNode; done?: boolean }) {
  return (
    <Card id={`step-${n}`} className="scroll-mt-4">
      <CardHeader title={<span className="flex items-center gap-2.5"><span className={cn("flex size-6 items-center justify-center rounded-full text-xs font-semibold", done ? "bg-success text-white" : "bg-primary-soft text-primary")}>{done ? <Check className="size-3.5" /> : n}</span>{title}</span>} description={description} />
      <CardBody className="pt-0">{children}</CardBody>
    </Card>
  );
}

export function CampaignCreator({ c }: { c: Campaign }) {
  const qc = useQueryClient(); const toast = useToast(); const router = useRouter();
  const ov = useOverview(); const tpls = useCampaignTemplates(); const flows = useFlows();
  const opts = useQuery({ queryKey: ["wa-campaigns", "options"], queryFn: () => api.get<Options>("/api/v1/wa-campaigns/audience-options"), staleTime: 60_000 });
  const key = ["wa-campaigns", "one", c.id];
  const [name, setName] = React.useState(c.name);
  const [aud, setAud] = React.useState<Audience>(c.audience);
  const [picking, setPicking] = React.useState(false);
  const [params, setParams] = React.useState<string[]>(c.params);
  const [when, setWhen] = React.useState<"now" | "later">("now"); const [at, setAt] = React.useState("");
  const [testPhone, setTestPhone] = React.useState(""); const [testing, setTesting] = React.useState(false);
  const [confirm, setConfirm] = React.useState(false); const [del, setDel] = React.useState(false); const [writing, setWriting] = React.useState(false);
  const [uploading, setUploading] = React.useState(false); const fileRef = React.useRef<HTMLInputElement>(null);
  const focused = React.useRef<number>(0);
  const inputs = React.useRef<(HTMLInputElement | null)[]>([]);

  const patch = React.useCallback(async (body: Record<string, unknown>) => {
    try { const r = await api.patch<Campaign>(`/api/v1/wa-campaigns/campaigns/${c.id}`, body); qc.setQueryData(key, r); return r; }
    catch (e) { toast.error("Couldn't save", (e as Error).message); return null; }
  }, [c.id]); // eslint-disable-line react-hooks/exhaustive-deps

  // The audience saves itself and the count refreshes as filters change.
  const debAud = useDebounce(aud, 500);
  const first = React.useRef(true);
  React.useEffect(() => { if (first.current) { first.current = false; return; } patch({ audience: debAud }); }, [debAud]); // eslint-disable-line react-hooks/exhaustive-deps
  const preview = useQuery({ queryKey: ["wa-campaigns", "preview", debAud, c.template?.category], placeholderData: (p) => p,
    queryFn: () => api.post<Preview>("/api/v1/wa-campaigns/preview", { audience: debAud, category: c.template?.category, campaign_id: c.id }) });
  const debParams = useDebounce(params, 600);
  React.useEffect(() => { if (JSON.stringify(debParams) !== JSON.stringify(c.params) && c.template) patch({ params: debParams }); }, [debParams]); // eslint-disable-line react-hooks/exhaustive-deps

  const setA = (ch: Partial<Audience>) => setAud((a) => ({ ...a, ...ch }));
  const usable = (tpls.data?.approved ?? []).filter((t) => t.supported && t.header !== "VIDEO");
  const t = c.template;
  const pickTemplate = async (k: string) => {
    if (!k) { await patch({ clear_template: true }); setParams([]); return; }
    const x = usable.find((y) => tKey(y) === k); if (!x) return;
    const guess = x.param_names.map((n, i) => (n.includes("name") || i === 0 ? "{{first_name}}" : n.includes("project") || i === 1 ? "{{project}}" : ""));
    const r = await patch({ template: { name: x.name, language: x.language }, params: guess });
    if (r) setParams(r.params);
  };
  const insert = (field: string) => {
    const i = focused.current; const el = inputs.current[i]; const tag = `{{${field}}}`;
    const cur = params[i] ?? ""; const pos = el?.selectionStart ?? cur.length;
    setParams(params.map((p, j) => (j === i ? cur.slice(0, pos) + tag + cur.slice(pos) : p)));
    requestAnimationFrame(() => { el?.focus(); el?.setSelectionRange(pos + tag.length, pos + tag.length); });
  };
  const upload = async (file: File) => {
    setUploading(true);
    try { const fd = new FormData(); fd.append("file", file); const r = await api.upload<{ id: string }>("/api/v1/files", fd); await patch({ header_file_id: r.id }); }
    catch (e) { toast.error("Couldn't upload", (e as Error).message); } finally { setUploading(false); }
  };
  const sendTest = async () => {
    setTesting(true);
    try { await patch({ params }); const r = await api.post<{ sent_to: string }>(`/api/v1/wa-campaigns/campaigns/${c.id}/test`, { phone: testPhone || undefined }); toast.success("Test sent", `Check WhatsApp on ${r.sent_to}.`); }
    catch (e) { toast.error("Couldn't send the test", (e as Error).message); } finally { setTesting(false); }
  };
  const launch = async () => {
    await patch({ params, audience: aud, name });
    const r = await api.post<Campaign>(`/api/v1/wa-campaigns/campaigns/${c.id}/launch`, { scheduled_at: when === "later" ? fromLocalInput(at) : null });
    qc.setQueryData(key, r); qc.invalidateQueries({ queryKey: ["wa-campaigns"] });
    toast.success(r.status === "scheduled" ? "Campaign scheduled" : "Campaign started", r.status === "scheduled" ? `It goes out ${formatDate(r.scheduled_at!, "datetime")}.` : `${nf(r.total)} people. You can pause it any time.`);
  };

  const o = ov.data; const p = preview.data; const s = o?.settings; const op = opts.data; const gstPct = Number(s?.gst ?? 18);
  const values = params.map((x) => withSamples(x));
  const body = t ? fillBody(t.body, t.param_names, values) : "";
  const flow = flows.data?.find((f) => f.id === c.flow_id);
  const replyButtons = (t?.buttons ?? []).filter((b) => b.type === "QUICK_REPLY").map((b) => b.text.trim().toLowerCase());
  const missingAnswers = flow ? flow.steps[0].options.filter((o) => !replyButtons.includes(o.label.trim().toLowerCase())).map((o) => o.label) : [];
  const flowOk = !c.flow_id || (!!flow && !!flow.steps[0]?.options.length && !missingAnswers.length);
  const ready = flowOk && !!t && params.filter((x) => x.trim()).length >= (t?.body_params ?? 0) && (!(t?.header === "IMAGE" || t?.header === "DOCUMENT") || !!c.header_file_id) && (p?.count ?? 0) > 0 && (when === "now" || !!at);
  const later = when === "later" && at ? new Date(at) : null;
  const filled = !!t && params.filter((x) => x.trim()).length >= (t?.body_params ?? 0) && (!(t?.header === "IMAGE" || t?.header === "DOCUMENT") || !!c.header_file_id);
  const steps = [
    { n: 1, title: "Who gets it", done: (p?.count ?? 0) > 0, sub: p ? `${nf(p.count)} ${p.count === 1 ? "person" : "people"}` : "…" },
    { n: 2, title: "What it says", done: filled, sub: t ? tplLabel(t.name) : "Pick a template" },
    { n: 3, title: "When it goes", done: when === "now" || !!at, sub: when === "now" ? "Right away" : at ? formatDate(new Date(at).toISOString(), "datetime") : "Pick a time" },
    { n: 4, title: "Check and launch", done: false, sub: ready ? "Ready to launch" : "Finish the steps above" },
  ];
  const quietNote = s && !(s.quiet_start === 0 && s.quiet_end === 24) ? `Messages only go out between ${hourLabel(s.quiet_start)} and ${hourLabel(s.quiet_end)}.` : "";

  return (
    <PageContainer>
      <PageHeader title={c.name} ai={c.ai} back={<Button variant="link" asChild className="mb-2 text-fg-muted"><Link href="/app/campaigns"><ArrowLeft /> Campaigns</Link></Button>}
        actions={<Button variant="ghost" onClick={() => setDel(true)}><Trash2 /> Delete draft</Button>} />
      <ol className="mb-5 grid grid-cols-2 gap-2 lg:grid-cols-4" aria-label="Steps" data-testid="campaign-steps">
        {steps.map((x) => (
          <li key={x.n} className="min-w-0">
            <a href={`#step-${x.n}`} className={cn("flex h-full items-center gap-3 rounded-xl border px-3 py-2.5 hover:bg-surface-hover", x.done ? "border-success/40 bg-success-soft/40" : x.n === 4 && ready ? "border-primary bg-primary-soft/50" : "border-border bg-surface")}>
              <span className={cn("flex size-7 shrink-0 items-center justify-center rounded-full text-xs font-semibold", x.done ? "bg-success text-white" : "bg-primary-soft text-primary")}>{x.done ? <Check className="size-4" /> : x.n}</span>
              <span className="min-w-0"><span className="block truncate text-sm font-medium">{x.title}</span><span translate="no" className="block truncate text-xs text-fg-muted">{x.sub}</span></span>
            </a>
          </li>))}
      </ol>
      <div className="grid gap-5 lg:grid-cols-[1fr_340px]">
        <div className="min-w-0 space-y-5">
          <Card><CardBody><Field label="Campaign name" hint="Only you see this.">
            <Input value={name} maxLength={120} onChange={(e) => setName(e.target.value)} onBlur={() => name.trim() && name !== c.name && patch({ name })} />
          </Field></CardBody></Card>

          <Step n={1} title="Who gets it" description="Filter your buyers, pick people from the CRM, upload a list of numbers, or mix them. People who can't or shouldn't get it are left out automatically, with the reason on the right." done={(p?.count ?? 0) > 0}>
            {!op ? <Skeleton className="h-48" /> : <div className="space-y-4">
              <div className="flex items-center justify-between gap-3">
                <p className="text-sm font-medium">Everyone matching filters</p>
                <label className="flex items-center gap-2 text-xs text-fg-muted"><Switch checked={aud.use_filters} onCheckedChange={(x) => setA({ use_filters: x })} aria-label="Use filters" />{aud.use_filters ? "On" : "Off"}</label>
              </div>
              {!aud.use_filters ? <p className="rounded-lg bg-bg-subtle px-3 py-2 text-xs text-fg-muted">Filters are off: only the people you pick or upload below get it.</p> : <>
              <Segmented value={aud.entity} onChange={(v) => setA({ entity: v })} options={[{ value: "leads", label: "Leads" }, { value: "contacts", label: "Clients" }, { value: "both", label: "Both" }]} />
              <div className="grid gap-2.5 sm:grid-cols-2">
                {aud.entity !== "contacts" && <>
                  <MultiPick label="Status" value={aud.statuses} onChange={(v) => setA({ statuses: v })} options={op.statuses.map((x) => ({ value: x.key, label: x.label }))} />
                  <MultiPick label="Source" value={aud.sources} onChange={(v) => setA({ sources: v })} options={op.sources.map((x) => ({ value: x, label: cap(x) }))} />
                  <MultiPick label="Project" value={aud.project_ids} onChange={(v) => setA({ project_ids: v })} options={op.projects.map((x) => ({ value: x.id, label: x.name }))} />
                  <MultiPick label="Area" value={aud.areas} onChange={(v) => setA({ areas: v })} options={op.areas.map((x) => ({ value: x, label: x }))} />
                  <MultiPick label="Looking to" value={aud.intents} onChange={(v) => setA({ intents: v })} options={op.intents.map((x) => ({ value: x, label: cap(x) }))} />
                  <MultiPick label="BHK" value={aud.bhks} onChange={(v) => setA({ bhks: v })} options={op.bhks.map((x) => ({ value: x, label: x }))} />
                </>}
                <MultiPick label="Tags" value={aud.tags} onChange={(v) => setA({ tags: v })} options={op.tags.map((x) => ({ value: x.toLowerCase(), label: x }))} />
                <MultiPick label="Rep" value={aud.owner_ids} onChange={(v) => setA({ owner_ids: v })} options={op.team.map((x) => ({ value: x.id, label: x.name }))} empty="Anyone" />
                {aud.entity !== "contacts" && <div className="grid grid-cols-2 gap-2">
                  <Input inputMode="numeric" placeholder="Budget from ₹" aria-label="Budget from" value={aud.budget_min ?? ""} onChange={(e) => setA({ budget_min: e.target.value ? Number(e.target.value.replace(/\D/g, "")) : null })} />
                  <Input inputMode="numeric" placeholder="Budget up to ₹" aria-label="Budget up to" value={aud.budget_max ?? ""} onChange={(e) => setA({ budget_max: e.target.value ? Number(e.target.value.replace(/\D/g, "")) : null })} />
                </div>}
                <NativeSelect value={String(aud.created_days ?? "")} onChange={(e) => setA({ created_days: e.target.value ? Number(e.target.value) : null })} aria-label="Added">
                  <option value="">Added any time</option>{[7, 30, 90, 180, 365].map((n) => <option key={n} value={n}>Added in the last {n} days</option>)}
                </NativeSelect>
              </div></>}
              <div className="space-y-2.5 border-t border-border pt-4">
                <p className="text-sm font-medium">Add people yourself</p>
                <div className="flex flex-wrap items-center gap-2">
                  <Button variant="secondary" onClick={() => setPicking(true)}><UserPlus /> Pick from the CRM</Button>
                  <ListUpload campaignId={c.id} aud={aud} onSaved={(x) => { qc.setQueryData(key, x); setAud((a) => ({ ...a, upload: x.audience.upload })); }} />
                </div>
                <p className="text-xs text-fg-muted">A list is a CSV or Excel file with a Phone column; Name and Consent (yes / no) columns are optional. Bad and repeated numbers are shown before anything is added.</p>
                <AddedSummary aud={aud} setA={setA} state={p?.picked_state} />
              </div>
              <div>
                <p className="mb-2 text-sm font-medium">Consent</p>
                <div className="grid gap-2 sm:grid-cols-2">
                  {([["allowed", "Only people who allowed WhatsApp offers", p?.count_allowed, "Safest. Mark people “Allowed” on their WhatsApp tab or in bulk from the Leads list."],
                    ["allowed_or_recent", "Also people who enquired recently", p?.count_allowed_or_recent, `Adds anyone added or who messaged you in the last ${aud.recent_days} days. Reaches more, risks more blocks.`]] as const).map(([v, l, n, h]) => (
                    <button key={v} type="button" onClick={() => setA({ consent: v })} aria-pressed={aud.consent === v}
                      className={cn("rounded-xl border px-3 py-2.5 text-left", aud.consent === v ? "border-primary bg-primary-soft/50" : "border-border hover:bg-surface-hover")}>
                      <p className="flex items-center justify-between gap-2 text-sm font-medium"><span>{l}</span><span className="tabular text-primary">{n === undefined ? "…" : nf(n)}</span></p>
                      <p className="mt-0.5 text-xs text-fg-muted">{h}</p>
                    </button>))}
                </div>
                {aud.consent === "allowed_or_recent" && <div className="mt-2 flex items-center gap-2 text-xs text-fg-muted">Recent means the last
                  <NativeSelect size="sm" className="w-auto" value={String(aud.recent_days)} onChange={(e) => setA({ recent_days: Number(e.target.value) })} aria-label="Recent days">{[30, 60, 90, 180].map((n) => <option key={n} value={n}>{n} days</option>)}</NativeSelect></div>}
              </div>
              <div className="grid gap-3 sm:grid-cols-[1fr_auto] sm:items-end">
                <Field label="Leave out these tags"><TagInput value={aud.exclude_tags} onChange={(v) => setA({ exclude_tags: v })} /></Field>
                <label className="flex items-center gap-2 pb-2 text-sm"><Switch checked={aud.skip_us} onCheckedChange={(x) => setA({ skip_us: x })} aria-label="Leave out +1 numbers" />Leave out +1 numbers</label>
              </div>
            </div>}
          </Step>

          <Step n={2} title="What it says" description="Choose an approved template and what goes in each blank." done={filled}>
            {tpls.isLoading ? <Skeleton className="h-10" /> : <div className="space-y-4">
              <div className="flex flex-wrap items-end gap-2">
                <Field label="Template" className="min-w-0 flex-1">
                  <NativeSelect value={t ? tKey(t) : ""} onChange={(e) => pickTemplate(e.target.value)}>
                    <option value="">{usable.length ? "Choose an approved template…" : "No approved templates yet"}</option>
                    {usable.map((x: ApprovedTemplate) => <option key={tKey(x)} value={tKey(x)}>{tplLabel(x.name)} ({x.language}){x.category === "UTILITY" ? " · update" : ""}</option>)}
                  </NativeSelect>
                </Field>
                <Button variant="secondary" onClick={() => setWriting(true)}><Plus /> Write one</Button>
              </div>
              {!!tpls.data?.crm.some((x) => x.status === "pending") && <p className="text-xs text-fg-muted">Templates in review at Meta show up here once approved. <Link className="text-primary hover:underline" href="/app/campaigns/templates">See templates</Link></p>}
              {t?.category === "UTILITY" && <p className="rounded-lg bg-warning-soft/60 px-3 py-2 text-xs text-warning">This is an update template. Meta may treat an offer sent this way as marketing and charge for it, or pause the template.</p>}
              {t && t.param_names.length > 0 && <div className="space-y-2.5">
                <div className="flex flex-wrap items-center gap-1.5 text-xs text-fg-muted">Insert:{Object.entries(o?.placeholders ?? {}).map(([k, l]) => (
                  <button key={k} type="button" onMouseDown={(e) => e.preventDefault()} onClick={() => insert(k)} className="rounded-full border border-border px-2 py-0.5 hover:bg-surface-hover">{l}</button>))}</div>
                {t.param_names.map((n, i) => (
                  <Field key={n} label={`Blank {{${n}}}`}>
                    <Input ref={(el) => { inputs.current[i] = el; }} value={params[i] ?? ""} maxLength={500} onFocus={() => { focused.current = i; }} placeholder="A field, your own words, or both"
                      onChange={(e) => setParams(params.map((x, j) => (j === i ? e.target.value : x)))} aria-label={`Blank ${n}`} />
                  </Field>))}
              </div>}
              {t && <Field label="WhatsApp Automation (optional)" hint="Choose an automation to answer people automatically when they tap one of the template's reply buttons.">
                <div className="space-y-2">
                  <NativeSelect value={c.flow_id ?? ""} onChange={(e) => patch(e.target.value ? { flow_id: e.target.value } : { clear_flow: true })} aria-label="WhatsApp Automation">
                    <option value="">No automation: people just reply</option>
                    {(flows.data ?? []).map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
                  </NativeSelect>
                  {flow && !flow.steps[0]?.options.length && <p className="rounded-lg bg-warning-soft/60 px-3 py-2 text-xs text-warning">The first step of this automation has no answers yet. <Link className="underline" href={`/app/campaigns/flows/${flow.id}`}>Open the automation</Link></p>}
                  {flow && !!missingAnswers.length && <p className="rounded-lg bg-warning-soft/60 px-3 py-2 text-xs text-warning" data-testid="flow-mismatch">
                    This template has no reply button called {missingAnswers.map((m) => `“${m}”`).join(" or ")}. Add it to the template (copy it, add the button, send it for approval) or rename the answer in <Link className="underline" href={`/app/campaigns/flows/${flow.id}`}>the automation</Link>. Template buttons now: {replyButtons.length ? replyButtons.join(", ") : "none"}.</p>}
                  {flow && flowOk && <p className="rounded-lg bg-success-soft/50 px-3 py-2 text-xs text-fg-muted">Matched: {flow.steps[0].options.map((o) => o.label).join(", ")}. <Link className="text-primary hover:underline" href={`/app/campaigns/flows/${flow.id}`}>Edit the automation</Link></p>}
                </div>
              </Field>}
              {(t?.header === "IMAGE" || t?.header === "DOCUMENT") && <Field label={t.header === "IMAGE" ? "Photo at the top" : "PDF at the top"} hint="Sent to WhatsApp once and reused for everyone.">
                <div className="flex flex-wrap items-center gap-2">
                  {c.header_file && <span className="flex min-w-0 items-center gap-1.5 rounded-lg bg-bg-subtle px-2.5 py-1.5 text-xs"><FileText className="size-3.5" /><span className="truncate">{c.header_file.filename}</span></span>}
                  <Button size="sm" variant="secondary" loading={uploading} onClick={() => fileRef.current?.click()}><UploadCloud /> {c.header_file ? "Change" : "Upload"}</Button>
                  <input ref={fileRef} type="file" hidden accept={t.header === "IMAGE" ? "image/jpeg,image/png" : "application/pdf"} onChange={(e) => { const x = e.target.files?.[0]; if (x) upload(x); e.target.value = ""; }} />
                </div>
              </Field>}
            </div>}
          </Step>

          <Step n={3} title="When it goes" description={`${quietNote} At most ${s ? nf(s.daily_limit) : "…"} a day; the rest carry on the next day.`} done={when === "now" || !!at}>
            <div className="space-y-3">
              <Segmented value={when} onChange={setWhen} options={[{ value: "now", label: "Send now", icon: <Send /> }, { value: "later", label: "Schedule", icon: <CalendarClock /> }]} />
              {when === "later" && <Input type="datetime-local" className="max-w-xs" value={at} min={toLocalInput(new Date().toISOString())} onChange={(e) => setAt(e.target.value)} aria-label="Send at" />}
              {p && s && p.count > 0 && <p className="text-xs text-fg-muted">{p.days <= 1 ? "Everyone should get it the same day." : `With ${nf(s.daily_limit)} a day, reaching all ${nf(p.count)} takes about ${p.days} days.`}</p>}
            </div>
          </Step>

          <Step n={4} title="Check and launch">
            <div className="space-y-4">
              <div className="flex flex-wrap items-end gap-2">
                <Field label="Send a test to" className="min-w-0 flex-1" hint="Goes only to this number, with sample values. Not counted or charged to anyone's record.">
                  <Input type="tel" value={testPhone} placeholder="Your mobile on your profile" onChange={(e) => setTestPhone(e.target.value)} />
                </Field>
                <Button variant="secondary" loading={testing} disabled={!t} onClick={sendTest}><Send /> Send test</Button>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-bg-subtle px-4 py-3">
                <p className="text-sm">{p ? <><b className="tabular">{nf(p.count)}</b> {p.count === 1 ? "person" : "people"} · about <b>{rupees(p.cost)}</b> incl. {gstPct}% GST</> : "…"}{later ? ` · ${formatDate(later.toISOString(), "datetime")}` : ""}</p>
                <Button disabled={!ready} onClick={() => setConfirm(true)}><Rocket /> {when === "later" ? "Schedule campaign" : "Launch campaign"}</Button>
              </div>
              {!ready && <p className="text-xs text-fg-muted">{!t ? "Choose a template first." : !flowOk ? "The WhatsApp Automation and the template's buttons don't match yet (see What it says)." : (p?.count ?? 0) === 0 ? "Nobody can get it yet: widen the filters, add people, or change the consent choice." : when === "later" && !at ? "Pick the date and time." : "Fill every blank and add the header file."}</p>}
            </div>
          </Step>
        </div>

        <aside className="min-w-0 space-y-4 lg:sticky lg:top-4 lg:self-start">
          <Card><CardBody>
            <p className="flex items-center gap-2 text-xs font-medium text-fg-muted"><Users className="size-3.5" />Will get it</p>
            <p className="mt-1 text-3xl font-semibold tabular">{p ? nf(p.count) : <Skeleton className="h-9 w-20" />}</p>
            {p && <p className="text-xs text-fg-muted">about {rupees(p.cost)} incl. {gstPct}% GST · {rupees(p.price_each)} each, charged only when delivered</p>}
            {p && gstPct > 0 && <p className="text-xs text-fg-subtle" data-testid="cost-before-gst">{rupees(p.cost / (1 + gstPct / 100))} before GST + {rupees(p.cost - p.cost / (1 + gstPct / 100))} GST</p>}
            {p && p.count_new > 0 && <p className="mt-2 text-xs text-fg-muted" data-testid="new-clients-note">{nf(p.count_new)} uploaded {p.count_new === 1 ? "number isn't" : "numbers aren't"} in the CRM yet. At launch {p.count_new === 1 ? "it's" : "they're"} saved as clients tagged “campaign upload”, so replies show in WhatsApp chats.</p>}
            {p && Object.keys(p.excluded).length > 0 && <ul className="mt-3 space-y-1 border-t border-border pt-3 text-xs">
              <li className="text-fg-muted">Left out</li>
              {Object.entries(p.excluded).sort((a, b) => b[1] - a[1]).map(([k, n]) => <li key={k} className="flex justify-between gap-3"><span className="text-fg-muted">{EXCLUDED[k] ?? k}</span><span className="tabular">{nf(n)}</span></li>)}
            </ul>}
            {p && p.sample.length > 0 && <p className="mt-3 border-t border-border pt-3 text-xs text-fg-muted">For example: {p.sample.join(", ")}{p.count > p.sample.length ? "…" : ""}</p>}
          </CardBody></Card>
          {t ? <PhonePreview header={t.header} headerText={t.header_text} headerFile={c.header_file?.filename} body={body} footer={t.footer} buttons={t.buttons} />
            : <Card><EmptyState compact icon={<Megaphone />} title="No template yet" description="The message preview shows here." /></Card>}
          {t && <p className="flex gap-1.5 text-xs text-fg-muted"><ShieldCheck className="mt-0.5 size-3.5 shrink-0" /><span>{`Preview uses sample values like “${SAMPLE.first_name}”. Empty fields fall back to words like “there”.`}</span></p>}
        </aside>
      </div>
      <ConfirmDialog open={confirm} onOpenChange={setConfirm} tone="primary" confirmLabel={when === "later" ? "Schedule" : "Send now"}
        title={when === "later" ? `Schedule for ${p ? nf(p.count) : ""} people?` : `Send to ${p ? nf(p.count) : ""} people now?`}
        description={<>About {p ? rupees(p.cost) : "…"} including {gstPct}% GST{p && gstPct > 0 ? ` (${rupees(p.cost / (1 + gstPct / 100))} before GST)` : ""}, charged by Meta when messages are delivered. You can pause or cancel it, but messages already sent can't be taken back.</>}
        onConfirm={async () => { try { await launch(); } catch (e) { toast.error("Couldn't launch", e instanceof ApiError ? e.message : (e as Error).message); throw e; } }} />
      <ConfirmDialog open={del} onOpenChange={setDel} title="Delete this draft?" confirmLabel="Delete" description="Nothing was sent. The draft goes away."
        onConfirm={async () => { await api.delete(`/api/v1/wa-campaigns/campaigns/${c.id}`); qc.invalidateQueries({ queryKey: ["wa-campaigns"] }); router.push("/app/campaigns"); }} />
      <PeoplePicker open={picking} onOpenChange={setPicking} aud={aud} options={op} onDone={(l, ct) => setA({ picked_lead_ids: l, picked_contact_ids: ct })} />
      <TemplateEditor open={writing} onOpenChange={setWriting} template={null} languages={o?.languages ?? { en: "English" }}
        onSaved={(x) => { qc.invalidateQueries({ queryKey: ["wa-campaigns", "templates"] }); if (x.status !== "approved") toast.toast({ tone: "info", title: "Waiting for Meta", description: "Pick it here once it's approved, usually within minutes." }); }} />
    </PageContainer>
  );
}
