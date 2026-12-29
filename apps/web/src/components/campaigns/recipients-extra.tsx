"use client";
import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, Download, FileSpreadsheet, Search, Trash2, UploadCloud, UserPlus, XCircle } from "lucide-react";
import * as React from "react";
import {
  Badge, Button, Checkbox, Dialog, DialogContent, DialogFooter, EmptyState, Input, NativeSelect, Segmented, Skeleton, Switch, Table, TBody, TD, TH, THead, TR, cn, useDebounce, useToast,
} from "@crm/ui";
import { api } from "@/lib/api";
import { MultiPick, nf, type Audience, type Campaign } from "./shared";

type Kind = "leads" | "contacts";
type Person = { id: string; name: string; phone: string | null; phone_masked?: boolean; status: string | null; tags: string[]; wa_marketing: "allowed" | "stopped" | null };
type PeoplePage = { data: Person[]; meta: { page: number; pages: number; total: number } };
export type PickerOptions = { statuses: { key: string; label: string }[]; sources: string[]; projects: { id: string; name: string }[]; tags: string[] };

const CONSENT_BADGE = { allowed: { label: "Allowed offers", tone: "success" }, stopped: { label: "Stopped offers", tone: "danger" } } as const;

/** Tick leads and flat owners by hand: search, a few filters, tick on this page or every match at once. */
export function PeoplePicker({ open, onOpenChange, aud, onDone, options }: {
  open: boolean; onOpenChange: (o: boolean) => void; aud: Audience; options: PickerOptions | undefined;
  onDone: (leadIds: string[], contactIds: string[]) => void;
}) {
  const toast = useToast();
  const [kind, setKind] = React.useState<Kind>("leads");
  const [q, setQ] = React.useState(""); const term = useDebounce(q, 300);
  const [statuses, setStatuses] = React.useState<string[]>([]); const [tags, setTags] = React.useState<string[]>([]); const [projects, setProjects] = React.useState<string[]>([]);
  const [consent, setConsent] = React.useState("");
  const [page, setPage] = React.useState(1);
  const [leads, setLeads] = React.useState<Set<string>>(new Set()); const [contacts, setContacts] = React.useState<Set<string>>(new Set());
  const [all, setAll] = React.useState(false);
  React.useEffect(() => { if (open) { setLeads(new Set(aud.picked_lead_ids)); setContacts(new Set(aud.picked_contact_ids)); } }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  React.useEffect(() => setPage(1), [kind, term, statuses, tags, projects, consent]);
  const params = { kind, q: term || undefined, status: kind === "leads" ? statuses : undefined, project_id: kind === "leads" ? projects : undefined, tag: tags, consent: consent || undefined };
  const list = useQuery({ queryKey: ["wa-campaigns", "people", params, page], enabled: open, placeholderData: (p) => p,
    queryFn: () => api.page<Person>("/api/v1/wa-campaigns/people", { ...params, page }) as Promise<PeoplePage> });
  const sel = kind === "leads" ? leads : contacts; const setSel = kind === "leads" ? setLeads : setContacts;
  const rows = list.data?.data ?? [];
  const pageAll = rows.length > 0 && rows.every((r) => sel.has(r.id)); const pageSome = rows.some((r) => sel.has(r.id));
  const flip = (id: string) => setSel((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const flipPage = () => setSel((s) => { const n = new Set(s); rows.forEach((r) => (pageAll ? n.delete(r.id) : n.add(r.id))); return n; });
  const selectAll = async () => {
    setAll(true);
    try {
      const r = await api.get<{ ids: string[]; capped: boolean }>("/api/v1/wa-campaigns/people", { ...params, ids_only: 1 });
      setSel((s) => new Set([...s, ...r.ids].slice(0, 5000)));
      if (r.capped) toast.toast({ tone: "info", title: "First 5,000 picked", description: "You can pick up to 5,000 leads and 5,000 flat owners by hand. Use the filters for more." });
    } catch (e) { toast.error("Couldn't pick them all", (e as Error).message); } finally { setAll(false); }
  };
  const total = list.data?.meta.total ?? 0;
  const op = options;
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent size="xl" title="Pick people from the CRM" description="Tick anyone you want to add. They still need to have allowed WhatsApp offers (or match your consent choice) to get it.">
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <Segmented value={kind} onChange={setKind} options={[{ value: "leads", label: `Leads${leads.size ? ` · ${nf(leads.size)}` : ""}` }, { value: "contacts", label: `Flat owners${contacts.size ? ` · ${nf(contacts.size)}` : ""}` }]} />
            <Input className="min-w-0 flex-1 sm:max-w-xs" icon={<Search />} placeholder="Search name or email" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search people" />
          </div>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            {kind === "leads" && op && <MultiPick label="Status" value={statuses} onChange={setStatuses} options={op.statuses.map((x) => ({ value: x.key, label: x.label }))} />}
            {kind === "leads" && op && <MultiPick label="Project" value={projects} onChange={setProjects} options={op.projects.map((x) => ({ value: x.id, label: x.name }))} />}
            {op && <MultiPick label="Tags" value={tags} onChange={setTags} options={op.tags.map((x) => ({ value: x.toLowerCase(), label: x }))} />}
            <NativeSelect value={consent} onChange={(e) => setConsent(e.target.value)} aria-label="WhatsApp offers">
              <option value="">Any consent</option><option value="allowed">Allowed offers</option><option value="not_asked">Not asked yet</option><option value="stopped">Stopped offers</option>
            </NativeSelect>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-fg-muted">
            <span>{list.data ? `${nf(total)} ${kind === "leads" ? (total === 1 ? "lead" : "leads") : total === 1 ? "flat owner" : "flat owners"} match` : "…"}</span>
            <span className="flex gap-1">
              {total > rows.length && <Button size="xs" variant="ghost" loading={all} onClick={selectAll}>Pick all {nf(Math.min(total, 5000))} that match</Button>}
              {sel.size > 0 && <Button size="xs" variant="ghost" onClick={() => setSel(new Set())}>Clear {kind === "leads" ? "leads" : "flat owners"}</Button>}
            </span>
          </div>
          <div className="overflow-x-auto rounded-xl border border-border">
            {list.isLoading ? <Skeleton className="h-64" /> : rows.length === 0 ? <EmptyState compact icon={<UserPlus />} title="Nobody matches" description="Try another search or clear a filter." /> : (
              <Table>
                <THead><TR>
                  <TH className="w-10"><Checkbox checked={pageAll ? true : pageSome ? "indeterminate" : false} onCheckedChange={flipPage} aria-label="Pick everyone on this page" /></TH>
                  <TH>Name</TH><TH>Number</TH>{kind === "leads" && <TH className="hidden sm:table-cell">Status</TH>}<TH>WhatsApp offers</TH>
                </TR></THead>
                <TBody>{rows.map((r) => (
                  <TR key={r.id} className={cn("cursor-pointer hover:bg-surface-hover", sel.has(r.id) && "bg-primary-soft/40")} onClick={() => flip(r.id)}>
                    <TD onClick={(e) => e.stopPropagation()}><Checkbox checked={sel.has(r.id)} onCheckedChange={() => flip(r.id)} aria-label={`Pick ${r.name}`} /></TD>
                    <TD className="max-w-[14rem] truncate font-medium">{r.name}</TD>
                    <TD className="whitespace-nowrap tabular text-fg-muted">{r.phone ?? <span className="text-fg-subtle">No number</span>}</TD>
                    {kind === "leads" && <TD className="hidden whitespace-nowrap sm:table-cell">{r.status}</TD>}
                    <TD>{r.wa_marketing ? <Badge tone={CONSENT_BADGE[r.wa_marketing].tone}>{CONSENT_BADGE[r.wa_marketing].label}</Badge> : <span className="text-xs text-fg-subtle">Not asked</span>}</TD>
                  </TR>))}</TBody>
              </Table>)}
          </div>
          {(list.data?.meta.pages ?? 1) > 1 && <div className="flex items-center justify-between text-xs text-fg-muted">
            <span>Page {list.data!.meta.page} of {list.data!.meta.pages}</span>
            <span className="flex gap-1"><Button size="xs" variant="ghost" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button><Button size="xs" variant="ghost" disabled={page >= list.data!.meta.pages} onClick={() => setPage(page + 1)}>Next</Button></span>
          </div>}
        </div>
        <DialogFooter className="items-center">
          <p className="mr-auto text-sm text-fg-muted" data-testid="picked-count">{nf(leads.size)} {leads.size === 1 ? "lead" : "leads"} and {nf(contacts.size)} {contacts.size === 1 ? "flat owner" : "flat owners"} picked</p>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button onClick={() => { onDone([...leads], [...contacts]); onOpenChange(false); }}>Use these people</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

type Check = {
  file: string; columns: { phone: string | null; name: string | null; consent: string | null }; rows: number; valid: number; invalid_count: number;
  invalid: { row: number; value: string; name: string; reason: string }[]; repeats: number; already: number; over_limit: number; limit: number; with_consent: number;
  sample: { phone: string; name: string | null; consent: "allowed" | "no" | null; in_crm: string | true | null }[]; campaign?: Campaign;
};

const SAMPLE_CSV = "Name,Phone,Consent\nPriya Mehta,+91 98765 43210,yes\nRohan Gupta,9812345678,yes\n";

/** Upload a CSV / Excel list of numbers: check it first (good rows, bad rows, repeats), then add it. */
export function ListUpload({ campaignId, aud, onSaved }: { campaignId: string; aud: Audience; onSaved: (c: Campaign) => void }) {
  const toast = useToast();
  const ref = React.useRef<HTMLInputElement>(null);
  const [file, setFile] = React.useState<File | null>(null); const [check, setCheck] = React.useState<Check | null>(null);
  const [busy, setBusy] = React.useState(false); const [agreed, setAgreed] = React.useState(aud.upload.agreed);
  const send = async (f: File, dry: boolean) => {
    const fd = new FormData(); fd.append("file", f); if (agreed) fd.append("agreed", "1");
    return api.upload<Check>(`/api/v1/wa-campaigns/campaigns/${campaignId}/upload${dry ? "?dry_run=1" : ""}`, fd);
  };
  const pick = async (f: File) => {
    setBusy(true);
    try { setCheck(await send(f, true)); setFile(f); setAgreed(aud.upload.agreed); }
    catch (e) { toast.error("Couldn't read the file", (e as Error).message); } finally { setBusy(false); }
  };
  const add = async () => {
    if (!file) return;
    setBusy(true);
    try { const r = await send(file, false); if (r.campaign) onSaved(r.campaign); toast.success("List added", `${nf(r.valid)} numbers added to this campaign.`); setCheck(null); setFile(null); }
    catch (e) { toast.error("Couldn't add the list", (e as Error).message); } finally { setBusy(false); }
  };
  const sampleHref = `data:text/csv;charset=utf-8,${encodeURIComponent(SAMPLE_CSV)}`;
  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="secondary" loading={busy && !check} onClick={() => ref.current?.click()}><UploadCloud /> {aud.upload.count ? "Add another list" : "Upload a list"}</Button>
        <a href={sampleHref} download="campaign-numbers-sample.csv" className="inline-flex items-center gap-1 text-xs text-primary hover:underline"><Download className="size-3.5" />Sample file</a>
        <input ref={ref} type="file" hidden accept=".csv,.txt,.xlsx,.xlsm,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
          onChange={(e) => { const x = e.target.files?.[0]; if (x) pick(x); e.target.value = ""; }} aria-label="Upload a list of numbers" />
      </div>
      <Dialog open={!!check} onOpenChange={(o) => { if (!o) { setCheck(null); setFile(null); } }}>
        {check && <DialogContent size="lg" title={`Check ${check.file}`} description={`Numbers read from the “${check.columns.phone ?? "phone"}” column${check.columns.name ? `, names from “${check.columns.name}”` : ""}${check.columns.consent ? `, consent from “${check.columns.consent}”` : ""}.`}>
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              {([["Ready to add", check.valid, "success"], ["Can't use", check.invalid_count, check.invalid_count ? "danger" : undefined], ["Repeated in the file", check.repeats, undefined], ["Already in this campaign", check.already, undefined]] as const).map(([l, n, tone]) => (
                <div key={l} className="rounded-xl border border-border px-3 py-2"><p className="text-xs text-fg-muted">{l}</p><p className={cn("text-lg font-semibold tabular", tone === "success" && "text-success", tone === "danger" && "text-danger")}>{nf(n)}</p></div>))}
            </div>
            {check.over_limit > 0 && <p className="rounded-lg bg-warning-soft/60 px-3 py-2 text-xs text-warning">A campaign holds up to {nf(check.limit)} uploaded numbers, so the last {nf(check.over_limit)} are left out.</p>}
            {check.sample.length > 0 && <div>
              <p className="mb-1.5 flex items-center gap-1.5 text-sm font-medium"><CheckCircle2 className="size-4 text-success" />Good numbers{check.valid > check.sample.length ? ` (first ${check.sample.length})` : ""}</p>
              <div className="max-h-56 overflow-auto rounded-xl border border-border"><Table>
                <THead><TR><TH>Number</TH><TH>Name</TH><TH>Consent in file</TH><TH>In the CRM</TH></TR></THead>
                <TBody>{check.sample.map((x) => (
                  <TR key={x.phone}><TD className="whitespace-nowrap tabular">{x.phone}</TD><TD className="max-w-[10rem] truncate">{x.name ?? <span className="text-fg-subtle">-</span>}</TD>
                    <TD>{x.consent === "allowed" ? "Yes" : x.consent === "no" ? "No" : <span className="text-fg-subtle">Not given</span>}</TD>
                    <TD className="max-w-[10rem] truncate">{x.in_crm === true ? "Yes" : x.in_crm ?? <span className="text-fg-subtle">New</span>}</TD></TR>))}</TBody>
              </Table></div>
            </div>}
            {check.invalid.length > 0 && <div>
              <p className="mb-1.5 flex items-center gap-1.5 text-sm font-medium"><XCircle className="size-4 text-danger" />Rows that can't be used{check.invalid_count > check.invalid.length ? ` (first ${check.invalid.length})` : ""}</p>
              <div className="max-h-48 overflow-auto rounded-xl border border-border"><Table>
                <THead><TR><TH>Row</TH><TH>What it says</TH><TH>Why</TH></TR></THead>
                <TBody>{check.invalid.map((x) => (<TR key={x.row}><TD className="tabular">{x.row}</TD><TD className="max-w-[12rem] truncate">{x.value || <span className="text-fg-subtle">empty</span>}{x.name ? ` · ${x.name}` : ""}</TD><TD>{x.reason}</TD></TR>))}</TBody>
              </Table></div>
            </div>}
            <label className="flex items-start gap-2.5 rounded-xl border border-border px-3 py-2.5 text-sm">
              <Checkbox checked={agreed} onCheckedChange={setAgreed} aria-label="Everyone in this list agreed" className="mt-0.5" />
              <span><span className="font-medium">Everyone in this list agreed to get WhatsApp offers from us</span>
                <span className="block text-xs text-fg-muted">{check.with_consent ? `${nf(check.with_consent)} rows already say yes in the file. ` : ""}Without this, new numbers only get it when their row says yes. People who asked to stop are always left out. Recorded on each person’s timeline.</span></span>
            </label>
          </div>
          <DialogFooter>
            <Button variant="ghost" onClick={() => { setCheck(null); setFile(null); }}>Cancel</Button>
            <Button loading={busy} disabled={!check.valid} onClick={add}><FileSpreadsheet /> Add {nf(check.valid)} {check.valid === 1 ? "number" : "numbers"}</Button>
          </DialogFooter>
        </DialogContent>}
      </Dialog>
    </>
  );
}

/** What's been added by hand: picked people and uploaded lists, each with a way to take it back out. */
const PICK_WHY: Record<string, string> = {
  no_consent: "not allowed WhatsApp offers and not added or in touch recently, so left out. Mark them “Allowed” on their WhatsApp tab, or pick a longer “Recent” window",
  stopped: "asked to stop WhatsApp offers, so always left out",
  tagged: "has a tag you chose to leave out (see Leave out these tags)",
  no_phone: "no usable mobile number",
  us_number: "a +1 number, which Meta blocks for offers",
  recent_campaign: "already got a campaign in the last few days",
};
function pickedNote(state: Record<string, number> | undefined, consent: string): string[] {
  if (!state) return [];
  const lines = Object.entries(PICK_WHY).filter(([k]) => state[k]).map(([k, why]) => `${state[k]} picked: ${why}.`);
  if (state.recent && consent === "allowed") lines.push(`${state.recent} picked: only counted under “Also people who enquired recently”.`);
  return lines;
}
export function AddedSummary({ aud, setA, state }: { aud: Audience; setA: (ch: Partial<Audience>) => void; state?: Record<string, number> }) {
  const notes = pickedNote(state, aud.consent);
  const picked = aud.picked_lead_ids.length + aud.picked_contact_ids.length;
  if (!picked && !aud.upload.count) return null;
  return (
    <ul className="space-y-1.5 text-sm" data-testid="added-summary">
      {picked > 0 && <li className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-bg-subtle px-3 py-2">
        <span><UserPlus className="mr-1.5 inline size-4 text-fg-muted" /><b className="tabular">{nf(aud.picked_lead_ids.length)}</b> leads and <b className="tabular">{nf(aud.picked_contact_ids.length)}</b> flat owners picked by hand</span>
        <Button size="xs" variant="ghost" onClick={() => setA({ picked_lead_ids: [], picked_contact_ids: [] })}><Trash2 /> Remove</Button>
        {notes.length > 0 && <ul className="basis-full space-y-0.5 text-xs text-fg-muted" data-testid="picked-why">{notes.map((n) => <li key={n}>{n}</li>)}</ul>}
      </li>}
      {aud.upload.count > 0 && <li className="rounded-lg bg-bg-subtle px-3 py-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="min-w-0"><FileSpreadsheet className="mr-1.5 inline size-4 text-fg-muted" /><b className="tabular">{nf(aud.upload.count)}</b> numbers from <span className="break-all">{aud.upload.files.join(", ")}</span></span>
          <Button size="xs" variant="ghost" onClick={() => setA({ upload: { files: [], agreed: false, count: 0, people: [] } })}><Trash2 /> Remove</Button>
        </div>
        <label className="mt-1.5 flex items-center gap-2 text-xs text-fg-muted"><Switch checked={aud.upload.agreed} onCheckedChange={(x) => setA({ upload: { ...aud.upload, agreed: x } })} aria-label="Everyone in these lists agreed" />Everyone in these lists agreed to get WhatsApp offers</label>
      </li>}
    </ul>
  );
}
