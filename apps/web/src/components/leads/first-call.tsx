"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, ChevronUp, PhoneCall, PhoneMissed, Timer, UserX, X } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import * as React from "react";
import { Avatar, Button, Card, CardBody, CardHeader, EmptyState, NativeSelect, Segmented, Skeleton, Switch, cn, formatDate, timeAgo, useToast, ColumnsPicker, ColumnsScope, Td, Th, useColumnPrefs } from "@crm/ui";
import { api } from "@/lib/api";
import { useBackgroundPoll } from "@/lib/sleep-mode";
import { useAccess } from "@/lib/queries";
import { CallButton, useCanCall } from "../calls/calling";
import { playReminderSound, useUnlockAudio } from "../reminders/reminders";
import { Divided, FieldRow, SettingsSection } from "../settings/ui";

/** The first-call clock on a lead, as the API sends it (`lead.first_call`). */
export type FirstCall = {
  status: "pending" | "met" | "missed" | "excused" | "closed"; user_id: string | null; arrived_at: string; started_at: string; due_at: string;
  called_at: string | null; seconds: number | null; limit: number; reason: string | null;
};
type Settings = { enabled: boolean; seconds: number; office_hours_only: boolean; alert_rep: boolean; alert_manager: boolean; daily_summary: boolean };

/** "45s", "3 min", "2 h" */
export const dur = (s: number) => s < 90 ? `${Math.max(0, Math.round(s))}s` : s < 5400 ? `${Math.round(s / 60)} min` : `${Math.round(s / 3600)} h`;
const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

/** Re-render every second while `on`. */
function useNow(on: boolean) {
  const [now, setNow] = React.useState(() => Date.now());
  React.useEffect(() => { if (!on) return; const t = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(t); }, [on]);
  return now;
}

function state(fc: FirstCall, now: number) {
  const left = (new Date(fc.due_at).getTime() - now) / 1000;
  const waiting = new Date(fc.started_at).getTime() > now;
  const late = fc.status === "missed" || (fc.status === "pending" && left < 0);
  return { left, waiting, late, ticking: fc.status === "pending" && left >= 0 && !waiting };
}

/** Leads list: a ticking countdown on fresh leads, red when the first call is late, green with the time when it was quick. */
export function FirstCallChip({ fc }: { fc?: FirstCall | null }) {
  const now = useNow(fc?.status === "pending" || (fc?.status === "missed" && !fc.called_at));
  if (!fc || fc.status === "closed") return <span className="text-[0.8125rem] text-fg-subtle">—</span>;
  const s = state(fc, now);
  const chip = "inline-flex items-center gap-1 whitespace-nowrap rounded-full border px-2 py-0.5 text-[0.71875rem] font-medium tabular";
  if (fc.status === "excused") return <span className={cn(chip, "border-border bg-surface-2 text-fg-muted")} title={fc.reason ?? undefined}><UserX className="size-3" /> On leave</span>;
  if (fc.called_at) return <span className={cn(chip, fc.status === "met" ? "border-success/30 bg-success-soft/60 text-success" : "border-warning/30 bg-warning-soft/60 text-warning")}
    title={`First call ${dur(fc.seconds ?? 0)} after the lead came in (limit ${dur(fc.limit)})`}><PhoneCall className="size-3" /> {dur(fc.seconds ?? 0)}</span>;
  if (s.waiting) return <span className={cn(chip, "border-border bg-surface-2 text-fg-muted")} title="Came in after hours. The clock starts when the office opens.">
    <Timer className="size-3" /> {formatDate(fc.started_at, "time")}</span>;
  if (s.late) return <span className={cn(chip, "border-danger/30 bg-danger-soft/60 text-danger")} title="No call yet"><PhoneMissed className="size-3" /> Late {dur(-s.left)}</span>;
  return <span className={cn(chip, "animate-pulse border-danger/30 bg-danger-soft/60 text-danger")} title="Call before this runs out"><Timer className="size-3" /> {clock(s.left)}</span>;
}

/** On a lead: the countdown and a call button while it ticks, a red flag when it ran out, how fast it was once called. */
export function FirstCallBanner({ fc, call }: { fc?: FirstCall | null; call: React.ReactNode }) {
  const now = useNow(fc?.status === "pending" || (fc?.status === "missed" && !fc?.called_at));
  if (!fc || fc.status === "closed") return null;
  const s = state(fc, now);
  if (fc.called_at || fc.status === "excused") {
    const quick = fc.status === "met";
    return (
      <div className={cn("flex items-center gap-2.5 rounded-xl border px-3 py-2 text-[0.8125rem]", quick ? "border-success/25 bg-success-soft/40" : "border-warning/25 bg-warning-soft/40")}>
        {fc.status === "excused" ? <UserX className="size-4 shrink-0 text-fg-muted" /> : <PhoneCall className={cn("size-4 shrink-0", quick ? "text-success" : "text-warning")} />}
        <span>{fc.status === "excused" && !fc.called_at ? "First call excused: the rep was on leave" : <>First call <b className="tabular">{dur(fc.seconds ?? 0)}</b> after it came in{quick ? "" : `, over the ${dur(fc.limit)} limit`}</>}</span>
      </div>
    );
  }
  const pct = Math.max(0, Math.min(1, s.left / fc.limit));
  return (
    <Card className={cn("overflow-hidden", s.late ? "border-danger/40" : "border-danger/25")}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 px-3 py-2.5">
        <span className="relative grid size-9 shrink-0 place-items-center">
          <svg viewBox="0 0 36 36" className="absolute inset-0 -rotate-90"><circle cx="18" cy="18" r="16" fill="none" strokeWidth="3" className="stroke-border" />
            {!s.late && !s.waiting && <circle cx="18" cy="18" r="16" fill="none" strokeWidth="3" strokeLinecap="round" className="stroke-danger transition-[stroke-dasharray] duration-1000" strokeDasharray={`${pct * 100.5} 100.5`} />}</svg>
          {s.late ? <PhoneMissed className="size-4 text-danger" /> : <span className="tabular text-[0.6875rem] font-semibold">{s.waiting ? <Timer className="size-4 text-fg-muted" /> : clock(s.left)}</span>}
        </span>
        <div className="min-w-0 flex-1 basis-56">
          <p className={cn("text-sm font-semibold leading-tight", s.late && "text-danger")}>{s.late ? `First call late by ${dur(-s.left)}` : s.waiting ? "Fresh lead, came in after hours" : "Fresh lead: call now"}</p>
          <p className="text-xs text-fg-muted">{s.late ? "Your manager has been told. Call now, it still helps." : s.waiting ? `The ${dur(fc.limit)} clock starts at ${formatDate(fc.started_at, "datetime")}.` : `Call within ${dur(fc.limit)} of it coming in. Fast calls win clients.`}</p>
        </div>
        <div className="shrink-0">{call}</div>
      </div>
    </Card>
  );
}

/* ---------- the "Call now" pop-up, on every page ---------- */

type Waiting = FirstCall & { lead: { id: string; name: string; source: string | null } };

/** Alerts the rep closed with ×, per lead and clock, kept a day in this browser. */
const HIDDEN_KEY = "crm.first-call.hidden";
const DAY = 86_400_000;
const hideKey = (i: Waiting) => `${i.lead.id}:${i.due_at}`;
function readHidden(): Record<string, number> {
  try {
    const all = JSON.parse(localStorage.getItem(HIDDEN_KEY) || "{}") as Record<string, number>;
    return Object.fromEntries(Object.entries(all).filter(([, at]) => Date.now() - at < DAY));
  } catch { return {}; }
}
function saveHidden(h: Record<string, number>) { try { localStorage.setItem(HIDDEN_KEY, JSON.stringify(h)); } catch { /* private window */ } }

/** Bottom corner card for the rep while a fresh lead of theirs waits for its first call. Rings once per new lead. */
export function CallNowPopup() {
  const { me, restricted } = useAccess(); const router = useRouter(); const path = usePathname(); const canCall = useCanCall();
  useUnlockAudio();
  const bgPoll = useBackgroundPoll();
  const q = useQuery({ queryKey: ["first-call-waiting"], enabled: !!me?.workspace && !restricted, refetchInterval: 15_000, refetchIntervalInBackground: bgPoll,
    queryFn: () => api.get<{ items: Waiting[] }>("/api/v1/first-call/waiting") });
  const [small, setSmall] = React.useState(false);
  const [hidden, setHidden] = React.useState<Record<string, number>>({});
  React.useEffect(() => setHidden(readHidden()), []);
  const hide = (i: Waiting) => { const h = { ...readHidden(), [hideKey(i)]: Date.now() }; saveHidden(h); setHidden(h); };
  const rung = React.useRef<Set<string>>(new Set());
  const items = q.data?.items ?? [];
  const now = useNow(items.length > 0);
  React.useEffect(() => {
    const fresh = items.filter((i) => i.status === "pending" && !rung.current.has(i.lead.id));
    if (fresh.length) { fresh.forEach((i) => rung.current.add(i.lead.id)); setSmall(false); playReminderSound("bell", 70); }
  }, [items]);
  // still ticking first (those can be saved), then late ones; not the lead already open on screen, which has its own countdown
  const live = items.filter((i) => !state(i, now).waiting && !path.endsWith(i.lead.id) && !hidden[hideKey(i)]);
  const cur = live.find((i) => state(i, now).ticking) ?? live[0];
  if (!cur) return null;
  const s = state(cur, now);
  const more = live.length - 1;
  return (
    // bottom centre: the top right is where toasts sit
    <div data-first-call className="pointer-events-none fixed inset-x-0 bottom-4 z-[60] flex justify-center px-4 sm:bottom-6">
    <div role="status" aria-live="polite" className="anim-dialog glass-pop pointer-events-auto w-full max-w-sm rounded-2xl border border-danger/30 p-3.5 shadow-lg">
      <div className="flex items-center gap-3">
        <span className={cn("grid size-10 shrink-0 place-items-center rounded-full", s.late ? "bg-danger text-white" : "animate-pulse bg-danger-soft text-danger")}>{s.late ? <PhoneMissed className="size-4" /> : <PhoneCall className="size-4" />}</span>
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-semibold">{s.late ? `Late: call ${cur.lead.name}` : `New lead: call ${cur.lead.name}`}</p>
          <p className="text-xs text-fg-muted">{s.late ? `First call ${dur(-s.left)} overdue` : <>Call within <b className="tabular text-danger">{clock(s.left)}</b></>}{more > 0 ? ` · ${more} more waiting` : ""}</p>
        </div>
        <Button size="icon-sm" variant="ghost" aria-label={small ? "Show more" : "Show less"} onClick={() => setSmall(!small)}>{small ? <ChevronUp /> : <ChevronDown />}</Button>
        <Button size="icon-sm" variant="ghost" aria-label="Dismiss" title="Dismiss this alert" onClick={() => hide(cur)}><X /></Button>
      </div>
      {!small && <div className="mt-3 flex gap-2">
        {canCall ? <CallButton entity="lead" id={cur.lead.id} name={cur.lead.name} size="sm" variant="primary" className="flex-1" /> : null}
        <Button size="sm" variant={canCall ? "secondary" : "primary"} className="flex-1" onClick={() => router.push(`/app/leads/${cur.lead.id}`)}>Open lead</Button>
      </div>}
    </div>
    </div>
  );
}

/* ---------- report: who calls fresh leads fast, who doesn't ---------- */

type Person = { user_id: string | null; name: string; leads: number; met: number; missed: number; not_called: number; excused: number; pending: number; avg_seconds: number | null; within_pct: number | null };
type Report = {
  days: number; settings: Settings; team: { id: string; name: string }[];
  totals: { leads: number; met: number; missed: number; not_called: number; excused: number; within_pct: number | null; avg_seconds: number | null };
  people: Person[]; missed: (FirstCall & { lead_id: string; lead_name: string; user_name: string })[];
};

const pctTone = (p: number | null) => p == null ? "text-fg-muted" : p >= 90 ? "text-success" : p >= 70 ? "text-warning" : "text-danger";

/** Per rep: fresh leads, % called within the limit, average time to the first call, and the latest misses. Home and Settings. */
export function FirstCallReport({ compact }: { compact?: boolean }) {
  const [days, setDays] = React.useState("7");
  const q = useQuery({ queryKey: ["first-call-report", days], queryFn: () => api.get<Report>("/api/v1/first-call/report", { days }), refetchInterval: 60_000 });
  const r = q.data; const t = r?.totals;
  const cols = useColumnPrefs("first-call-report", [{ key: "person", label: "Person", locked: true }, { key: "leads", label: "Leads" }, { key: "in_time", label: "In time" }, { key: "missed", label: "Missed" }, { key: "avg", label: "Avg first call" }]);
  const title = <span className="flex items-center gap-2"><Timer className="size-4 text-primary" /> First-call speed</span>;
  const desc = !r ? "How fast fresh leads get their first call" : !r.settings.enabled ? "Switched off in Settings → First-call speed" : `Called within ${dur(r.settings.seconds)} of coming in, last ${r.days} day${r.days === 1 ? "" : "s"}`;
  return (
    <Card className="h-full">
      <CardHeader title={title} description={desc} actions={<Segmented size="sm" value={days} onChange={setDays} options={[{ value: "1", label: "Today" }, { value: "7", label: "7d" }, { value: "30", label: "30d" }]} />} />
      <CardBody className="pt-2">
        {q.isLoading || !r || !t ? <Skeleton className="h-48" /> : !t.leads ? <EmptyState compact icon={<Timer />} title="No fresh leads yet" description="Leads that reach a rep start a clock. Their first-call times show up here." /> : <>
          <div className="grid grid-cols-3 gap-2">
            <Stat label="Called in time" value={t.within_pct == null ? "—" : `${t.within_pct}%`} tone={pctTone(t.within_pct)} sub={`${t.met} of ${t.met + t.missed}`} />
            <Stat label="Avg first call" value={t.avg_seconds == null ? "—" : dur(t.avg_seconds)} sub={`${t.leads} fresh lead${t.leads === 1 ? "" : "s"}`} />
            <Stat label="Never called" value={String(t.not_called)} tone={t.not_called ? "text-danger" : "text-success"} sub={`${t.missed} missed in all`} />
          </div>
          <div className="mt-4 flex justify-end"><ColumnsPicker prefs={cols} /></div>
          <ColumnsScope prefs={cols}><div className="-mx-1 mt-2 overflow-x-auto px-1">
            <table className="w-full min-w-[300px] text-[0.8125rem]">
              <thead><tr className="text-left text-[0.71875rem] text-fg-subtle"><Th col="person" className="pb-2 font-medium">Person</Th><Th col="leads" className="pb-2 text-right font-medium">Leads</Th><Th col="in_time" className="pb-2 text-right font-medium">In time</Th><Th col="missed" className="pb-2 text-right font-medium">Missed</Th><Th col="avg" className="pb-2 text-right font-medium">Avg first call</Th></tr></thead>
              <tbody className="divide-y divide-border">{r.people.map((p) => (
                <tr key={p.user_id ?? p.name}>
                  <Td col="person" className="py-2"><span className="flex items-center gap-2"><Avatar name={p.name} size={24} /><span className="truncate font-medium">{p.name}</span></span></Td>
                  <Td col="leads" className="tabular py-2 text-right text-fg-muted">{p.leads}</Td>
                  <Td col="in_time" className={cn("tabular py-2 text-right font-semibold", pctTone(p.within_pct))}>{p.within_pct == null ? "—" : `${p.within_pct}%`}</Td>
                  <Td col="missed" className="tabular py-2 text-right">{p.missed ? <span className="text-danger">{p.missed}{p.not_called ? ` (${p.not_called} never)` : ""}</span> : <span className="text-fg-subtle">0</span>}</Td>
                  <Td col="avg" className="tabular py-2 text-right text-fg-muted">{p.avg_seconds == null ? "—" : dur(p.avg_seconds)}</Td>
                </tr>))}</tbody>
            </table>
          </div></ColumnsScope>
          {r.missed.length > 0 && <div className="mt-4">
            <p className="mb-1.5 text-xs font-semibold uppercase tracking-wider text-fg-subtle">Latest misses</p>
            <ul className="divide-y divide-border">{r.missed.slice(0, compact ? 4 : 15).map((m) => (
              <li key={`${m.lead_id}${m.due_at}`} className="flex items-center gap-2 py-2 text-[0.8125rem]">
                <PhoneMissed className="size-3.5 shrink-0 text-danger" />
                <Link href={`/app/leads/${m.lead_id}`} className="min-w-0 truncate font-medium hover:text-primary hover:underline">{m.lead_name}</Link>
                <span className="min-w-0 flex-1 truncate text-fg-muted">· {m.user_name}</span>
                <span className={cn("shrink-0 text-xs tabular", m.called_at ? "text-warning" : "text-danger")}>{m.called_at ? `called after ${dur(m.seconds ?? 0)}` : "not called"}</span>
                <time className="shrink-0 text-xs text-fg-subtle" title={formatDate(m.started_at, "datetime")}>{timeAgo(m.started_at)}</time>
              </li>))}</ul>
          </div>}
        </>}
      </CardBody>
    </Card>
  );
}

const Stat = ({ label, value, sub, tone }: { label: string; value: string; sub?: string; tone?: string }) => (
  <div className="rounded-xl border border-border bg-surface-2/40 p-2.5"><p className="text-[0.71875rem] text-fg-muted">{label}</p><p className={cn("tabular mt-0.5 text-xl font-semibold", tone)}>{value}</p>{sub && <p className="text-[0.6875rem] text-fg-subtle">{sub}</p>}</div>
);

/* ---------- Settings → First-call speed ---------- */

type View = { settings: Settings; seconds_options: number[]; can_edit: boolean; sees_team: boolean };
const KEY = ["first-call-settings"];

export function FirstCallSettings() {
  const qc = useQueryClient(); const toast = useToast();
  const q = useQuery({ queryKey: KEY, queryFn: () => api.get<View>("/api/v1/first-call/settings") });
  const v = q.data; const s = v?.settings; const off = !v?.can_edit;
  const save = async (ch: Partial<Settings>) => {
    const prev = qc.getQueryData<View>(KEY);
    if (prev) qc.setQueryData<View>(KEY, { ...prev, settings: { ...prev.settings, ...ch } });
    try { qc.setQueryData(KEY, await api.put<View>("/api/v1/first-call/settings", ch)); qc.invalidateQueries({ queryKey: ["first-call-report"] }); }
    catch (e) { if (prev) qc.setQueryData(KEY, prev); toast.error("Couldn't save", (e as Error).message); }
  };
  const toggle = (k: keyof Settings, label: string) => s && <div className="flex items-center gap-3"><Switch checked={!!s[k]} disabled={off || !s.enabled} onCheckedChange={(x) => save({ [k]: x })} aria-label={label} /><span className="text-sm">{s[k] ? "On" : "Off"}</span></div>;
  return (
    <div className="space-y-6">
      <SettingsSection title="First-call speed" description="When a fresh lead reaches someone, a clock starts. They should call within the time below. Late calls are flagged on the lead and in the list, and their manager is told. These settings apply to the whole team."
        actions={s && <Switch checked={s.enabled} disabled={off} onCheckedChange={(x) => save({ enabled: x })} aria-label="First-call clock on" />}>
        {!s ? <Skeleton className="h-64" /> : <>
          {off && <p className="mb-2 rounded-xl bg-bg-subtle px-3 py-2 text-[0.8125rem] text-fg-muted">Only the owner or an admin can change these.</p>}
          <Divided>
            <FieldRow label="Call within" hint="Counted from when the lead reaches its owner: when it comes in already assigned, or when someone assigns it.">
              <NativeSelect value={String(s.seconds)} disabled={off || !s.enabled} onChange={(e) => save({ seconds: Number(e.target.value) })} aria-label="Call within">
                {[...new Set([...v.seconds_options, s.seconds])].sort((a, b) => a - b).map((n) => <option key={n} value={n}>{n < 120 ? `${n} seconds` : `${n / 60} minutes`}</option>)}</NativeSelect>
            </FieldRow>
            <FieldRow label="Only in office hours" hint="A lead at night, on a weekly off or a holiday starts its clock when the office opens. Hours come from Settings → Attendance.">{toggle("office_hours_only", "Only in office hours")}</FieldRow>
            <FieldRow label="Tell the rep when late" hint="A notification to call right away.">{toggle("alert_rep", "Tell the rep")}</FieldRow>
            <FieldRow label="Tell their manager" hint="Goes to the person they report to, else the owner and admins. A rep on leave is excused, and their manager is asked to hand the lead on.">{toggle("alert_manager", "Tell their manager")}</FieldRow>
            <FieldRow label="Closing-time summary" hint="Managers get the day's misses once, at closing time, by email and in the CRM.">{toggle("daily_summary", "Closing-time summary")}</FieldRow>
          </Divided>
          <p className="mt-3 text-xs text-fg-subtle">Counts as a first call: any call placed or logged on the lead (answered or not), or the client&apos;s call picked up. Leads someone adds for themselves, leads with no phone number and leads older than three days don&apos;t get a clock.</p>
        </>}
      </SettingsSection>
      {v?.sees_team && <FirstCallReport />}
    </div>
  );
}
