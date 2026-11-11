"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Calendar, CheckSquare, ChevronDown, ClipboardList, ExternalLink, Flame, Home, Link2, ListPlus, Mail, MapPin, MessageCircle, Pencil, Phone, Plus, RefreshCw, Tag, Trash2, User, UserCheck, X } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { Avatar, Badge, Button, ColorChip, DropdownContent, DropdownItem, DropdownMenu, DropdownTrigger, EmptyState, SkeletonRows, cn, formatDate, formatMoney, timeAgo } from "@crm/ui";
import { api } from "@/lib/api";
import { INTENTS, SOURCES, label } from "@/lib/constants";
import { BHK_OPTIONS } from "@/lib/realestate";
import { useAccess, useCustomFields, useMe } from "@/lib/queries";
import type { Lead, Meeting, Task } from "@/lib/types";
import { AreaInput, AsyncSelect, MemberSelect, TagInput, fromLocalInput, toLocalInput } from "../forms/fields";
import { CallButton } from "../calls/calling";
import { FirstCallBanner, type FirstCall } from "../leads/first-call";
import { NextActionCard } from "../leads/next-action";
import { ScorePill } from "../list/cells";
import { useUI } from "../shell/ui-context";
import { InlineField } from "./inline-field";
import { PhoneField, PhoneText } from "./phone-field";
import { CustomRow, Fact, Glance, InlineTitle, Row, FoldCard } from "./record-bits";
import { useToggleTask, TaskRow } from "./related";
import { isMasked } from "./phone-field";

type Rec = Lead & Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any

export type LeadViewProps = {
  id: string; lead: Rec; save: (p: Record<string, unknown>) => Promise<unknown>; canEdit: boolean;
  setTab: (t: string) => void; setEdit: (o: boolean) => void; setConvert: (o: boolean) => void; setDel: (o: boolean) => void;
  /** Slid in over the list (true) or shown as a full page after a direct link (false). */
  panel: boolean; onClose?: () => void;
  refresh: () => void; refreshing: boolean;
  wa: boolean; companyCall: boolean;
  /** Pieces RecordPage already builds for every record type. */
  headerExtras: React.ReactNode; activity: React.ReactNode; aiCard: React.ReactNode; matches: React.ReactNode;
};

const HEAT = (score: number) => (score >= 70 ? "Hot" : score >= 40 ? "Warm" : "Cold");

/** One value in the strip under the name: icon, the value, and what it is. */
function Chip({ icon, caption, children, tone, note }: { icon: React.ReactNode; caption: string; children: React.ReactNode; tone?: string; note?: string }) {
  return (
    <div className="flex min-w-0 items-center gap-2.5 border-b border-border/50 px-3 py-2.5 @6xl:border-b-0" data-chip={caption}>
      <span className={cn("grid size-8 shrink-0 place-items-center rounded-lg bg-primary-soft text-primary [&>svg]:size-4", tone)}>{icon}</span>
      <div className="min-w-0"><div className="truncate text-sm font-semibold leading-tight">{children}</div><p className="mt-0.5 truncate text-xs text-fg-subtle">{note ? `${caption} · ${note}` : caption}</p></div>
    </div>
  );
}

/** A button of the vertical rail down the right edge (a row under the header on small screens). */
function RailBtn({ icon, text, onClick, danger, href, title, tour }: { icon: React.ReactNode; text: string; onClick?: () => void; danger?: boolean; href?: string; title?: string; tour?: string }) {
  const cls = cn("flex min-w-[64px] shrink-0 flex-col items-center gap-1 rounded-xl px-2 py-2.5 text-[0.6875rem] font-medium leading-tight transition-colors [&>svg]:size-5", danger ? "text-danger hover:bg-danger-soft" : "text-fg-muted hover:bg-surface-hover hover:text-fg");
  return href ? <a href={href} title={title} data-tour={tour} className={cls}>{icon}<span>{text}</span></a> : <button type="button" onClick={onClick} title={title} data-tour={tour} className={cls}>{icon}<span>{text}</span></button>;
}

function FollowUps({ id, lead, name, onAll }: { id: string; lead: Rec; name: string; onAll: () => void }) {
  const { can } = useAccess(); const ui = useUI(); const toggle = useToggleTask();
  const q = useQuery({ queryKey: ["tasks", "lead", id, { sort: "due_at" }], queryFn: () => api.page<Task>("/api/v1/tasks", { lead_id: id, per_page: 50, sort: "due_at" }) });
  const open = (q.data?.data ?? []).filter((t) => t.status !== "completed");
  const next = lead.next_follow_up_at; const late = next && new Date(next) < new Date();
  return (
    <div className="rounded-xl border border-border bg-surface shadow-xs" data-card="follow-ups">
      <div className="flex flex-wrap items-center gap-x-2.5 gap-y-2 px-4 py-2.5"><span className="grid size-8 shrink-0 place-items-center rounded-lg bg-primary-soft text-primary"><CheckSquare className="size-4" /></span><h3 className="flex-1 whitespace-nowrap text-[0.9375rem] font-semibold">Follow-ups <span className="font-normal text-fg-subtle">({open.length + (next ? 1 : 0)})</span></h3>
        {can("tasks.create") && <Button size="xs" variant="secondary" onClick={() => ui.openCreate("task", { lead_id: id, kind: "follow_up", title: `Follow up: ${name}` })}><Plus /> New follow-up</Button>}</div>
      <div className="border-t border-border/60 px-2 pb-2 pt-1">
        {next && <div className={cn("mx-2 my-2 rounded-lg border-l-4 bg-bg-subtle px-3 py-2.5", late ? "border-danger" : "border-primary")}>
          {late && <Badge tone="danger">Overdue</Badge>}
          <p className="mt-1 line-clamp-2 break-words text-sm font-medium">Next follow-up with {name}</p>
          <p className={cn("mt-0.5 flex items-center gap-1.5 text-xs", late ? "font-medium text-danger" : "text-fg-muted")}><Calendar className="size-3.5" />{formatDate(next, "datetime")} · {timeAgo(next)}</p>
        </div>}
        {q.isLoading ? <div className="p-2"><SkeletonRows rows={2} /></div> : open.length > 0 ? <ul>{open.slice(0, 3).map((t) => <TaskRow key={t.id} t={t} onToggle={(x) => toggle.mutate(x)} />)}</ul>
          : !next && <p className="px-2 py-2 text-[0.8125rem] text-fg-muted">No follow-ups yet. Schedule the next step so this lead never goes cold.</p>}
        {open.length > 3 && <button type="button" onClick={onAll} data-more className="mx-3 mb-1 mt-1 text-xs font-medium text-primary hover:underline">{`+${open.length - 3} more in the Tasks tab`}</button>}
      </div>
    </div>
  );
}

function Visits({ id, name, lead, onAll }: { id: string; name: string; lead: Rec; onAll: () => void }) {
  const { can } = useAccess(); const ui = useUI();
  const q = useQuery({ queryKey: ["meetings", "lead", id, { sort: "-starts_at" }], queryFn: () => api.page<Meeting>("/api/v1/meetings", { lead_id: id, per_page: 50, sort: "-starts_at" }) });
  const all = q.data?.data ?? []; const shown = all.slice(0, 4);
  // closed, the card still says the one thing that matters: the visit coming up, or else the last one
  const now = Date.now(); const live = (m: Meeting) => m.status !== "completed" && m.status !== "canceled" && new Date(m.starts_at).getTime() >= now;
  const coming = all.filter(live).sort((x, y) => +new Date(x.starts_at) - +new Date(y.starts_at))[0]; const last = all.find((m) => !live(m));
  const peek = q.isLoading ? "Loading…" : coming ? <span className="font-medium text-primary">{`Next: ${formatDate(coming.starts_at, "datetime")}`}</span> : last ? `Last: ${formatDate(last.starts_at, "datetime")} · ${label(last.status)}` : "No visits scheduled";
  return (
    <FoldCard fold="lead-visits" card="visits" icon={<Home />} title="Visits" count={all.length} peek={peek}
      actions={can("meetings.create") && <Button size="xs" variant="secondary" onClick={() => ui.openCreate("meeting", { lead_id: id, kind: "site_visit", title: `Site visit with ${name}`, ...(lead.unit_id ? { unit_id: lead.unit_id } : {}) })}><Plus /> New visit</Button>}>
      {q.isLoading ? <SkeletonRows rows={2} /> : !shown.length ? <EmptyState compact icon={<Home />} title="No visits scheduled" /> : (
        <ul className="space-y-2">{shown.map((m) => (
          <li key={m.id} className="flex items-start gap-3"><span className="mt-0.5 grid size-8 shrink-0 place-items-center rounded-lg bg-primary-soft text-primary"><Calendar className="size-4" /></span>
            <div className="min-w-0 flex-1"><p className="truncate text-sm font-medium" title={m.title}>{m.title}</p><p className="text-xs text-fg-muted">{formatDate(m.starts_at, "datetime")}</p></div>
            <Badge tone={m.status === "completed" ? "success" : m.status === "canceled" ? "neutral" : "primary"}>{label(m.status)}</Badge></li>))}</ul>)}
      {all.length > shown.length && <button type="button" onClick={onAll} data-more className="mt-2 text-xs font-medium text-primary hover:underline">{`See all ${all.length}`}</button>}
    </FoldCard>
  );
}

/**
 * How a lead is laid out, whether it slides in over the list or is opened by a direct link.
 * Header and the strip of key facts stay in view; below, details, the activity feed and follow-ups/visits sit side by side
 * (stacked when narrow), so a rep sees the whole lead without scrolling or opening anything else.
 */
export function LeadView(p: LeadViewProps) {
  const { id, lead, save, canEdit, panel } = p;
  const { can } = useAccess(); const ui = useUI(); const qc = useQueryClient(); const { data: me } = useMe(); const customDefs = useCustomFields("lead"); const { has } = useAccess();
  const statuses = me?.workspace?.lead_statuses ?? []; const st = statuses.find((s) => s.key === lead.status);
  const name = lead.name ?? `${lead.first_name} ${lead.last_name ?? ""}`.trim();
  const nameSave = (v: string | null) => save({ first_name: (v ?? "").split(" ")[0], last_name: (v ?? "").split(" ").slice(1).join(" ") || null });
  const custom = lead.custom as Record<string, unknown>;
  const callEl = p.companyCall ? <CallButton entity="lead" id={id} name={name} size="sm" variant="primary" /> : <Button size="sm" onClick={() => ui.openCreate("call", { lead_id: id })}><Phone /> Log a call</Button>;
  const e = lead.email; const late = !!lead.next_follow_up_at && new Date(lead.next_follow_up_at) < new Date();
  const reqSummary = [lead.bhk, lead.intent && INTENTS.find((i) => i[0] === lead.intent)?.[1].replace("Wants to ", ""), lead.budget_max ? `up to ${formatMoney(lead.budget_max)}` : null].filter(Boolean).join(" · ");

  const rail = (
    <>
      {p.companyCall ? <div className="flex min-w-[64px] shrink-0 justify-center py-1"><CallButton entity="lead" id={id} name={name} size="sm" variant="ghost" /></div>
        : can("meetings.create") && <RailBtn icon={<Phone />} text="Log call" onClick={() => ui.openCreate("call", { lead_id: id })} />}
      {p.wa && lead.phone && can("emails.create") && <RailBtn icon={<MessageCircle className="text-[#25d366]" />} text="WhatsApp" onClick={() => p.setTab("whatsapp")} />}
      {e && can("emails.create") && <RailBtn icon={<Mail />} text="Email" onClick={() => ui.openCompose({ to: e, lead_id: id })} />}
      {canEdit && <RailBtn icon={<Pencil />} text="Edit" onClick={() => p.setEdit(true)} />}
      {lead.status !== "converted" && can("leads.convert") && <RailBtn icon={<UserCheck />} text="Convert" onClick={() => p.setConvert(true)} title="Convert to client" />}
      {can("leads.delete") && <RailBtn icon={<Trash2 />} text="Delete" danger onClick={() => p.setDel(true)} />}
    </>
  );

  const intent = lead.intent ? (INTENTS.find((i) => i[0] === lead.intent)?.[1] ?? label(lead.intent)).replace("Wants to ", "").replace(/^\w/, (c) => c.toUpperCase()) : null;
  const budget = lead.budget_min && lead.budget_max ? `${formatMoney(lead.budget_min)} – ${formatMoney(lead.budget_max)}` : lead.budget_max ? `Up to ${formatMoney(lead.budget_max)}` : lead.budget_min ? `From ${formatMoney(lead.budget_min)}` : null;
  const areas: string[] = lead.locations ?? []; const tags: string[] = lead.tags ?? [];
  const pill = "max-w-full truncate rounded-full bg-primary/10 px-2.5 py-0.5 text-xs font-medium";
  const noDetails = !lead.email && !tags.length && !lead.description;
  const noReq = !intent && !lead.bhk && !budget && !lead.project_name && !lead.unit_label && !areas.length;

  const left = (
    <div className="space-y-3">
      {/* phone, source and the follow-up are already in the strip above, so the summary leaves them out */}
      <Glance fold="lead-details" title="Lead details" icon={<User />} empty={noDetails && canEdit} actions={canEdit && <Button variant="ghost" size="xs" onClick={() => p.setEdit(true)}>Edit</Button>}
        summary={<dl className="grid grid-cols-2 gap-x-4 gap-y-3">
          <Fact label="Email" wide>{lead.email ? <span className="block truncate" title={lead.email} translate="no">{lead.email}</span> : <span className="font-normal text-fg-subtle">—</span>}</Fact>
          <Fact label="Last contacted">{lead.last_contacted_at ? timeAgo(lead.last_contacted_at) : "Never"}</Fact>
          <Fact label="Created">{formatDate(lead.created_at)}</Fact>
          {tags.length > 0 && <Fact label="Tags" wide><span className="flex flex-wrap gap-1.5 pt-0.5" translate="no">{tags.slice(0, 3).map((t) => <span key={t} className={pill} title={t}>{t}</span>)}{tags.length > 3 && <span className="rounded-full border border-border px-2 py-0.5 text-xs font-medium text-fg-muted">{`+${tags.length - 3} more`}</span>}</span></Fact>}
          {lead.description && <Fact label="Notes" wide><span className="line-clamp-2 whitespace-pre-line font-normal text-fg-muted" translate="no">{lead.description}</span></Fact>}
        </dl>}>
        <dl className="divide-y divide-border/60">
          <InlineField label="Email" type="email" value={lead.email} onSave={(v) => save({ email: v })} editable={canEdit} />
          <PhoneField plural="leads" id={id} value={lead.phone} onSave={(v) => save({ phone: v })} editable={canEdit} />
          <InlineField label="Source" value={lead.source} display={lead.source && label(lead.source)} options={SOURCES.map((s) => [s, label(s)])} onSave={(v) => save({ source: v })} editable={canEdit} />
          <InlineField label="Follow-up" type="datetime-local" value={toLocalInput(lead.next_follow_up_at)} display={lead.next_follow_up_at && formatDate(lead.next_follow_up_at, "datetime")} onSave={(v) => save({ next_follow_up_at: fromLocalInput(v ?? "") })} editable={canEdit} placeholder="Schedule…" />
          <Row label="Last contacted">{lead.last_contacted_at ? timeAgo(lead.last_contacted_at) : "Never"}</Row>
          <div className="grid grid-cols-[110px_1fr] items-start gap-3 py-2 text-sm"><dt className="pt-1.5 text-[0.8125rem] text-fg-muted">Tags</dt><dd className="min-w-0"><TagInput value={lead.tags ?? []} onChange={(t) => save({ tags: t })} /></dd></div>
          <InlineField label="Notes" multiline value={lead.description} onSave={(v) => save({ description: v })} editable={canEdit} placeholder="Add a description…" />
        </dl>
      </Glance>
      <Glance fold="lead-requirements" title="Requirements" icon={<ClipboardList />} empty={noReq && canEdit}
        summary={noReq ? <p className="text-[0.8125rem] text-fg-muted">Nothing noted yet. Add the size, budget and areas to see flats that fit.</p> : <dl className="grid grid-cols-2 gap-x-4 gap-y-3">
          <Fact label="Looking to">{intent ?? <span className="font-normal text-fg-subtle">—</span>}</Fact>
          <Fact label="Size">{lead.bhk ?? <span className="font-normal text-fg-subtle">—</span>}</Fact>
          <Fact label="Budget" wide><span className="tabular">{budget ?? <span className="font-normal text-fg-subtle">—</span>}</span></Fact>
          {(lead.project_name || lead.unit_label) && <Fact label="Interested in" wide><span className="block truncate" title={[lead.project_name, lead.unit_label].filter(Boolean).join(" · ")}>{[lead.project_name, lead.unit_label].filter(Boolean).join(" · ")}</span></Fact>}
          {areas.length > 0 && <Fact label="Preferred areas" wide><span className="flex flex-wrap items-center gap-1.5 pt-0.5" data-areas>{areas.slice(0, 3).map((a) => <span key={a} className={cn(pill, "inline-flex items-center gap-1")} title={a}><MapPin className="size-3 shrink-0 text-primary" /><span className="truncate">{a}</span></span>)}{areas.length > 3 && <span className="rounded-full border border-border px-2 py-0.5 text-xs font-medium text-fg-muted" title={areas.slice(3).join(", ")}>{`+${areas.length - 3} more`}</span>}</span></Fact>}
        </dl>}>
        <dl className="divide-y divide-border/60">
          <InlineField label="Looking to" value={lead.intent} display={lead.intent && INTENTS.find((i) => i[0] === lead.intent)?.[1].replace("Wants to ", "")} options={INTENTS.map(([k, l]) => [k, l.replace("Wants to ", "").replace(/^\w/, (c) => c.toUpperCase())])} onSave={(v) => save({ intent: v })} editable={canEdit} placeholder="Buy, rent, invest…" />
          <InlineField label="Size" value={lead.bhk} options={BHK_OPTIONS.map((b) => [b, b])} onSave={(v) => save({ bhk: v })} editable={canEdit} placeholder="3 BHK…" />
          <InlineField label="Budget from" type="number" value={lead.budget_min} display={lead.budget_min ? formatMoney(lead.budget_min) : undefined} onSave={(v) => save({ budget_min: v === null ? null : Number(v) })} editable={canEdit} mono placeholder="Add minimum" />
          <InlineField label="Budget up to" type="number" value={lead.budget_max} display={lead.budget_max ? formatMoney(lead.budget_max) : undefined} onSave={(v) => save({ budget_max: v === null ? null : Number(v) })} editable={canEdit} mono placeholder="Add maximum" />
          <Row label="Project"><AsyncSelect endpoint="/api/v1/projects" value={lead.project_id} initialLabel={lead.project_name} onChange={(c) => save(c ? { project_id: c } : { project_id: null, unit_id: null })} placeholder="Interested in…" /></Row>
          <Row label="Flat"><AsyncSelect endpoint="/api/v1/units" labelKey="label" params={lead.project_id ? { project_id: lead.project_id } : undefined} value={lead.unit_id} initialLabel={lead.unit_label} onChange={(c) => save({ unit_id: c })} placeholder="A specific flat…" /></Row>
          <div className="grid grid-cols-[110px_1fr] items-start gap-3 py-2 text-sm"><dt className="pt-1.5 text-[0.8125rem] text-fg-muted">Preferred areas</dt><dd className="min-w-0">{canEdit
            ? <AreaInput value={lead.locations ?? []} onChange={(a) => save({ locations: a })} placeholder="Add areas…" />
            : lead.locations?.length ? <div className="flex flex-wrap gap-1.5 pt-1">{lead.locations.map((a) => <span key={a} className="rounded-full bg-primary/10 px-2.5 py-0.5 text-xs font-medium">{a}</span>)}</div> : <span className="text-fg-subtle">—</span>}</dd></div>
        </dl>
      </Glance>
      {(customDefs.data?.length ?? 0) > 0 && has("custom_fields") && (
        <FoldCard fold="lead-custom" icon={<ListPlus />} title="Custom fields" count={customDefs.data!.length}><dl className="-my-2 divide-y divide-border/60">{customDefs.data!.map((d) => <CustomRow key={d.id} def={d} value={custom?.[d.key]} canEdit={canEdit} onSave={(v) => save({ custom: { [d.key]: v } })} />)}</dl></FoldCard>
      )}
      {lead.last_activity_at && <p className="px-1 text-xs text-fg-subtle">Last activity {timeAgo(lead.last_activity_at)}</p>}
    </div>
  );

  const urgent = (
    <div className="space-y-3">
      <FirstCallBanner fc={lead.first_call as FirstCall | null | undefined} call={callEl} />
      <NextActionCard leadId={id} version={`${lead.updated_at}|${lead.last_activity_at ?? ""}`} h={{
        call: callEl,
        whatsapp: p.wa && lead.phone ? () => p.setTab("whatsapp") : undefined,
        visit: () => ui.openCreate("meeting", { lead_id: id, kind: "site_visit", title: `Site visit with ${name}`, ...(lead.unit_id ? { unit_id: lead.unit_id } : {}) }),
        tab: p.setTab, edit: () => p.setEdit(true), followUp: (iso) => save({ next_follow_up_at: iso }),
      }} />
      <FollowUps id={id} lead={lead} name={name} onAll={() => p.setTab("tasks")} />
      <Visits id={id} name={name} lead={lead} onAll={() => p.setTab("meetings")} />
    </div>
  );

  // Panel: each column scrolls by itself when there is room for three. Page: the whole page scrolls as usual.
  const col = panel ? "@5xl:min-h-0 @5xl:overflow-y-auto @5xl:overscroll-contain @5xl:pr-1" : "";
  return (
    <div className={cn("@container flex min-h-0 flex-1 gap-3", panel ? "h-full" : "")} data-lead-view={panel ? "panel" : "page"}>
      <div className="flex min-h-0 min-w-0 flex-1 flex-col gap-3">
        {/* name, status and the quick actions */}
        <section className="rounded-xl border border-border bg-surface px-4 pb-0 pt-4 shadow-xs sm:px-5">
          <div className="flex flex-wrap items-start justify-between gap-3 pb-4">
            <div className="flex min-w-0 items-center gap-3.5">
              {panel && p.onClose && <Button variant="ghost" size="icon-sm" className="-ml-1 @3xl:hidden" data-tour="lead-close" onClick={p.onClose} aria-label="Back to the list"><ArrowLeft /></Button>}
              <Avatar name={name} src={lead.avatar_url} size={48} />
              <div className="min-w-0">
                <h1 className="line-clamp-2 break-words text-xl font-semibold tracking-tight sm:text-2xl">{canEdit ? <InlineTitle value={name} onSave={nameSave} /> : name}</h1>
                <p className="mt-0.5 truncate text-sm text-fg-muted">{lead.company_name ? `${lead.job_title ? lead.job_title + " · " : ""}${lead.company_name}` : reqSummary || (lead.description ? String(lead.description).split("\n")[0] : "No description provided")}</p>
              </div>
            </div>
            <div data-tour="record-actions" className="flex flex-wrap items-center gap-2">
              {canEdit && lead.status !== "converted" && (
                <DropdownMenu><DropdownTrigger asChild><Button variant="secondary" size="sm" data-action="status"><Tag /> Status <ChevronDown className="!size-3.5 opacity-60" /></Button></DropdownTrigger>
                  <DropdownContent>{statuses.filter((s) => s.key !== "converted").map((s) => <DropdownItem key={s.key} onSelect={() => lead.status !== s.key && save({ status: s.key })}><span className="flex items-center gap-2"><span className="size-2 rounded-full" style={{ background: s.color ?? "var(--fg-subtle)" }} />{s.label}{s.key === lead.status && <span className="text-xs text-fg-subtle">· current</span>}</span></DropdownItem>)}</DropdownContent></DropdownMenu>
              )}
              {can("tasks.create") && <Button variant="secondary" size="sm" onClick={() => ui.openCreate("task", { lead_id: id, kind: "follow_up", title: `Follow up: ${name}` })}><CheckSquare /> Follow up</Button>}
              {can("meetings.create") && <Button variant="secondary" size="sm" onClick={() => ui.openCreate("meeting", { lead_id: id, kind: "site_visit", title: `Site visit with ${name}`, ...(lead.unit_id ? { unit_id: lead.unit_id } : {}) })}><Home /> Create visit</Button>}
              {p.headerExtras}
              {lead.converted_contact_id && <Button variant="secondary" size="sm" asChild><Link href={`/app/contacts/${lead.converted_contact_id}`}>View client</Link></Button>}
              <Button variant="secondary" size="icon-sm" onClick={p.refresh} aria-label="Refresh" title="Refresh"><RefreshCw className={cn(p.refreshing && "animate-spin")} /></Button>
              {panel && <Button variant="secondary" size="icon-sm" asChild><a href={`/app/leads/${id}`} aria-label="Open as a full page" title="Open as a full page"><ExternalLink /></a></Button>}
             
            </div>
          </div>
          {/* key facts, always in view */}
          <div className="-mx-4 grid grid-cols-2 border-t border-border/70 sm:-mx-5 @3xl:grid-cols-3 @6xl:grid-cols-[1.25fr_1.15fr_1fr_0.9fr_1.3fr_1.15fr] @6xl:divide-x [&>*]:min-w-0" data-strip="chips">
            <Chip icon={<Phone />} caption="Mobile">{lead.phone ? <PhoneText value={lead.phone} className="hover:text-primary [&>svg]:hidden" /> : <span className="font-normal text-fg-subtle">—</span>}</Chip>
            <Chip icon={<Tag />} caption="Status">{st ? <ColorChip color={st.color}>{st.label}</ColorChip> : label(lead.status)}</Chip>
            <Chip icon={<Flame />} caption={`Score ${lead.score}/100`} tone={lead.score >= 70 ? "!bg-danger-soft !text-danger" : lead.score >= 40 ? "!bg-warning-soft !text-warning" : "!bg-bg-subtle !text-fg-muted"}><span className="inline-flex items-center gap-2">{HEAT(lead.score)}<ScorePill score={lead.score} /></span></Chip>
            <Chip icon={<Link2 />} caption="Source">{lead.source ? label(lead.source) : <span className="font-normal text-fg-subtle">—</span>}</Chip>
            <Chip icon={<User />} caption="Assigned to">{canEdit ? <MemberSelect size="sm" value={lead.owner_id} onChange={(v) => save({ owner_id: v })} /> : lead.owner?.name ?? "Unassigned"}</Chip>
            <Chip icon={<Calendar />} caption="Next follow-up" tone={late ? "!bg-danger-soft !text-danger" : undefined} note={late ? "Overdue" : undefined}><span className={cn(late && "text-danger")}>{lead.next_follow_up_at ? formatDate(lead.next_follow_up_at, "datetime") : <span className="font-normal text-fg-subtle">Not set</span>}</span></Chip>
          </div>
        </section>

        {/* a phone: the same actions as the rail, in a row */}
        <div className="-mx-1 flex gap-1 overflow-x-auto rounded-xl border border-border bg-surface px-1 shadow-xs @3xl:hidden" data-rail="row">{rail}</div>

        {/* body: details | activity | follow-ups and visits */}
        <div className={cn("grid min-h-0 flex-1 grid-cols-1 items-start gap-3 @3xl:grid-cols-[minmax(280px,320px)_minmax(0,1fr)] @5xl:grid-cols-[minmax(280px,320px)_minmax(0,1fr)_minmax(280px,340px)]", panel && "overflow-y-auto overscroll-contain @5xl:grid-rows-[minmax(0,1fr)] @5xl:items-stretch @5xl:overflow-hidden")}>
          <div data-col="details" className={cn("order-2 @3xl:col-start-1 @3xl:row-span-2 @3xl:row-start-1 @5xl:row-span-1", col)}>{left}</div>
          <div data-tour="record-timeline" data-col="activity" className={cn("order-3 min-w-0 @3xl:col-start-2 @3xl:row-start-2 @5xl:row-start-1", col)}>
            <div className="rounded-xl border border-border bg-surface p-4 shadow-xs sm:p-5">{p.activity}</div>
          </div>
          <div data-tour="record-side" data-col="next" className={cn("order-1 space-y-3 @3xl:col-start-2 @3xl:row-start-1 @5xl:col-start-3", col)}>
            {urgent}
            <div className="mt-3 space-y-3 empty:hidden">{p.aiCard}{p.matches}</div>
          </div>
        </div>
      </div>

      {/* the rail down the right edge */}
      <aside aria-label="Lead actions" data-rail="side" className="hidden w-[78px] shrink-0 flex-col items-center gap-0.5 rounded-xl border border-border bg-surface py-2 shadow-xs @3xl:flex">
        <p className="px-2 pb-1 pt-1 text-[0.625rem] font-semibold uppercase tracking-wider text-fg-subtle">Actions</p>
        {panel && p.onClose && <RailBtn icon={<X />} text="Close" onClick={p.onClose} tour="lead-close" />}
        {rail}
      </aside>
    </div>
  );
}
export { isMasked };
