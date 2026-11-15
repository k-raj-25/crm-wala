"use client";
import { AiMarkBadge } from "@/components/ai/ai-mark";
import type { AiMark } from "@/lib/ai";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Calendar, CalendarPlus, CheckSquare, ChevronDown, ClipboardList, Copy, ExternalLink, Flame, Home, LayoutGrid, Link2, ListPlus, Mail, MapPin, MessageCircle, Mic, MicOff, Pencil, Phone, PhoneCall, Plus, RefreshCw, Rows3, Sparkles, StickyNote, Tag, Trash2, User, UserCheck, UserX, Wallet, X } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { Avatar, Button, ColorChip, DropdownContent, DropdownItem, DropdownMenu, DropdownSeparator, DropdownTrigger, EmptyState, Segmented, SkeletonRows, Tabs, TabsContent, TabsList, TabsTrigger, Textarea, cn, formatDate, formatMoney, formatMoneyCompact, timeAgo, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { useDictation } from "@/lib/ai";
import { INTENTS, SOURCES, label } from "@/lib/constants";
import { BHK_OPTIONS } from "@/lib/realestate";
import { useAccess, useCustomFields, useMe } from "@/lib/queries";
import type { Lead, Meeting, Note, Task } from "@/lib/types";
import { AreaInput, AsyncSelect, MemberSelect, TagInput, fromLocalInput, toLocalInput } from "../forms/fields";
import { CallButton } from "../calls/calling";
import { FirstCallBanner, dur, type FirstCall } from "../leads/first-call";
import { NextActionCard } from "../leads/next-action";
import { useUI } from "../shell/ui-context";
import type { WaMessage } from "../whatsapp/whatsapp";
import { InlineField } from "./inline-field";
import { PhoneField, PhoneText } from "./phone-field";
import { CustomRow, FoldCard, InlineTitle, Row, useFold } from "./record-bits";
import { useToggleTask, TaskRow } from "./related";
import { ActivityCards, Timeline, useTimeline } from "./timeline";
import { isMasked } from "./phone-field";

type Rec = Lead & Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any

export type LeadViewProps = {
  id: string; lead: Rec; save: (p: Record<string, unknown>) => Promise<unknown>; canEdit: boolean;
  tab: string; setTab: (t: string) => void; setEdit: (o: boolean) => void; setConvert: (o: boolean) => void; setDel: (o: boolean) => void;
  /** Slid in over the list (true) or shown as a full page after a direct link (false). */
  panel: boolean; onClose?: () => void;
  refresh: () => void; refreshing: boolean;
  wa: boolean; companyCall: boolean;
  /** Pieces RecordPage builds: the voice log and WhatsApp helper buttons, each tab's content, the summary and the matches. */
  voice: React.ReactNode; waHelper: React.ReactNode;
  panes: { notes: React.ReactNode; tasks: React.ReactNode; emails: React.ReactNode; calls: React.ReactNode; meetings: React.ReactNode; files: React.ReactNode; whatsapp: React.ReactNode | null };
  ai: React.ReactNode | null; matches: React.ReactNode | null;
};

const HEAT = (score: number) => (score >= 70 ? "Hot" : score >= 40 ? "Warm" : "Cold");

/** The lead's WhatsApp chat, read for the header: when the last message came, and how many of theirs are still waiting for a reply. */
function useWaInfo(id: string, on: boolean) {
  const q = useQuery({ queryKey: ["wa-conversation", "lead", id], enabled: on, retry: false, refetchInterval: 60_000, queryFn: () => api.get<{ messages: WaMessage[] }>("/api/v1/whatsapp/conversation", { lead_id: id }) });
  const msgs = q.data?.messages ?? [];
  const last = msgs[msgs.length - 1];
  let waiting = 0; for (let i = msgs.length - 1; i >= 0 && msgs[i].direction === "inbound"; i--) waiting++;
  return { last, waiting };
}

/** One fact in the line under the name: an icon, and the value (with what it is, when that isn't obvious). */
function Meta({ icon, children, tone, k }: { icon: React.ReactNode; children: React.ReactNode; tone?: string; k: string }) {
  return <span className={cn("inline-flex min-w-0 max-w-full items-center gap-1.5 [&>svg]:size-4 [&>svg]:shrink-0", tone)} data-meta={k}>{icon}<span className="min-w-0 truncate">{children}</span></span>;
}

/** One row of the profile card: icon and label on the left, the value on the right. */
function ProfileRow({ icon, label: l, children, k }: { icon: React.ReactNode; label: string; children: React.ReactNode; k: string }) {
  return (
    <div className="flex items-start justify-between gap-3 py-2.5" data-row={k}>
      <dt className="flex shrink-0 items-center gap-2 text-sm text-fg-muted [&>svg]:size-4 [&>svg]:text-fg-subtle">{icon}{l}</dt>
      <dd className="min-w-0 text-right text-sm font-semibold">{children}</dd>
    </div>
  );
}

/** Notes & follow-ups: write (or say) a quick note, the next follow-up, open to-dos and the latest notes. */
function NotesFollowUps({ id, lead, name, setTab }: { id: string; lead: Rec; name: string; setTab: (t: string) => void }) {
  const { can } = useAccess(); const ui = useUI(); const toggle = useToggleTask(); const qc = useQueryClient(); const toast = useToast();
  const tasks = useQuery({ queryKey: ["tasks", "lead", id, { sort: "due_at" }], queryFn: () => api.page<Task>("/api/v1/tasks", { lead_id: id, per_page: 50, sort: "due_at" }) });
  const notes = useQuery({ queryKey: ["notes", "lead", id, { sort: "-created_at" }], enabled: can("notes.read"), queryFn: () => api.page<Note>("/api/v1/notes", { lead_id: id, per_page: 50, sort: "-created_at" }) });
  const open = (tasks.data?.data ?? []).filter((t) => t.status !== "completed");
  const recent = [...(notes.data?.data ?? [])].sort((a, b) => Number(b.pinned) - Number(a.pinned)).slice(0, 2);
  const next = lead.next_follow_up_at; const late = next && new Date(next) < new Date();
  const [text, setText] = React.useState("");
  const dictation = useDictation((t) => setText((x) => (x ? `${x} ${t}` : t)));
  const add = useMutation({
    mutationFn: () => api.post("/api/v1/notes", { body: text.trim(), lead_id: id }),
    onSuccess: () => { setText(""); qc.invalidateQueries({ queryKey: ["notes"] }); qc.invalidateQueries({ queryKey: ["timeline"] }); toast.success("Note added"); },
    onError: (e) => toast.error("Couldn't add note", (e as Error).message),
  });
  const canNote = can("notes.create");
  return (
    <section className="rounded-xl border border-border bg-surface shadow-xs" data-card="follow-ups">
      <div className="flex items-start gap-2 px-4 pb-2 pt-3.5">
        <div className="min-w-0 flex-1">
          <h3 className="text-[0.9375rem] font-semibold">Notes &amp; Follow-ups <span className="font-normal text-fg-subtle">({open.length + (next ? 1 : 0)})</span></h3>
          {canNote && dictation.supported && <p className="mt-0.5 text-xs text-fg-subtle">Tap Speak to say a note in Hindi or English</p>}
        </div>
        {canNote && dictation.supported && <Button size="sm" variant="soft" aria-pressed={dictation.on} onClick={() => (dictation.on ? dictation.stop() : dictation.start())} data-action="speak">{dictation.on ? <><MicOff /> Stop</> : <><Mic /> Speak</>}</Button>}
        {can("tasks.create") && <Button size="icon-sm" variant="secondary" aria-label="New follow-up" title="New follow-up" onClick={() => ui.openCreate("task", { lead_id: id, kind: "follow_up", title: `Follow up: ${name}` })}><Plus /></Button>}
      </div>
      <div className="space-y-2 px-4 pb-3">
        {canNote && (dictation.on || text) && <div className="rounded-lg border border-border bg-bg-subtle/60 p-2">
          <Textarea rows={2} value={text} onChange={(e) => setText(e.target.value)} aria-label="Quick note" placeholder={dictation.on ? "Listening… speak now" : "Write a note… (visible to your team)"} className="border-0 bg-transparent shadow-none focus:ring-0" />
          <div className="flex justify-end gap-2 pt-1"><Button size="xs" variant="ghost" onClick={() => { dictation.stop(); setText(""); }}>Clear</Button><Button size="xs" onClick={() => { dictation.stop(); add.mutate(); }} disabled={!text.trim()} loading={add.isPending}>Save note</Button></div>
        </div>}
        {dictation.error && <p role="alert" className="text-xs text-danger">{dictation.error}</p>}
        {next && <div className={cn("rounded-lg border px-3 py-2.5", late ? "border-danger/30 bg-danger-soft/50" : "border-warning/30 bg-warning-soft/50")} data-next-follow-up>
          <div className="flex items-start justify-between gap-2">
            <p className="min-w-0 break-words text-sm font-semibold">Next follow-up with {name}</p>
            <span className={cn("shrink-0 rounded-md px-1.5 py-0.5 text-[0.6875rem] font-semibold tabular", late ? "bg-danger-soft text-danger" : "bg-warning-soft text-warning")}>{late ? "Overdue" : formatDate(next, "datetime")}</span>
          </div>
          <p className={cn("mt-0.5 flex items-center gap-1.5 text-xs", late ? "font-medium text-danger" : "text-fg-muted")}><Calendar className="size-3.5" />{formatDate(next, "datetime")} · {timeAgo(next)}</p>
        </div>}
        {tasks.isLoading ? <SkeletonRows rows={2} /> : open.length > 0 && <ul className="-mx-2" data-tasks>{open.slice(0, 3).map((t) => <TaskRow key={t.id} t={t} onToggle={(x) => toggle.mutate(x)} />)}</ul>}
        {open.length > 3 && <button type="button" onClick={() => setTab("tasks")} data-more className="text-xs font-medium text-primary hover:underline">{`+${open.length - 3} more in the Tasks tab`}</button>}
        {!tasks.isLoading && !next && !open.length && <p className="text-[0.8125rem] text-fg-muted">No follow-ups yet. Schedule the next step so this lead never goes cold.</p>}
        {recent.length > 0 && <div className="border-t border-border/60 pt-2" data-notes>
          <ul className="space-y-2">{recent.map((n) => (
            <li key={n.id} className="text-[0.8125rem]"><p translate="no" className="line-clamp-2 whitespace-pre-line">{n.body}</p><p className="mt-0.5 text-xs text-fg-subtle">{n.author?.name ?? "Unknown"} · {timeAgo(n.created_at)}</p></li>))}</ul>
          <button type="button" onClick={() => setTab("notes")} className="mt-2 text-xs font-medium text-primary hover:underline">All notes</button>
        </div>}
      </div>
    </section>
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
            <span className={cn("shrink-0 rounded-full px-2 py-0.5 text-xs font-medium", m.status === "completed" ? "bg-success-soft text-success" : m.status === "canceled" ? "bg-bg-subtle text-fg-muted" : "bg-primary-soft text-primary")}>{label(m.status)}</span></li>))}</ul>)}
      {all.length > shown.length && <button type="button" onClick={onAll} data-more className="mt-2 text-xs font-medium text-primary hover:underline">{`See all ${all.length}`}</button>}
    </FoldCard>
  );
}

/** The first-call chip in the header, once the first call is made (or excused). While the clock still ticks the banner in the Activity tab shows it. */
function FirstCallDone({ fc }: { fc?: FirstCall | null }) {
  if (!fc || fc.status === "closed") return null;
  if (fc.status === "excused" && !fc.called_at) return <span className="inline-flex items-center gap-1.5 rounded-full border border-border bg-surface-2 px-2.5 py-1 text-xs font-medium text-fg-muted" data-chip="first-call"><UserX className="size-3.5" /> First call excused (on leave)</span>;
  if (!fc.called_at) return null;
  const quick = fc.status === "met";
  return <span className={cn("inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium tabular", quick ? "border-success/30 bg-success-soft text-success" : "border-warning/30 bg-warning-soft text-warning")} data-chip="first-call" title={`Limit ${dur(fc.limit)}`}><PhoneCall className="size-3.5" /> First call {dur(fc.seconds ?? 0)} after enquiry</span>;
}

/**
 * How a lead is laid out, whether it slides in over the list or is opened by a direct link:
 *  - a bar with where you are, Lead actions and the Stage picker
 *  - a tinted header: who they are, how warm, what they want, and the big Call / Reply on WhatsApp buttons
 *  - below, the tabs (Activity first, with Do this next and the latest activity as cards) beside the profile and notes & follow-ups.
 */
export function LeadView(p: LeadViewProps) {
  const { id, lead, save, canEdit, panel } = p;
  const { can, has } = useAccess(); const ui = useUI(); const toast = useToast(); const { data: me } = useMe(); const customDefs = useCustomFields("lead");
  const statuses = me?.workspace?.lead_statuses ?? []; const st = statuses.find((s) => s.key === lead.status);
  const cur = me?.workspace?.currency ?? "INR";
  const name = lead.name ?? `${lead.first_name} ${lead.last_name ?? ""}`.trim();
  const nameSave = (v: string | null) => save({ first_name: (v ?? "").split(" ")[0], last_name: (v ?? "").split(" ").slice(1).join(" ") || null });
  const custom = lead.custom as Record<string, unknown>;
  const e = lead.email; const late = !!lead.next_follow_up_at && new Date(lead.next_follow_up_at) < new Date();
  const waOn = p.wa && !!lead.phone && can("emails.create");
  const waInfo = useWaInfo(id, p.wa && !!lead.phone);
  const fc = lead.first_call as FirstCall | null | undefined;
  const tabsRef = React.useRef<HTMLDivElement>(null);
  const goTab = (t: string) => { p.setTab(t); requestAnimationFrame(() => tabsRef.current?.scrollIntoView({ behavior: "smooth", block: "start" })); };

  const phoneNote = lead.phone ? <span className="hidden font-normal opacity-75 tabular @3xl:inline" translate="no">({lead.phone})</span> : null;
  // the big Call button: the company number when calling is set up, otherwise log a call made from your own phone
  const callBig = p.companyCall ? <CallButton entity="lead" id={id} name={name} size="lg" label={<>Call lead {phoneNote}</>} />
    : can("meetings.create") ? <Button size="lg" variant="secondary" onClick={() => ui.openCreate("call", { lead_id: id })}><Phone className="text-danger" /> Log a call {phoneNote}</Button> : null;
  // the same, green, for Do this next
  const callGo = p.companyCall ? <CallButton entity="lead" id={id} name={name} variant="go" label="Call now" /> : <Button variant="go" onClick={() => ui.openCreate("call", { lead_id: id })}><Phone /> Log a call</Button>;
  const visit = () => ui.openCreate("meeting", { lead_id: id, kind: "site_visit", title: `Site visit with ${name}`, ...(lead.unit_id ? { unit_id: lead.unit_id } : {}) });
  const followUp = () => ui.openCreate("task", { lead_id: id, kind: "follow_up", title: `Follow up: ${name}` });

  const intent = lead.intent ? (INTENTS.find((i) => i[0] === lead.intent)?.[1] ?? label(lead.intent)).replace("Wants to ", "").replace(/^\w/, (c) => c.toUpperCase()) : null;
  const money = (v: number | string) => formatMoneyCompact(v, cur);
  const budget = lead.budget_min && lead.budget_max ? `${money(lead.budget_min)} – ${money(lead.budget_max)}` : lead.budget_max ? `Up to ${money(lead.budget_max)}` : lead.budget_min ? `From ${money(lead.budget_min)}` : null;
  const budgetFull = lead.budget_min && lead.budget_max ? `${formatMoney(lead.budget_min, cur)} – ${formatMoney(lead.budget_max, cur)}` : lead.budget_max ? `Up to ${formatMoney(lead.budget_max, cur)}` : lead.budget_min ? `From ${formatMoney(lead.budget_min, cur)}` : undefined;
  const areas: string[] = lead.locations ?? []; const tags: string[] = lead.tags ?? [];
  const wants = [lead.bhk, intent, budget].filter(Boolean).join(" · ");
  const noReq = !intent && !lead.bhk && !budget && !lead.project_name && !lead.unit_label && !areas.length;
  const [more, setMore] = useFold("lead-profile");
  const [view, setView] = useFold("lead-activity-log"); // false = cards (the default), true = the full log
  const tl = useTimeline("lead", id); const loaded = tl.data?.pages.flatMap((x) => x.data).length ?? 0;
  const matchCount = useQuery({ queryKey: ["lead-matches", id, !!(lead.bhk || lead.budget_max || lead.intent)], enabled: !!p.matches && can("units.read"), queryFn: () => api.get<unknown[]>(`/api/v1/leads/${id}/matches`) }).data?.length;
  const pill = "max-w-full truncate rounded-full bg-primary/10 px-2.5 py-0.5 text-xs font-medium";

  const stageBtn = st ? `Stage: ${st.label}` : `Stage: ${label(lead.status)}`;
  const bar = (
    <div className={cn("flex flex-wrap items-center gap-x-3 gap-y-2 pb-3", panel && "sticky top-0 z-[5] -mx-2 border-b border-border bg-bg/85 px-2 pt-2 backdrop-blur-md sm:-mx-3 sm:px-3")} data-lead-bar>
      {panel && p.onClose && <Button variant="ghost" size="icon-sm" className="-ml-1" data-tour="lead-close" onClick={p.onClose} aria-label="Back to the list" title="Close (Esc)"><X /></Button>}
      <nav aria-label="Breadcrumb" className="flex min-w-0 flex-1 basis-[calc(100%-3rem)] items-center gap-2 text-sm @2xl:basis-auto">
        <Link href="/app" className="shrink-0 text-fg-muted hover:text-fg" aria-label="Home"><Home className="size-4" /></Link>
        <span className="text-fg-subtle" aria-hidden>/</span>
        {panel && p.onClose ? <button type="button" onClick={p.onClose} className="shrink-0 text-fg-muted hover:text-fg">Leads</button> : <Link href="/app/leads" className="shrink-0 text-fg-muted hover:text-fg">Leads</Link>}
        <span className="text-fg-subtle" aria-hidden>/</span>
        <span className="min-w-0 truncate font-medium" aria-current="page">{name}</span>
        {st && <span className="hidden shrink-0 sm:inline-flex"><ColorChip color={st.color}>{st.label}</ColorChip></span>}
      </nav>
      <div data-tour="record-actions" className="flex w-full items-center gap-2 @2xl:w-auto [&>*]:flex-1 @2xl:[&>*]:flex-none">
        <DropdownMenu><DropdownTrigger asChild><Button variant="secondary" data-action="lead-actions" className="min-w-0 shrink justify-between @2xl:min-w-[10rem] [&>span]:w-full [&>span]:justify-between">Lead actions <ChevronDown className="!size-4 opacity-60" /></Button></DropdownTrigger>
          <DropdownContent align="end">
            {p.companyCall && can("meetings.create") && <DropdownItem icon={<Phone />} onSelect={() => ui.openCreate("call", { lead_id: id })}>Log a call</DropdownItem>}
            {can("tasks.create") && <DropdownItem icon={<CheckSquare />} onSelect={followUp}>Follow up</DropdownItem>}
            {can("meetings.create") && <DropdownItem icon={<CalendarPlus />} onSelect={visit}>Create visit</DropdownItem>}
            {can("notes.create") && <DropdownItem icon={<StickyNote />} onSelect={() => goTab("notes")}>Add note</DropdownItem>}
            {e && can("emails.create") && <DropdownItem icon={<Mail />} onSelect={() => ui.openCompose({ to: e, lead_id: id })}>Email</DropdownItem>}
            {canEdit && <DropdownItem icon={<Pencil />} onSelect={() => p.setEdit(true)}>Edit all fields</DropdownItem>}
            {lead.status !== "converted" && can("leads.convert") && <DropdownItem icon={<UserCheck />} onSelect={() => p.setConvert(true)}>Convert to client</DropdownItem>}
            {lead.converted_contact_id && <DropdownItem icon={<User />} onSelect={() => { window.location.href = `/app/contacts/${lead.converted_contact_id}`; }}>View client</DropdownItem>}
            <DropdownSeparator />
            <DropdownItem icon={<RefreshCw className={cn(p.refreshing && "animate-spin")} />} onSelect={p.refresh}>Refresh</DropdownItem>
            {panel && <DropdownItem icon={<ExternalLink />} onSelect={() => { window.location.href = `/app/leads/${id}`; }}>Open as a full page</DropdownItem>}
            <DropdownItem icon={<Copy />} onSelect={() => { navigator.clipboard?.writeText(`${window.location.origin}/app/leads/${id}`); toast.success("Link copied"); }}>Copy link</DropdownItem>
            {can("leads.delete") && <><DropdownSeparator /><DropdownItem danger icon={<Trash2 />} onSelect={() => p.setDel(true)}>Delete lead</DropdownItem></>}
          </DropdownContent></DropdownMenu>
        {canEdit && lead.status !== "converted" ? (
          <DropdownMenu><DropdownTrigger asChild><Button data-action="status" className="min-w-0 shrink justify-between overflow-hidden @2xl:min-w-[11rem] [&>span]:min-w-0 [&>span]:w-full [&>span]:justify-between"><span className="min-w-0 truncate">{stageBtn}</span> <ChevronDown className="!size-4 opacity-80" /></Button></DropdownTrigger>
            <DropdownContent align="end">{statuses.filter((s) => s.key !== "converted").map((s) => <DropdownItem key={s.key} onSelect={() => lead.status !== s.key && save({ status: s.key })}><span className="flex items-center gap-2"><span className="size-2 rounded-full" style={{ background: s.color ?? "var(--fg-subtle)" }} />{s.label}{s.key === lead.status && <span className="text-xs text-fg-subtle">· current</span>}</span></DropdownItem>)}</DropdownContent></DropdownMenu>
        ) : <span className="inline-flex h-9 items-center rounded-lg bg-primary-soft px-4 text-sm font-medium text-primary" data-action="status">{stageBtn}</span>}
      </div>
    </div>
  );

  const band = (
    <section className="rounded-xl border border-primary/15 bg-gradient-to-br from-primary-soft to-surface px-4 py-4 shadow-xs sm:px-5" data-band>
      <div className="flex flex-col gap-4 @4xl:flex-row @4xl:items-start @4xl:justify-between">
        <div className="flex min-w-0 flex-1 items-start gap-3.5">
          <span className="hidden shrink-0 @[20rem]:block"><Avatar name={name} src={lead.avatar_url} size={52} /></span>
          <div className="min-w-0 flex-1">
            <h1 className="break-words text-xl font-bold tracking-tight @[22rem]:text-2xl @2xl:text-[1.75rem]">{canEdit ? <InlineTitle value={name} onSave={nameSave} /> : name}</h1>
            <div className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1.5">
              <span className={cn("inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium tabular", lead.score >= 70 ? "border-danger/25 bg-danger-soft text-danger" : lead.score >= 40 ? "border-warning/30 bg-warning-soft text-warning" : "border-border bg-surface-2 text-fg-muted")} data-chip="score" title="Lead score: how likely they are to buy, from what we know">
                <Flame className="size-3.5" /> <span>{HEAT(lead.score)}</span><span translate="no">{`(${lead.score}/100)`}</span>{tags.length > 0 && <span className="hidden font-normal sm:inline"><span aria-hidden>·</span> <span>Tag:</span> <span translate="no">{tags[0]}</span>{tags.length > 1 && <span translate="no">{` +${tags.length - 1}`}</span>}</span>}
              </span>
              <FirstCallDone fc={fc} />
              <AiMarkBadge ai={(lead as { ai?: AiMark }).ai} />
            </div>
            <div className="mt-2.5 flex flex-wrap items-center gap-x-5 gap-y-2 text-sm text-fg-muted" data-strip="meta">
              <Meta k="wants" icon={<Home className="text-primary" />}><span className="font-semibold text-fg">{wants || "Requirement not noted yet"}</span></Meta>
              {areas.length > 0 && <Meta k="areas" icon={<MapPin className="text-danger" />}><span className="font-medium text-primary" title={areas.join(", ")}>{areas[0]}{areas.length > 1 ? ` +${areas.length - 1}` : ""}</span></Meta>}
              <Meta k="source" icon={<Link2 />}>Source: <span className="font-semibold text-fg">{lead.source ? label(lead.source) : "—"}</span></Meta>
              {waInfo.last && <Meta k="last-message" icon={<MessageCircle className="text-success" />} tone={waInfo.waiting ? "text-danger" : undefined}>Last msg: <span className="font-semibold">{timeAgo(waInfo.last.created_at)}{waInfo.waiting > 0 && <span> (awaiting reply)</span>}</span></Meta>}
              <Meta k="follow-up" icon={<Calendar />} tone={late ? "text-danger" : undefined}>Follow-up: <span className={cn("font-semibold", late ? "text-danger" : "text-fg")}>{lead.next_follow_up_at ? <>{formatDate(lead.next_follow_up_at, "datetime")}{late && <span> (overdue)</span>}</> : "Not set"}</span></Meta>
              <span className="inline-flex min-w-0 items-center gap-1.5" data-meta="owner"><User className="size-4 shrink-0" />Owner:{canEdit ? <MemberSelect size="sm" value={lead.owner_id} onChange={(v) => save({ owner_id: v })} /> : <span className="font-semibold text-fg">{lead.owner?.name ?? "Unassigned"}</span>}</span>
            </div>
          </div>
        </div>
        <div className="flex flex-col gap-2 @4xl:max-w-[34rem] @4xl:items-end" data-band-actions>
          <div className="grid grid-cols-1 gap-2 @lg:flex @lg:flex-wrap @4xl:justify-end">
          {callBig}
          {waOn && <Button size="lg" variant="go" onClick={() => goTab("whatsapp")} data-action="reply-whatsapp"><MessageCircle /> Reply on WhatsApp{waInfo.waiting > 0 && <span className="ml-0.5 grid min-w-5 place-items-center rounded-full bg-white px-1.5 text-xs font-bold text-go tabular" aria-label={`${waInfo.waiting} waiting`}>{waInfo.waiting}</span>}</Button>}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {p.voice}
            {p.waHelper}
            {can("meetings.create") && <Button variant="secondary" size="icon" onClick={visit} aria-label="Create visit" title="Create visit"><CalendarPlus /></Button>}
            {can("tasks.create") && <Button variant="secondary" size="icon" onClick={followUp} aria-label="Follow up" title="New follow-up"><CheckSquare /></Button>}
            {e && can("emails.create") && <Button variant="secondary" size="icon" onClick={() => ui.openCompose({ to: e, lead_id: id })} aria-label="Email" title={`Email ${e}`}><Mail /></Button>}
            {canEdit && <Button variant="secondary" size="icon" onClick={() => p.setEdit(true)} aria-label="Edit" title="Edit all fields"><Pencil /></Button>}
          </div>
        </div>
      </div>
    </section>
  );

  const tabs: { k: string; l: React.ReactNode; icon: React.ReactNode; show: boolean }[] = [
    { k: "overview", l: "Activities", icon: <LayoutGrid />, show: true },
    { k: "matches", l: <>Matches{matchCount ? <span className="rounded-full bg-primary-soft px-2 py-px text-xs font-semibold text-primary">{matchCount} flats</span> : null}</>, icon: <Sparkles />, show: !!p.matches },
    { k: "whatsapp", l: <>WhatsApp{waInfo.last && <span className={cn("rounded-full px-2 py-px text-xs font-semibold", waInfo.waiting ? "bg-success-soft text-success" : "bg-bg-subtle text-fg-muted")}>{timeAgo(waInfo.last.created_at)}</span>}</>, icon: <MessageCircle />, show: !!p.panes.whatsapp },
    { k: "ai", l: "Summary", icon: <StickyNote />, show: !!p.ai },
    { k: "notes", l: "Notes", icon: null, show: true }, { k: "tasks", l: "Tasks", icon: null, show: true }, { k: "emails", l: "Emails", icon: null, show: true },
    { k: "calls", l: "Calls", icon: null, show: true }, { k: "meetings", l: "Site visits", icon: null, show: true }, { k: "files", l: "Files", icon: null, show: true },
  ];

  const activity = (
    <div className="space-y-5">
      {fc && !fc.called_at && fc.status !== "excused" && fc.status !== "closed" && <FirstCallBanner fc={fc} call={callGo} />}
      <NextActionCard leadId={id} version={`${lead.updated_at}|${lead.last_activity_at ?? ""}`} h={{
        call: callGo,
        whatsapp: waOn ? () => goTab("whatsapp") : undefined,
        visit, tab: goTab, edit: () => p.setEdit(true), followUp: (iso) => save({ next_follow_up_at: iso }),
      }} />
      <div className="@container/acts">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-[0.9375rem] font-semibold">Latest activities</h3>
          <Segmented size="sm" value={view ? "log" : "cards"} onChange={(v) => setView(v === "log")} options={[{ value: "cards", label: "Cards", icon: <LayoutGrid /> }, { value: "log", label: loaded ? `Full log (${loaded}${tl.hasNextPage ? "+" : ""})` : "Full log", icon: <Rows3 /> }]} />
        </div>
        {view ? <Timeline entity="lead" id={id} /> : <ActivityCards entity="lead" id={id} onAll={() => setView(true)} />}
      </div>
    </div>
  );

  const main = (
    <div ref={tabsRef} data-tour="record-timeline" data-col="activity" className="min-w-0 scroll-mt-16 rounded-xl border border-border bg-surface shadow-xs">
      <Tabs value={p.tab} onValueChange={p.setTab}>
        <TabsList className="px-3 sm:px-4">{tabs.filter((t) => t.show).map((t) => <TabsTrigger key={t.k} value={t.k} className="gap-1.5 py-3.5 [&>svg]:size-4 data-[state=active]:text-primary">{t.icon}{t.l}</TabsTrigger>)}</TabsList>
        <div className="p-3 sm:p-5">
          <TabsContent value="overview">{activity}</TabsContent>
          {p.matches && <TabsContent value="matches"><div className="space-y-3">{p.matches}</div></TabsContent>}
          {p.panes.whatsapp && <TabsContent value="whatsapp">{p.panes.whatsapp}</TabsContent>}
          {p.ai && <TabsContent value="ai">{p.ai}</TabsContent>}
          <TabsContent value="notes">{p.panes.notes}</TabsContent>
          <TabsContent value="tasks">{p.panes.tasks}</TabsContent>
          <TabsContent value="emails">{p.panes.emails}</TabsContent>
          <TabsContent value="calls">{p.panes.calls}</TabsContent>
          <TabsContent value="meetings">{p.panes.meetings}</TabsContent>
          <TabsContent value="files">{p.panes.files}</TabsContent>
        </div>
      </Tabs>
    </div>
  );

  const profile = (
    <section className="rounded-xl border border-border bg-surface shadow-xs" data-card="lead-profile" data-open={more ? "" : undefined}>
      <div className="flex items-center gap-2 border-b border-border/60 px-4 py-3">
        <h3 className="min-w-0 flex-1 truncate text-[0.9375rem] font-semibold">Lead Profile &amp; Requirements</h3>
        {canEdit && <button type="button" onClick={() => p.setEdit(true)} className="text-sm font-medium text-primary hover:underline">Edit</button>}
      </div>
      {!more ? (
        <dl className="divide-y divide-border/50 px-4">
          {noReq && <p className="py-2.5 text-[0.8125rem] text-fg-muted" data-row="empty">Nothing noted yet. Add the size, budget and areas to see flats that fit.</p>}
          <ProfileRow k="looking" icon={<ClipboardList />} label="Looking to">{[intent, lead.bhk].filter(Boolean).join(" · ") || <span className="font-normal text-fg-subtle">—</span>}</ProfileRow>
          <ProfileRow k="budget" icon={<Wallet />} label="Budget"><span className="tabular text-success" title={budget ?? undefined}>{budgetFull ?? <span className="font-normal text-fg-subtle">—</span>}</span></ProfileRow>
          <ProfileRow k="areas" icon={<MapPin />} label={areas.length > 1 ? "Preferred areas" : "Preferred area"}>{areas.length ? <span className="flex flex-wrap justify-end gap-1.5" data-areas>{areas.slice(0, 3).map((a) => <span key={a} className={cn(pill, "font-semibold")} title={a}>{a}</span>)}{areas.length > 3 && <span className="rounded-full border border-border px-2 py-0.5 text-xs font-medium text-fg-muted" title={areas.slice(3).join(", ")}>{`+${areas.length - 3} more`}</span>}</span> : <span className="font-normal text-fg-subtle">—</span>}</ProfileRow>
          <ProfileRow k="mobile" icon={<Phone />} label="Mobile">{lead.phone ? <PhoneText value={lead.phone} className="tabular text-primary hover:underline [&>svg]:hidden" /> : <span className="font-normal text-fg-subtle">—</span>}</ProfileRow>
          {(lead.project_name || lead.unit_label) && <ProfileRow k="interested" icon={<Home />} label="Interested in"><span className="line-clamp-2 break-words">{[lead.project_name, lead.unit_label].filter(Boolean).join(" · ")}</span></ProfileRow>}
          {lead.email && <ProfileRow k="email" icon={<Mail />} label="Email"><span className="block max-w-[14rem] truncate font-medium" title={lead.email} translate="no">{lead.email}</span></ProfileRow>}
          {tags.length > 0 && <ProfileRow k="tags" icon={<Tag />} label="Tags"><span className="flex flex-wrap justify-end gap-1.5" translate="no">{tags.slice(0, 3).map((t) => <span key={t} className={pill} title={t}>{t}</span>)}{tags.length > 3 && <span className="rounded-full border border-border px-2 py-0.5 text-xs font-medium text-fg-muted">{`+${tags.length - 3} more`}</span>}</span></ProfileRow>}
          {lead.description && <div className="py-2.5" data-row="notes"><dt className="text-xs text-fg-subtle">Notes</dt><dd className="mt-0.5 line-clamp-2 whitespace-pre-line text-sm text-fg-muted" translate="no">{lead.description}</dd></div>}
        </dl>
      ) : (
        <dl className="divide-y divide-border/60 px-4 pb-1 pt-1">
          <InlineField label="Looking to" value={lead.intent} display={lead.intent && INTENTS.find((i) => i[0] === lead.intent)?.[1].replace("Wants to ", "")} options={INTENTS.map(([k, l]) => [k, l.replace("Wants to ", "").replace(/^\w/, (c) => c.toUpperCase())])} onSave={(v) => save({ intent: v })} editable={canEdit} placeholder="Buy, rent, invest…" />
          <InlineField label="Size" value={lead.bhk} options={BHK_OPTIONS.map((b) => [b, b])} onSave={(v) => save({ bhk: v })} editable={canEdit} placeholder="3 BHK…" />
          <InlineField label="Budget from" type="number" value={lead.budget_min} display={lead.budget_min ? formatMoney(lead.budget_min, cur) : undefined} onSave={(v) => save({ budget_min: v === null ? null : Number(v) })} editable={canEdit} mono placeholder="Add minimum" />
          <InlineField label="Budget up to" type="number" value={lead.budget_max} display={lead.budget_max ? formatMoney(lead.budget_max, cur) : undefined} onSave={(v) => save({ budget_max: v === null ? null : Number(v) })} editable={canEdit} mono placeholder="Add maximum" />
          <div className="grid grid-cols-[110px_1fr] items-start gap-3 py-2 text-sm"><dt className="pt-1.5 text-[0.8125rem] text-fg-muted">Preferred areas</dt><dd className="min-w-0">{canEdit
            ? <AreaInput value={lead.locations ?? []} onChange={(a) => save({ locations: a })} placeholder="Add areas…" />
            : areas.length ? <div className="flex flex-wrap gap-1.5 pt-1">{areas.map((a) => <span key={a} className="rounded-full bg-primary/10 px-2.5 py-0.5 text-xs font-medium">{a}</span>)}</div> : <span className="text-fg-subtle">—</span>}</dd></div>
          <PhoneField plural="leads" id={id} value={lead.phone} onSave={(v) => save({ phone: v })} editable={canEdit} />
          <InlineField label="Email" type="email" value={lead.email} onSave={(v) => save({ email: v })} editable={canEdit} />
          <Row label="Project"><AsyncSelect endpoint="/api/v1/projects" value={lead.project_id} initialLabel={lead.project_name} onChange={(c) => save(c ? { project_id: c } : { project_id: null, unit_id: null })} placeholder="Interested in…" /></Row>
          <Row label="Flat"><AsyncSelect endpoint="/api/v1/units" labelKey="label" params={lead.project_id ? { project_id: lead.project_id } : undefined} value={lead.unit_id} initialLabel={lead.unit_label} onChange={(c) => save({ unit_id: c })} placeholder="A specific flat…" /></Row>
          <InlineField label="Source" value={lead.source} display={lead.source && label(lead.source)} options={SOURCES.map((s) => [s, label(s)])} onSave={(v) => save({ source: v })} editable={canEdit} />
          <InlineField label="Follow-up" type="datetime-local" value={toLocalInput(lead.next_follow_up_at)} display={lead.next_follow_up_at && formatDate(lead.next_follow_up_at, "datetime")} onSave={(v) => save({ next_follow_up_at: fromLocalInput(v ?? "") })} editable={canEdit} placeholder="Schedule…" />
          <Row label="Last contacted">{lead.last_contacted_at ? timeAgo(lead.last_contacted_at) : "Never"}</Row>
          <Row label="Created">{formatDate(lead.created_at)}</Row>
          <div className="grid grid-cols-[110px_1fr] items-start gap-3 py-2 text-sm"><dt className="pt-1.5 text-[0.8125rem] text-fg-muted">Tags</dt><dd className="min-w-0"><TagInput value={lead.tags ?? []} onChange={(t) => save({ tags: t })} /></dd></div>
          <InlineField label="Notes" multiline value={lead.description} onSave={(v) => save({ description: v })} editable={canEdit} placeholder="Add a description…" />
        </dl>
      )}
      <div className="px-4 pb-4 pt-1">
        <button type="button" aria-expanded={more} onClick={() => setMore(!more)} data-more className="flex w-full items-center justify-center gap-1 rounded-lg border border-border px-4 py-2 text-[0.8125rem] font-medium text-fg-muted transition-colors hover:bg-surface-hover hover:text-fg">
          {more ? "Show less" : noReq && canEdit ? "Add details" : "Show more"}<ChevronDown className={cn("size-3.5 transition-transform", more && "rotate-180")} />
        </button>
      </div>
    </section>
  );

  const side = (
    <div data-tour="record-side" data-col="side" className="min-w-0 space-y-4">
      {profile}
      <NotesFollowUps id={id} lead={lead} name={name} setTab={goTab} />
      <Visits id={id} name={name} lead={lead} onAll={() => goTab("meetings")} />
      {(customDefs.data?.length ?? 0) > 0 && has("custom_fields") && (
        <FoldCard fold="lead-custom" icon={<ListPlus />} title="Custom fields" count={customDefs.data!.length}><dl className="-my-2 divide-y divide-border/60">{customDefs.data!.map((d) => <CustomRow key={d.id} def={d} value={custom?.[d.key]} canEdit={canEdit} onSave={(v) => save({ custom: { [d.key]: v } })} />)}</dl></FoldCard>
      )}
      <p className="flex flex-wrap gap-x-1.5 px-1 text-xs text-fg-subtle"><span>{`Created ${formatDate(lead.created_at)}`}</span>{lead.last_contacted_at && <><span aria-hidden>·</span><span>{`Last contacted ${timeAgo(lead.last_contacted_at)}`}</span></>}{lead.last_activity_at && <><span aria-hidden>·</span><span>{`Last activity ${timeAgo(lead.last_activity_at)}`}</span></>}</p>
    </div>
  );

  return (
    <div className={cn("@container min-w-0", panel ? "h-full overflow-y-auto overscroll-contain px-2 pb-24 sm:px-3 md:pb-4" : "")} data-lead-view={panel ? "panel" : "page"}>
      {bar}
      <div className={cn("space-y-4", panel && "pt-3")}>
        {band}
        <div className="grid grid-cols-1 items-start gap-4 @4xl:grid-cols-[minmax(0,1fr)_minmax(300px,380px)]">
          {main}
          {side}
        </div>
      </div>
    </div>
  );
}
export { isMasked };
