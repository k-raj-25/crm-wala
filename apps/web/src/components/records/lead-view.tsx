"use client";
import { AiMarkBadge } from "@/components/ai/ai-mark";
import { FeedbackBadge, useFeedbackOpener } from "../visits/feedback-form";
import type { AiMark } from "@/lib/ai";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Calendar, CalendarClock, CalendarPlus, CheckCircle2, ListChecks, ChevronDown, Copy, Flame, Home, LayoutGrid, ListPlus, MessagesSquare, MoreHorizontal, Pencil, Phone, PhoneCall, Plus, RefreshCw, Rows3, Sparkles, StickyNote, Trash2, User, UserCheck, UserX } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { Avatar, Badge, Button, Card, CardBody, CardHeader, DropdownContent, DropdownItem, DropdownMenu, DropdownSeparator, DropdownTrigger, EmptyState, Input, Segmented, SkeletonRows, Tabs, TabsContent, TabsList, TabsTrigger, cn, formatDate, formatMoney, formatMoneyCompact, timeAgo, useToast, WhatsAppIcon } from "@crm/ui";
import { api } from "@/lib/api";
import { TeamChatButton } from "@/components/chat/share";
import { INTENTS, PROPERTY_TYPES, label } from "@/lib/constants";
import { useAccess, useCustomFields, useMe } from "@/lib/queries";
import type { Lead, Meeting, Task } from "@/lib/types";
import { MemberSelect, fromLocalInput, toLocalInput } from "../forms/fields";
import { CallButton } from "../calls/calling";
import { DialButton, useDial } from "../calls/dial";
import { WaCallButton } from "../whatsapp/wa-call";
import { FirstCallBanner, dur, type FirstCall } from "../leads/first-call";
import { canMarkClient } from "../leads/mark-client";
import { NextActionCard, inDays } from "../leads/next-action";
import { ShortlistsCard } from "../shortlists/lead-shortlists";
import { isoDay, useTaskRights } from "../tasks/plan-kit";
import { useUI } from "../shell/ui-context";
import type { WaMessage } from "../whatsapp/whatsapp";
import { LeadCommunication, isCommunication } from "./lead-communication";
import { LeadQuickBar } from "./lead-quick-bar";
import { PhoneField, PhoneText } from "./phone-field";
import { CustomRow, FoldCard, useFold } from "./record-bits";
import { useToggleTask, TaskRow } from "./related";
import { ActivityCards, Timeline, useTimeline } from "./timeline";
import { isMasked } from "./phone-field";

type Rec = Lead & Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any

export type LeadViewProps = {
  id: string; lead: Rec; save: (p: Record<string, unknown>) => Promise<unknown>; canEdit: boolean;
  tab: string; setTab: (t: string) => void; setEdit: (o: boolean) => void; setConvert: (o: boolean) => void; setDel: (o: boolean) => void;
  /** Slid in over the list (true) or shown as a full page after a direct link (false). */
  refresh: () => void; refreshing: boolean;
  wa: boolean; companyCall: boolean;
  /** Pieces RecordPage builds: the voice log and WhatsApp helper buttons, each tab's content, the summary and the matches. */
  voice: React.ReactNode; waHelper: React.ReactNode;
  panes: { notes: React.ReactNode; tasks: React.ReactNode; emails: React.ReactNode; calls: React.ReactNode; meetings: React.ReactNode; files: React.ReactNode; deals: React.ReactNode | null; whatsapp: React.ReactNode | null };
  ai: React.ReactNode | null; matches: React.ReactNode | null;
};

const INTENT = (k?: string | null) => (k ? (INTENTS.find((i) => i[0] === k)?.[1] ?? label(k)).replace("Wants to ", "").replace(/^\w/, (c) => c.toUpperCase()) : null);
const HEAT = (score: number) => (score >= 70 ? "Hot" : score >= 40 ? "Warm" : "Cold");

/** The lead's WhatsApp chat, read for the header: when the last message came, and how many of theirs are still waiting for a reply. */
function useWaInfo(id: string, on: boolean) {
  const q = useQuery({ queryKey: ["wa-conversation", "lead", id], enabled: on, retry: false, refetchInterval: 60_000, queryFn: () => api.get<{ messages: WaMessage[]; connected: boolean }>("/api/v1/whatsapp/conversation", { lead_id: id }) });
  const msgs = q.data?.messages ?? [];
  const last = msgs[msgs.length - 1];
  let waiting = 0; for (let i = msgs.length - 1; i >= 0 && msgs[i].direction === "inbound"; i--) waiting++;
  return { last, waiting, connected: q.data?.connected };
}

/** One fact in the line under the name: an icon, and the value (with what it is, when that isn't obvious). */
function Meta({ icon, children, tone, k, cls }: { icon: React.ReactNode; children: React.ReactNode; tone?: string; k: string; cls?: string }) {
  return <span className={cn("inline-flex min-w-0 max-w-full items-center gap-1.5 [&>svg]:size-4 [&>svg]:shrink-0", tone, cls)} data-meta={k}>{icon}<span className="min-w-0 truncate">{children}</span></span>;
}

/** One row of the profile card, laid out like the client page: the label in a narrow column, the value beside it. */
function ProfileRow({ label: l, children, k }: { label: string; children: React.ReactNode; k: string }) {
  return (
    <div className="grid grid-cols-[110px_1fr] items-start gap-3 py-2.5 text-sm" data-row={k}>
      <dt className="pt-px text-[0.8125rem] text-fg-muted">{l}</dt>
      <dd className="min-w-0 break-words">{children}</dd>
    </div>
  );
}

/** The next follow-up, big and clear, with Mark done and Reschedule; under it, the lead's other to-dos.
 *  A follow-up is either the lead's own date or a follow-up to-do, whichever comes first. */
function FollowUps({ id, lead, name, canEdit, save, setTab }: { id: string; lead: Rec; name: string; canEdit: boolean; save: LeadViewProps["save"]; setTab: (t: string) => void }) {
  const { can } = useAccess(); const ui = useUI(); const toggle = useToggleTask(); const rights = useTaskRights(); const qc = useQueryClient(); const toast = useToast();
  const tasks = useQuery({ queryKey: ["tasks", "lead", id, { sort: "due_at" }], queryFn: () => api.page<Task>("/api/v1/tasks", { lead_id: id, per_page: 50, sort: "due_at" }) });
  const open = (tasks.data?.data ?? []).filter((t) => t.status === "todo" || t.status === "in_progress");
  const own = lead.next_follow_up_at; const first = open.find((t) => t.kind === "follow_up" && t.due_at);
  const task = first && (!own || new Date(first.due_at!) < new Date(own)) ? first : undefined;
  const at = task?.due_at ?? own; const rest = open.filter((t) => t !== task);
  const [pick, setPick] = React.useState<string | null>(null); // the date box, once "Pick a date and time" is chosen
  React.useEffect(() => setPick(null), [id, task?.id]); // never save the picked time onto another follow-up
  const refresh = () => { for (const k of ["tasks", "timeline", "calendar", "dashboard", "leads", "next-action"]) qc.invalidateQueries({ queryKey: [k] }); };
  const move = useMutation({
    mutationFn: async (iso: string) => { if (task) await api.patch(`/api/v1/tasks/${task.id}`, { due_at: iso }); else await save({ next_follow_up_at: iso }); },
    onSuccess: (_r, iso) => { setPick(null); refresh(); toast.success("Follow-up set", formatDate(iso, "datetime")); },
    onError: (e) => { if (task) toast.error("Couldn't save", (e as Error).message); }, // `save` says so itself
  });
  const done = useMutation({
    mutationFn: () => api.post<Rec>(`/api/v1/leads/${id}/follow-up/done`, {}),
    onSuccess: (r) => { qc.setQueryData(["record", "lead", id], r); refresh(); toast.success("Follow-up done"); },
    onError: (e) => toast.error("Couldn't save", (e as Error).message),
  });
  const late = !!at && new Date(at) < new Date(); const today = !!at && new Date(at).toDateString() === new Date().toDateString();
  const allowed = task ? rights.act(task, isoDay(new Date())) : canEdit;
  const plan = allowed && (
    <DropdownMenu><DropdownTrigger asChild><Button size="sm" variant="secondary" loading={move.isPending} data-action="reschedule"><CalendarPlus /> {at ? "Reschedule" : "Schedule"}</Button></DropdownTrigger>
      <DropdownContent align="start">
        {([["Tomorrow", 1], ["In 3 days", 3], ["In a week", 7]] as const).map(([l, n]) => <DropdownItem key={n} shortcut={formatDate(inDays(n), "datetime")} onSelect={() => move.mutate(inDays(n))}>{l}</DropdownItem>)}
        <DropdownSeparator />
        <DropdownItem icon={<Calendar />} onSelect={() => setPick(toLocalInput(late || !at ? inDays(1) : at))}>Pick a date and time</DropdownItem>
      </DropdownContent></DropdownMenu>
  );
  return (
    <Card data-card="follow-ups">
      <CardHeader className="!pt-4" title="Follow-up"
        actions={can("tasks.create") && <Button size="xs" variant="ghost" aria-label="New follow-up" title="New follow-up" onClick={() => ui.openCreate("task", { lead_id: id, kind: "follow_up", title: `Follow up: ${name}` })}><Plus /> Add</Button>} />
      <CardBody className="space-y-3 pb-4 pt-3">
        {tasks.isLoading && !own ? <SkeletonRows rows={2} /> : (
          <div className={cn("rounded-lg border px-3.5 py-3", !at ? "border-border" : late ? "border-danger/30 bg-danger-soft/50" : today ? "border-warning/30 bg-warning-soft/50" : "border-primary/25 bg-primary-soft/50")} data-next-follow-up={!at ? "none" : late ? "overdue" : today ? "today" : "upcoming"}>
            {at ? <>
              <div className="flex items-start justify-between gap-2">
                <p className="text-base font-semibold tabular">{formatDate(at, "datetime")}</p>
                <Badge dot tone={late ? "danger" : today ? "warning" : "primary"}>{late ? "Overdue" : today ? "Today" : "Upcoming"}</Badge>
              </div>
              <p className={cn("mt-0.5 text-xs", late ? "font-medium text-danger" : "text-fg-muted")}>{timeAgo(at)}</p>
              {task && <p className="mt-1 break-words text-[0.8125rem]" translate="no">{task.title}</p>}
            </> : <p className="text-[0.8125rem] text-fg-muted">No follow-up planned. Schedule the next step so this lead never goes cold.</p>}
            {pick === null ? allowed && <div className="mt-3 flex flex-wrap gap-2">
              {at && <Button size="sm" loading={done.isPending || toggle.isPending} onClick={() => (task ? toggle.mutate(task, { onSuccess: refresh }) : done.mutate())} data-action="follow-up-done"><CheckCircle2 /> Mark done</Button>}
              {plan}
            </div> : (
              <form className="mt-3 space-y-2" onSubmit={(e) => { e.preventDefault(); const iso = fromLocalInput(pick); if (iso) move.mutate(iso); }}>
                <Input type="datetime-local" autoFocus required value={pick} onChange={(e) => setPick(e.target.value)} aria-label="Follow-up date and time" />
                <div className="flex justify-end gap-2"><Button type="button" size="sm" variant="ghost" onClick={() => setPick(null)}>Cancel</Button><Button type="submit" size="sm" loading={move.isPending}>Save</Button></div>
              </form>)}
          </div>)}
        {task && own && <p className="text-xs text-fg-muted">{`Then: ${formatDate(own, "datetime")}`}</p>}
        {rest.length > 0 && <ul className="-mx-2" data-tasks>{rest.slice(0, 3).map((t) => <TaskRow key={t.id} t={t} onToggle={(x) => toggle.mutate(x)} />)}</ul>}
        {rest.length > 3 && <button type="button" onClick={() => setTab("tasks")} data-more className="text-xs font-medium text-primary hover:underline">{`+${rest.length - 3} more in the Tasks tab`}</button>}
      </CardBody>
    </Card>
  );
}

/** What we know about the lead, to read: Lead Profile (who they are) and Requirements (what they want). Edit details opens the form. */
function ProfileCard({ id, lead, name, cur, canEdit, onEdit }: { id: string; lead: Rec; name: string; cur: string; canEdit: boolean; onEdit: () => void }) {
  const dial = useDial();
  const [allAreas, setAllAreas] = React.useState(false);
  React.useEffect(() => setAllAreas(false), [id]);
  const none = <span className="text-fg-subtle">—</span>;
  const phone = (label: string, field: "phone" | "alternate_phone") => isMasked(lead[field])
    ? <div data-row={field === "phone" ? "mobile" : field}><PhoneField plural="leads" id={id} label={label} field={field} value={lead[field]} editable={false} onSave={() => {}} /></div>
    : <ProfileRow k={field === "phone" ? "mobile" : field} label={label}>{lead[field] ? <PhoneText value={lead[field]} className="tabular text-primary hover:underline [&>svg]:hidden" onClick={() => dial({ entity: "lead", id, name })} /> : none}</ProfileRow>;
  const { intent, budget_min: lo, budget_max: hi } = lead; const areas: string[] = lead.locations ?? []; const fc = lead.first_call as FirstCall | null | undefined;
  const budget = lo && hi ? `${formatMoney(lo, cur)} – ${formatMoney(hi, cur)}` : hi ? `Up to ${formatMoney(hi, cur)}` : lo ? `From ${formatMoney(lo, cur)}` : null;
  const heading = "pt-3 text-xs font-semibold text-fg-muted"; const list = "divide-y divide-border/60";
  return (
    <Card data-card="lead-profile">
      <Tabs defaultValue="profile" key={id}>
        <TabsList className="px-3 pt-1.5"><TabsTrigger value="profile">Lead Profile</TabsTrigger><TabsTrigger value="requirements">Requirements</TabsTrigger></TabsList>
        <TabsContent value="profile" className="px-5">
          <h3 className={heading}>Contact details</h3>
          <dl className={list}>
            <ProfileRow k="name" label="Name"><span translate="no">{name}</span></ProfileRow>
            {phone("Primary phone", "phone")}
            {phone("Alternate phone", "alternate_phone")}
            <ProfileRow k="email" label="Email">{lead.email ? <span className="block truncate" title={lead.email} translate="no">{lead.email}</span> : none}</ProfileRow>
          </dl>
          <h3 className={heading}>About this lead</h3>
          <dl className={list}>
            <ProfileRow k="source" label="Source">{lead.source ? label(lead.source) : none}</ProfileRow>
            <ProfileRow k="added" label="Added on">{formatDate(lead.created_at)}</ProfileRow>
            <ProfileRow k="contacted" label="Last contacted">{lead.last_contacted_at ? timeAgo(lead.last_contacted_at) : "Never"}</ProfileRow>
            {fc && fc.status !== "closed" && (fc.called_at || fc.status === "excused") && <ProfileRow k="first-call" label="Response"><FirstCallDone fc={fc} /></ProfileRow>}
          </dl>
        </TabsContent>
        <TabsContent value="requirements" className="px-5">
          <dl className={list}>
            <ProfileRow k="looking" label="Looking for">{INTENT(intent) ?? none}</ProfileRow>
            <ProfileRow k="interested" label="Interested in">{[lead.project_name, lead.unit_label].filter(Boolean).join(" · ") || none}</ProfileRow>
            <ProfileRow k="budget" label="Budget"><span className="tabular">{budget ?? none}</span></ProfileRow>
            <ProfileRow k="areas" label={areas.length > 1 ? "Preferred areas" : "Preferred area"}>{areas.length ? <span className="flex flex-wrap gap-1.5" data-areas>
              {(allAreas ? areas : areas.slice(0, 3)).map((a) => <span key={a} className="max-w-full truncate rounded-full border border-border px-2 py-0.5 text-xs font-medium leading-5 text-fg-muted" title={a}>{a}</span>)}
              {!allAreas && areas.length > 3 && <button type="button" onClick={() => setAllAreas(true)} className="rounded-full border border-border px-2 py-0.5 text-xs font-medium text-primary hover:bg-surface-hover">{`+${areas.length - 3} more`}</button>}
            </span> : none}</ProfileRow>
            <ProfileRow k="type" label="Property type">{PROPERTY_TYPES.find(([k]) => k === lead.property_type)?.[1] ?? none}</ProfileRow>
            <ProfileRow k="size" label="Size">{lead.bhk ?? none}</ProfileRow>
          </dl>
        </TabsContent>
      </Tabs>
      {canEdit && <div className="px-5 pb-4 pt-2"><Button variant="secondary" className="w-full" onClick={onEdit} data-action="edit-details"><Pencil /> Edit details</Button></div>}
    </Card>
  );
}

function Visits({ id, name, lead, onAll }: { id: string; name: string; lead: Rec; onAll: () => void }) {
  const { can } = useAccess(); const ui = useUI(); const fbOpen = useFeedbackOpener();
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
          <li key={m.id} className="flex items-start gap-3"><Calendar className="mt-0.5 size-4 shrink-0 text-fg-subtle" />
            <div className="min-w-0 flex-1"><p className="truncate text-sm font-medium" title={m.title}>{m.title}</p><p className="text-xs text-fg-muted">{formatDate(m.starts_at, "datetime")}</p></div>
            <div className="flex shrink-0 flex-col items-end gap-1"><Badge dot tone={m.status === "completed" ? "success" : m.status === "canceled" ? "neutral" : "primary"}>{label(m.status)}</Badge>
              {m.feedback && <button type="button" onClick={() => void fbOpen.open(m.feedback!.id)} title="Open the visit feedback"><FeedbackBadge stage={m.feedback.stage} label={m.feedback.label} /></button>}</div></li>))}</ul>)}
      {fbOpen.form}
      {all.length > shown.length && <button type="button" onClick={onAll} data-more className="mt-2 text-xs font-medium text-primary hover:underline">{`See all ${all.length}`}</button>}
    </FoldCard>
  );
}

/** The first-call chip in the header, once the first call is made (or excused). While the clock still ticks the banner in the Activity tab shows it. */
function FirstCallDone({ fc }: { fc?: FirstCall | null }) {
  if (!fc || fc.status === "closed") return null;
  if (fc.status === "excused" && !fc.called_at) return <Badge tone="outline" data-chip="first-call"><UserX className="size-3.5" /> First call excused (on leave)</Badge>;
  if (!fc.called_at) return null;
  const quick = fc.status === "met";
  return <Badge tone={quick ? "success" : "warning"} className="tabular" data-chip="first-call" title={`Limit ${dur(fc.limit)}`}><PhoneCall className="size-3.5" /> First call {dur(fc.seconds ?? 0)} after enquiry</Badge>;
}

/**
 * How a lead is laid out, as a full page:
 *  - a bar with where you are, Lead actions and the Stage picker
 *  - a header: who they are, how warm, what they want, how old the lead is, and the Call / WhatsApp buttons
 *  - below, the tabs (Activity first, with Do this next and the latest activity as cards) beside the profile and the follow-up.
 */
export function LeadView(p: LeadViewProps) {
  const { id, lead, save, canEdit } = p;
  const { can, has } = useAccess(); const ui = useUI(); const toast = useToast(); const { data: me } = useMe(); const customDefs = useCustomFields("lead");
  const statuses = me?.workspace?.lead_statuses ?? []; const st = statuses.find((s) => s.key === lead.status);
  const cur = me?.workspace?.currency ?? "INR";
  const name = lead.name ?? `${lead.first_name} ${lead.last_name ?? ""}`.trim();
  const custom = lead.custom as Record<string, unknown>;
  const e = lead.email;
  const waOn = p.wa && !!lead.phone && can("emails.create");
  const waInfo = useWaInfo(id, p.wa && !!lead.phone);
  const fc = lead.first_call as FirstCall | null | undefined;
  const tabsRef = React.useRef<HTMLDivElement>(null);
  const stickyMarkRef = React.useRef<HTMLDivElement>(null);
  const [tabsStuck, setTabsStuck] = React.useState(false);
  React.useEffect(() => {
    let raf = 0;
    const check = () => { raf = 0; const el = stickyMarkRef.current; if (el) setTabsStuck(el.getBoundingClientRect().bottom <= 76); };
    const onScroll = () => { if (!raf) raf = requestAnimationFrame(check); };
    check();
    window.addEventListener("scroll", onScroll, { capture: true, passive: true });
    return () => { window.removeEventListener("scroll", onScroll, true); if (raf) cancelAnimationFrame(raf); };
  }, []);
  const goTab = (t: string) => { p.setTab(t); requestAnimationFrame(() => tabsRef.current?.scrollIntoView({ behavior: "smooth", block: "start" })); };

  // the header's Call, as on the client page: the company number when calling is set up, otherwise your own phone app
  const callBig = p.companyCall ? <CallButton entity="lead" id={id} name={name} className="max-sm:!size-10 max-sm:!px-0" />
    : can("meetings.create") ? <DialButton entity="lead" id={id} name={name} phone={lead.phone} short className="max-sm:!size-10 max-sm:!px-0" /> : null;
  // the same, green, for Do this next
  const callGo = p.companyCall ? <CallButton entity="lead" id={id} name={name} variant="go" label="Call now" /> : <DialButton entity="lead" id={id} name={name} phone={lead.phone} variant="go" label="Call now" />;
  const visit = () => ui.openCreate("meeting", { lead_id: id, kind: "site_visit", title: `Site visit with ${name}`, ...(lead.unit_id ? { unit_id: lead.unit_id } : {}) });
  const [shortlistAsk, setShortlistAsk] = React.useState(0); // the actions menu opens the Shortlists card's Send dialog

  const money = (v: number | string) => formatMoneyCompact(v, cur);
  const budget = lead.budget_min && lead.budget_max ? `${money(lead.budget_min)} – ${money(lead.budget_max)}` : lead.budget_max ? `Up to ${money(lead.budget_max)}` : lead.budget_min ? `From ${money(lead.budget_min)}` : null;
  const wants = [lead.bhk, INTENT(lead.intent), budget].filter(Boolean).join(" · ");
  const [view, setView] = useFold("lead-activity-log"); // false = cards (the default), true = the full log
  const tl = useTimeline("lead", id); const loaded = tl.data?.pages.flatMap((x) => x.data).length ?? 0;
  const matchCount = useQuery({ queryKey: ["lead-matches", id, !!(lead.bhk || lead.budget_max || lead.intent)], enabled: !!p.matches && can("units.read"), queryFn: () => api.get<unknown[]>(`/api/v1/leads/${id}/matches`) }).data?.length;

  const stageBtn = st ? `Stage: ${st.label}` : `Stage: ${label(lead.status)}`;
  const bar = (
    <div className="mb-1 flex flex-wrap items-center gap-x-3 gap-y-2 pb-3" data-lead-bar>
      <Link href="/app/leads" data-tour="lead-close" className="inline-flex items-center gap-1.5 text-[0.8125rem] font-medium text-fg-muted hover:text-fg"><ArrowLeft className="size-3.5" /> Leads</Link>
    </div>
  );

  const band = (
    <section className="pb-1 pt-2" data-band>
      <div className="flex flex-col gap-4 @4xl:flex-row @4xl:items-start @4xl:justify-between">
        <div className="flex min-w-0 flex-1 items-start gap-4">
          <span className="hidden shrink-0 @[20rem]:block"><Avatar name={name} src={lead.avatar_url} size={56} /></span>
          <div className="min-w-0 flex-1">
            <h1 className="break-words text-xl font-semibold tracking-tight @[22rem]:text-2xl @2xl:text-[28px]">{name}</h1>
            <div className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1.5">
              <Badge tone={lead.score >= 70 ? "danger" : lead.score >= 40 ? "warning" : "neutral"} className="tabular" data-chip="score" title="Lead score: how likely they are to buy, from what we know">
                <Flame className="size-3.5" /> <span>{HEAT(lead.score)}</span><span translate="no">{`(${lead.score}/100)`}</span>
              </Badge>
              <span className="inline-flex min-w-0 max-w-full">
        {canEdit && lead.status !== "converted" ? (
          <DropdownMenu><DropdownTrigger asChild><Button size="xs" variant="soft" data-action="status" className="max-w-full"><span className="min-w-0 truncate">{stageBtn}</span> <ChevronDown className="!size-3.5 opacity-80" /></Button></DropdownTrigger>
            <DropdownContent align="start">{statuses.filter((s) => s.key !== "converted" || canMarkClient(can)).map((s) => <DropdownItem key={s.key} onSelect={() => s.key === "converted" ? p.setConvert(true) : lead.status !== s.key && save({ status: s.key })}><span className="flex items-center gap-2"><span className="size-2 rounded-full" style={{ background: s.color ?? "var(--fg-subtle)" }} />{s.label}{s.key === lead.status && <span className="text-xs text-fg-subtle">· current</span>}</span></DropdownItem>)}</DropdownContent></DropdownMenu>
        ) : <Badge tone="primary" data-action="status">{stageBtn}</Badge>}
              </span>
              {has("ai_assistant") && <AiMarkBadge ai={(lead as { ai?: AiMark }).ai} />}
            </div>
            <div className="mt-2.5 grid grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)] gap-x-3 gap-y-1.5 text-sm text-fg-muted @2xl:flex @2xl:flex-wrap @2xl:items-center @2xl:gap-x-5 @2xl:gap-y-2 [&_svg]:text-fg-subtle" data-strip="meta">
              {wants && <Meta k="wants" icon={<Home />} cls="col-span-2"><span className="font-medium text-fg">{wants}</span></Meta>}
              <Meta k="age" icon={<CalendarClock />}><span className="font-medium text-fg" title={`Added on ${formatDate(lead.created_at)}`}>{lead.age_days === 0 ? "Added today" : lead.age_days === 1 ? "1 day old" : `${lead.age_days} days old`}</span></Meta>
              <Meta k="contacted" icon={<PhoneCall />} cls="col-span-2">{lead.contacted_at
                ? <span className="font-medium text-fg" title={`First contacted on ${formatDate(lead.contacted_at)}. Weekly offs and holidays are not counted.`}>{lead.contacted_days === 0 ? "First contacted today" : lead.contacted_days === 1 ? "First contacted: 1 working day" : `First contacted: ${lead.contacted_days} working days`}</span>
                : "Not contacted yet"}</Meta>
              <span className="col-span-2 inline-flex min-w-0 items-center gap-1.5" data-meta="owner"><User className="size-4 shrink-0" />Owner:{canEdit ? <MemberSelect size="sm" value={lead.owner_id} onChange={(v) => save({ owner_id: v })} /> : <span className="font-medium text-fg">{lead.owner?.name ?? "Unassigned"}</span>}</span>
            </div>
          </div>
        </div>
        <div className="flex flex-col gap-2 @4xl:max-w-[34rem] @4xl:items-end" data-band-actions>
          <div data-tour="record-actions" className="flex flex-wrap items-center justify-between gap-2 @4xl:justify-end">
            {waOn && <Button variant="secondary" className="max-sm:!size-10 max-sm:!px-0" onClick={() => goTab("whatsapp")} data-action="reply-whatsapp"><WhatsAppIcon /> <span className="hidden sm:inline">WhatsApp</span></Button>}
            {callBig}
            {waOn && <WaCallButton entity="lead" id={id} name={name} className="max-sm:!size-10" />}
            <TeamChatButton record={{ type: "lead", id, name }} iconOnly />
            {p.voice}
            {p.waHelper}
            <DropdownMenu><DropdownTrigger asChild><Button variant="secondary" size="icon" className="max-sm:!size-10" data-action="lead-actions" aria-label="Lead actions" title="Lead actions"><MoreHorizontal /></Button></DropdownTrigger>
          <DropdownContent align="end">
            {can("meetings.create") && <DropdownItem icon={<CalendarPlus />} onSelect={visit}>Create visit</DropdownItem>}
            {can("units.read") && has("map") && <DropdownItem icon={<ListChecks />} onSelect={() => setShortlistAsk((n) => n + 1)}>Send shortlist</DropdownItem>}
            {lead.status !== "converted" && canMarkClient(can) && <DropdownItem icon={<UserCheck />} onSelect={() => p.setConvert(true)}>Mark as client</DropdownItem>}
            <DropdownSeparator />
            <DropdownItem icon={<RefreshCw className={cn(p.refreshing && "animate-spin")} />} onSelect={p.refresh}>Refresh</DropdownItem>
            <DropdownItem icon={<Copy />} onSelect={() => { navigator.clipboard?.writeText(`${window.location.origin}/app/leads/${id}`); toast.success("Link copied"); }}>Copy link</DropdownItem>
            {can("leads.delete") && <><DropdownSeparator /><DropdownItem danger icon={<Trash2 />} onSelect={() => p.setDel(true)}>Delete lead</DropdownItem></>}
          </DropdownContent></DropdownMenu>
          </div>
        </div>
      </div>
    </section>
  );

  const tabs: { k: string; l: React.ReactNode; icon: React.ReactNode; show: boolean }[] = [
    { k: "overview", l: "Activities", icon: <LayoutGrid />, show: true },
    { k: "communication", l: <>Communication{waInfo.last && <Badge tone={waInfo.waiting ? "success" : "neutral"}>{timeAgo(waInfo.last.created_at)}</Badge>}</>, icon: <MessagesSquare />, show: true },
    { k: "matches", l: <>Matches{matchCount ? <Badge tone="primary">{matchCount} flats</Badge> : null}</>, icon: <Sparkles />, show: !!p.matches },
    { k: "ai", l: "Summary", icon: <StickyNote />, show: !!p.ai },
    { k: "notes", l: "Notes", icon: null, show: true }, { k: "tasks", l: "Tasks", icon: null, show: true },
    { k: "meetings", l: "Site visits", icon: null, show: true }, { k: "deals", l: "Deals", icon: null, show: !!p.panes.deals }, { k: "files", l: "Files", icon: null, show: true },
  ];

  const activity = (
    <div className="space-y-5">
      {has("reminders") && fc && !fc.called_at && fc.status !== "excused" && fc.status !== "closed" && <FirstCallBanner fc={fc} call={callGo} />}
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
    <div ref={tabsRef} data-tour="record-timeline" data-col="activity" className="min-w-0 scroll-mt-16 @4xl:col-start-1 @4xl:row-span-2 @4xl:row-start-1">
      <Tabs value={isCommunication(p.tab) ? "communication" : p.tab} onValueChange={p.setTab}>
        <div ref={stickyMarkRef} aria-hidden className="h-px" />
        <TabsList className={cn("sticky top-[76px] z-20 -mt-px bg-transparent transition-[background-color,box-shadow] duration-300 ease-out motion-reduce:transition-none", tabsStuck && "bg-surface-solid shadow-sm")}>{tabs.filter((t) => t.show).map((t) => <TabsTrigger key={t.k} value={t.k} className="gap-1.5 [&>svg]:size-4 [&>svg]:opacity-70">{t.icon}{t.l}</TabsTrigger>)}</TabsList>
        <div className="pt-6">
          <TabsContent value="overview">{activity}</TabsContent>
          {p.matches && <TabsContent value="matches"><div className="space-y-3">{p.matches}</div></TabsContent>}
          <TabsContent value="communication"><LeadCommunication id={id} name={name} phone={lead.phone} email={e} tab={p.tab} setTab={p.setTab} companyCall={p.companyCall}
            wa={p.wa ? { connected: waInfo.connected, lastAt: waInfo.last?.created_at } : null} panes={p.panes} /></TabsContent>
          {p.ai && <TabsContent value="ai">{p.ai}</TabsContent>}
          <TabsContent value="notes"><div className="space-y-4">
            {lead.description && <Card className="p-4" data-lead-note><p className="text-xs font-semibold text-fg-muted">Saved with the lead</p><p translate="no" className="mt-1 whitespace-pre-line break-words text-sm">{lead.description}</p></Card>}
            {p.panes.notes}</div></TabsContent>
          <TabsContent value="tasks">{p.panes.tasks}</TabsContent>
          <TabsContent value="meetings">{p.panes.meetings}</TabsContent>
          {p.panes.deals && <TabsContent value="deals">{p.panes.deals}</TabsContent>}
          <TabsContent value="files">{p.panes.files}</TabsContent>
        </div>
      </Tabs>
    </div>
  );

  // On a phone: who they are and the follow-up, then the tabs, then the rest. On a wide screen both sides sit in the right column.
  const top = (
    <div data-tour="record-side" data-col="side" className="min-w-0 space-y-4 @4xl:col-start-2 @4xl:row-start-1">
      <ProfileCard id={id} lead={lead} name={name} cur={cur} canEdit={canEdit} onEdit={() => p.setEdit(true)} />
      <FollowUps id={id} lead={lead} name={name} canEdit={canEdit} save={save} setTab={goTab} />
    </div>
  );
  const rest = (
    <div className="min-w-0 space-y-4 @4xl:col-start-2 @4xl:row-start-2">
      <Visits id={id} name={name} lead={lead} onAll={() => goTab("meetings")} />
      {has("map") && <ShortlistsCard leadId={id} name={name} email={lead.email} openSignal={shortlistAsk} />}
      {(customDefs.data?.length ?? 0) > 0 && has("custom_fields") && (
        <FoldCard fold="lead-custom" icon={<ListPlus />} title="Custom fields" count={customDefs.data!.length}><dl className="-my-2 divide-y divide-border/60">{customDefs.data!.map((d) => <CustomRow key={d.id} def={d} value={custom?.[d.key]} canEdit={canEdit} onSave={(v) => save({ custom: { [d.key]: v } })} />)}</dl></FoldCard>
      )}
    </div>
  );

  return (
    <div className="@container min-w-0" data-lead-view="page">
      {bar}
      <div className="space-y-6">
        {band}
        <div className="grid grid-cols-1 items-start gap-6 @4xl:grid-cols-[minmax(0,1fr)_minmax(300px,380px)] @4xl:grid-rows-[auto_1fr] @4xl:gap-y-4">
          {top}
          {main}
          {rest}
        </div>
      </div>
      <LeadQuickBar id={id} name={name} tab={p.tab} />
    </div>
  );
}
export { isMasked };
