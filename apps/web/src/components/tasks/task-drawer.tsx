"use client";
/** One task, opened from Today's Plan: who it's for and who gave it, its deadline, when it was started and finished, how late
 *  it was and the time spent. Its own person starts, pauses and finishes it here. A mandatory task from the owner says so and
 *  has no Edit or Delete for staff; the owner and admins can still fix one person's copy. */
import { Lock, PencilLine, RotateCcw, Trash2 } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { Badge, Button, ConfirmDialog, Drawer, Field, Input, Select, Textarea, cn, formatDate, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { PRIORITIES, label } from "@/lib/constants";
import type { Task } from "@/lib/types";
import { MemberSelect, fromLocalInput, toLocalInput } from "../forms/fields";
import { OutcomeBadge, SourceBadge, TaskButtons, TaskLink, TimeSpent, durationLabel, useRefreshTasks, useTaskAct, useTaskRights } from "./plan-kit";

const PATH: Record<string, string> = { lead: "leads", contact: "contacts", company: "companies", deal: "deals" };
const STATUS_WORD: Record<Task["status"], string> = { todo: "To do", in_progress: "In progress", completed: "Completed", missed: "Missed" };

function Fact({ label: l, children }: { label: string; children: React.ReactNode }) {
  return <div className="min-w-0"><dt className="text-xs font-medium text-fg-subtle">{l}</dt><dd className="mt-0.5 text-sm">{children}</dd></div>;
}

function EditForm({ t, onDone }: { t: Task; onDone: (t: Task | null) => void }) {
  const toast = useToast(); const refresh = useRefreshTasks();
  const [v, setV] = React.useState({ title: t.title, due_at: toLocalInput(t.due_at), priority: t.priority, assignee_id: t.assignee_id, description: t.description ?? "" });
  const [busy, setBusy] = React.useState(false); const [err, setErr] = React.useState<string | null>(null);
  const save = async (e: React.FormEvent) => {
    e.preventDefault(); if (!v.title.trim()) { setErr("Give the task a title"); return; }
    setBusy(true); setErr(null);
    try {
      const r = await api.patch<Task>(`/api/v1/tasks/${t.id}`, { title: v.title.trim(), due_at: fromLocalInput(v.due_at), priority: v.priority, assignee_id: v.assignee_id, description: v.description.trim() || null });
      refresh(); toast.success("Task updated"); onDone(r);
    } catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
  };
  return (
    <form onSubmit={save} className="space-y-4">
      <Field label="Title" required><Input value={v.title} onChange={(e) => setV({ ...v, title: e.target.value })} autoFocus /></Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Deadline"><Input type="datetime-local" value={v.due_at} onChange={(e) => setV({ ...v, due_at: e.target.value })} /></Field>
        <Field label="Priority"><Select value={v.priority} onValueChange={(p) => setV({ ...v, priority: p as Task["priority"] })} options={PRIORITIES.map(([value, l]) => ({ value, label: l }))} /></Field>
      </div>
      {!t.mandatory && <Field label="For"><MemberSelect value={v.assignee_id} onChange={(a) => setV({ ...v, assignee_id: a })} /></Field>}
      <Field label="Details"><Textarea rows={4} value={v.description} onChange={(e) => setV({ ...v, description: e.target.value })} placeholder="Steps, notes or a phone script…" /></Field>
      {err && <p role="alert" className="text-[0.8125rem] text-danger">{err}</p>}
      <div className="flex justify-end gap-2"><Button type="button" variant="secondary" onClick={() => onDone(null)}>Cancel</Button><Button type="submit" loading={busy}>Save changes</Button></div>
    </form>
  );
}

export function TaskDrawer({ task, onClose, today, tz }: { task: Task | null; onClose: () => void; today: string; tz?: string }) {
  const [cur, setCur] = React.useState<Task | null>(task);
  const [editing, setEditing] = React.useState(false); const [del, setDel] = React.useState(false);
  React.useEffect(() => { if (task) setCur(task); setEditing(false); }, [task]);
  const rights = useTaskRights(); const refresh = useRefreshTasks(); const toast = useToast();
  const act = useTaskAct((r) => setCur(r));
  const t = cur;
  const reopen = t && t.status === "completed" && rights.act(t, today) && (!t.mandatory || rights.mine(t) || rights.ceo);
  const fixMissed = t && t.status === "missed" && rights.ceo;
  const footer = t && !editing ? (
    <div className="flex w-full flex-wrap items-center gap-2">
      {rights.remove(t) && <Button variant="ghost" size="sm" className="text-danger" onClick={() => setDel(true)}><Trash2 />Delete</Button>}
      {rights.edit(t) && <Button variant="ghost" size="sm" onClick={() => setEditing(true)}><PencilLine />Edit</Button>}
      <span className="ml-auto flex items-center gap-2">
        {reopen && <Button variant="secondary" size="sm" loading={act.isPending} onClick={() => act.mutate({ t, act: "reopen" })}><RotateCcw />Reopen</Button>}
        {fixMissed && <Button variant="secondary" size="sm" loading={act.isPending} onClick={() => act.mutate({ t, act: "done" })} title="Counts as done late">Mark done anyway</Button>}
        <TaskButtons t={t} today={today} size="sm" anyone onChanged={setCur} />
      </span>
    </div>
  ) : undefined;
  return (
    <Drawer open={!!task} onOpenChange={(o) => !o && onClose()} title={t?.title ?? ""} description={t ? STATUS_WORD[t.status] : undefined} width={520} footer={footer}>
      {t && (editing ? <EditForm t={t} onDone={(r) => { if (r) setCur(r); setEditing(false); }} /> : (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center gap-1.5">
            <SourceBadge t={t} mine={rights.mine(t)} />
            <OutcomeBadge t={t} />
            {t.running && <Badge tone="primary" dot>Clock running</Badge>}
            {t.priority !== "medium" && <Badge tone={t.priority === "urgent" ? "danger" : t.priority === "high" ? "warning" : "neutral"}>{label(t.priority)}</Badge>}
            {t.kind !== "task" && <Badge tone="outline">{label(t.kind)}</Badge>}
          </div>
          {t.mandatory && (
            <div className="flex gap-3 rounded-xl border border-warning/40 bg-warning-soft/40 p-3.5 text-[0.8125rem]">
              <Lock className="mt-0.5 size-4 shrink-0 text-warning" />
              {rights.ceo
                ? <p>This is a mandatory daily task. Changes here are for this one copy only. To change it for everyone, go to <Link href="/app/tasks?tab=routines" className="font-medium text-primary hover:underline">Mandatory tasks</Link>.</p>
                : <p>This is a mandatory task from the owner. You can start it and mark it done, but you can&apos;t delete or change it. If it isn&apos;t done today, it counts as missed.</p>}
            </div>)}
          {t.link && <TaskLink href={t.link} task={t} size="sm" variant="secondary" />}
          <dl className="grid grid-cols-2 gap-x-4 gap-y-3.5">
            <Fact label="For">{t.assignee?.name ?? "Nobody yet"}</Fact>
            <Fact label="Given by">{t.mandatory ? "Owner (mandatory)" : t.source === "own" ? (rights.mine(t) ? "You (your own task)" : "Self-added") : t.created_by_name ?? "—"}</Fact>
            <Fact label="Deadline">{t.due_at ? formatDate(t.due_at, "datetime", tz) : "No deadline"}</Fact>
            <Fact label="Result">{t.outcome && t.outcome !== "pending" ? <OutcomeBadge t={t} /> : <span className="text-fg-muted">{t.outcome === "pending" ? "Not due yet" : "—"}</span>}</Fact>
            <Fact label="Started">{t.started_at ? formatDate(t.started_at, "datetime", tz) : <span className="text-fg-muted">Not started</span>}</Fact>
            <Fact label="Finished">{t.completed_at ? formatDate(t.completed_at, "datetime", tz) : <span className="text-fg-muted">Not yet</span>}</Fact>
            <Fact label="Time spent"><TimeSpent t={t} always /></Fact>
            {t.outcome === "late" || t.outcome === "overdue" ? <Fact label={t.outcome === "late" ? "Finished late by" : "Overdue by"}><span className="text-danger">{durationLabel(t.late_seconds)}</span></Fact>
              : <Fact label="Priority">{label(t.priority)}</Fact>}
          </dl>
          {t.description && <div><h3 className="mb-1 text-xs font-medium text-fg-subtle">Details</h3><p translate="no" className="whitespace-pre-line text-sm leading-relaxed">{t.description}</p></div>}
          {t.related.length > 0 && (
            <div><h3 className="mb-1.5 text-xs font-medium text-fg-subtle">Linked to</h3>
              <ul className="flex flex-wrap gap-1.5">{t.related.map((r) => <li key={r.type + r.id}><Link href={`/app/${PATH[r.type]}/${r.id}`} className={cn("inline-flex rounded-full border border-border px-2.5 py-1 text-xs hover:border-primary hover:text-primary")}><span className="mr-1 text-fg-subtle">{label(r.type)}</span><span translate="no">{r.label}</span></Link></li>)}</ul>
            </div>)}
        </div>))}
      <ConfirmDialog open={del} onOpenChange={setDel} title="Delete this task?" description={t?.mandatory ? "This removes this person's copy for this day only, and it won't count against them. The mandatory task itself stays." : "This can't be undone."} confirmLabel="Delete"
        onConfirm={async () => { if (!t) return; await api.delete(`/api/v1/tasks/${t.id}`); refresh(); toast.success("Task deleted"); onClose(); }} />
    </Drawer>
  );
}
