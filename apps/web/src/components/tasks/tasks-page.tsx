"use client";
/** Today's Plan. Opens on the day's Board (To do → In progress → Completed), with List and Calendar a click away. Mandatory
 *  tasks from the owner are labelled and locked; everyone's own tasks sit beside them. Performance shows how the day (or the
 *  week) went, and the owner and admins set the mandatory daily tasks under Mandatory tasks. */
import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import { CalendarDays, CheckCircle2, Columns3, List, Plus } from "lucide-react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import * as React from "react";
import { Button, Card, EmptyState, ErrorState, Input, Segmented, SkeletonRows, Tabs, TabsContent, TabsList, TabsTrigger, cn, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { useAccess } from "@/lib/queries";
import type { Task } from "@/lib/types";
import { CalendarView } from "../calendar/calendar";
import { MemberSelect } from "../forms/fields";
import { TaskRow, useToggleTask } from "../records/related";
import { PageContainer, PageHeader } from "../shell/page";
import { useUI } from "../shell/ui-context";
import { DayBoard, type DayMeta } from "./board";
import { PerformanceView } from "./performance";
import { isoDay, useCeo, useRefreshTasks } from "./plan-kit";
import { RoutinesView } from "./routines";
import { TaskDrawer } from "./task-drawer";

type V = "board" | "list" | "calendar";
type Tab = "plan" | "performance" | "routines";
const SECTIONS = [["overdue", "Overdue", "text-danger"], ["today", "Due today", "text-primary"], ["upcoming", "Upcoming", "text-fg"], ["no_date", "No due date", "text-fg-muted"]] as const;
const CARDS = [["overdue", "Overdue", "text-danger"], ["today", "Due today", "text-primary"], ["upcoming", "Upcoming", "text-fg"], ["missed", "Missed this week", "text-danger"], ["completed", "Completed", "text-success"]] as const;

/** A task for today, due at 5 pm, or in an hour when it's already late in the day. */
function quickDue() {
  const d = new Date(); d.setHours(17, 0, 0, 0);
  if (d.getTime() < Date.now() + 30 * 60_000) d.setTime(Math.min(Date.now() + 60 * 60_000, new Date().setHours(23, 59, 0, 0)));
  return d.toISOString();
}

function QuickAdd() {
  const toast = useToast(); const refresh = useRefreshTasks(); const [title, setTitle] = React.useState("");
  const add = useMutation({ mutationFn: (t: string) => api.post("/api/v1/tasks", { title: t, due_at: quickDue() }), onSuccess: () => { setTitle(""); refresh(); toast.success("Task added for today", "It's your own task, labelled My task."); }, onError: (e) => toast.error("Couldn't add task", (e as Error).message) });
  return <form onSubmit={(e) => { e.preventDefault(); if (title.trim()) add.mutate(title.trim()); }} className="flex gap-2"><Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Add your own task for today… press Enter" aria-label="Quick add task" icon={<Plus />} /><Button type="submit" disabled={!title.trim()} loading={add.isPending}>Add</Button></form>;
}

function ListView({ params, onOpen }: { params: Record<string, unknown>; onOpen: (t: Task) => void }) {
  const toggle = useToggleTask();
  const lists = useQuery({
    queryKey: ["tasks", "grouped", params], placeholderData: keepPreviousData,
    queryFn: async () => {
      const [overdue, today, upcoming, no_date, missed, done] = await Promise.all([
        ...["overdue", "today", "upcoming", "no_date"].map((v) => api.page<Task>("/api/v1/tasks", { ...params, view: v, per_page: 50, sort: "due_at" })),
        api.page<Task>("/api/v1/tasks", { ...params, status: "missed", per_page: 20, sort: "-due_at" }),
        api.page<Task>("/api/v1/tasks", { ...params, status: "completed", per_page: 10, sort: "-due_at" }),
      ]);
      return { overdue: overdue.data, today: today.data, upcoming: upcoming.data, no_date: no_date.data, missed: missed.data, done: done.data };
    },
  });
  if (lists.isLoading) return <SkeletonRows rows={6} />;
  if (lists.isError || !lists.data) return <ErrorState compact onRetry={() => lists.refetch()} kind="unavailable" />;
  const d = lists.data; const total = Object.values(d).reduce((a, l) => a + l.length, 0);
  if (!total) return <EmptyState icon={<CheckCircle2 />} title="No tasks yet" description="Add a task above, or create follow-ups from any lead, client or deal." />;
  const row = (t: Task) => <TaskRow key={t.id} t={t} labels onOpen={onOpen} onToggle={(x) => toggle.mutate(x)} />;
  return (
    <>
      {SECTIONS.map(([k, l, c]) => d[k].length ? <section key={k}><h2 className={cn("mb-2 flex items-center gap-2 text-sm font-semibold", c)}>{l}<span className="rounded-full bg-bg-subtle px-2 text-xs font-medium text-fg-muted">{d[k].length}</span></h2><Card><ul className="divide-y divide-border p-1">{d[k].map(row)}</ul></Card></section> : null)}
      {d.missed.length > 0 && <details><summary className="cursor-pointer text-sm font-semibold text-danger">{`Missed mandatory tasks (${d.missed.length})`}</summary><Card className="mt-2"><ul className="divide-y divide-border p-1">{d.missed.map(row)}</ul></Card></details>}
      {d.done.length > 0 && <details><summary className="cursor-pointer text-sm font-semibold text-fg-muted">{`Recently completed (${d.done.length})`}</summary><Card className="mt-2"><ul className="divide-y divide-border p-1">{d.done.map(row)}</ul></Card></details>}
    </>
  );
}

function PlanView({ onOpen, onMeta }: { onOpen: (t: Task) => void; onMeta: (m: DayMeta) => void }) {
  const { can } = useAccess();
  const [view, setView] = React.useState<V>("board"); // Board first, every time the plan opens
  const [who, setWho] = React.useState<"mine" | "all">("mine"); const [assignee, setAssignee] = React.useState<string | null>(null);
  const params = React.useMemo<Record<string, unknown>>(() => (who === "mine" ? { assignee_id: "me" } : assignee ? { assignee_id: assignee } : {}), [who, assignee]);
  const summary = useQuery({ queryKey: ["tasks-summary", who], queryFn: () => api.get<Record<string, number>>("/api/v1/tasks/summary", { mine: who === "mine" ? "true" : undefined }) });
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <Segmented size="sm" value={who} onChange={setWho} options={[{ value: "mine", label: "Mine" }, { value: "all", label: "Everyone" }]} />
          {who === "all" && <div className="w-44"><MemberSelect value={assignee} onChange={setAssignee} noneLabel="All assignees" size="sm" /></div>}
        </div>
        <Segmented size="sm" value={view} onChange={setView} options={[{ value: "board", label: "Board", icon: <Columns3 /> }, { value: "list", label: "List", icon: <List /> }, { value: "calendar", label: "Calendar", icon: <CalendarDays /> }]} />
      </div>
      <div data-tour="tasks-summary" className="grid grid-cols-2 gap-3 sm:grid-cols-5">
        {CARDS.map(([k, l, c], i) => <Card key={k} className={cn("p-4", i === CARDS.length - 1 && "col-span-2 sm:col-span-1")}><p className="text-xs font-medium text-fg-muted">{l}</p><p className={cn("tabular mt-1 text-2xl font-semibold", (summary.data?.[k] ?? 0) === 0 && k !== "completed" ? "text-fg" : c)}>{summary.data?.[k] ?? "–"}</p></Card>)}
      </div>
      {can("tasks.create") && view !== "calendar" && <QuickAdd />}
      {view === "board" && <DayBoard params={params} people={who === "all"} onOpen={onOpen} onMeta={onMeta} />}
      {view === "list" && <div data-tour="tasks-list" className="space-y-5"><ListView params={params} onOpen={onOpen} /></div>}
      {view === "calendar" && <CalendarView mine={who === "mine"} taskOnly defaultView="month" />}
    </div>
  );
}

export function TasksPage() {
  const ui = useUI(); const { can } = useAccess(); const ceo = useCeo();
  const router = useRouter(); const path = usePathname(); const search = useSearchParams();
  const asked = search.get("tab");
  const tab: Tab = asked === "performance" ? "performance" : asked === "routines" && ceo ? "routines" : "plan";
  const setTab = (v: string) => router.replace(v === "plan" ? path : `${path}?tab=${v}`, { scroll: false });
  const [open, setOpen] = React.useState<Task | null>(null);
  const [meta, setMeta] = React.useState<DayMeta | null>(null);
  return (
    <PageContainer>
      <PageHeader title="Today's Plan" actions={tab === "plan" && can("tasks.create") ? <Button onClick={() => ui.openCreate("task")}><Plus /> New task</Button> : undefined} />
      <Tabs value={tab} onValueChange={setTab}>
        <TabsList className="mb-5">
          <TabsTrigger value="plan">Plan</TabsTrigger>
          <TabsTrigger value="performance">{ceo ? "Performance" : "My performance"}</TabsTrigger>
          {ceo && <TabsTrigger value="routines">Mandatory tasks</TabsTrigger>}
        </TabsList>
        <TabsContent value="plan"><PlanView onOpen={setOpen} onMeta={setMeta} /></TabsContent>
        <TabsContent value="performance"><PerformanceView ceo={ceo} tz={meta?.timezone} /></TabsContent>
        {ceo && <TabsContent value="routines"><RoutinesView /></TabsContent>}
      </Tabs>
      <TaskDrawer task={open} onClose={() => setOpen(null)} today={meta?.today ?? isoDay(new Date())} tz={meta?.timezone} />
    </PageContainer>
  );
}
