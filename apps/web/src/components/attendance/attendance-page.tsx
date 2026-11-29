"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarCheck2, CalendarOff, Check, Coffee, ChevronLeft, ChevronRight, Clock, Download, LogIn, LogOut, MapPin, Palmtree, PencilLine, Plane, TriangleAlert, UserCheck, UserX, Users, X } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import * as React from "react";
import { Avatar, Badge, Button, Card, CardBody, CardHeader, Checkbox, Dialog, DialogContent, DialogFooter, Drawer, EmptyState, ErrorState, Field, Input, NativeSelect, Popover, PopoverContent, PopoverTrigger, Segmented, Skeleton, Tabs, TabsContent, TabsList, TabsTrigger, Textarea, Tooltip, cn, formatDate, useToast, ColumnsPicker, ColumnsScope, Td, Th, useColumnPrefs } from "@crm/ui";
import { PageContainer, PageHeader } from "@/components/shell/page";
import { api } from "@/lib/api";
import { useAccess } from "@/lib/queries";
import { LocationsView } from "./locations";
import { TrackingNote } from "./location-tracker";
import { CELL, CheckDialog, DOT, MODE_LABEL, STATUS, hoursLabel, mapLink, useLiveHours, useToday, useTz, type Day, type DayStatus, type Today } from "./attendance";

type Summary = { present: number; late: number; half_days: number; absent: number; leave: number; offs: number; missed_check_out: number; hours: number; avg_hours: number | null };
type Balance = { kind: string; label: string; allowed: number | null; used: number; pending: number; left: number | null };
type Month = { days: Day[]; summary: Summary; from: string; to: string; user: { id: string; name: string }; balances: Balance[] };
type Person = Day & { user_id: string; name: string; avatar_url: string | null; role: string };
type TeamDay = { date: string; holiday: string | null; working_day: boolean; counts: Record<"in" | "late" | "not_in" | "absent" | "leave" | "off" | "checked_out", number>; people: Person[] };
type RegDay = Pick<Day, "date" | "status" | "code" | "late" | "hours" | "check_in_at" | "check_out_at" | "missed_check_out" | "corrected" | "site_visits"> & { leave: string | null };
type Register = { from: string; to: string; working_days: number; dates: { date: string; working: boolean; holiday: string | null; weekly_off: boolean }[]; people: { user_id: string; name: string; avatar_url: string | null; role: string; summary: Summary; days: RegDay[] }[] };
type Leave = { id: string; user_id: string; user_name: string; kind: string; label: string; start_date: string; end_date: string; half_day: boolean; days: number; reason: string | null;
  status: "pending" | "approved" | "rejected" | "cancelled"; decided_by: string | null; decided_at: string | null; decision_note: string | null; created_at: string; can_decide: boolean; mine: boolean };
type LeaveMeta = { pending_for_me: number; balances: Balance[] };

const LEAVE_TONE: Record<Leave["status"], "warning" | "success" | "danger" | "neutral"> = { pending: "warning", approved: "success", rejected: "danger", cancelled: "neutral" };
const LEAVE_WORD: Record<Leave["status"], string> = { pending: "Waiting", approved: "Approved", rejected: "Turned down", cancelled: "Cancelled" };
const WEEK = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/* ---------- dates (kept as YYYY-MM-DD strings so the browser's time zone never shifts a day) ---------- */
const parse = (s: string) => { const [y, m, d] = s.split("-").map(Number); return new Date(y, m - 1, d); };
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const addDays = (s: string, n: number) => { const d = parse(s); d.setDate(d.getDate() + n); return iso(d); };
const monthOf = (s: string) => s.slice(0, 7);
const addMonths = (m: string, n: number) => { const [y, mo] = m.split("-").map(Number); const d = new Date(y, mo - 1 + n, 1); return iso(d).slice(0, 7); };
const monthLabel = (m: string) => parse(`${m}-01`).toLocaleDateString("en-IN", { month: "long", year: "numeric" });
const dayTitle = (s: string) => parse(s).toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long" });
const range = (a: string, b: string, half?: boolean) => a === b ? `${parse(a).toLocaleDateString("en-IN", { day: "numeric", month: "short" })}${half ? " (half day)" : ""}`
  : `${parse(a).toLocaleDateString("en-IN", { day: "numeric", month: "short" })} – ${parse(b).toLocaleDateString("en-IN", { day: "numeric", month: "short" })}`;
const days = (n: number) => `${n % 1 ? n.toFixed(1) : n} day${n === 1 ? "" : "s"}`;

function MonthNav({ month, onChange, max }: { month: string; onChange: (m: string) => void; max?: string }) {
  return (
    <div className="flex items-center gap-1">
      <Button variant="ghost" size="icon-sm" aria-label="Previous month" onClick={() => onChange(addMonths(month, -1))}><ChevronLeft /></Button>
      <span className="min-w-32 text-center text-sm font-medium tabular">{monthLabel(month)}</span>
      <Button variant="ghost" size="icon-sm" aria-label="Next month" disabled={!!max && month >= max} onClick={() => onChange(addMonths(month, 1))}><ChevronRight /></Button>
    </div>
  );
}

/* ---------- my day ---------- */
function TodayCard({ t }: { t: Today }) {
  const tz = t.timezone;
  const [open, setOpen] = React.useState(false);
  const d = t.today; const hours = useLiveHours(d); const inNow = !!d.check_in_at && !d.check_out_at; const s = STATUS[d.status];
  const done = !!d.check_out_at; const fixed = d.status === "leave" || d.status === "half_leave" || (d.corrected && ["absent", "off", "leave"].includes(d.status));
  return (
    <Card className="relative overflow-hidden">
      <div aria-hidden className={cn("pointer-events-none absolute -right-20 -top-24 size-72 rounded-full opacity-60 blur-3xl", inNow ? "bg-success-soft" : "bg-primary-soft")} />
      <CardBody className="relative flex flex-col gap-5 sm:flex-row sm:items-center sm:justify-between">
        <div className="min-w-0">
          <p className="text-[0.8125rem] text-fg-muted">{dayTitle(d.date)} · office {t.start_time} – {t.end_time}</p>
          <div className="mt-1 flex flex-wrap items-baseline gap-x-3 gap-y-1">
            <p className="text-3xl font-semibold tracking-tight tabular sm:text-4xl">{d.check_in_at ? hoursLabel(hours) : s.label || "—"}</p>
            {d.check_in_at && <Badge tone={s.tone} dot>{inNow ? (d.late ? "In · late" : "In") : s.label}</Badge>}
          </div>
          <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[0.8125rem] text-fg-muted">
            {d.check_in_at && <span className="inline-flex items-center gap-1.5"><LogIn className="size-3.5" />In {formatDate(d.check_in_at, "time", tz)}</span>}
            {d.check_out_at && <span className="inline-flex items-center gap-1.5"><LogOut className="size-3.5" />Out {formatDate(d.check_out_at, "time", tz)}</span>}
            {d.mode && <span>{MODE_LABEL[d.mode]}</span>}
            {d.check_in_loc && <a href={mapLink(d.check_in_loc)} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 hover:text-primary hover:underline"><MapPin className="size-3.5" />Location saved</a>}
            {d.site_visits > 0 && <span>{d.site_visits} site visit{d.site_visits === 1 ? "" : "s"} today</span>}
            {d.leave && <span>{d.leave.label}</span>}
            {d.holiday && <span>{d.holiday}</span>}
            {d.weekly_off && <span className="inline-flex items-center gap-1.5"><Coffee className="size-3.5" />Weekly off</span>}
          </div>
          {d.note && <p className="mt-2 max-w-lg text-[0.8125rem] text-fg-subtle">“{d.note}”</p>}
        </div>
        {!fixed && <Button size="lg" variant={inNow ? "secondary" : "primary"} onClick={() => setOpen(true)} className="shrink-0">
          {inNow ? <><LogOut /> Check out</> : <><LogIn /> {done ? "Check in again" : "Check in"}</>}</Button>}
      </CardBody>
      <CheckDialog open={open} onOpenChange={setOpen} today={t} />
    </Card>
  );
}

function Tiles({ s }: { s: Summary }) {
  const tiles = [
    { label: "Days present", value: s.present % 1 ? s.present.toFixed(1) : s.present, icon: <UserCheck />, tone: "text-success" },
    { label: "Late", value: s.late, icon: <Clock />, tone: "text-warning" },
    { label: "Absent", value: s.absent, icon: <UserX />, tone: "text-danger" },
    { label: "On leave", value: s.leave, icon: <Palmtree />, tone: "text-info" },
    { label: "Average day", value: hoursLabel(s.avg_hours), icon: <CalendarCheck2 />, tone: "text-primary" },
  ];
  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
      {tiles.map((x) => <Card key={x.label} className="px-4 py-3"><p className={cn("flex items-center gap-1.5 text-xs font-medium text-fg-muted [&_svg]:size-3.5", x.tone)}>{x.icon}<span className="text-fg-muted">{x.label}</span></p><p className="mt-1 text-2xl font-semibold tabular">{x.value}</p></Card>)}
    </div>
  );
}

function DayDetail({ d }: { d: Day }) {
  const s = STATUS[d.status]; const tz = useTz();
  return (
    <div className="space-y-2 text-[0.8125rem]">
      <div className="flex items-center justify-between gap-3"><p className="font-medium">{dayTitle(d.date)}</p>{d.weekly_off ? <Badge tone="neutral"><Coffee className="size-3" /> Weekly off</Badge> : s.label && <Badge tone={s.tone}>{s.label}</Badge>}</div>
      {d.weekly_off && d.status !== "off" && s.label && <p className="text-fg-muted">Marked {s.label.toLowerCase()} on this day</p>}
      {d.check_in_at && <p className="text-fg-muted">In {formatDate(d.check_in_at, "time", tz)}{d.check_out_at ? ` · out ${formatDate(d.check_out_at, "time", tz)}` : ""} · {hoursLabel(d.hours)}{d.late ? " · late" : ""}</p>}
      {d.missed_check_out && <p className="flex items-center gap-1.5 text-warning"><TriangleAlert className="size-3.5" />Didn't check out</p>}
      {d.mode && <p className="text-fg-muted">{MODE_LABEL[d.mode]}</p>}
      {(d.check_in_loc || d.check_out_loc) && <p className="flex gap-3">{d.check_in_loc && <a className="inline-flex items-center gap-1 text-primary hover:underline" href={mapLink(d.check_in_loc)} target="_blank" rel="noreferrer"><MapPin className="size-3.5" />Check-in spot</a>}
        {d.check_out_loc && <a className="inline-flex items-center gap-1 text-primary hover:underline" href={mapLink(d.check_out_loc)} target="_blank" rel="noreferrer"><MapPin className="size-3.5" />Check-out spot</a>}</p>}
      {d.site_visits > 0 && <p className="text-fg-muted">{d.site_visits} site visit{d.site_visits === 1 ? "" : "s"}</p>}
      {d.leave && <p className="text-fg-muted">{d.leave.label}</p>}
      {d.holiday && <p className="text-fg-muted">{d.holiday}</p>}
      {d.note && <p className="text-fg-subtle">“{d.note}”</p>}
      {d.edits.length > 0 && <div className="border-t border-border pt-2 text-xs text-fg-subtle">{d.edits.map((e, i) => <p key={i}>Changed by {e.by ?? "a manager"} on {formatDate(e.at, "datetime")}: {e.reason}</p>)}</div>}
    </div>
  );
}

function Calendar({ m, onEdit }: { m: Month; onEdit?: (d: Day) => void }) {
  const first = parse(m.from); const lead = (first.getDay() + 6) % 7; const today = iso(new Date());
  return (
    <div>
      <div className="grid grid-cols-7 gap-1.5 text-center text-[0.6875rem] font-medium uppercase tracking-wider text-fg-subtle">{WEEK.map((w) => <span key={w} className="py-1">{w}</span>)}</div>
      <div className="mt-1 grid grid-cols-7 gap-1.5">
        {Array.from({ length: lead }).map((_, i) => <span key={`x${i}`} />)}
        {m.days.map((d) => {
          const s = STATUS[d.status]; const blank = d.status === "upcoming" || d.status === "before_join";
          if (d.weekly_off) return (
            // a weekly off always looks the same, so the eye skips it: no colour, no hours, no dots
            <Popover key={d.date}>
              <PopoverTrigger asChild>
                <button aria-label={`${dayTitle(d.date)}: Weekly off`} className={cn("wo-day relative flex aspect-square min-h-11 flex-col items-center justify-center rounded-xl text-sm font-medium sm:aspect-[4/3]", d.date === today && "ring-2 ring-primary ring-offset-2 ring-offset-[var(--bg)]")}>
                  <span className="tabular">{parse(d.date).getDate()}</span>
                  <span className="hidden items-center gap-1 text-[0.625rem] font-normal sm:flex"><Coffee className="size-2.5" />Weekly off</span>
                </button>
              </PopoverTrigger>
              <PopoverContent className="w-72 p-3.5"><DayDetail d={d} /></PopoverContent>
            </Popover>
          );
          return (
            <Popover key={d.date}>
              <PopoverTrigger asChild>
                <button aria-label={`${dayTitle(d.date)}: ${s.label || "no record"}`} className={cn("relative flex aspect-square min-h-11 flex-col items-center justify-center rounded-xl text-sm font-medium transition-[transform,box-shadow] hover:scale-[1.04] hover:shadow-sm sm:aspect-[4/3]",
                  blank ? "border border-dashed border-border text-fg-subtle" : CELL[s.tone], d.date === today && "ring-2 ring-primary ring-offset-2 ring-offset-[var(--bg)]")}>
                  <span className="tabular">{parse(d.date).getDate()}</span>
                  {!blank && <span className="hidden text-[0.625rem] font-normal opacity-80 sm:block">{d.check_in_at ? hoursLabel(d.hours) : s.label}</span>}
                  {(d.missed_check_out || d.corrected) && <span className={cn("absolute right-1.5 top-1.5 size-1.5 rounded-full", d.missed_check_out ? "bg-warning" : "bg-fg-subtle")} aria-hidden />}
                </button>
              </PopoverTrigger>
              <PopoverContent className="w-72 p-3.5">
                <DayDetail d={d} />
                {onEdit && d.date <= today && <Button size="sm" variant="secondary" className="mt-3 w-full" onClick={() => onEdit(d)}><PencilLine /> Change this day</Button>}
              </PopoverContent>
            </Popover>
          );
        })}
      </div>
      <div className="mt-4 flex flex-wrap gap-x-4 gap-y-1.5 text-xs text-fg-muted">
        {(["present", "late", "half_day", "absent", "leave"] as DayStatus[]).map((k) => <span key={k} className="inline-flex items-center gap-1.5"><span className={cn("size-2 rounded-full", DOT[STATUS[k].tone])} />{STATUS[k].label}</span>)}
        <span className="inline-flex items-center gap-1.5"><span className="wo-day size-3 rounded-[3px] border border-border" />Weekly off</span>
        <span className="inline-flex items-center gap-1.5"><span className="size-1.5 rounded-full bg-warning" />Didn't check out</span>
      </div>
    </div>
  );
}

function MonthCard({ userId, onEdit, title = "This month" }: { userId?: string; onEdit?: (d: Day) => void; title?: string }) {
  const [month, setMonth] = React.useState(() => iso(new Date()).slice(0, 7));
  const q = useQuery({ queryKey: ["attendance", "month", userId ?? "me", month], queryFn: () => api.get<Month>("/api/v1/attendance/month", { month, user_id: userId }) });
  return (
    <div className="space-y-4">
      {q.data ? <Tiles s={q.data.summary} /> : <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">{Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-[74px] rounded-2xl" />)}</div>}
      <Card>
        <CardHeader title={title} description={q.data?.summary.missed_check_out ? `${q.data.summary.missed_check_out} day(s) without a check-out.` : "Tap a day to see its times and where it was checked in."}
          actions={<MonthNav month={month} onChange={setMonth} max={iso(new Date()).slice(0, 7)} />} />
        <CardBody>{q.isError ? <ErrorState compact onRetry={() => q.refetch()} /> : q.data ? <Calendar m={q.data} onEdit={onEdit} /> : <Skeleton className="h-80" />}</CardBody>
      </Card>
    </div>
  );
}

/* ---------- leave ---------- */
function LeaveDialog({ open, onOpenChange, balances }: { open: boolean; onOpenChange: (o: boolean) => void; balances: Balance[] }) {
  const qc = useQueryClient(); const toast = useToast();
  const tomorrow = addDays(iso(new Date()), 1);
  const [f, setF] = React.useState({ kind: "casual", start_date: tomorrow, end_date: tomorrow, half_day: false, reason: "" });
  const [busy, setBusy] = React.useState(false);
  React.useEffect(() => { if (open) setF({ kind: balances.find((b) => b.kind === "casual") ? "casual" : balances[0]?.kind ?? "unpaid", start_date: tomorrow, end_date: tomorrow, half_day: false, reason: "" }); }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const b = balances.find((x) => x.kind === f.kind); const one = f.start_date === f.end_date;
  const submit = async () => {
    setBusy(true);
    try {
      await api.post<Leave>("/api/v1/attendance/leave", { ...f, half_day: one && f.half_day, reason: f.reason || undefined });
      qc.invalidateQueries({ queryKey: ["attendance"] });
      toast.success("Leave requested", "Your manager has been told. You'll get a notification when they decide.");
      onOpenChange(false);
    } catch (e) { toast.error("Couldn't send the request", (e as Error).message); }
    finally { setBusy(false); }
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title="Apply for leave" description="Weekly offs and holidays inside these dates aren't counted.">
        <div className="space-y-4">
          <Field label="Type of leave" hint={b ? b.allowed == null ? "No limit, but it isn't paid." : `${b.left! - b.pending} of ${b.allowed} left this year${b.pending ? ` (${days(b.pending)} waiting for approval)` : ""}.` : undefined}>
            <NativeSelect value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })} aria-label="Type of leave">{balances.map((x) => <option key={x.kind} value={x.kind}>{x.label}</option>)}</NativeSelect>
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="From"><Input type="date" value={f.start_date} onChange={(e) => setF({ ...f, start_date: e.target.value, end_date: e.target.value > f.end_date ? e.target.value : f.end_date })} /></Field>
            <Field label="To"><Input type="date" value={f.end_date} min={f.start_date} onChange={(e) => setF({ ...f, end_date: e.target.value })} /></Field>
          </div>
          {one && <label className="flex items-center gap-2.5 text-sm"><Checkbox checked={f.half_day} onCheckedChange={(x) => setF({ ...f, half_day: !!x })} />Half day only</label>}
          <Field label="Reason" hint="Optional, but it helps your manager say yes."><Textarea rows={3} maxLength={500} value={f.reason} onChange={(e) => setF({ ...f, reason: e.target.value })} /></Field>
        </div>
        <DialogFooter><Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button><Button onClick={submit} loading={busy} disabled={!f.start_date || !f.end_date}><Plane /> Send request</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function Balances({ list }: { list: Balance[] }) {
  return (
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-1">
      {list.map((b) => {
        const pct = b.allowed ? Math.min(100, (b.used / b.allowed) * 100) : 0;
        return (
          <div key={b.kind} className="rounded-xl border border-border px-3.5 py-3">
            <div className="flex items-baseline justify-between gap-2"><p className="text-sm font-medium">{b.label}</p><p className="text-sm tabular">{b.allowed == null ? <span className="text-fg-muted">{days(b.used)} used</span> : <><span className="font-semibold">{b.left}</span><span className="text-fg-muted"> / {b.allowed} left</span></>}</p></div>
            {b.allowed != null && <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-bg-subtle"><div className="h-full rounded-full bg-primary transition-[width]" style={{ width: `${pct}%` }} /></div>}
            {b.pending > 0 && <p className="mt-1.5 text-xs text-warning">{days(b.pending)} waiting for approval</p>}
          </div>
        );
      })}
    </div>
  );
}

function LeaveRow({ l, onChange, showName }: { l: Leave; onChange: () => void; showName?: boolean }) {
  const toast = useToast(); const [note, setNote] = React.useState(""); const [busy, setBusy] = React.useState<string | null>(null);
  const today = iso(new Date());
  const act = async (what: "approve" | "reject" | "cancel") => {
    setBusy(what);
    try {
      if (what === "cancel") await api.post(`/api/v1/attendance/leave/${l.id}/cancel`);
      else await api.post(`/api/v1/attendance/leave/${l.id}/decide`, { approve: what === "approve", note: note || undefined });
      toast.success(what === "approve" ? "Leave approved" : what === "reject" ? "Leave turned down" : "Leave cancelled");
      onChange();
    } catch (e) { toast.error("Couldn't do that", (e as Error).message); }
    finally { setBusy(null); }
  };
  return (
    <li className="flex flex-col gap-3 py-3.5 sm:flex-row sm:items-start">
      {showName && <Avatar name={l.user_name} size={34} />}
      <div className="min-w-0 flex-1">
        <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">{showName && <span className="font-medium">{l.user_name}</span>}<span className={cn(!showName && "font-medium")}>{l.label}</span>
          <span className="text-fg-muted">· {range(l.start_date, l.end_date, l.half_day)} · {days(l.days)}</span><Badge tone={LEAVE_TONE[l.status]}>{LEAVE_WORD[l.status]}</Badge></p>
        {l.reason && <p className="mt-0.5 text-[0.8125rem] text-fg-muted">“{l.reason}”</p>}
        {l.decided_by && <p className="mt-0.5 text-xs text-fg-subtle">{LEAVE_WORD[l.status]} by {l.decided_by} on {formatDate(l.decided_at)}{l.decision_note ? `: ${l.decision_note}` : ""}</p>}
        {l.can_decide && <Input className="mt-2 h-8 max-w-sm text-[0.8125rem]" placeholder="Note for them (optional)" value={note} maxLength={300} onChange={(e) => setNote(e.target.value)} aria-label="Note" />}
      </div>
      <div className="flex shrink-0 gap-2">
        {l.can_decide && <><Button size="sm" variant="secondary" loading={busy === "reject"} onClick={() => act("reject")}><X /> Turn down</Button><Button size="sm" loading={busy === "approve"} onClick={() => act("approve")}><Check /> Approve</Button></>}
        {l.mine && (l.status === "pending" || (l.status === "approved" && l.start_date > today)) && <Button size="sm" variant="ghost" loading={busy === "cancel"} onClick={() => act("cancel")}>Cancel</Button>}
      </div>
    </li>
  );
}

function MyLeave({ onApply }: { onApply: () => void }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["attendance", "leave", "mine"], queryFn: () => api.page<Leave>("/api/v1/attendance/leave", { scope: "mine" }) });
  const meta = q.data?.meta as unknown as LeaveMeta | undefined;
  return (
    <Card>
      <CardHeader title="My leave" description={`What's left for ${new Date().getFullYear()}, and your requests.`} actions={<Button size="sm" onClick={onApply}><Plane /> Apply for leave</Button>} />
      <CardBody className="space-y-5">
        {!q.data ? <Skeleton className="h-40" /> : <>
          <Balances list={meta?.balances ?? []} />
          {q.data.data.length ? <ul className="divide-y divide-border border-t border-border">{q.data.data.map((l) => <LeaveRow key={l.id} l={l} onChange={() => qc.invalidateQueries({ queryKey: ["attendance"] })} />)}</ul>
            : <p className="border-t border-border pt-4 text-[0.8125rem] text-fg-muted">No leave requested yet.</p>}
        </>}
      </CardBody>
    </Card>
  );
}

function LeaveApprovals() {
  const qc = useQueryClient(); const [status, setStatus] = React.useState<"pending" | "">("pending");
  const q = useQuery({ queryKey: ["attendance", "leave", "team", status], queryFn: () => api.page<Leave>("/api/v1/attendance/leave", { scope: "team", status }) });
  return (
    <Card>
      <CardHeader title="Leave requests" description="From the people who report to you. They get a notification when you decide." actions={<Segmented size="sm" value={status} onChange={setStatus} options={[{ value: "pending", label: "Waiting" }, { value: "", label: "All" }]} />} />
      <CardBody>
        {!q.data ? <Skeleton className="h-48" /> : !q.data.data.length
          ? <EmptyState compact icon={<Palmtree />} title={status ? "Nothing waiting" : "No leave requests yet"} description={status ? "You're all caught up." : "Requests from your team show up here."} />
          : <ul className="divide-y divide-border">{q.data.data.map((l) => <LeaveRow key={l.id} l={l} showName onChange={() => qc.invalidateQueries({ queryKey: ["attendance"] })} />)}</ul>}
      </CardBody>
    </Card>
  );
}

/* ---------- managers: fix a day ---------- */
const OVERRIDE = [["", "Work it out from check-in"], ["present", "Present"], ["half_day", "Half day"], ["absent", "Absent"], ["leave", "On leave"], ["off", "Day off"]] as const;
const toTime = (s: string | null, tz?: string) => s ? new Date(s).toLocaleTimeString("en-GB", { timeZone: tz, hour: "2-digit", minute: "2-digit", hourCycle: "h23" }) : "";

function CorrectDialog({ target, onClose }: { target: { userId: string; name: string; day: Day } | null; onClose: () => void }) {
  const qc = useQueryClient(); const toast = useToast(); const tz = useTz();
  const [f, setF] = React.useState({ status: "", in: "", out: "", reason: "" }); const [busy, setBusy] = React.useState(false);
  React.useEffect(() => { if (target) { const d = target.day; setF({ status: d.corrected && ["present", "half_day", "absent", "leave", "off"].includes(d.status) ? d.status : "", in: toTime(d.check_in_at, tz), out: toTime(d.check_out_at, tz), reason: "" }); } }, [target]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!target) return null;
  const at = (t: string) => t ? `${target.day.date}T${t}:00` : null; // the server reads it in the workspace's time zone
  const save = async () => {
    setBusy(true);
    try {
      await api.put(`/api/v1/attendance/days/${target.userId}/${target.day.date}`, { status: f.status || null, check_in_at: at(f.in), check_out_at: at(f.out), reason: f.reason });
      qc.invalidateQueries({ queryKey: ["attendance"] }); qc.invalidateQueries({ queryKey: ["attendance-today"] });
      toast.success("Attendance updated", `${target.name}, ${dayTitle(target.day.date)}`); onClose();
    } catch (e) { toast.error("Couldn't save", (e as Error).message); }
    finally { setBusy(false); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent size="sm" title={`Change ${target.name}'s day`} description={`${dayTitle(target.day.date)}. The change and your reason are kept with the day.`}>
        <div className="space-y-4">
          <Field label="Mark as"><NativeSelect value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })} aria-label="Mark as">{OVERRIDE.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</NativeSelect></Field>
          <div className="grid grid-cols-2 gap-3"><Field label="Checked in"><Input type="time" value={f.in} onChange={(e) => setF({ ...f, in: e.target.value })} /></Field><Field label="Checked out"><Input type="time" value={f.out} onChange={(e) => setF({ ...f, out: e.target.value })} /></Field></div>
          <Field label="Reason" required><Input value={f.reason} maxLength={300} placeholder="e.g. Forgot to check out after the site visit" onChange={(e) => setF({ ...f, reason: e.target.value })} /></Field>
        </div>
        <DialogFooter><Button variant="secondary" onClick={onClose}>Cancel</Button><Button onClick={save} loading={busy} disabled={f.reason.trim().length < 2}>Save</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/* ---------- managers: today's board ---------- */
function Count({ label, n, tone, icon }: { label: string; n: number; tone: string; icon: React.ReactNode }) {
  return <Card className="flex items-center gap-3 px-4 py-3"><span className={cn("grid size-9 place-items-center rounded-full [&_svg]:size-4", tone)}>{icon}</span><div><p className="text-xl font-semibold tabular leading-tight">{n}</p><p className="text-xs text-fg-muted">{label}</p></div></Card>;
}

function TeamToday({ onOpenPerson, onEdit, canEdit }: { onOpenPerson: (p: { id: string; name: string }) => void; onEdit: (t: { userId: string; name: string; day: Day }) => void; canEdit: (userId: string) => boolean }) {
  const today = iso(new Date()); const [date, setDate] = React.useState(today); const tz = useTz();
  const q = useQuery({ queryKey: ["attendance", "team", date], queryFn: () => api.get<TeamDay>("/api/v1/attendance/team", { date }), refetchInterval: date === today ? 60_000 : false });
  const c = q.data?.counts;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-1">
          <Button variant="ghost" size="icon-sm" aria-label="Previous day" onClick={() => setDate(addDays(date, -1))}><ChevronLeft /></Button>
          <span className="min-w-44 text-center text-sm font-medium">{date === today ? "Today, " : ""}{parse(date).toLocaleDateString("en-IN", { weekday: date === today ? undefined : "short", day: "numeric", month: "long" })}</span>
          <Button variant="ghost" size="icon-sm" aria-label="Next day" disabled={date >= today} onClick={() => setDate(addDays(date, 1))}><ChevronRight /></Button>
        </div>
        {q.data && !q.data.working_day && <Badge tone="neutral">{q.data.holiday ?? "Weekly off"}</Badge>}
      </div>
      {c ? <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Count label="In" n={c.in} tone="bg-success-soft text-success" icon={<UserCheck />} />
        <Count label="Came in late" n={c.late} tone="bg-warning-soft text-warning" icon={<Clock />} />
        <Count label={date === today ? "Not in yet" : "Absent"} n={date === today ? c.not_in : c.absent} tone="bg-danger-soft text-danger" icon={<UserX />} />
        <Count label="On leave / off" n={c.leave + c.off} tone="bg-info-soft text-info" icon={<CalendarOff />} />
      </div> : <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-[66px] rounded-2xl" />)}</div>}
      <Card>
        {q.isError ? <ErrorState compact onRetry={() => q.refetch()} /> : !q.data ? <CardBody><Skeleton className="h-72" /></CardBody> : !q.data.people.length ? <EmptyState compact icon={<Users />} title="Nobody here yet" description="People who report to you show up here." /> : (
          <ul className="divide-y divide-border">
            {q.data.people.map((p) => {
              const s = STATUS[p.status];
              return (
                <li key={p.user_id} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-5 py-3.5">
                  <button className="flex min-w-0 flex-1 items-center gap-3 text-left" onClick={() => onOpenPerson({ id: p.user_id, name: p.name })}>
                    <Avatar name={p.name} src={p.avatar_url} size={36} />
                    <span className="min-w-0"><span className="block truncate text-sm font-medium hover:text-primary">{p.name}</span><span className="block truncate text-xs text-fg-muted">{p.role}{p.mode ? ` · ${MODE_LABEL[p.mode]}` : ""}{p.leave ? ` · ${p.leave.label}` : ""}</span></span>
                  </button>
                  <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[0.8125rem] text-fg-muted">
                    {p.check_in_at && <span className="tabular">{formatDate(p.check_in_at, "time", tz)} – {p.check_out_at ? formatDate(p.check_out_at, "time", tz) : <span className="text-success">now</span>}</span>}
                    {p.check_in_at && <span className="tabular">{hoursLabel(p.hours)}</span>}
                    {p.portal_opened_at && <Tooltip content="When they pressed Open 99acres on the 99acres time screen"><span className="tabular">99acres {formatDate(p.portal_opened_at, "time", tz)}</span></Tooltip>}
                    {p.site_visits > 0 && <Tooltip content="Site visits on their calendar"><span>{p.site_visits} visit{p.site_visits === 1 ? "" : "s"}</span></Tooltip>}
                    {p.check_in_loc && <a href={mapLink(p.check_in_loc)} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 hover:text-primary hover:underline" aria-label={`Where ${p.name} checked in`}><MapPin className="size-3.5" />Map</a>}
                    {p.missed_check_out && <Badge tone="warning">No check-out</Badge>}
                    <Badge tone={s.tone} dot>{p.late && p.status !== "late" ? `${s.label} · late` : s.label}</Badge>
                  </div>
                  {canEdit(p.user_id) ? <Tooltip content="Change this day"><Button variant="ghost" size="icon-sm" aria-label={`Change ${p.name}'s day`} onClick={() => onEdit({ userId: p.user_id, name: p.name, day: p })}><PencilLine /></Button></Tooltip> : <span className="size-8" />}
                </li>
              );
            })}
          </ul>
        )}
      </Card>
    </div>
  );
}

/* ---------- managers: monthly register ---------- */
function RegisterView({ onOpenPerson }: { onOpenPerson: (p: { id: string; name: string }) => void }) {
  const toast = useToast(); const [month, setMonth] = React.useState(() => iso(new Date()).slice(0, 7)); const [busy, setBusy] = React.useState(false); const tz = useTz();
  const cols = useColumnPrefs("attendance-register", [{ key: "person", label: "Person", locked: true }, { key: "days", label: "Daily marks" }, { key: "present", label: "Present" }, { key: "late", label: "Late" }, { key: "absent", label: "Absent" }, { key: "leave", label: "Leave" }, { key: "hours", label: "Hours" }]);
  const q = useQuery({ queryKey: ["attendance", "register", month], queryFn: () => api.get<Register>("/api/v1/attendance/register", { month }) });
  const download = async () => {
    setBusy(true);
    try {
      const r = await api.raw("GET", `/api/v1/attendance/register?month=${month}&format=csv`);
      if (!r.ok) throw new Error("The download didn't work. Try again.");
      const url = URL.createObjectURL(await r.blob()); const a = document.createElement("a"); a.href = url; a.download = `attendance-${month}.csv`; a.click(); URL.revokeObjectURL(url);
    } catch (e) { toast.error("Couldn't download", (e as Error).message); }
    finally { setBusy(false); }
  };
  const today = iso(new Date());
  return (
    <Card>
      <CardHeader title="Monthly register" description={q.data ? `${q.data.working_days} working days. P present · L late · H half day · A absent · LV leave · WO weekly off · HO holiday.` : undefined}
        actions={<div className="flex flex-wrap items-center gap-2"><MonthNav month={month} onChange={setMonth} max={monthOf(today)} /><Button size="sm" variant="secondary" loading={busy} onClick={download}><Download /> CSV for payroll</Button></div>} />
      {q.isError ? <ErrorState compact onRetry={() => q.refetch()} /> : !q.data ? <CardBody><Skeleton className="h-72" /></CardBody> : (
        <ColumnsScope prefs={cols}><div className="flex justify-end px-4 pb-2"><ColumnsPicker prefs={cols} /></div>
        <div className="overflow-x-auto pb-2">
          <table className="w-full border-separate border-spacing-0 text-xs">
            <thead><tr>
              <Th col="person" className="sticky left-0 z-[1] min-w-44 bg-[var(--surface)] px-4 py-2 text-left font-medium text-fg-muted">Person</Th>
              {q.data.dates.map((d) => <Th col="days" key={d.date} title={d.holiday ?? (d.weekly_off ? "Weekly off" : undefined)} className={cn("min-w-8 px-0.5 py-2 text-center font-medium tabular", d.working ? "text-fg-muted" : "text-fg-subtle", d.weekly_off && "opacity-70", d.date === today && "text-primary")}>
                <span className="block text-[0.625rem] font-normal">{WEEK[(parse(d.date).getDay() + 6) % 7][0]}</span>{parse(d.date).getDate()}</Th>)}
              {["Present", "Late", "Absent", "Leave", "Hours"].map((h) => <Th col={h.toLowerCase()} key={h} className="px-2.5 py-2 text-right font-medium text-fg-muted">{h}</Th>)}
            </tr></thead>
            <tbody>{q.data.people.map((p) => (
              <tr key={p.user_id} className="group">
                <Td col="person" className="sticky left-0 z-[1] border-t border-border bg-[var(--surface)] px-4 py-2"><button className="flex items-center gap-2 text-left hover:text-primary" onClick={() => onOpenPerson({ id: p.user_id, name: p.name })}><Avatar name={p.name} src={p.avatar_url} size={24} /><span className="truncate text-[0.8125rem] font-medium">{p.name}</span></button></Td>
                {p.days.map((d, i) => {
                  const s = STATUS[d.status];
                  if (q.data.dates[i]?.weekly_off) {
                    const tip = [dayTitle(d.date), "Weekly off", d.status !== "off" && s.label ? `marked ${s.label.toLowerCase()}` : null, d.leave].filter(Boolean).join(" · ");
                    return <Td col="days" key={d.date} className="border-t border-border p-0.5 text-center" title={tip}><span className="wo-day grid h-7 place-items-center rounded-md text-[0.65625rem] font-semibold">WO</span></Td>;
                  } const blank = !d.code || d.status === "not_in";
                  const tip = [dayTitle(d.date), s.label, d.leave, d.check_in_at && `${formatDate(d.check_in_at, "time", tz)}–${d.check_out_at ? formatDate(d.check_out_at, "time", tz) : "?"} (${hoursLabel(d.hours)})`, d.site_visits ? `${d.site_visits} site visit(s)` : null, d.corrected ? "changed by a manager" : null].filter(Boolean).join(" · ");
                  return <Td col="days" key={d.date} className="border-t border-border p-0.5 text-center" title={tip}><span className={cn("relative grid h-7 place-items-center rounded-md text-[0.65625rem] font-semibold", blank ? "text-fg-subtle" : CELL[s.tone])}>{d.code}{d.missed_check_out && <span className="absolute right-0.5 top-0.5 size-1 rounded-full bg-warning" />}</span></Td>;
                })}
                <Td col="present" className="border-t border-border px-2.5 text-right font-semibold tabular">{p.summary.present % 1 ? p.summary.present.toFixed(1) : p.summary.present}</Td>
                <Td col="late" className="border-t border-border px-2.5 text-right tabular text-warning">{p.summary.late || "–"}</Td>
                <Td col="absent" className="border-t border-border px-2.5 text-right tabular text-danger">{p.summary.absent || "–"}</Td>
                <Td col="leave" className="border-t border-border px-2.5 text-right tabular text-info">{p.summary.leave || "–"}</Td>
                <Td col="hours" className="border-t border-border px-2.5 text-right tabular">{p.summary.hours}</Td>
              </tr>))}</tbody>
          </table>
        </div></ColumnsScope>
      )}
    </Card>
  );
}

/* ---------- page ---------- */
type TabKey = "me" | "team" | "register" | "leave" | "locations";

export function AttendancePage() {
  const t = useToday(); const router = useRouter(); const path = usePathname(); const params = useSearchParams();
  const [person, setPerson] = React.useState<{ id: string; name: string } | null>(null);
  const [edit, setEdit] = React.useState<{ userId: string; name: string; day: Day } | null>(null);
  const [apply, setApply] = React.useState(false);
  const team = !!t.data?.can_view_team;
  const { me: who } = useAccess();
  // the owner and admins can fix anyone's day; a manager can fix their people's, but not their own
  const boss = (who?.permissions ?? []).includes("*") || ["owner", "admin"].includes(who?.role?.key ?? "");
  const canEdit = (userId: string) => boss || userId !== who?.user.id;
  const leaveQ = useQuery({ queryKey: ["attendance", "leave", "mine"], queryFn: () => api.page<Leave>("/api/v1/attendance/leave", { scope: "mine" }) });
  const meta = leaveQ.data?.meta as unknown as LeaveMeta | undefined;
  const tabParam = params.get("tab") as TabKey | null;
  const tab: TabKey = team && tabParam && ["team", "register", "leave", ...(boss ? ["locations"] : [])].includes(tabParam) ? tabParam : "me";
  const setTab = (v: string) => router.replace(v === "me" ? path : `${path}?tab=${v}`, { scroll: false });

  if (t.isError) return <PageContainer><ErrorState onRetry={() => t.refetch()} /></PageContainer>;
  const me = (
    <div className="space-y-5">
      {t.data ? <TodayCard t={t.data} /> : <Skeleton className="h-36 rounded-2xl" />}
      <TrackingNote tz={t.data?.timezone} />
      <div className="grid gap-5 xl:grid-cols-[1fr_400px]">
        <MonthCard />
        <MyLeave onApply={() => setApply(true)} />
      </div>
    </div>
  );
  return (
    <PageContainer>
      <PageHeader title="Attendance"
        more={t.data?.can_view_team ? <Button variant="secondary" asChild><Link href="/app/settings/attendance">Office hours & leave rules</Link></Button> : undefined} actions={<Button variant="secondary" onClick={() => setApply(true)}><Plane /> Apply for leave</Button>} />
      {t.data && !t.data.enabled && <p className="mb-4 rounded-xl bg-bg-subtle px-4 py-2.5 text-[0.8125rem] text-fg-muted">Attendance is turned off for this workspace. The owner can turn it on in Settings → Attendance.</p>}
      {team ? (
        <Tabs value={tab} onValueChange={setTab}>
          <TabsList className="mb-5">
            <TabsTrigger value="me">My attendance</TabsTrigger>
            <TabsTrigger value="team">Team today</TabsTrigger>
            <TabsTrigger value="register">Monthly register</TabsTrigger>
            <TabsTrigger value="leave" count={meta?.pending_for_me}>Leave requests</TabsTrigger>
            {boss && <TabsTrigger value="locations">Locations</TabsTrigger>}
          </TabsList>
          <TabsContent value="me">{me}</TabsContent>
          <TabsContent value="team"><TeamToday onOpenPerson={setPerson} onEdit={setEdit} canEdit={canEdit} /></TabsContent>
          <TabsContent value="register"><RegisterView onOpenPerson={setPerson} /></TabsContent>
          <TabsContent value="leave"><LeaveApprovals /></TabsContent>
          {boss && <TabsContent value="locations"><LocationsView /></TabsContent>}
        </Tabs>
      ) : me}
      <LeaveDialog open={apply} onOpenChange={setApply} balances={meta?.balances ?? []} />
      <Drawer open={!!person} onOpenChange={(o) => !o && setPerson(null)} title={person?.name ?? ""} description="Their month, day by day." width={640}>
        {person && <MonthCard userId={person.id} title="Month" onEdit={canEdit(person.id) ? (d) => setEdit({ userId: person.id, name: person.name, day: d }) : undefined} />}
      </Drawer>
      <CorrectDialog target={edit} onClose={() => setEdit(null)} />
    </PageContainer>
  );
}
