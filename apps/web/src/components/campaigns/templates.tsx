"use client";
import { AiMarkBadge } from "@/components/ai/ai-mark";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ArrowLeft, Copy, FileText, ImageIcon, Info, MoreHorizontal, Pencil, Plus, Send, Trash2, Type, UploadCloud, X } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import {
  ApiError, Badge, Button, Card, ConfirmDialog, Dialog, DialogContent, DialogFooter, DropdownContent, DropdownItem, DropdownMenu, DropdownTrigger, EmptyState, ErrorState, Field, Input,
  NativeSelect, Segmented, Skeleton, Switch, Textarea, cn, formatDate, useDebounce, useToast,
} from "@crm/ui";
import { PageContainer, PageHeader } from "@/components/shell/page";
import { api } from "@/lib/api";
import { PhonePreview, TEMPLATE_STATUS, fillBody, rupees, tplLabel, useCampaignTemplates, useOverview, type ApprovedTemplate, type Button_, type CrmTemplate, type FileRef } from "./shared";

const KEY = ["wa-campaigns", "templates"];
const STOP = "Stop promotions";

export function TemplatesPage() {
  const q = useCampaignTemplates(); const ov = useOverview();
  const [editing, setEditing] = React.useState<CrmTemplate | "new" | null>(null);
  const d = q.data;
  const fromMeta = (d?.approved ?? []).filter((a) => !a.crm_template_id);
  return (
    <PageContainer>
      <PageHeader title="WhatsApp templates" back={<Button variant="link" asChild className="mb-2 text-fg-muted"><Link href="/app/campaigns"><ArrowLeft /> Campaigns</Link></Button>}
        description="WhatsApp only lets you message buyers first with a template Meta has approved. Write one here and send it for approval; it usually takes a few minutes."
        actions={<Button onClick={() => setEditing("new")}><Plus /> New template</Button>} />
      {q.isError ? <ErrorState onRetry={() => q.refetch()} description={(q.error as Error).message} /> : !d ? <Skeleton className="h-72 rounded-2xl" /> : <>
        {d.error && <p className="mb-4 rounded-xl bg-warning-soft/60 px-4 py-2.5 text-[0.8125rem] text-warning">Couldn't read approved templates from WhatsApp: {d.error}</p>}
        <h2 className="mb-2 text-sm font-semibold">Written in the CRM</h2>
        {!d.crm.length ? (
          <Card className="mb-8"><EmptyState icon={<FileText />} title="No templates written here yet" description="Start with an offer or a new launch. Add blanks like the buyer's first name so every message feels personal."
            action={<Button onClick={() => setEditing("new")}><Plus /> New template</Button>} /></Card>
        ) : (
          <div className="mb-8 grid grid-cols-[repeat(auto-fill,minmax(min(100%,22rem),1fr))] gap-4" data-testid="template-grid">{d.crm.map((t) => <CrmCard key={t.id} t={t} onEdit={() => setEditing(t)} />)}</div>
        )}
        <h2 className="mb-1 text-sm font-semibold">Approved in WhatsApp Manager</h2>
        <p className="mb-3 text-xs text-fg-muted">Templates made directly in Meta's WhatsApp Manager. Campaigns can use these too.</p>
        {!fromMeta.length ? <p className="rounded-xl border border-dashed border-border px-4 py-6 text-center text-sm text-fg-muted">None besides the ones above.</p> : (
          <div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,22rem),1fr))] gap-4" data-testid="template-grid">{fromMeta.map((a) => <MetaCard key={`${a.name}|${a.language}`} a={a} />)}</div>
        )}
      </>}
      <TemplateEditor open={!!editing} onOpenChange={(o) => !o && setEditing(null)} template={editing === "new" ? null : editing} languages={ov.data?.languages ?? { en: "English" }} />
    </PageContainer>
  );
}

function CrmCard({ t, onEdit }: { t: CrmTemplate; onEdit: () => void }) {
  const qc = useQueryClient(); const toast = useToast();
  const [busy, setBusy] = React.useState(false); const [del, setDel] = React.useState(false);
  const s = TEMPLATE_STATUS[t.status] ?? { label: t.status, tone: "neutral" as const };
  const act = async (fn: () => Promise<unknown>, ok: string) => {
    setBusy(true);
    try { await fn(); qc.invalidateQueries({ queryKey: KEY }); toast.success(ok); } catch (e) { toast.error("Couldn't do that", (e as Error).message); } finally { setBusy(false); }
  };
  const nums = (t.body.match(/\{\{\s*(\d+)\s*\}\}/g) ?? []).map((m) => m.replace(/\D/g, ""));
  return (
    <Card className="flex flex-col p-4">
      <div className="mb-3 flex items-start gap-2">
        <div className="min-w-0 flex-1"><p translate="no" className="truncate font-medium">{tplLabel(t.name)}{(t as { ai?: never }).ai && <span className="ml-2 align-middle"><AiMarkBadge ai={(t as { ai?: never }).ai} compact /></span>}</p><p className="text-xs text-fg-muted">{t.language_label} · {t.category === "MARKETING" ? "Marketing" : "Utility"}</p></div>
        <Badge tone={s.tone}>{s.label}</Badge>
        <DropdownMenu><DropdownTrigger asChild><Button variant="ghost" size="icon-sm" aria-label="More"><MoreHorizontal /></Button></DropdownTrigger><DropdownContent>
          {t.editable && <DropdownItem icon={<Pencil />} onSelect={onEdit}>Edit</DropdownItem>}
          <DropdownItem icon={<Copy />} onSelect={() => act(() => api.post(`/api/v1/wa-campaigns/templates/${t.id}/copy`), "Copied as a new draft")}>Make a copy</DropdownItem>
          <DropdownItem icon={<Trash2 />} danger onSelect={() => setDel(true)}>Delete</DropdownItem>
        </DropdownContent></DropdownMenu>
      </div>
      <PhonePreview fill className="flex-1" header={t.header_type} headerText={t.header_text} headerFile={t.header_file?.filename} body={fillBody(t.body, nums, t.examples)} footer={t.footer} buttons={t.buttons} />
      {t.status === "rejected" && t.rejected_reason && <p className="mt-3 rounded-lg bg-danger-soft/60 px-3 py-2 text-xs text-danger">{t.rejected_reason}</p>}
      {t.status === "pending" && <p className="mt-3 text-xs text-fg-muted">Sent {t.submitted_at ? formatDate(t.submitted_at, "datetime") : ""}. Meta usually answers within minutes, at most a day.</p>}
      {t.editable && <div className="mt-3 flex gap-2">
        <Button size="sm" variant="secondary" onClick={onEdit}><Pencil /> Edit</Button>
        <Button size="sm" loading={busy} onClick={() => act(() => api.post(`/api/v1/wa-campaigns/templates/${t.id}/submit`), "Sent to Meta for approval")}><Send /> {t.status === "rejected" ? "Send again" : "Send for approval"}</Button>
      </div>}
      <ConfirmDialog open={del} onOpenChange={setDel} title="Delete this template?" confirmLabel="Delete"
        description={t.meta_id ? "It's deleted from your WhatsApp account too. Campaigns already sent keep their reports. Meta won't let you reuse the name for a month." : "The draft goes away."}
        onConfirm={async () => { await api.delete(`/api/v1/wa-campaigns/templates/${t.id}`); qc.invalidateQueries({ queryKey: KEY }); }} />
    </Card>
  );
}

function MetaCard({ a }: { a: ApprovedTemplate }) {
  return (
    <Card className="flex flex-col p-4">
      <div className="mb-3 flex items-start gap-2">
        <div className="min-w-0 flex-1"><p translate="no" className="truncate font-medium">{tplLabel(a.name)}</p><p className="text-xs text-fg-muted">{a.language} · {a.category === "MARKETING" ? "Marketing" : a.category === "UTILITY" ? "Utility" : a.category}</p></div>
        <Badge tone={a.supported ? "success" : "neutral"}>{a.supported ? "Approved" : "Can't be filled from the CRM"}</Badge>
      </div>
      <PhonePreview fill className="flex-1" header={a.header} headerText={a.header_text} body={a.body} footer={a.footer} buttons={a.buttons} />
    </Card>
  );
}

/* ---------- writing a template ---------- */

type Form = {
  title: string; language: string; category: "MARKETING" | "UTILITY"; header_type: "NONE" | "TEXT" | "IMAGE" | "DOCUMENT"; header_text: string; header_file: FileRef;
  body: string; examples: string[]; footer: string; stop: boolean; buttons: Button_[];
};
const blank = (): Form => ({ title: "", language: "en", category: "MARKETING", header_type: "NONE", header_text: "", header_file: null,
  body: "Hi {{1}}, ", examples: ["Priya"], footer: "", stop: true, buttons: [] });
const fromTemplate = (t: CrmTemplate): Form => ({
  title: t.name, language: t.language, category: t.category, header_type: t.header_type ?? "NONE", header_text: t.header_text ?? "", header_file: t.header_file,
  body: t.body, examples: t.examples, footer: t.footer ?? "", stop: t.buttons.some((b) => b.type === "QUICK_REPLY" && b.text === STOP), buttons: t.buttons.filter((b) => !(b.type === "QUICK_REPLY" && b.text === STOP)),
});
const blanks = (body: string) => [...new Set((body.match(/\{\{\s*(\d+)\s*\}\}/g) ?? []).map((m) => Number(m.replace(/\D/g, ""))))].sort((a, b) => a - b);

type CategoryWarning = { id: string; title: string; why: string; found: string[] };

/** Live hints (rules in backend/app/services/wa_template_rules.py) that an Update template reads like Marketing. Never blocks saving. */
function useCategoryWarnings(f: Form, open: boolean) {
  const input = useDebounce({ category: f.category, body: f.body, header_type: f.header_type === "NONE" ? null : f.header_type, header_text: f.header_text, footer: f.footer, buttons: f.buttons }, 400);
  const q = useQuery({
    queryKey: ["wa-campaigns", "template-check", input], enabled: open && input.category === "UTILITY", placeholderData: (p) => p, retry: false, staleTime: 60_000,
    queryFn: () => api.post<{ warnings: CategoryWarning[] }>("/api/v1/wa-campaigns/templates/check", input),
  });
  return f.category === "UTILITY" ? q.data?.warnings ?? [] : [];
}

function CategoryWarnings({ warnings, onMarketing }: { warnings: CategoryWarning[]; onMarketing: () => void }) {
  const ov = useOverview(); const st = ov.data?.settings;
  if (!warnings.length) return null;
  return (
    <div role="status" data-testid="category-warnings" className="rounded-xl border border-warning/40 bg-warning-soft/50 px-3.5 py-3 text-[0.8125rem]">
      <p className="flex items-center gap-2 font-semibold text-warning"><AlertTriangle className="size-4 shrink-0" />Meta may treat this as Marketing</p>
      <p className="mt-1 text-xs text-fg-muted">
        Meta checks every Update template. If it reads like a promotion, Meta approves it as Marketing or rejects it. Marketing messages cost more and only go to buyers who allowed offers, and repeated mistakes can get your Update templates restricted.
        {st ? <span>{` Marketing costs about ${rupees(st.price_marketing)} a message, updates ${rupees(st.price_utility)}, plus ${st.gst}% GST.`}</span> : null}
      </p>
      <ul className="mt-2.5 space-y-2">
        {warnings.map((w) => (
          <li key={w.id} className="flex gap-2"><span aria-hidden className="mt-1.5 size-1.5 shrink-0 rounded-full bg-warning" /><div className="min-w-0">
            <p className="font-medium">{w.title}{w.found.length > 0 && <span translate="no" className="ml-1.5 inline-flex flex-wrap gap-1 align-middle">{w.found.map((x) => <span key={x} className="rounded-md bg-surface/70 px-1.5 py-0.5 text-[0.6875rem] font-normal text-fg-muted">{x}</span>)}</span>}</p>
            <p className="text-xs text-fg-muted">{w.why}</p>
          </div></li>))}
      </ul>
      <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1.5">
        <Button size="xs" variant="secondary" onClick={onMarketing}>Make it Marketing</Button>
        <span className="text-xs text-fg-muted">Or reword it to be only about the buyer's own visit, booking or payment. You can still save it as an update.</span>
      </div>
    </div>
  );
}

export function TemplateEditor({ open, onOpenChange, template, languages, onSaved }: {
  open: boolean; onOpenChange: (o: boolean) => void; template: CrmTemplate | null; languages: Record<string, string>; onSaved?: (t: CrmTemplate) => void;
}) {
  const qc = useQueryClient(); const toast = useToast();
  const [f, setF] = React.useState<Form>(blank); const [busy, setBusy] = React.useState<"" | "save" | "submit">(""); const [errors, setErrors] = React.useState<Record<string, string>>({});
  const [uploading, setUploading] = React.useState(false);
  const bodyRef = React.useRef<HTMLTextAreaElement>(null); const fileRef = React.useRef<HTMLInputElement>(null);
  React.useEffect(() => { if (open) { setF(template ? fromTemplate(template) : blank()); setErrors({}); } }, [open, template]);
  const set = (ch: Partial<Form>) => setF((x) => ({ ...x, ...ch }));
  const nums = blanks(f.body);
  const addBlank = () => {
    const n = (nums.at(-1) ?? 0) + 1; const el = bodyRef.current; const tag = `{{${n}}}`;
    const at = el ? el.selectionStart : f.body.length;
    const body = f.body.slice(0, at) + tag + f.body.slice(at);
    set({ body, examples: [...f.examples.slice(0, n - 1), ...Array(Math.max(0, n - 1 - f.examples.length)).fill(""), f.examples[n - 1] ?? ""] });
    requestAnimationFrame(() => { el?.focus(); el?.setSelectionRange(at + tag.length, at + tag.length); });
  };
  const allButtons: Button_[] = [...(f.category === "MARKETING" && f.stop ? [{ type: "QUICK_REPLY" as const, text: STOP }] : []), ...f.buttons];
  const upload = async (file: File) => {
    setUploading(true);
    try { const fd = new FormData(); fd.append("file", file); const r = await api.upload<{ id: string; filename: string; mime_type: string }>("/api/v1/files", fd); set({ header_file: r }); }
    catch (e) { toast.error("Couldn't upload", (e as Error).message); } finally { setUploading(false); }
  };
  const save = async (submit: boolean) => {
    setBusy(submit ? "submit" : "save"); setErrors({});
    const body = {
      name: f.title, language: f.language, category: f.category, body: f.body, examples: nums.map((n) => f.examples[n - 1] ?? ""),
      header_type: f.header_type === "NONE" ? null : f.header_type, header_text: f.header_type === "TEXT" ? f.header_text : null,
      header_file_id: f.header_type === "IMAGE" || f.header_type === "DOCUMENT" ? f.header_file?.id ?? null : null, footer: f.footer || null, buttons: allButtons, submit,
    };
    try {
      const r = template ? await api.patch<CrmTemplate>(`/api/v1/wa-campaigns/templates/${template.id}`, body) : await api.post<CrmTemplate>("/api/v1/wa-campaigns/templates", body);
      qc.invalidateQueries({ queryKey: KEY });
      toast.success(submit ? "Sent to Meta for approval" : "Draft saved", submit ? "You'll see the result here, usually within minutes." : undefined);
      onSaved?.(r); onOpenChange(false);
    } catch (e) {
      const d = (e as ApiError).details as Record<string, string> | undefined; if (d) setErrors(d);
      toast.error(submit ? "Couldn't send for approval" : "Couldn't save", (e as Error).message);
      if (submit && !template && e instanceof ApiError && e.code === "template_rejected_by_meta") { qc.invalidateQueries({ queryKey: KEY }); onOpenChange(false); }
    } finally { setBusy(""); }
  };
  const preview = fillBody(f.body, nums.map(String), nums.map((n) => f.examples[n - 1] ?? ""));
  const warnings = useCategoryWarnings(f, open);
  const setButton = (i: number, ch: Partial<Button_>) => set({ buttons: f.buttons.map((b, j) => (j === i ? { ...b, ...ch } : b)) });
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent size="xl" title={template ? "Edit template" : "New WhatsApp template"} description="Meta checks every template. Clear wording, real samples and links to your own website get approved fastest.">
        <div className="grid gap-6 lg:grid-cols-[1fr_320px]">
          <div className="min-w-0 space-y-4">
            <div className="grid gap-4 sm:grid-cols-[1fr_180px]">
              <Field label="Name" required error={errors.name} hint={template?.meta_id ? "Can't change after it's sent to Meta." : "Only you see this. e.g. “Diwali offer 2026”"}>
                <Input value={f.title} maxLength={120} disabled={!!template?.meta_id} onChange={(e) => set({ title: e.target.value })} invalid={!!errors.name} />
              </Field>
              <Field label="Language" error={errors.language}><NativeSelect value={f.language} onChange={(e) => set({ language: e.target.value })}>{Object.entries(languages).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</NativeSelect></Field>
            </div>
            <Field label="Type" error={errors.category}>
              <div className="grid gap-2 sm:grid-cols-2">
                {([["MARKETING", "Marketing", "Offers, new launches, price changes, events."], ["UTILITY", "Update", "About something the buyer already asked for: a visit, a payment."]] as const).map(([v, l, h]) => (
                  <button key={v} type="button" onClick={() => set({ category: v })} aria-pressed={f.category === v}
                    className={cn("rounded-xl border px-3 py-2.5 text-left", f.category === v ? "border-primary bg-primary-soft/50" : "border-border hover:bg-surface-hover")}>
                    <p className="text-sm font-medium">{l}</p><p className="text-xs text-fg-muted">{h}</p>
                  </button>))}
              </div>
            </Field>
            <CategoryWarnings warnings={warnings} onMarketing={() => set({ category: "MARKETING" })} />
            <Field label="Header" hint="Optional. A bold line, a photo or a PDF at the top." error={errors.header_text || errors.header_file_id || errors.header_type}>
              <div className="space-y-2">
                <Segmented size="sm" value={f.header_type} onChange={(v) => set({ header_type: v, header_file: v === f.header_type ? f.header_file : null })}
                  options={[{ value: "NONE", label: "None" }, { value: "TEXT", label: "Text", icon: <Type /> }, { value: "IMAGE", label: "Photo", icon: <ImageIcon /> }, { value: "DOCUMENT", label: "PDF", icon: <FileText /> }]} />
                {f.header_type === "TEXT" && <Input value={f.header_text} maxLength={60} placeholder="e.g. Diwali offer at Ireo Victory Valley" onChange={(e) => set({ header_text: e.target.value })} aria-label="Header line" />}
                {(f.header_type === "IMAGE" || f.header_type === "DOCUMENT") && <div className="flex flex-wrap items-center gap-2">
                  {f.header_file ? <span className="flex min-w-0 items-center gap-1.5 rounded-lg bg-bg-subtle px-2.5 py-1.5 text-xs"><FileText className="size-3.5" /><span className="truncate">{f.header_file.filename}</span>
                    <button type="button" onClick={() => set({ header_file: null })} aria-label="Remove file"><X className="size-3.5" /></button></span> : null}
                  <Button size="sm" variant="secondary" loading={uploading} onClick={() => fileRef.current?.click()}><UploadCloud /> {f.header_file ? "Change" : f.header_type === "IMAGE" ? "Upload a photo" : "Upload a PDF"}</Button>
                  <input ref={fileRef} type="file" hidden accept={f.header_type === "IMAGE" ? "image/jpeg,image/png" : "application/pdf"} onChange={(e) => { const x = e.target.files?.[0]; if (x) upload(x); e.target.value = ""; }} />
                  <p className="w-full text-xs text-fg-muted">{f.header_type === "IMAGE" ? "An example for Meta. Each campaign can send its own photo." : "An example for Meta. Each campaign can send its own brochure."}</p>
                </div>}
              </div>
            </Field>
            <Field label="Message" required error={errors.body} hint={`${f.body.length} / 1,024 characters. Blanks like {{1}} are filled per buyer when you send a campaign.`}>
              <div className="space-y-2">
                <Textarea ref={bodyRef} rows={6} value={f.body} maxLength={1024} onChange={(e) => set({ body: e.target.value })} invalid={!!errors.body} aria-label="Message" />
                <Button size="xs" variant="soft" onClick={addBlank}><Plus /> Add a blank</Button>
              </div>
            </Field>
            {nums.length > 0 && <Field label="Samples for Meta" error={errors.examples} hint="What a real message would put in each blank.">
              <div className="grid gap-2 sm:grid-cols-2">{nums.map((n) => (
                <Input key={n} value={f.examples[n - 1] ?? ""} maxLength={200} placeholder={n === 1 ? "e.g. Priya" : "e.g. Ireo Victory Valley"} aria-label={`Sample for {{${n}}}`}
                  onChange={(e) => { const x = [...f.examples]; while (x.length < n) x.push(""); x[n - 1] = e.target.value; set({ examples: x }); }} />))}</div>
            </Field>}
            <Field label="Footer" hint="Optional small grey line, up to 60 characters." error={errors.footer}><Input value={f.footer} maxLength={60} placeholder="e.g. Acme Realty, Gurgaon" onChange={(e) => set({ footer: e.target.value })} /></Field>
            <Field label="Buttons" error={errors.buttons}>
              <div className="space-y-2">
                {f.category === "MARKETING" && <label className="flex items-center gap-3 rounded-xl border border-border px-3 py-2.5 text-sm">
                  <Switch checked={f.stop} onCheckedChange={(x) => set({ stop: x })} aria-label="Stop promotions button" /><span className="min-w-0 flex-1"><span className="font-medium">{`“${STOP}” button`}</span>
                  <span className="block text-xs text-fg-muted">Recommended. A tap marks the buyer as stopped, so they never get another campaign. Fewer blocks keep your number healthy.</span></span></label>}
                {f.buttons.map((b, i) => (
                  <div key={i} className="grid gap-2 rounded-xl border border-border p-2.5 sm:grid-cols-[8.5rem_minmax(0,1fr)_minmax(0,1fr)_auto]">
                    <NativeSelect size="sm" value={b.type} onChange={(e) => setButton(i, { type: e.target.value as Button_["type"] })} aria-label="Button type">
                      <option value="QUICK_REPLY">Reply</option><option value="URL">Open link</option><option value="PHONE_NUMBER">Call</option>
                    </NativeSelect>
                    <Input className="h-8" value={b.text} maxLength={25} placeholder={b.type === "URL" ? "See the project" : b.type === "PHONE_NUMBER" ? "Call us" : "Book a visit"} onChange={(e) => setButton(i, { text: e.target.value })} aria-label="Button label" />
                    {b.type === "URL" ? <Input className="h-8" value={b.url ?? ""} placeholder="https://your-site.com/project" onChange={(e) => setButton(i, { url: e.target.value })} aria-label="Link" />
                      : b.type === "PHONE_NUMBER" ? <Input className="h-8" type="tel" value={b.phone ?? ""} placeholder="+91 98765 43210" onChange={(e) => setButton(i, { phone: e.target.value })} aria-label="Phone number" /> : <span className="hidden sm:block" />}
                    <Button size="icon-sm" variant="ghost" onClick={() => set({ buttons: f.buttons.filter((_, j) => j !== i) })} aria-label="Remove button"><X /></Button>
                  </div>))}
                {allButtons.length < 6 && <Button size="xs" variant="ghost" onClick={() => set({ buttons: [...f.buttons, { type: "QUICK_REPLY", text: "" }] })}><Plus /> Add a button</Button>}
              </div>
            </Field>
          </div>
          <div className="min-w-0 lg:sticky lg:top-0 lg:self-start">
            <p className="mb-2 text-xs font-medium text-fg-muted">How it looks</p>
            <PhonePreview header={f.header_type === "NONE" ? null : f.header_type} headerText={f.header_text} headerFile={f.header_file?.filename} body={preview} footer={f.footer} buttons={allButtons.filter((b) => b.text)} />
            <p className="mt-3 flex gap-1.5 text-xs text-fg-muted"><Info className="mt-0.5 size-3.5 shrink-0" />Don't start or end with a blank, don't use short links, and name your business. Approved templates can't be edited; make a copy instead.</p>
          </div>
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button variant="secondary" loading={busy === "save"} disabled={!!busy} onClick={() => save(false)}>Save draft</Button>
          <Button loading={busy === "submit"} disabled={!!busy} onClick={() => save(true)}><Send /> Send for approval</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
