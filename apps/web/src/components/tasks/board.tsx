"use client";
/** Today's Plan as a board (the view it opens on): one day at a time, To do → In progress → Completed, with Missed when a
 *  mandatory task wasn't done on its day. Mandatory tasks from the owner sit first, with an amber edge and a lock label.
 *  Dragging moves a task the way its buttons would; a mandatory task only moves for its own person, on its own day. */
import { DndContext, DragOverlay, PointerSensor, useDraggable, useDroppable, useSensor, useSensors, type DragEndEvent } from "@dnd-kit/core";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlarmClock, CalendarClock, ChevronLeft, ChevronRight, CircleAlert, Lock, Timer } from "lucide-react";
import * as React from "react";
import { Avatar, Badge, Button, ErrorState, Progress, Skeleton, cn, formatDate, useToast, type Page } from "@crm/ui";
import { AiMarkBadge } from "@/components/ai/ai-mark";
import type { AiMark } from "@/lib/ai";
import { api } from "@/lib/api";
import { taskConfetti } from "@/lib/confetti";
import { label } from "@/lib/constants";
import type { Task } from "@/lib/types";
import { OutcomeBadge, SourceBadge, TaskButtons, TaskLink, TimeSpent, addDays, dayTitle, deadlineLabel, dayOf, durationLabel, liveSpent, setStatus, useRefreshTasks, useTaskRights, useTick } from "./plan-kit";

export type DayMeta = { date: string; today: string; timezone: string; can_manage: boolean };
const COLS = [["todo", "To do"], ["in_progress", "In progress"], ["completed", "Completed"], ["missed", "Missed"]] as const;

function BoardCard({ t, day, meta, people, onOpen, overlay }: { t: Task; day: string; meta: DayMeta; people: boolean; onOpen: (t: Task) => void; overlay?: boolean }) {
  const rights = useTaskRights();
  const canDrag = !overlay && t.status !== "missed" && rights.act(t, meta.today);
  const { attributes, listeners, setNodeRef, isDragging } = useDraggable({ id: t.id, disabled: !canDrag });
  const done = t.status === "completed";
  const canAct = !done && t.status !== "missed" && rights.act(t, meta.today) && (!t.mandatory || rights.mine(t)); // same rule as TaskButtons
  return (
    <div ref={setNodeRef} {...attributes} {...listeners} data-task={t.id} data-mandatory={t.mandatory ? "true" : undefined}
      onClick={() => onOpen(t)} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onOpen(t); } }}
      className={cn("relative touch-manipulation overflow-hidden rounded-xl border bg-board-card p-3.5 pl-4 shadow-xs outline-none transition-shadow focus-visible:ring-2 focus-visible:ring-primary/50",
        canDrag ? "cursor-grab active:cursor-grabbing" : "cursor-pointer", t.mandatory ? "border-warning/45" : "border-border",
        isDragging && !overlay && "opacity-30", overlay && "rotate-2 shadow-lg ring-2 ring-primary/40")}>
      {t.mandatory && <span aria-hidden className="absolute inset-y-0 left-0 w-1 bg-warning" />}
      <div className="mb-1.5 flex flex-wrap items-center gap-1.5">
        <SourceBadge t={t} mine={rights.mine(t)} />
        <OutcomeBadge t={t} />
        {t.priority !== "medium" && !done && <Badge tone={t.priority === "urgent" ? "danger" : t.priority === "high" ? "warning" : "neutral"} className="bg-transparent px-1">{label(t.priority)}</Badge>}
      </div>
      <p className={cn("flex items-start gap-1.5 text-[0.84375rem] font-medium leading-snug", done && "text-fg-subtle line-through")}><span>{t.title}</span><AiMarkBadge ai={(t as { ai?: AiMark }).ai} compact /></p>
      {t.related[0] && <p className="mt-0.5 truncate text-xs text-fg-subtle" translate="no">{t.related[0].label}</p>}
      <div className="mt-2.5 flex flex-wrap items-center justify-between gap-x-3 gap-y-1.5">
        <span className={cn("inline-flex items-center gap-1 text-xs", t.outcome === "overdue" ? "font-medium text-danger" : "text-fg-subtle")}><CalendarClock className="size-3.5" /><span>{deadlineLabel(t, day, meta.timezone)}</span></span>
        <TimeSpent t={t} />
      </div>
      {(canAct || t.link || (people && t.assignee)) && (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <TaskButtons t={t} today={meta.today} />
          <span className="ml-auto flex items-center gap-1.5">
            {t.link && <TaskLink href={t.link} task={t} />}
            {people && t.assignee && <Avatar name={t.assignee.name} size={22} />}
          </span>
        </div>)}
    </div>
  );
}

function Column({ id, title, tasks, children }: { id: string; title: string; tasks: Task[]; children: React.ReactNode }) {
  const { setNodeRef, isOver } = useDroppable({ id, disabled: id === "missed" });
  const locked = tasks.filter((t) => t.mandatory).length;
  return (
    <section aria-label={title} data-column={id} className="flex w-[300px] shrink-0 flex-col rounded-2xl bg-board-col sm:w-[320px] xl:w-auto xl:min-w-[260px] xl:max-w-[360px] xl:flex-1">
      <h3 className={cn("flex items-center justify-between gap-2 px-4 pb-2 pt-3.5 text-[0.8125rem] font-semibold", id === "missed" && "text-danger")}>
        <span>{title}</span>
        <span className="flex items-center gap-1.5">
          {locked > 0 && id !== "completed" && <span className="inline-flex items-center gap-0.5 text-xs font-medium text-warning" title="Mandatory tasks in this column"><Lock className="size-3" />{locked}</span>}
          <span className="rounded-full bg-surface px-2 text-xs font-medium text-fg-muted">{tasks.length}</span>
        </span>
      </h3>
      <div ref={setNodeRef} className={cn("min-h-[140px] flex-1 space-y-2.5 rounded-b-2xl p-2.5 pt-1 transition-colors", isOver && "bg-primary-soft/50")}>{children}</div>
    </section>
  );
}

/** How the day is going: x of y done, with the mandatory ones still open called out. */
function DayProgress({ tasks }: { tasks: Task[] }) {
  const done = tasks.filter((t) => t.status === "completed").length;
  const mustLeft = tasks.filter((t) => t.mandatory && (t.status === "todo" || t.status === "in_progress")).length;
  if (!tasks.length) return null;
  return (
    <div className="flex min-w-[220px] flex-1 items-center gap-3 sm:max-w-md">
      <Progress value={done} max={tasks.length} tone={done === tasks.length ? "success" : "primary"} className="flex-1" label="Tasks done" />
      <span className="whitespace-nowrap text-xs font-medium text-fg-muted tabular">{`${done} of ${tasks.length} done`}</span>
      {mustLeft > 0 && <Badge tone="warning"><Lock className="size-3" /><span>{`${mustLeft} mandatory left`}</span></Badge>}
    </div>
  );
}

/** The space beside the columns on a wide screen: what's next, what's late, the rest of the day's deadlines in order, and the
 *  time on the clock. Each line opens its task. */
function DayGlance({ tasks, meta, onOpen }: { tasks: Task[]; meta: DayMeta; onOpen: (t: Task) => void }) {
  useTick(tasks.some((t) => t.running));
  const now = Date.now();
  const open = tasks.filter((t) => t.status === "todo" || t.status === "in_progress").sort((a, b) => (a.due_at ?? "9").localeCompare(b.due_at ?? "9"));
  const late = open.filter((t) => t.due_at && new Date(t.due_at).getTime() < now);
  const ahead = open.filter((t) => !t.due_at || new Date(t.due_at).getTime() >= now);
  const next = ahead[0]; // the nearest deadline still ahead
  const RANK: Record<string, number> = { urgent: 0, high: 1, medium: 2, low: 3 };
  const rest = [...ahead].sort((a, b) => Number(b.mandatory) - Number(a.mandatory) || (RANK[a.priority] ?? 2) - (RANK[b.priority] ?? 2)); // mandatory, then by priority; same rank keeps deadline order
  const must = tasks.filter((t) => t.mandatory); const mustDone = must.filter((t) => t.status === "completed").length;
  const spent = tasks.reduce((a, t) => a + liveSpent(t), 0);
  const time = (t: Task) => !t.due_at ? "—" : dayOf(t.due_at, meta.timezone) === meta.date ? formatDate(t.due_at, "time", meta.timezone)
    : new Date(t.due_at).toLocaleDateString("en-IN", { day: "numeric", month: "short", timeZone: meta.timezone }); // an earlier day: just its date
  const Row = ({ t, danger }: { t: Task; danger?: boolean }) => (
    <li><button type="button" onClick={() => onOpen(t)} className="flex w-full items-center gap-3 rounded-lg px-2 py-1.5 text-left text-[0.8125rem] hover:bg-surface-hover">
      <span className={cn("w-16 shrink-0 tabular text-xs", danger ? "font-medium text-danger" : "text-fg-muted")}>{time(t)}</span>
      <span className="min-w-0 flex-1 truncate">{t.title}</span>
      {t.mandatory && <Lock className="size-3 shrink-0 text-warning" aria-label="Mandatory" />}
    </button></li>
  );
  return (
    <aside aria-label="Your day at a glance" className="sticky top-24 hidden w-[280px] shrink-0 space-y-3 self-start xl:block 2xl:w-[320px]">
      <div className="rounded-2xl border border-border bg-board-card p-4 shadow-xs">
        <p className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-fg-subtle"><AlarmClock className="size-3.5" /><span>Up next</span></p>
        {next ? (
          <button type="button" onClick={() => onOpen(next)} className="mt-2 block w-full text-left">
            <span className="block font-medium leading-snug hover:text-primary">{next.title}</span>
            <span className="mt-1 flex flex-wrap items-center gap-2 text-xs text-fg-muted"><span>{deadlineLabel(next, meta.date, meta.timezone)}</span><SourceBadge t={next} /></span>
          </button>
        ) : <p className="mt-2 text-[0.8125rem] text-fg-muted">{open.length ? "Only late tasks are left. Clear them first." : "Nothing else due today."}</p>}
      </div>
      <div className="grid grid-cols-2 gap-3">
        <div className="rounded-2xl border border-border bg-board-card p-3.5 shadow-xs"><p className="flex items-center gap-1 text-xs text-fg-muted"><Lock className="size-3" /><span>Mandatory done</span></p><p className="tabular mt-1 text-lg font-semibold">{`${mustDone} of ${must.length}`}</p></div>
        <div className="rounded-2xl border border-border bg-board-card p-3.5 shadow-xs"><p className="flex items-center gap-1 text-xs text-fg-muted"><Timer className="size-3" /><span>Time on tasks</span></p><p className="tabular mt-1 text-lg font-semibold">{durationLabel(spent)}</p></div>
      </div>
      {late.length > 0 && (
        <div className="rounded-2xl border border-danger/30 bg-board-card p-3 shadow-xs">
          <p className="flex items-center gap-1.5 px-2 text-xs font-semibold uppercase tracking-wide text-danger"><CircleAlert className="size-3.5" /><span>Past the deadline</span></p>
          <ul className="mt-1.5">{late.slice(0, 5).map((t) => <Row key={t.id} t={t} danger />)}</ul>
        </div>)}
      <div className="rounded-2xl border border-border bg-board-card p-3 shadow-xs">
        <p className="flex items-center gap-1.5 px-2 text-xs font-semibold uppercase tracking-wide text-fg-subtle"><CalendarClock className="size-3.5" /><span>Rest of the day</span></p>
        {rest.length ? <ul className="mt-1.5">{rest.slice(0, 8).map((t) => <Row key={t.id} t={t} />)}</ul> : <p className="px-2 pt-2 text-[0.8125rem] text-fg-muted">No deadlines left today.</p>}
      </div>
    </aside>
  );
}

export function DayBoard({ params, people, onOpen, onMeta }: { params: Record<string, unknown>; people: boolean; onOpen: (t: Task) => void; onMeta?: (m: DayMeta) => void }) {
  const [day, setDay] = React.useState<string | null>(null);
  const key = React.useMemo(() => ["tasks", "day", day, params] as const, [day, params]);
  const q = useQuery({ queryKey: key, queryFn: () => api.page<Task>("/api/v1/tasks/day", { date: day ?? undefined, ...params }), placeholderData: keepPreviousData, refetchInterval: 120_000 });
  const meta = q.data?.meta as unknown as DayMeta | undefined;
  React.useEffect(() => { if (meta) onMeta?.(meta); }, [meta?.today, meta?.timezone]); // eslint-disable-line react-hooks/exhaustive-deps
  const qc = useQueryClient(); const toast = useToast(); const refresh = useRefreshTasks();
  const [active, setActive] = React.useState<Task | null>(null);
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 6 } }));
  const tasks = q.data?.data ?? [];

  if (q.isError && !q.data) return <ErrorState compact onRetry={() => q.refetch()} kind="unavailable" />;
  if (!meta) return <div className="flex gap-4 overflow-hidden">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-72 w-[300px] shrink-0 rounded-2xl" />)}</div>;
  const shown = meta.date;
  const move = async (e: DragEndEvent) => {
    const t = active; setActive(null);
    const status = e.over?.id as Task["status"] | undefined;
    if (!t || !status || status === t.status || status === "missed") return;
    qc.setQueryData(key, (d: Page<Task> | undefined) => d && { ...d, data: d.data.map((x) => (x.id === t.id ? { ...x, status, running: status === "in_progress" } : x)) });
    try { const r = await setStatus(t, status); if (status === "completed") { void taskConfetti(); toast.success("Task done", r.outcome === "late" ? "Finished after its deadline" : r.outcome === "on_time" ? "On time" : undefined); } }
    catch (err) { toast.error("Couldn't move the task", (err as Error).message); }
    finally { refresh(); }
  };
  const cols = COLS.filter(([k]) => k !== "missed" || tasks.some((t) => t.status === "missed"));
  return (
    <div data-tour="tasks-list">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-1">
          <Button variant="ghost" size="icon-sm" aria-label="Previous day" onClick={() => setDay(addDays(shown, -1))}><ChevronLeft /></Button>
          <h2 className="min-w-48 text-center text-sm font-semibold">{shown === meta.today ? <><span>Today</span><span aria-hidden className="font-normal text-fg-muted"> · </span><span className="font-normal text-fg-muted">{dayTitle(shown)}</span></> : <span>{dayTitle(shown)}</span>}</h2>
          <Button variant="ghost" size="icon-sm" aria-label="Next day" onClick={() => setDay(addDays(shown, 1))}><ChevronRight /></Button>
          {shown !== meta.today && <Button variant="secondary" size="xs" onClick={() => setDay(null)}>Back to today</Button>}
        </div>
        <DayProgress tasks={tasks} />
      </div>
      {shown > meta.today && <p className="mb-3 rounded-xl bg-bg-subtle px-4 py-2 text-[0.8125rem] text-fg-muted">Mandatory tasks are added on the day itself, so they show up here that morning.</p>}
      <DndContext sensors={sensors} onDragStart={(e) => setActive(tasks.find((t) => t.id === e.active.id) ?? null)} onDragEnd={move} onDragCancel={() => setActive(null)}>
        <div className="flex items-start gap-5">
        <div className={cn("-mx-4 flex min-w-0 flex-1 gap-4 overflow-x-auto px-4 pb-4 sm:-mx-8 sm:px-8 xl:mr-0 xl:pr-0", q.isFetching && q.isPlaceholderData && "opacity-60")}>
          {cols.map(([k, l]) => {
            const list = tasks.filter((t) => t.status === k);
            return (
              <Column key={k} id={k} title={l} tasks={list}>
                {list.map((t) => <BoardCard key={t.id} t={t} day={shown} meta={meta} people={people} onOpen={onOpen} />)}
                {!list.length && <p className="rounded-xl border border-dashed border-border-strong px-3 py-8 text-center text-xs text-fg-subtle">{k === "todo" ? (tasks.length ? "All clear. Nothing waiting." : "Nothing planned for this day.") : "Drop tasks here"}</p>}
              </Column>
            );
          })}
        </div>
        {shown === meta.today && <DayGlance tasks={tasks} meta={meta} onOpen={onOpen} />}
        </div>
        <DragOverlay>{active ? <BoardCard t={active} day={shown} meta={meta} people={people} onOpen={() => {}} overlay /> : null}</DragOverlay>
      </DndContext>
    </div>
  );
}
