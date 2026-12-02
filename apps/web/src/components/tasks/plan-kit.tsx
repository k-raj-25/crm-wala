"use client";
/** Small pieces shared by Today's Plan: labels that tell a mandatory task from the owner apart from someone's own, the clock on a
 *  task, how late it is, the Start / Pause / Done buttons, and date helpers that keep days as YYYY-MM-DD so the browser's time
 *  zone never shifts a day. */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, CheckCircle2, CircleAlert, Clock3, ExternalLink, Lock, Pause, Play, Timer, UserRound, UserRoundPlus, XCircle } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { Badge, Button, cn, formatDate, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { taskConfetti } from "@/lib/confetti";
import { useAccess } from "@/lib/queries";
import type { Task } from "@/lib/types";

/* ---------- who ---------- */
/** The owner and admins ("CEO" in the brief): they set mandatory tasks and see everyone's performance. Same rule as the server. */
export function useCeo() {
  const { me } = useAccess();
  return (me?.permissions ?? []).includes("*") || ["owner", "admin"].includes(me?.role?.key ?? "");
}

/** Whether this person may start, pause, finish or move a task. A mandatory task: only its own person, only on its day. */
export function useTaskRights() {
  const { me, can } = useAccess(); const ceo = useCeo(); const uid = me?.user.id;
  return React.useMemo(() => ({
    ceo,
    act: (t: Task, today: string) => ceo || (t.mandatory ? t.assignee_id === uid && t.status !== "missed" && (!t.routine_day || t.routine_day >= today) : can("tasks.update") && t.status !== "missed"),
    edit: (t: Task) => ceo || (!t.mandatory && can("tasks.update")),
    remove: (t: Task) => (ceo || !t.mandatory) && can("tasks.delete"),
    mine: (t: Task) => t.assignee_id === uid,
  }), [ceo, can, uid]);
}

/** Why someone can't start or finish a task, for the tooltip on a greyed-out check box. */
export function lockedReason(t: Task) {
  if (t.status === "missed") return "Missed on its day. Only the owner can change it now.";
  if (t.mandatory) return t.assignee ? `Mandatory task for ${t.assignee.name}. Only they can mark it done.` : "Mandatory task. Only its own person can mark it done.";
  return "You can't change this task.";
}

/* ---------- days ---------- */
export const parseDay = (s: string) => { const [y, m, d] = s.split("-").map(Number); return new Date(y, m - 1, d); };
export const isoDay = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
export const addDays = (s: string, n: number) => { const d = parseDay(s); d.setDate(d.getDate() + n); return isoDay(d); };
export const dayTitle = (s: string) => parseDay(s).toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long" });
export const dayShort = (s: string) => parseDay(s).toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" });
/** "11:00" → "11:00 am" */
export const clockLabel = (hhmm: string) => { const [h, m] = hhmm.split(":").map(Number); return new Date(2000, 0, 1, h, m).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" }); };
/** The local day (YYYY-MM-DD) of a moment, in the workspace's time zone. */
export const dayOf = (iso: string, tz?: string) => new Date(iso).toLocaleDateString("en-CA", { timeZone: tz });
/** "Due by 11:00 am" on the task's own day, with the date too otherwise. */
export function deadlineLabel(t: Task, day: string, tz?: string) {
  if (!t.due_at) return "No deadline";
  return `Due by ${formatDate(t.due_at, dayOf(t.due_at, tz) === day ? "time" : "datetime", tz)}`;
}

/* ---------- time ---------- */
/** 45 s → "1m", 25 min → "25m", 65 min → "1h 05m", 26 h → "1d 2h". */
export function durationLabel(seconds: number | null | undefined) {
  if (seconds == null) return "—";
  const m = Math.max(Math.round(seconds / 60), seconds > 0 ? 1 : 0);
  if (m >= 1440) { const h = Math.floor((m % 1440) / 60); return `${Math.floor(m / 1440)}d${h ? ` ${h}h` : ""}`; }
  return m < 60 ? `${m}m` : `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, "0")}m`;
}

/** Re-renders every `ms` while `on`, for clocks that are running. */
export function useTick(on: boolean, ms = 30_000) {
  const [, set] = React.useState(0);
  React.useEffect(() => { if (!on) return; const t = setInterval(() => set((n) => n + 1), ms); return () => clearInterval(t); }, [on, ms]);
}

/** Seconds worked so far, counting a running clock up to now (at most 12 hours a stretch, like the server). */
export function liveSpent(t: Task) {
  const base = (t as Task & { time_spent_seconds?: number }).time_spent_seconds;
  if (!t.timer_started_at || base == null) return t.spent_seconds ?? base ?? 0;
  return base + Math.min(Math.max((Date.now() - new Date(t.timer_started_at).getTime()) / 1000, 0), 12 * 3600);
}

/* ---------- labels ---------- */
/** Mandatory (the owner's daily task, locked) · My task / Self-added · From <who gave it>. */
export function SourceBadge({ t, mine, className }: { t: Task; mine?: boolean; className?: string }) {
  if (t.source === "mandatory" || t.mandatory) return <Badge tone="warning" className={cn("font-semibold", className)} title="Set by the owner. It can't be deleted or changed, only started and marked done."><Lock className="size-3" /><span>Mandatory</span></Badge>;
  if (t.source === "assigned") return <Badge tone="info" className={className}><UserRoundPlus className="size-3" /><span>{t.created_by_name ? `From ${t.created_by_name}` : "Assigned"}</span></Badge>;
  return <Badge tone="neutral" className={className}><UserRound className="size-3" /><span>{mine ? "My task" : "Self-added"}</span></Badge>;
}

/** On time · Late by 25m · Overdue by 1h 10m · Missed · Done. Nothing while the deadline is still ahead. */
export function OutcomeBadge({ t, className }: { t: Task; className?: string }) {
  const late = durationLabel(t.late_seconds);
  switch (t.outcome) {
    case "on_time": return <Badge tone="success" className={className}><CheckCircle2 className="size-3" /><span>On time</span></Badge>;
    case "done": return <Badge tone="success" className={className}><CheckCircle2 className="size-3" /><span>Done</span></Badge>;
    case "late": return <Badge tone="warning" className={className}><Clock3 className="size-3" /><span>{`Late by ${late}`}</span></Badge>;
    case "overdue": return <Badge tone="danger" className={className}><CircleAlert className="size-3" /><span>{`Overdue by ${late}`}</span></Badge>;
    case "missed": return <Badge tone="danger" className={className}><XCircle className="size-3" /><span>Missed</span></Badge>;
    default: return null;
  }
}

/** The clock: time spent, against the time to spend when there is one, ticking while it runs. */
export function TimeSpent({ t, className, always }: { t: Task; className?: string; always?: boolean }) {
  useTick(!!t.running);
  const s = liveSpent(t); const target = t.target_minutes ? t.target_minutes * 60 : null;
  if (!always && !s && !target && !t.running) return null;
  const pct = target ? Math.min(100, (s / target) * 100) : 0;
  return (
    <span className={cn("inline-flex items-center gap-1.5 text-xs tabular", t.running ? "font-medium text-primary" : "text-fg-muted", className)} title={t.running ? "The clock is running" : "Time spent"}>
      <Timer className={cn("size-3.5", t.running && "animate-pulse")} />
      <span>{target ? `${durationLabel(s)} of ${durationLabel(target)}` : durationLabel(s)}</span>
      {target ? <span aria-hidden className="h-1 w-10 overflow-hidden rounded-full bg-bg-subtle"><span className={cn("block h-full rounded-full", pct >= 100 ? "bg-success" : "bg-primary")} style={{ width: `${pct}%` }} /></span> : null}
    </span>
  );
}

/** The page a task opens (99acres, the leads list…): "Open 99acres.com" for a website, "Open" for a CRM page. */
/** Open a task's link. Pressing Open on your own mandatory 99acres task also tells the server, which ticks it: done, or with
 *  minutes to spend its clock starts (feature 79: a manager's daily 99acres check). The page still opens in a new tab. */
export function TaskLink({ href, task, size = "xs", variant = "ghost", className }: { href: string; task?: Task; size?: "xs" | "sm"; variant?: "ghost" | "secondary"; className?: string }) {
  const rights = useTaskRights(); const refresh = useRefreshTasks(); const toast = useToast();
  const stop = (e: React.SyntheticEvent) => e.stopPropagation();
  let host = ""; try { host = href.startsWith("/") ? "" : new URL(href).hostname.replace(/^www\./, ""); } catch { /* shown as plain "Open" */ }
  const ticks = !!task && !!host && !!task.mandatory && (task.status === "todo" || task.status === "in_progress") && rights.mine(task) && !task.running;
  const opened = (e: React.MouseEvent) => {
    stop(e);
    if (!ticks) return;
    api.post<Task & { ticked: "done" | "started" | null }>(`/api/v1/tasks/${task!.id}/opened`, {}).then((r) => {
      if (!r.ticked) return;
      refresh();
      if (r.ticked === "done") { void taskConfetti(); toast.success("Task done", "You opened 99acres, so it's ticked off."); }
      else toast.success("Clock started", r.target_minutes ? `Press Done after your ${r.target_minutes} minutes on 99acres.` : undefined);
    }).catch(() => { /* the link still opened; they can press Start or Done themselves */ });
  };
  return (
    <Button asChild size={size} variant={variant} className={className} onPointerDown={stop} onClick={opened} title={href}>
      {href.startsWith("/") ? <Link href={href}><ExternalLink /><span>Open</span></Link> : <a href={href} target="_blank" rel="noreferrer"><ExternalLink /><span>Open</span>{host && <span translate="no" className="-ml-1">{host}</span>}</a>}
    </Button>
  );
}

/* ---------- doing ---------- */
/** Everything a task change touches on other screens. */
export function useRefreshTasks() {
  const qc = useQueryClient();
  return React.useCallback(() => {
    for (const k of ["tasks", "tasks-summary", "tasks-summary-badge", "plan-report", "plan-routines", "dashboard", "timeline", "calendar"]) qc.invalidateQueries({ queryKey: [k] });
  }, [qc]);
}

export const startTask = (t: Task) => api.post<Task>(`/api/v1/tasks/${t.id}/timer`, { action: "start" });
export const pauseTask = (t: Task) => api.post<Task>(`/api/v1/tasks/${t.id}/timer`, { action: "pause" });
export const setStatus = (t: Task, status: Task["status"]) => api.patch<Task>(`/api/v1/tasks/${t.id}`, { status });

export type TaskAct = "start" | "pause" | "done" | "reopen";
/** Start, pause, finish or reopen a task, then refresh every screen that shows it. */
export function useTaskAct(onChanged?: (t: Task) => void) {
  const refresh = useRefreshTasks(); const toast = useToast();
  return useMutation({
    mutationFn: ({ t, act }: { t: Task; act: TaskAct }) => act === "start" ? startTask(t) : act === "pause" ? pauseTask(t) : setStatus(t, act === "done" ? "completed" : "todo"),
    onSuccess: (r, { act }) => {
      refresh(); onChanged?.(r);
      if (act === "done") { void taskConfetti(); toast.success("Task done", r.outcome === "late" ? `Late by ${durationLabel(r.late_seconds)}` : r.outcome === "on_time" ? "On time" : undefined); }
    },
    onError: (e) => toast.error("Couldn't update the task", (e as Error).message),
  });
}

/** Start / Pause / Resume and Done, for the person whose task it is. Clicks don't reach the card under them (no drag, no open).
 *  On the board the owner gets no buttons on someone else's mandatory task (so a stray tap can't change their record);
 *  `anyone` (the task's own panel) shows them to the owner too. */
export function TaskButtons({ t, today, onChanged, size = "xs", className, anyone }: { t: Task; today: string; onChanged?: (t: Task) => void; size?: "xs" | "sm" | "md"; className?: string; anyone?: boolean }) {
  const rights = useTaskRights(); const act = useTaskAct(onChanged);
  if (t.status === "completed" || t.status === "missed" || !rights.act(t, today) || (t.mandatory && !anyone && !rights.mine(t))) return null;
  const stop = (e: React.SyntheticEvent) => e.stopPropagation();
  const busy = act.isPending ? act.variables?.act : null;
  const resumed = t.status === "in_progress" || liveSpent(t) > 0;
  return (
    <div className={cn("flex items-center gap-1.5", className)} onPointerDown={stop} onClick={stop} onKeyDown={stop}>
      {t.running
        ? <Button size={size} variant="secondary" loading={busy === "pause"} disabled={!!busy} onClick={() => act.mutate({ t, act: "pause" })}><Pause />Pause</Button>
        : <Button size={size} variant="secondary" loading={busy === "start"} disabled={!!busy} onClick={() => act.mutate({ t, act: "start" })}><Play />{resumed ? "Resume" : "Start"}</Button>}
      <Button size={size} variant="go" loading={busy === "done"} disabled={!!busy} onClick={() => act.mutate({ t, act: "done" })}><Check />Done</Button>
    </div>
  );
}
