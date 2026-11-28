"use client";
/** Performance, the report side of Today's Plan: for a day, the last 7 days or the last 30, how many tasks were done, on time,
 *  late, still pending, overdue or missed, the time spent and a score. Everyone sees their own; the owner and admins see the
 *  whole team, open any one person, and can download the report. */
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ArrowLeft, BarChart3, ChevronLeft, ChevronRight, Download } from "lucide-react";
import * as React from "react";
import { Avatar, Badge, BarsChart, Button, Card, CardHeader, EmptyState, ErrorState, Segmented, Skeleton, TBody, TD, TH, THead, TR, Table, cn, formatDate, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import type { Task } from "@/lib/types";
import { STATUS, type DayStatus } from "../attendance/attendance";
import { MemberSelect } from "../forms/fields";
import { OutcomeBadge, SourceBadge, addDays, dayOf, dayTitle, durationLabel, isoDay, liveSpent, parseDay } from "./plan-kit";

type Counts = { total: number; done: number; on_time: number; late: number; pending: number; overdue: number; missed: number; mandatory: number; mandatory_done: number;
  own: number; own_done: number; assigned: number; assigned_done: number; late_seconds: number; spent_seconds: number; score: number | null };
type TeamRow = Counts & { user_id: string; name: string; avatar_url: string | null; role: string; role_key: string; attendance: DayStatus | null };
type TeamReport = { scope: "team"; timezone?: string; from: string; to: string; today: string; people: TeamRow[]; totals: Counts };
type DayRow = Counts & { date: string };
type PersonReport = { scope: "person"; timezone?: string; user: { id: string; name: string; avatar_url: string | null }; from: string; to: string; today: string; day: string; days: DayRow[]; totals: Counts; tasks: Task[] };
type Period = "day" | "7" | "30";

/* The three results, in the chart, the team table's bars and their keys. Colours checked for colour-blind readers in both themes. */
const MIX = [{ key: "on_time", label: "On time", color: "var(--series-3)" }, { key: "late", label: "Late", color: "var(--series-4)" }, { key: "missed", label: "Missed or overdue", color: "var(--series-7)" }];
const short = (d: string) => parseDay(d).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
const STATUS_WORD: Record<Task["status"], string> = { todo: "To do", in_progress: "In progress", completed: "Completed", missed: "Missed" };

function Score({ v }: { v: number | null }) {
  if (v == null) return <span className="text-fg-subtle">—</span>;
  return <Badge tone={v >= 80 ? "success" : v >= 50 ? "warning" : "danger"} className="tabular">{`${v}%`}</Badge>;
}

/** A thin bar split into on time, late, missed or overdue and not due yet, so a row reads at a glance. */
function MixBar({ c, className }: { c: Counts; className?: string }) {
  if (!c.total) return <span className={cn("block h-2 rounded-full bg-bg-subtle", className)} aria-hidden />;
  const parts = [{ n: c.on_time, color: MIX[0].color }, { n: c.late, color: MIX[1].color }, { n: c.missed + c.overdue, color: MIX[2].color }, { n: c.pending, color: undefined }].filter((p) => p.n > 0);
  return (
    <span aria-hidden className={cn("flex h-2 gap-[2px] overflow-hidden rounded-full", className)}>
      {parts.map((p, i) => <span key={i} className={cn("h-full", !p.color && "bg-bg-subtle")} style={{ flexGrow: p.n, background: p.color }} />)}
    </span>
  );
}

function Keys() {
  return (
    <ul className="flex flex-wrap items-center gap-x-4 gap-y-1" aria-label="Legend">
      {MIX.map((m) => <li key={m.key} className="flex items-center gap-1.5 text-xs text-fg-muted"><span className="size-2.5 rounded-sm" style={{ background: m.color }} />{m.label}</li>)}
      <li className="flex items-center gap-1.5 text-xs text-fg-muted"><span className="size-2.5 rounded-sm bg-bg-subtle ring-1 ring-inset ring-border" />Not due yet</li>
    </ul>
  );
}

function Tiles({ c }: { c: Counts }) {
  const tiles: [string, React.ReactNode, string | undefined][] = [
    ["Score", c.score == null ? "—" : `${c.score}%`, "On time counts in full, late counts half"],
    ["Done", `${c.done} of ${c.total}`, c.total ? `${Math.round((100 * c.done) / c.total)}% of tasks` : "No tasks"],
    ["On time", c.on_time, undefined],
    ["Late", c.late, c.late ? `${durationLabel(c.late_seconds)} late in all` : undefined],
    ["Overdue", c.overdue, c.pending ? `${c.pending} not due yet` : undefined],
    ["Missed", c.missed, "Mandatory tasks not done on their day"],
    ["Mandatory done", `${c.mandatory_done} of ${c.mandatory}`, c.own || c.assigned ? `Own and given tasks: ${c.own_done + c.assigned_done} of ${c.own + c.assigned}` : undefined],
    ["Time spent", durationLabel(c.spent_seconds), "On the task clock"],
  ];
  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
      {tiles.map(([l, v, hint]) => (
        <Card key={l} className="p-4">
          <p className="text-xs font-medium text-fg-muted">{l}</p>
          <p className="tabular mt-1 text-2xl font-semibold">{v}</p>
          {hint && <p className="mt-0.5 text-xs text-fg-subtle">{hint}</p>}
        </Card>))}
    </div>
  );
}

type SortKey = "name" | "done" | "missed" | "spent" | "score";
function TeamView({ r, onPerson }: { r: TeamReport; onPerson: (id: string) => void }) {
  const [sort, setSort] = React.useState<{ key: SortKey; dir: "asc" | "desc" }>({ key: "name", dir: "asc" });
  const single = r.from === r.to;
  const val = (p: TeamRow): number | string => sort.key === "name" ? p.name.toLowerCase() : sort.key === "done" ? (p.total ? p.done / p.total : -1) : sort.key === "missed" ? p.missed + p.overdue : sort.key === "spent" ? p.spent_seconds : p.score ?? -1;
  const rows = [...r.people].sort((a, b) => { const x = val(a), y = val(b); const c = x < y ? -1 : x > y ? 1 : 0; return sort.dir === "asc" ? c : -c; });
  const by = (key: SortKey) => ({ sortable: true, sortDir: sort.key === key ? sort.dir : null, onSort: () => setSort((s) => ({ key, dir: s.key === key && s.dir === (key === "name" ? "asc" : "desc") ? (key === "name" ? "desc" : "asc") : key === "name" ? "asc" : "desc" })) });
  return (
    <div className="space-y-5">
      <Tiles c={r.totals} />
      <Card>
        <CardHeader className="flex-col gap-2 sm:flex-row sm:gap-4" title="Team" description={single ? "Each person's tasks for the day. Open a person to see their tasks one by one." : "Each person's tasks over the period. Open a person to see them day by day."} actions={<Keys />} />
        {!rows.length ? <EmptyState compact icon={<BarChart3 />} title="Nobody to show yet" description="Invite your team, then their tasks show here." /> : <>
          <PeopleList rows={rows} single={single} onPerson={onPerson} />
          <div className="hidden overflow-x-auto sm:block">
            <Table className="min-w-[860px]">
              <THead><tr>
                <TH {...by("name")}>Person</TH>{single && <TH>Attendance</TH>}<TH {...by("done")}>Done</TH><TH className="text-right">On time</TH><TH className="text-right">Late</TH>
                <TH className="text-right" {...by("missed")}>Missed / overdue</TH><TH className="text-right">Mandatory</TH><TH className="text-right" {...by("spent")}>Time</TH><TH className="text-right" {...by("score")}>Score</TH>
              </tr></THead>
              <TBody>{rows.map((p) => (
                <TR key={p.user_id} className="cursor-pointer hover:bg-surface-hover" onClick={() => onPerson(p.user_id)} tabIndex={0} onKeyDown={(e) => { if (e.key === "Enter") onPerson(p.user_id); }}>
                  <TD><span className="flex items-center gap-2.5"><Avatar name={p.name} src={p.avatar_url} size={28} /><span className="min-w-0"><span className="block truncate font-medium" translate="no">{p.name}</span><span className="block text-xs text-fg-subtle">{p.role}</span></span></span></TD>
                  {single && <TD>{p.attendance && STATUS[p.attendance]?.label ? <Badge tone={STATUS[p.attendance].tone} dot>{STATUS[p.attendance].label}</Badge> : <span className="text-fg-subtle">—</span>}</TD>}
                  <TD><span className="flex items-center gap-2.5"><MixBar c={p} className="w-24" /><span className="whitespace-nowrap text-xs tabular text-fg-muted">{p.total ? `${p.done} of ${p.total}` : "No tasks"}</span></span></TD>
                  <TD className="text-right tabular">{p.on_time}</TD>
                  <TD className="text-right tabular">{p.late ? <span title={`Late by ${durationLabel(p.late_seconds)} in all`}>{p.late}</span> : 0}</TD>
                  <TD className={cn("text-right tabular", p.missed + p.overdue > 0 && "font-semibold text-danger")}>{p.missed + p.overdue}</TD>
                  <TD className="text-right tabular text-fg-muted">{p.mandatory ? `${p.mandatory_done}/${p.mandatory}` : "—"}</TD>
                  <TD className="text-right tabular text-fg-muted">{p.spent_seconds ? durationLabel(p.spent_seconds) : "—"}</TD>
                  <TD className="text-right"><Score v={p.score} /></TD>
                </TR>))}</TBody>
            </Table>
          </div>
        </>}
      </Card>
    </div>
  );
}

/** "On time 3": a column name and its number, side by side, for the phone rows. */
function Pair({ label, children, danger }: { label: string; children: React.ReactNode; danger?: boolean }) {
  return <span className="whitespace-nowrap"><span className="text-fg-subtle">{label}</span>{" "}<span className={cn("font-medium tabular text-fg", danger && "text-danger")}>{children}</span></span>;
}

/** The team table as a list on a phone, so nothing has to scroll sideways. */
function PeopleList({ rows, single, onPerson }: { rows: TeamRow[]; single: boolean; onPerson: (id: string) => void }) {
  return (
    <ul className="divide-y divide-border border-t border-border sm:hidden">
      {rows.map((p) => (
        <li key={p.user_id}>
          <button type="button" onClick={() => onPerson(p.user_id)} className="block w-full space-y-2.5 px-4 py-3 text-left transition-colors hover:bg-surface-hover">
            <span className="flex items-center gap-2.5">
              <Avatar name={p.name} src={p.avatar_url} size={32} />
              <span className="min-w-0 flex-1"><span className="block truncate font-medium" translate="no">{p.name}</span><span className="block truncate text-xs text-fg-subtle">{p.role}</span></span>
              {single && p.attendance && STATUS[p.attendance]?.label && <Badge tone={STATUS[p.attendance].tone} dot>{STATUS[p.attendance].label}</Badge>}
              <Score v={p.score} />
            </span>
            <span className="flex items-center gap-2.5"><MixBar c={p} className="flex-1" /><span className="whitespace-nowrap text-xs tabular text-fg-muted">{p.total ? `${p.done} of ${p.total}` : "No tasks"}</span></span>
            <span className="flex flex-wrap gap-x-4 gap-y-1 text-xs">
              <Pair label="On time">{p.on_time}</Pair><Pair label="Late">{p.late}</Pair><Pair label="Missed / overdue" danger={p.missed + p.overdue > 0}>{p.missed + p.overdue}</Pair>
              {p.mandatory > 0 && <Pair label="Mandatory">{`${p.mandatory_done}/${p.mandatory}`}</Pair>}{p.spent_seconds > 0 && <Pair label="Time">{durationLabel(p.spent_seconds)}</Pair>}
            </span>
          </button>
        </li>))}
    </ul>
  );
}

/** What became of a task: a badge once it has a result, otherwise where it stands. */
function Result({ t }: { t: Task }) {
  if (t.outcome && t.outcome !== "pending") return <OutcomeBadge t={t} />;
  return <span className="whitespace-nowrap text-xs text-fg-muted">{t.outcome === "pending" ? (t.status === "in_progress" ? "In progress" : "Not due yet") : STATUS_WORD[t.status]}</span>;
}

function TasksTable({ tasks, day, tz }: { tasks: Task[]; day: string; tz?: string }) {
  const at = (iso: string | null | undefined) => (iso ? formatDate(iso, dayOf(iso, tz) === day ? "time" : "datetime", tz) : "—");
  const spent = (t: Task) => <>{durationLabel(liveSpent(t))}{t.target_minutes ? <span className="text-fg-subtle">{` of ${durationLabel(t.target_minutes * 60)}`}</span> : null}</>;
  return (
    <Card>
      <CardHeader title={`Tasks on ${dayTitle(day)}`} description="Deadline, when each was started and finished, how late, and the time spent." />
      {!tasks.length ? <EmptyState compact icon={<BarChart3 />} title="No tasks that day" description="Tasks due that day show here." /> : <>
        <ul className="divide-y divide-border border-t border-border sm:hidden">
          {tasks.map((t) => (
            <li key={t.id} data-task={t.id} className="space-y-2.5 px-4 py-3">
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0 space-y-1"><p className="text-sm font-medium leading-snug">{t.title}</p><SourceBadge t={t} /></div>
                <span className="shrink-0"><Result t={t} /></span>
              </div>
              <dl className="grid grid-cols-4 gap-2 text-xs">
                {([["Deadline", at(t.due_at)], ["Started", at(t.started_at)], ["Finished", at(t.completed_at)], ["Time spent", spent(t)]] as const).map(([l, v]) => (
                  <div key={l} className="min-w-0"><dt className="truncate text-fg-subtle">{l}</dt><dd className="tabular text-fg">{v}</dd></div>))}
              </dl>
            </li>))}
        </ul>
        <div className="hidden overflow-x-auto sm:block">
          <Table className="min-w-[760px]">
            <THead><tr><TH>Task</TH><TH>Deadline</TH><TH>Started</TH><TH>Finished</TH><TH className="text-right">Time spent</TH><TH>Result</TH></tr></THead>
            <TBody>{tasks.map((t) => (
              <TR key={t.id} data-task={t.id}>
                <TD className="max-w-[320px]"><span className="flex flex-col gap-1"><span className="truncate font-medium">{t.title}</span><span><SourceBadge t={t} /></span></span></TD>
                <TD className="whitespace-nowrap tabular">{at(t.due_at)}</TD>
                <TD className="whitespace-nowrap tabular text-fg-muted">{at(t.started_at)}</TD>
                <TD className="whitespace-nowrap tabular text-fg-muted">{at(t.completed_at)}</TD>
                <TD className="whitespace-nowrap text-right tabular">{spent(t)}</TD>
                <TD><Result t={t} /></TD>
              </TR>))}</TBody>
          </Table>
        </div>
      </>}
    </Card>
  );
}

function PersonView({ r, onDay, tz }: { r: PersonReport; onDay: (d: string) => void; tz?: string }) {
  const range = r.from !== r.to;
  const data = r.days.map((d) => ({ date: d.date, on_time: d.on_time, late: d.late, missed: d.missed + d.overdue }));
  return (
    <div className="space-y-5">
      <Tiles c={r.totals} />
      {range && (
        <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
          <Card className="min-w-0">
            <CardHeader title="Day by day" description="Tasks done on time, late, and missed or overdue, each day." />
            <div className="px-5 pb-5"><BarsChart data={data} xKey="date" stacked height={264} series={MIX} xFormat={short} format={(v) => (Number.isInteger(v) ? String(v) : "")} /></div>
          </Card>
          <Card className="min-w-0">
            <CardHeader title="Days" description="Pick a day to see its tasks." />
            <div className="max-h-[340px] overflow-auto">
              <Table>
                <THead><tr><TH>Day</TH><TH className="text-right">Done</TH><TH className="whitespace-normal text-right sm:whitespace-nowrap">Missed / overdue</TH><TH className="hidden text-right sm:table-cell">Time</TH><TH className="text-right">Score</TH></tr></THead>
                <TBody>{[...r.days].reverse().filter((d) => d.total || d.date === r.day).map((d) => (
                  <TR key={d.date} className={cn("cursor-pointer hover:bg-surface-hover", d.date === r.day && "bg-primary-soft/50")} onClick={() => onDay(d.date)} tabIndex={0} onKeyDown={(e) => { if (e.key === "Enter") onDay(d.date); }} aria-selected={d.date === r.day}>
                    <TD className="whitespace-nowrap">{parseDay(d.date).toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" })}</TD>
                    <TD className="whitespace-nowrap text-right tabular">{`${d.done} of ${d.total}`}</TD>
                    <TD className={cn("text-right tabular", d.missed + d.overdue > 0 && "font-semibold text-danger")}>{d.missed + d.overdue}</TD>
                    <TD className="hidden whitespace-nowrap text-right tabular text-fg-muted sm:table-cell">{d.spent_seconds ? durationLabel(d.spent_seconds) : "—"}</TD>
                    <TD className="text-right"><Score v={d.score} /></TD>
                  </TR>))}</TBody>
              </Table>
            </div>
          </Card>
        </div>)}
      <TasksTable tasks={r.tasks} day={r.day} tz={tz} />
    </div>
  );
}

export function PerformanceView({ ceo, tz }: { ceo: boolean; tz?: string }) {
  const [period, setPeriod] = React.useState<Period>("day");
  const [day, setDay] = React.useState<string | null>(null);
  const [person, setPerson] = React.useState<string | null>(null);
  const [picked, setPicked] = React.useState<string | null>(null);
  const [today, setToday] = React.useState(() => isoDay(new Date()));
  const toast = useToast(); const [busy, setBusy] = React.useState(false);
  const end = period === "day" ? day ?? today : today;
  const start = period === "day" ? end : addDays(today, -(Number(period) - 1));
  const q = useQuery({
    queryKey: ["plan-report", start, end, person, picked], placeholderData: keepPreviousData,
    queryFn: () => api.get<TeamReport | PersonReport>("/api/v1/plan/report", { from: start, to: end, user_id: ceo ? person ?? undefined : "me", day: picked ?? undefined }),
  });
  React.useEffect(() => { if (q.data?.today && q.data.today !== today) setToday(q.data.today); }, [q.data?.today]); // eslint-disable-line react-hooks/exhaustive-deps
  React.useEffect(() => setPicked(null), [start, end, person]);
  const download = async () => {
    setBusy(true);
    try {
      const res = await api.raw("GET", `/api/v1/plan/report/export?from=${start}&to=${end}`);
      if (!res.ok) throw new Error("The download didn't work. Try again.");
      const url = URL.createObjectURL(await res.blob()); const a = document.createElement("a"); a.href = url; a.download = `daily-plan-${start}-to-${end}.csv`; a.click(); URL.revokeObjectURL(url);
    } catch (e) { toast.error("Couldn't download", (e as Error).message); } finally { setBusy(false); }
  };
  const r = q.data;
  const zone = r?.timezone ?? tz; // times in the company's time zone, even when the plan hasn't been opened yet
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <Segmented size="sm" value={period} onChange={(p) => { setPeriod(p); setDay(null); }} options={[{ value: "day", label: "Day" }, { value: "7", label: "7 days" }, { value: "30", label: "30 days" }]} />
          {period === "day" ? (
            <div className="flex items-center gap-1">
              <Button variant="ghost" size="icon-sm" aria-label="Previous day" onClick={() => setDay(addDays(end, -1))}><ChevronLeft /></Button>
              <span className="min-w-40 text-center text-sm font-medium">{end === today ? `Today · ${short(end)}` : dayTitle(end)}</span>
              <Button variant="ghost" size="icon-sm" aria-label="Next day" disabled={end >= today} onClick={() => setDay(addDays(end, 1))}><ChevronRight /></Button>
            </div>
          ) : <span className="text-sm font-medium text-fg-muted">{`${short(start)} – ${short(end)}`}</span>}
        </div>
        {ceo && (
          <div className="flex flex-wrap items-center gap-2">
            <div className="w-52"><MemberSelect value={person} onChange={setPerson} noneLabel="Whole team" size="sm" /></div>
            <Button variant="secondary" size="sm" loading={busy} onClick={download}><Download />Download CSV</Button>
          </div>)}
      </div>
      {r?.scope === "person" && ceo && (
        <div className="flex items-center gap-3">
          <Button variant="ghost" size="sm" onClick={() => setPerson(null)}><ArrowLeft />Whole team</Button>
          <span className="flex items-center gap-2 font-medium"><Avatar name={r.user.name} src={r.user.avatar_url} size={26} /><span translate="no">{r.user.name}</span></span>
        </div>)}
      {q.isError && !r ? <ErrorState compact onRetry={() => q.refetch()} /> : !r ? (
        <div className="space-y-5"><div className="grid grid-cols-2 gap-3 sm:grid-cols-4">{Array.from({ length: 8 }, (_, i) => <Skeleton key={i} className="h-24 rounded-xl" />)}</div><Skeleton className="h-72 rounded-xl" /></div>
      ) : (
        <div className={cn(q.isFetching && q.isPlaceholderData && "opacity-60 transition-opacity")}>
          {r.scope === "team" ? <TeamView r={r} onPerson={setPerson} /> : <PersonView r={r} onDay={setPicked} tz={zone} />}
        </div>)}
    </div>
  );
}
