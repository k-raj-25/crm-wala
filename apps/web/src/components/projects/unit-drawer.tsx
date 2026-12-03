"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { motion } from "framer-motion";
import { CalendarPlus, Check, EyeOff, Handshake, History, Pencil, Phone, Scale, Sparkles, UserRound, Wand2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import * as React from "react";
import { ApiError, Button, Drawer, Field, Input, NativeSelect, PriceInput, Skeleton, Textarea, cn, formatDate, timeAgo, useTheme, useToast, WhatsAppIcon, currencySymbol, formatMoney } from "@crm/ui";
import { UnitRemarks } from "./unit-remarks";
import { ListingWriter } from "@/components/ai/listing-writer";
import { AsyncSelect, toLocalInput } from "@/components/forms/fields";
import { isMasked } from "@/components/records/phone-field";
import { UnitRental } from "@/components/rentals/rentals";
import { UnitDocuments } from "@/components/whatsapp/whatsapp";
import { useAiFeature } from "@/lib/ai";
import { useAccess, useCustomFields } from "@/lib/queries";
import { FlatFieldInput, flatFieldText } from "@/components/forms/record-form";
import { useOpenWaChat } from "@/lib/wa-chat";
import { api } from "@/lib/api";
import { MAX_COMPARE, compare, useCompare } from "@/lib/compare";
import { celebrate, useMotivationPrefs } from "@/components/motivation/celebration";
import { BHK_OPTIONS, FACINGS, STATUS, STATUS_ORDER, UNIT_KINDS, holdLeft, money, priceLine, sizeMatches, unitFieldsFor } from "@/lib/realestate";
import type { MatchLead, Project, Unit, UnitEvent, UnitStatus } from "@/lib/realestate";
import { CallButton, useCanCall } from "@/components/calls/calling";

const HOLDS = [[24, "1 day"], [48, "2 days"], [72, "3 days"], [168, "1 week"]] as const;
const NEEDS_CLIENT: UnitStatus[] = ["booked", "sold", "rented"];

function StatusPill({ status, big, label, color }: { status: UnitStatus; big?: boolean; label?: string | null; color?: string | null }) {
  const { resolved } = useTheme();
  const s = STATUS[status];
  const Icon = s.icon;
  const own = !!label && !!color; // a status the owner made: its own name and colour
  return <span className={cn("inline-flex items-center gap-1.5 rounded-full font-semibold", big ? "px-3 py-1 text-sm" : "px-2 py-0.5 text-xs")} style={own ? { background: color!, color: "#fff" } : { background: resolved === "dark" ? s.bgDark : s.bg, color: resolved === "dark" ? s.inkDark : s.ink }}><Icon className={big ? "size-4" : "size-3"} />{own ? label : s.label}</span>;
}

export function UnitDrawer({ unitId, onClose, canEdit }: { unitId: string | null; onClose: () => void; canEdit: boolean }) {
  const qc = useQueryClient();
  const toast = useToast(); const cheer = useMotivationPrefs();
  const router = useRouter();
  const canCall = useCanCall();
  const { me, has } = useAccess();
  const flatDefs = useCustomFields("unit").data ?? [];
  const [customKey, setCustomKey] = React.useState<string | null>(null);
  const { resolved } = useTheme();
  const [pending, setPending] = React.useState<UnitStatus | null>(null);
  const [hours, setHours] = React.useState(48);
  const [clientId, setClientId] = React.useState<string | null>(null);
  const [leadId, setLeadId] = React.useState<string | null>(null);
  const [note, setNote] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [editing, setEditing] = React.useState(false);
  const [visit, setVisit] = React.useState<{ lead: string | null; at: string } | null>(null);
  React.useEffect(() => { setPending(null); setEditing(false); setVisit(null); setClientId(null); setLeadId(null); setNote(""); }, [unitId]);
  // Header status button: scroll to "Change status" and give the current status a short wiggle.
  const statusRef = React.useRef<HTMLElement>(null);
  const [wiggle, setWiggle] = React.useState(0);
  React.useEffect(() => { if (!wiggle) return; const t = setTimeout(() => setWiggle(0), 700); return () => clearTimeout(t); }, [wiggle]);
  const jumpToStatus = () => {
    const calm = typeof window !== "undefined" && (window.matchMedia("(prefers-reduced-motion: reduce)").matches || document.documentElement.dataset.motion === "reduced");
    statusRef.current?.scrollIntoView({ behavior: calm ? "auto" : "smooth", block: "center" });
    setWiggle(0); setTimeout(() => setWiggle(Date.now()), calm ? 0 : 350); // start once the scroll has mostly landed
  };

  const unit = useQuery({ queryKey: ["unit", unitId], enabled: !!unitId, queryFn: () => api.get<Unit>(`/api/v1/units/${unitId}`) });
  const u = unit.data;
  const extras = u && has("custom_fields") ? unitFieldsFor(flatDefs, u.kind, u.bhk) : [];
  const history = useQuery({ queryKey: ["unit-history", unitId], enabled: !!unitId, queryFn: () => api.get<UnitEvent[]>(`/api/v1/units/${unitId}/history`) });
  const sellable = !!u && ["vacant", "for_sale", "for_rent", "on_hold"].includes(u.status);
  const matches = useQuery({ queryKey: ["unit-matches", unitId, u?.status, u?.sale_price, u?.bhk], enabled: !!unitId && sellable, queryFn: () => api.get<MatchLead[]>(`/api/v1/units/${unitId}/matches`) });

  const matching = useAiFeature("matching"); const writer = useAiFeature("writer"); const [writing, setWriting] = React.useState(false);
  const openChat = useOpenWaChat();
  const aiLeads = useQuery({ queryKey: ["unit-ai-leads", unitId], enabled: !!unitId && sellable && matching, staleTime: 5 * 60_000, retry: false, queryFn: () => api.get<{ unit: string; message: string; leads: { id: string; name: string; phone?: string | null; intent?: string | null; bhk?: string | null; budget_max?: number | null; url: string; why: string }[] }>(`/api/v1/ai/units/${unitId}/lead-matches`) });
  const [pitch, setPitch] = React.useState("");
  React.useEffect(() => { setPitch(aiLeads.data?.message ?? ""); }, [aiLeads.data?.message]);

  const refresh = () => { ["unit", "unit-history", "unit-docs", "unit-matches", "building", "project", "projects", "units"].forEach((k) => qc.invalidateQueries({ queryKey: [k] })); };
  const fail = (e: unknown) => toast.error(e instanceof ApiError ? e.message : "Something went wrong. Please try again.");

  const setStatus = async (status: string, extra: Record<string, unknown> = {}) => {
    setBusy(true);
    try {
      await api.post(`/api/v1/units/${unitId}/status`, { status, ...extra });
      toast.success(`${u?.name ?? "Unit"} is now ${(STATUS[status as UnitStatus]?.label ?? me?.workspace?.flat_statuses?.find((c) => c.key === status)?.label ?? status).toLowerCase()}`);
      if (status === "sold" || status === "booked") celebrate({ title: status === "sold" ? "Flat sold" : "Flat booked", value: u?.sale_price ?? null, currency: "INR", name: [u?.project_name, u?.name].filter(Boolean).join(" · "), lines: [], badges: [] }, cheer);
      setPending(null); setCustomKey(null); setNote(""); setClientId(null); setLeadId(null);
      refresh();
    } catch (e) { fail(e); } finally { setBusy(false); }
  };
  const approve = async () => {
    setBusy(true);
    try { await api.patch(`/api/v1/units/${unitId}`, { is_approved: true }); toast.success(`${u?.name ?? "Flat"} is now visible in the inventory`); refresh(); } catch (e) { fail(e); } finally { setBusy(false); }
  };
  const pick = (s: UnitStatus) => {
    if (!canEdit || !u || (s === u.status && !u.custom_status)) return;
    if (s === "on_hold" || NEEDS_CLIENT.includes(s)) setPending(s); else setStatus(s);
  };
  const pickCustom = (c: { key: string; base: string }) => {
    if (!canEdit || !u || u.custom_status === c.key) return;
    if (NEEDS_CLIENT.includes(c.base as UnitStatus)) { setPending(c.base as UnitStatus); setCustomKey(c.key); } else setStatus(c.key);
  };
  const confirm = () => {
    if (!pending) return;
    setStatus(customKey ?? pending, { note: note || undefined, ...(pending === "on_hold" ? { hold_hours: hours, lead_id: leadId } : { contact_id: clientId }) });
  };
  const holdFor = (m: MatchLead) => setStatus("on_hold", { hold_hours: 48, lead_id: m.id, note: `Held for ${m.name}` });

  const scheduleVisit = async () => {
    if (!visit || !u) return;
    setBusy(true);
    try {
      const start = new Date(visit.at);
      const lead = (matches.data ?? []).find((m) => m.id === visit.lead);
      await api.post("/api/v1/meetings", { title: `Site visit — ${lead?.name ?? "client"}, ${u.name}`, kind: "site_visit", starts_at: start.toISOString(), ends_at: new Date(start.getTime() + 45 * 60000).toISOString(),
        lead_id: visit.lead, unit_id: u.id, location: `${u.project_name ?? ""}${u.tower_name ? `, ${u.tower_name}` : ""}` });
      toast.success("Site visit scheduled"); setVisit(null); refresh(); qc.invalidateQueries({ queryKey: ["meetings"] });
    } catch (e) { fail(e); } finally { setBusy(false); }
  };
  const startDeal = async () => {
    if (!u) return;
    setBusy(true);
    try {
      const d = await api.post<{ id: string }>("/api/v1/deals", { name: `${u.name}, ${u.tower_name ?? ""}`.replace(/, $/, ""), unit_id: u.id, value: (u.status === "for_rent" ? u.monthly_rent : u.sale_price) ?? 0, contact_id: u.occupant_contact?.id ?? undefined });
      router.push(`/app/deals/${d.id}`);
    } catch (e) { fail(e); setBusy(false); }
  };

  return (
    <Drawer open={!!unitId} onOpenChange={(o) => !o && onClose()} width={540} title={u ? `${u.name} · ${u.tower_name ?? ""}` : "Flat"}
      headerAction={u ? (canEdit
        ? <button type="button" onClick={jumpToStatus} title="Change status" aria-label={`Status: ${u.status_label ?? STATUS[u.status].label}. Change status`} className="rounded-full transition-transform hover:scale-105 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary active:scale-95"><StatusPill status={u.status} label={u.status_label} color={u.status_color} /></button>
        : <StatusPill status={u.status} label={u.status_label} color={u.status_color} />) : undefined} description={u ? `${u.floor_label} · ${u.project_name}${u.project_city ? `, ${u.project_city}` : ""}` : undefined}>
      {!u ? <div className="space-y-4"><Skeleton className="h-16 w-full" /><Skeleton className="h-40 w-full" /><Skeleton className="h-32 w-full" /></div> : (
        <div className="space-y-6">
          <section className="rounded-xl border border-border bg-surface-2 p-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <StatusPill status={u.status} big label={u.status_label} color={u.status_color} />
              <p className="text-right text-xs text-fg-muted">{u.days_in_status != null && (u.days_in_status === 0 ? "Changed today" : `For ${u.days_in_status} day${u.days_in_status === 1 ? "" : "s"}`)}</p>
            </div>
            {!u.is_approved && (
              <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-lg bg-warning-soft px-3 py-2 text-sm text-warning">
                <span className="flex items-center gap-2"><EyeOff className="size-4 shrink-0" />Not approved yet: only the owner sees it. After approval it shows to the assigned person only, or to everyone if nobody is assigned.</span>
                {me?.role?.key === "owner" && <Button size="sm" variant="secondary" loading={busy} onClick={approve}>Approve and show</Button>}
              </div>
            )}
            {u.status === "on_hold" && (
              <p className="mt-3 rounded-lg px-3 py-2 text-sm" style={{ background: "color-mix(in srgb, #7c3aed 12%, transparent)" }}>
                Held {u.hold_lead ? <>for <Link href={`/app/leads/${u.hold_lead.id}`} className="font-medium text-primary hover:underline">{u.hold_lead.name}</Link></> : "for a client"}{u.held_by_name ? ` by ${u.held_by_name}` : ""} · <b>{holdLeft(u.hold_until)}</b>
              </p>
            )}
          </section>

          {canEdit && (
            <section ref={statusRef} aria-label="Change status" className="scroll-mt-4">
              <h3 className="mb-2 text-sm font-semibold">Change status</h3>
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                {STATUS_ORDER.map((s) => {
                  const m = STATUS[s]; const Icon = m.icon; const cur = u.status === s && !u.custom_status;
                  return (
                    <button key={s} type="button" disabled={busy} onClick={() => pick(s)} aria-pressed={cur} title={m.hint}
                      className={cn("flex h-11 items-center gap-2 rounded-lg border px-2 text-left text-[0.78125rem] font-medium transition-all", cur ? "border-transparent shadow-sm" : "border-border bg-surface hover:-translate-y-px hover:border-border-strong hover:shadow-xs", pending === s && "ring-2 ring-primary", cur && wiggle > 0 && "status-wiggle ring-2 ring-primary ring-offset-2 ring-offset-surface")}
                      style={cur ? { background: resolved === "dark" ? m.bgDark : m.bg, color: resolved === "dark" ? m.inkDark : m.ink } : undefined}>
                      <span className="grid size-6 shrink-0 place-items-center rounded-md" style={{ background: resolved === "dark" ? m.bgDark : m.bg, color: resolved === "dark" ? m.inkDark : m.ink }}><Icon className="size-3.5" /></span>
                      <span className="line-clamp-2 leading-tight">{m.label}</span>
                    </button>
                  );
                })}
                {(me?.workspace?.flat_statuses ?? []).map((c) => {
                  const cur = u.custom_status === c.key;
                  return (
                    <button key={c.key} type="button" disabled={busy} onClick={() => pickCustom(c)} aria-pressed={cur} title={`Behaves like ${STATUS[c.base as UnitStatus]?.label ?? c.base}`}
                      className={cn("flex h-11 items-center gap-2 rounded-lg border px-2 text-left text-[0.78125rem] font-medium transition-all", cur ? "border-transparent text-white shadow-sm" : "border-border bg-surface hover:-translate-y-px hover:border-border-strong hover:shadow-xs", cur && wiggle > 0 && "status-wiggle ring-2 ring-primary ring-offset-2 ring-offset-surface")} style={cur ? { background: c.color } : undefined}>
                      <span className="size-6 shrink-0 rounded-md" style={{ background: c.color }} /><span className="line-clamp-2 leading-tight">{c.label}</span>
                    </button>
                  );
                })}
              </div>
              {pending && (
                <motion.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }} className="mt-3 overflow-hidden">
                  <div className="space-y-3 rounded-xl border border-border bg-surface p-4">
                    {pending === "on_hold" ? (
                      <>
                        <Field label="Hold for how long?"><div className="flex flex-wrap gap-1.5">{HOLDS.map(([h, l]) => <button key={h} type="button" onClick={() => setHours(h)} aria-pressed={hours === h} className={cn("h-8 rounded-full border px-3 text-[0.8125rem] font-medium", hours === h ? "border-primary bg-primary-soft text-primary" : "border-border text-fg-muted hover:bg-surface-hover")}>{l}</button>)}</div></Field>
                        <Field label="For which client? (optional)"><AsyncSelect value={leadId} onChange={setLeadId} endpoint="/api/v1/leads" placeholder="Search your leads…" /></Field>
                      </>
                    ) : (
                      <Field label={pending === "rented" ? "Who is the tenant? (optional)" : "Who is the buyer? (optional)"}><AsyncSelect value={clientId} onChange={setClientId} endpoint="/api/v1/contacts" placeholder="Search your contacts…" /></Field>
                    )}
                    <Field label="Note (optional)"><Input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Anything worth remembering" maxLength={500} /></Field>
                    <div className="flex justify-end gap-2"><Button variant="ghost" size="sm" onClick={() => { setPending(null); setCustomKey(null); }}>Cancel</Button><Button size="sm" loading={busy} onClick={confirm}>Mark as {STATUS[pending].label.toLowerCase()}</Button></div>
                  </div>
                </motion.div>
              )}
            </section>
          )}

          {u.status === "rented" && <UnitRental unitId={u.id} label={`Flat ${u.number} · ${u.tower_name ?? ""} · ${u.project_name ?? ""}`} tenant={u.occupant_contact ? { id: u.occupant_contact.id, name: u.occupant_contact.name } : null} rent={u.monthly_rent} canEdit={canEdit} />}

          <section aria-label="Details">
            <div className="mb-2 flex items-center justify-between"><h3 className="text-sm font-semibold">Details</h3>{canEdit && !editing && <Button variant="ghost" size="sm" onClick={() => setEditing(true)}><Pencil /> Edit</Button>}</div>
            {editing ? <EditUnit u={u} onDone={() => { setEditing(false); refresh(); }} onError={fail} /> : (
              <dl className="grid grid-cols-2 gap-x-4 gap-y-3 rounded-xl border border-border p-4 text-sm">
                {[["Size", u.bhk ?? "—"], ["Area", u.area_sqft ? `${Math.round(u.area_sqft).toLocaleString("en-IN")} sq ft` : "—"], ["Facing", u.facing ?? "—"], ["Type", UNIT_KINDS.find((k) => k[0] === u.kind)?.[1] ?? u.kind],
                  ["Sale price", money(u.sale_price)], ["Monthly rent", money(u.monthly_rent)], ["Per sq ft", u.sale_price && u.area_sqft ? formatMoney(Math.round(u.sale_price / u.area_sqft)) : "—"], ["Asking", priceLine(u)],
                  ...(u.assigned_to_name ? [["Assigned to", u.assigned_to_name]] : []), ...(u.follow_up_at ? [["Next follow-up", formatDate(u.follow_up_at)]] : []),
                  ...extras.map((d): [string, string] => [d.label, flatFieldText(d.field_type, u.custom?.[d.key], money)])].map(([k, v]) => (
                  <div key={k}><dt className="text-xs text-fg-muted">{k}</dt><dd className="mt-0.5 font-medium tabular-nums">{v}</dd></div>))}
                {u.notes && <div className="col-span-2"><dt className="text-xs text-fg-muted">Notes</dt><dd className="mt-0.5 whitespace-pre-line">{u.notes}</dd></div>}
              </dl>
            )}
          </section>

          {(u.owner_contact || u.occupant_contact) && (
            <section aria-label="People" className="grid gap-2 sm:grid-cols-2">
              {([["Owner", u.owner_contact], [u.status === "rented" ? "Tenant" : "Buyer", u.occupant_contact]] as const).map(([label, p]) => p && (
                <Link key={label} href={`/app/contacts/${p.id}`} className="flex items-center gap-3 rounded-xl border border-border p-3 transition-colors hover:bg-surface-hover">
                  <span className="grid size-9 place-items-center rounded-full bg-primary-soft text-primary"><UserRound className="size-4" /></span>
                  <span className="min-w-0"><span className="block text-xs text-fg-muted">{label}</span><span className="block truncate text-sm font-medium">{p.name}</span>{p.phone && <span className="block truncate text-xs text-fg-subtle">{p.phone}</span>}</span>
                </Link>
              ))}
            </section>
          )}

          <UnitRemarks u={u} canEdit={canEdit} onChanged={refresh} />

          <section className="flex flex-wrap gap-2" aria-label="Actions">
            {canEdit && <Button variant="secondary" size="sm" onClick={() => setVisit({ lead: null, at: toLocalInput(new Date(Date.now() + 864e5).toISOString().replace(/T.*/, "T11:00:00")) })}><CalendarPlus /> Schedule site visit</Button>}
            {canEdit && <Button variant="secondary" size="sm" loading={busy} onClick={startDeal}><Handshake /> Start a deal</Button>}
            {writer && <Button variant="secondary" size="sm" onClick={() => setWriting(true)}><Wand2 /> Write listing</Button>}
            <CompareButton u={u} />
          </section>
          {visit && (
            <div className="space-y-3 rounded-xl border border-border bg-surface p-4">
              <Field label="Who is visiting?"><AsyncSelect value={visit.lead} onChange={(id) => setVisit({ ...visit, lead: id })} endpoint="/api/v1/leads" placeholder="Search your leads…" /></Field>
              <Field label="When?"><Input type="datetime-local" value={visit.at} onChange={(e) => setVisit({ ...visit, at: e.target.value })} /></Field>
              <div className="flex justify-end gap-2"><Button variant="ghost" size="sm" onClick={() => setVisit(null)}>Cancel</Button><Button size="sm" loading={busy} onClick={scheduleVisit} disabled={!visit.at}>Schedule</Button></div>
            </div>
          )}

          <UnitDocuments unit={u} canEdit={canEdit} defaultLead={u.hold_lead ?? (matches.data?.[0] ? { id: matches.data[0].id, name: matches.data[0].name } : null)} />

          {sellable && (matches.data?.length ?? 0) > 0 && (
            <section aria-label="Clients who may want this">
              <h3 className="mb-2 flex items-center gap-1.5 text-sm font-semibold"><Sparkles className="size-4 text-primary" /> Clients who may want this</h3>
              <ul className="divide-y divide-border rounded-xl border border-border">
                {matches.data!.map((m) => (
                  <li key={m.id} className="flex items-center gap-3 px-3 py-2.5">
                    <div className="min-w-0 flex-1">
                      <Link href={`/app/leads/${m.id}`} className="block truncate text-sm font-medium hover:text-primary">{m.name}</Link>
                      <p className="truncate text-xs text-fg-muted">{[m.intent ? m.intent.charAt(0).toUpperCase() + m.intent.slice(1) : null, m.bhk, m.budget_max ? `up to ${money(m.budget_max)}` : null].filter(Boolean).join(" · ")}{m.reasons.length ? ` — ${m.reasons.join(", ")}` : ""}</p>
                    </div>
                    {canCall ? <CallButton entity="lead" id={m.id} name={m.name} size="sm" variant="ghost" iconOnly /> : m.phone && !isMasked(m.phone) && <a href={`tel:${m.phone}`} aria-label={`Call ${m.name}`} className="grid size-8 place-items-center rounded-md text-fg-muted hover:bg-surface-hover hover:text-fg"><Phone className="size-4" /></a>}
                    {canEdit && u.status !== "on_hold" && <Button variant="secondary" size="sm" onClick={() => holdFor(m)} disabled={busy}>Hold</Button>}
                    {canEdit && <Button variant="ghost" size="sm" onClick={() => setVisit({ lead: m.id, at: toLocalInput(new Date(Date.now() + 864e5).toISOString().replace(/T.*/, "T11:00:00")) })}>Visit</Button>}
                  </li>
                ))}
              </ul>
            </section>
          )}

          {sellable && matching && (aiLeads.isLoading || (aiLeads.data?.leads.length ?? 0) > 0) && (
            <section aria-label="Interested leads">
              <h3 className="mb-2 flex items-center gap-1.5 text-sm font-semibold"><Sparkles className="size-4 text-primary" /> Interested leads</h3>
              {aiLeads.isLoading ? <Skeleton className="h-32 w-full" /> : (
                <div className="space-y-2">
                  <Field label="WhatsApp message" hint="{first_name} becomes each lead's first name"><Textarea rows={3} value={pitch} onChange={(e) => setPitch(e.target.value)} /></Field>
                  <ul className="divide-y divide-border rounded-xl border border-border">
                    {aiLeads.data!.leads.map((l) => (
                      <li key={l.id} className="flex items-center gap-3 px-3 py-2.5">
                        <div className="min-w-0 flex-1"><Link href={l.url} className="block truncate text-sm font-medium hover:text-primary">{l.name}</Link><p className="truncate text-xs text-fg-muted">{l.why}</p></div>
                        {l.phone && <Button variant="secondary" size="sm" onClick={() => openChat({ entity: "lead", id: l.id, text: pitch.replace(/\{first_name\}/g, l.name.split(" ")[0]) })}><WhatsAppIcon /> WhatsApp</Button>}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </section>
          )}

          <section aria-label="History">
            <h3 className="mb-2 flex items-center gap-1.5 text-sm font-semibold"><History className="size-4 text-fg-muted" /> History</h3>
            {history.isLoading ? <Skeleton className="h-20 w-full" /> : !(history.data?.length) ? <p className="text-sm text-fg-muted">Nothing yet.</p> : (
              <ol className="relative space-y-3 border-l border-border pl-4">
                {history.data.map((e) => (
                  <li key={e.id} className="relative text-sm">
                    <span className="absolute -left-[21px] top-1.5 size-2.5 rounded-full border-2 border-surface" style={{ background: e.to_status ? STATUS[e.to_status].bg : "var(--fg-subtle)" }} />
                    <p>{e.type === "status" && e.to_status ? <>Marked <b>{STATUS[e.to_status].label.toLowerCase()}</b>{e.from_status ? <span className="text-fg-muted"> (was {STATUS[e.from_status].label.toLowerCase()})</span> : null}</> : e.type === "visit" ? "Site visit" : e.type === "created" ? "Added to inventory" : e.note}</p>
                    {e.note && e.type !== "note" && <p className="text-[0.8125rem] text-fg-muted">{e.note}</p>}
                    <p className="text-xs text-fg-subtle" title={formatDate(e.created_at, "datetime")}>{e.user_name ? `${e.user_name} · ` : ""}{timeAgo(e.created_at)}</p>
                  </li>
                ))}
              </ol>
            )}
          </section>
        </div>
      )}
      {writer && u && <ListingWriter open={writing} onOpenChange={setWriting} unitId={u.id} projectId={u.project_id} label={`${u.name}${u.tower_name ? `, ${u.tower_name}` : ""}`} />}
    </Drawer>
  );
}

function CompareButton({ u }: { u: Unit }) {
  const list = useCompare(); const toast = useToast(); const router = useRouter();
  const inList = list.some((f) => f.id === u.id);
  const toggle = () => {
    const r = compare.toggle({ id: u.id, number: u.number, where: [u.tower_name, u.project_name].filter(Boolean).join(" · ") });
    if (r === "full") toast.error(`You can compare up to ${MAX_COMPARE} flats`, "Remove one to add another.");
  };
  return (
    <>
      <Button variant={inList ? "soft" : "secondary"} size="sm" onClick={toggle} aria-pressed={inList}>{inList ? <Check /> : <Scale />} {inList ? "In comparison" : "Add to comparison"}</Button>
      {inList && list.length > 1 && <Button variant="ghost" size="sm" onClick={() => router.push("/app/compare")}>Compare {list.length} flats</Button>}
    </>
  );
}

function EditUnit({ u, onDone, onError }: { u: Unit; onDone: () => void; onError: (e: unknown) => void }) {
  const [f, setF] = React.useState({ number: u.number, kind: u.kind, bhk: u.bhk ?? "", area_sqft: u.area_sqft?.toString() ?? "", facing: u.facing ?? "", sale_price: u.sale_price?.toString() ?? "", monthly_rent: u.monthly_rent?.toString() ?? "", notes: u.notes ?? "", owner_contact_id: u.owner_contact_id });
  const { has } = useAccess();
  const [custom, setCustom] = React.useState<Record<string, unknown>>(u.custom ?? {});
  const defs = useCustomFields("unit").data ?? [];
  const fields = has("custom_fields") ? unitFieldsFor(defs, f.kind, f.bhk) : [];
  // The project's size defaults (Project details › Sizes) fill fields this flat hasn't answered, as soon as its size is picked.
  const sizes = useQuery({ queryKey: ["project", u.project_id], queryFn: () => api.get<Project>(`/api/v1/projects/${u.project_id}`), staleTime: 60_000 }).data?.sizes;
  React.useEffect(() => {
    const z = sizes?.find((x) => x.defaults && sizeMatches(f.bhk, x.label));
    if (z?.defaults) setCustom((c) => ({ ...Object.fromEntries(Object.entries(z.defaults!).filter(([k]) => c[k] === undefined || c[k] === null)), ...Object.fromEntries(Object.entries(c).filter(([, v]) => v !== undefined && v !== null)) }));
  }, [f.bhk, sizes]); // eslint-disable-line react-hooks/exhaustive-deps
  const [busy, setBusy] = React.useState(false);
  const num = (v: string) => (v.trim() === "" ? null : Number(v));
  const save = async () => {
    setBusy(true);
    try {
      await api.patch(`/api/v1/units/${u.id}`, { number: f.number, kind: f.kind, bhk: f.bhk || null, area_sqft: num(f.area_sqft), facing: f.facing || null, sale_price: num(f.sale_price), monthly_rent: num(f.monthly_rent), notes: f.notes || null, owner_contact_id: f.owner_contact_id, custom: Object.fromEntries(fields.map((d) => [d.key, custom[d.key] === "" || (Array.isArray(custom[d.key]) && !(custom[d.key] as unknown[]).length) ? null : custom[d.key] ?? null])) });
      onDone();
    } catch (e) { onError(e); } finally { setBusy(false); }
  };
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value });
  return (
    <div className="grid grid-cols-2 gap-3 rounded-xl border border-border p-4">
      <Field label="Flat number"><Input value={f.number} onChange={set("number")} maxLength={20} /></Field>
      <Field label="Type"><NativeSelect value={f.kind} onChange={set("kind")}>{UNIT_KINDS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</NativeSelect></Field>
      <Field label="Size"><NativeSelect value={f.bhk} onChange={set("bhk")}><option value="">—</option>{BHK_OPTIONS.map((b) => <option key={b}>{b}</option>)}</NativeSelect></Field>
      <Field label="Area (sq ft)"><Input type="number" min={0} value={f.area_sqft} onChange={set("area_sqft")} /></Field>
      <Field label="Facing"><NativeSelect value={f.facing} onChange={set("facing")}><option value="">—</option>{FACINGS.map((b) => <option key={b}>{b}</option>)}</NativeSelect></Field>
      <Field label="Owner"><AsyncSelect value={f.owner_contact_id} onChange={(id) => setF({ ...f, owner_contact_id: id })} endpoint="/api/v1/contacts" initialLabel={u.owner_contact?.name} placeholder="Search contacts…" /></Field>
      <Field label={`Sale price (${currencySymbol()})`}><PriceInput value={f.sale_price} onValueChange={(x) => setF((p) => ({ ...p, sale_price: x }))} /></Field>
      <Field label={`Monthly rent (${currencySymbol()})`}><PriceInput value={f.monthly_rent} onValueChange={(x) => setF((p) => ({ ...p, monthly_rent: x }))} /></Field>
      {fields.length > 0 && (
        <div className="col-span-2 grid gap-3 rounded-lg bg-bg-subtle p-3 sm:grid-cols-2" aria-label="Extras for this flat">
          <p className="col-span-full text-xs font-medium text-fg-muted">Extras{f.bhk ? ` for ${f.bhk}` : ""}</p>
          {fields.map((d) => (
            <Field key={d.id} label={d.label} className={cn(["multi_select", "radio", "checkbox"].includes(d.field_type) && "sm:col-span-2")}>
              <FlatFieldInput def={d} value={custom[d.key]} onChange={(x) => setCustom((c) => ({ ...c, [d.key]: x }))} />
            </Field>
          ))}
        </div>
      )}
      <div className="col-span-2"><Field label="Notes"><Textarea rows={3} value={f.notes} onChange={set("notes")} maxLength={5000} /></Field></div>
      <div className="col-span-2 flex justify-end gap-2"><Button variant="ghost" size="sm" onClick={onDone}>Cancel</Button><Button size="sm" loading={busy} onClick={save}>Save details</Button></div>
    </div>
  );
}

