"use client";
import { AiMarkBadge } from "@/components/ai/ai-mark";
import { useDictation, type AiMark } from "@/lib/ai";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Calendar, CheckCircle2, Mic, MicOff, Download, FileText, Lock, Mail, Paperclip, Phone, Pin, Play, Plus, Trash2, UploadCloud, X } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { Avatar, Badge, Button, Card, CardBody, CardHeader, ColorChip, ConfirmDialog, EmptyState, Input, SkeletonRows, Textarea, cn, formatDate, formatMoney, timeAgo, useModKey, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { taskConfetti } from "@/lib/confetti";
import { CALL_OUTCOMES, label } from "@/lib/constants";
import { useAccess } from "@/lib/queries";
import type { Call, Deal, EmailMsg, Meeting, Note, Task } from "@/lib/types";
import { useUI } from "../shell/ui-context";
import { OutcomeBadge, SourceBadge, TimeSpent, isoDay, lockedReason, useTaskRights } from "../tasks/plan-kit";
import { CallAiNotes, MeetingRecorder, MeetingRecording } from "./ai-recording";
import { FeedbackBadge, useFeedbackOpener } from "../visits/feedback-form";

export type Scope = { entity: "lead" | "contact" | "company" | "deal"; id: string; label?: string };
const fk = (s: Scope) => ({ [`${s.entity}_id`]: s.id });

function useList<T>(key: string, path: string, s: Scope, extra: Record<string, unknown> = {}, enabled = true) {
  return useQuery({ enabled, queryKey: [key, s.entity, s.id, extra], queryFn: () => api.page<T>(path, { ...fk(s), per_page: 50, ...extra }) });
}
const Loading = () => <SkeletonRows rows={4} />;
const useNotes = (s: Scope) => useList<Note>("notes", "/api/v1/notes", s, { sort: "-created_at" });
const useTasks = (s: Scope) => useList<Task>("tasks", "/api/v1/tasks", s, { sort: "due_at" });
const useMeetings = (s: Scope) => useList<Meeting>("meetings", "/api/v1/meetings", s, { sort: "-starts_at" });
const useDeals = (s: Scope, enabled = true) => useList<Deal>("deals", "/api/v1/deals", s, { sort: "-created_at" }, enabled);
const useFiles = (s: Scope) => useQuery({ queryKey: ["files", s.entity, s.id], queryFn: () => api.get<FileRow[]>("/api/v1/files", fk(s)) });

/** How many of each a lead's Overview holds; the same requests its sections make, so nothing is read twice. */
export function useSectionCounts(s: Scope): Record<string, number | undefined> {
  const { can } = useAccess();
  return { notes: useNotes(s).data?.meta.total, meetings: useMeetings(s).data?.meta.total, tasks: useTasks(s).data?.meta.total, files: useFiles(s).data?.length, deals: useDeals(s, can("deals.read")).data?.meta.total };
}

/** A tab's content, or with a `title`, one section of a lead's Overview: a card with its name, count and main button on top. */
function Pane({ title, count, action, children }: { title?: string; count?: number; action?: React.ReactNode; children: React.ReactNode }) {
  if (!title) return <div className="space-y-4">{action}{children}</div>;
  return (
    <Card>
      <CardHeader className="items-center border-b border-border/60 py-3" title={<>{title}{count !== undefined && <span className="ml-1.5 font-normal text-fg-subtle">({count})</span>}</>} actions={action} />
      <CardBody className="space-y-4">{children}</CardBody>
    </Card>
  );
}

/** `saved`: the note kept on the lead itself, shown above the rest. */
export function NotesTab({ scope, title, saved }: { scope: Scope; title?: string; saved?: string | null }) {
  const q = useNotes(scope); const { can, has } = useAccess(); const qc = useQueryClient(); const toast = useToast();
  const [body, setBody] = React.useState(""); const [del, setDel] = React.useState<string | null>(null); const mod = useModKey();
  const dictation = useDictation((t) => setBody((x) => (x ? `${x} ${t}` : t)));
  const add = useMutation({ mutationFn: () => api.post("/api/v1/notes", { body, ...fk(scope) }), onSuccess: () => { setBody(""); qc.invalidateQueries({ queryKey: ["notes"] }); qc.invalidateQueries({ queryKey: ["timeline"] }); toast.success("Note added"); }, onError: (e) => toast.error("Couldn't add note", (e as Error).message) });
  const pin = useMutation({ mutationFn: (n: Note) => api.patch(`/api/v1/notes/${n.id}`, { pinned: !n.pinned }), onSuccess: () => qc.invalidateQueries({ queryKey: ["notes"] }) });
  const notes = [...(q.data?.data ?? [])].sort((a, b) => Number(b.pinned) - Number(a.pinned));
  return (
    <Pane title={title} count={q.data?.meta.total}>
      {saved && <div className="rounded-xl border border-border bg-surface p-4" data-lead-note><p className="text-xs font-semibold text-fg-muted">Saved with the lead</p><p translate="no" className="mt-1 whitespace-pre-line break-words text-sm">{saved}</p></div>}
      {can("notes.create") && <Card className="p-3"><Textarea value={body} onChange={(e) => setBody(e.target.value)} rows={3} placeholder="Write a note… (visible to your team)" className="border-0 shadow-none focus:ring-0" onKeyDown={(e) => { if ((e.metaKey || e.ctrlKey) && e.key === "Enter" && body.trim()) add.mutate(); }} /><div className="flex items-center justify-between px-1 pt-1"><span className="text-xs text-fg-subtle">{mod === "⌘" ? "⌘↵" : "Ctrl+Enter"} to save</span><span className="flex gap-2">
        {has("ai_assistant") && dictation.supported && <Button size="sm" variant="ghost" aria-pressed={dictation.on} onClick={() => (dictation.on ? dictation.stop() : dictation.start())} data-action="speak">{dictation.on ? <><MicOff /> Stop</> : <><Mic /> Speak</>}</Button>}
        <Button size="sm" onClick={() => { dictation.stop(); add.mutate(); }} disabled={!body.trim()} loading={add.isPending}>Add note</Button></span></div>
        {dictation.error && <p role="alert" className="px-1 pt-1 text-xs text-danger">{dictation.error}</p>}</Card>}
      {q.isLoading ? <Loading /> : !notes.length ? <EmptyState compact icon={<FileText />} title="No notes yet" description="Capture context, decisions and next steps." /> : (
        <ul className="space-y-3">{notes.map((n) => (
          <li key={n.id} className={cn("group rounded-xl border bg-surface p-4", n.pinned ? "border-warning/40 bg-warning-soft/30" : "border-border")}>
            <div className="mb-2 flex items-center justify-between gap-3"><span className="flex items-center gap-2 text-[0.8125rem]"><Avatar name={n.author?.name} size={22} /><span className="font-medium">{n.author?.name ?? "Unknown"}</span><span className="text-fg-subtle">· {timeAgo(n.created_at)}</span>{n.pinned && <Pin className="size-3.5 text-warning" />}</span>
              <span className="flex gap-1 opacity-0 transition-opacity group-hover:opacity-100 focus-within:opacity-100">{can("notes.update") && <Button variant="ghost" size="icon-xs" aria-label={n.pinned ? "Unpin" : "Pin"} onClick={() => pin.mutate(n)}><Pin /></Button>}{can("notes.delete") && <Button variant="ghost" size="icon-xs" aria-label="Delete note" onClick={() => setDel(n.id)}><Trash2 /></Button>}</span></div>
            <p translate="no" className="whitespace-pre-line text-sm leading-relaxed">{n.body}</p>
            <AiMarkBadge ai={(n as { ai?: AiMark }).ai} compact className="mt-1" />
          </li>))}</ul>)}
      <ConfirmDialog open={!!del} onOpenChange={(o) => !o && setDel(null)} title="Delete this note?" description="This can't be undone." confirmLabel="Delete" onConfirm={async () => { await api.delete(`/api/v1/notes/${del}`); qc.invalidateQueries({ queryKey: ["notes"] }); toast.success("Note deleted"); }} />
    </Pane>
  );
}

/** A task in a list. `labels` adds who it's from (Mandatory / My task / From …), how it went and the clock; a mandatory task
 *  always shows its lock label, and its check box only works for its own person on its day. `onOpen` makes the title open it. */
export function TaskRow({ t, onToggle, labels, onOpen }: { t: Task; onToggle: (t: Task) => void; labels?: boolean; onOpen?: (t: Task) => void }) {
  const rights = useTaskRights();
  const done = t.status === "completed"; const missed = t.status === "missed"; const overdue = !done && !missed && t.due_at && new Date(t.due_at) < new Date();
  const locked = missed || !rights.act(t, isoDay(new Date())) || (!!t.mandatory && !rights.mine(t));
  return (
    <li className="group flex items-center gap-3 rounded-lg px-2 py-2.5 hover:bg-surface-hover" data-task={t.id} data-mandatory={t.mandatory ? "true" : undefined}>
      <button onClick={() => !locked && onToggle(t)} disabled={locked} title={locked ? lockedReason(t) : undefined} aria-label={missed ? "Missed" : done ? "Mark as to do" : "Mark complete"} aria-pressed={done}
        className={cn("flex size-5 shrink-0 items-center justify-center rounded-full border-2 transition-all disabled:cursor-not-allowed", missed ? "border-danger text-danger" : done ? "border-success bg-success text-white" : locked ? "border-border-strong opacity-60" : "border-border-strong hover:border-primary")}>
        {done && <CheckCircle2 className="size-5 -m-0.5 fill-success text-white" />}{missed && <X className="size-3.5" />}{!done && !missed && locked && t.mandatory && <Lock className="size-2.5 text-fg-subtle" />}
      </button>
      <div className="min-w-0 flex-1">
        {onOpen ? <button type="button" onClick={() => onOpen(t)} className={cn("block max-w-full truncate text-left text-sm hover:text-primary", done && "text-fg-subtle line-through")}>{t.title}</button>
          : <p className={cn("truncate text-sm", done && "text-fg-subtle line-through")}>{t.title}</p>}
        <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-fg-subtle">
          {(labels || t.mandatory) && <SourceBadge t={t} mine={rights.mine(t)} />}
          {labels && <OutcomeBadge t={t} />}
          {t.due_at && <span className={cn(overdue && "font-medium text-danger")}>{formatDate(t.due_at, "datetime")}</span>}
          {t.kind === "follow_up" && <Badge tone="info">Follow-up</Badge>}
          {labels && <TimeSpent t={t} />}
          <AiMarkBadge ai={(t as { ai?: AiMark }).ai} compact />
        </p>
      </div>
      {t.priority !== "medium" && <Badge tone={t.priority === "urgent" ? "danger" : t.priority === "high" ? "warning" : "neutral"}>{label(t.priority)}</Badge>}
      {t.assignee && <Avatar name={t.assignee.name} size={22} />}
    </li>
  );
}

export function useToggleTask() {
  const qc = useQueryClient(); const toast = useToast();
  return useMutation({ mutationFn: (t: Task) => api.patch(`/api/v1/tasks/${t.id}`, { status: t.status === "completed" ? "todo" : "completed" }),
    onSuccess: (_r, t) => { for (const k of ["tasks", "timeline", "tasks-summary", "tasks-summary-badge", "plan-report", "plan-routines", "dashboard", "calendar"]) qc.invalidateQueries({ queryKey: [k] }); if (t.status !== "completed") { void taskConfetti(); toast.success("Task completed"); } },
    onError: (e) => toast.error("Couldn't update task", (e as Error).message) });
}

export function TasksTab({ scope, title }: { scope: Scope; title?: string }) {
  const q = useTasks(scope); const toggle = useToggleTask(); const ui = useUI(); const { can } = useAccess();
  const tasks = q.data?.data ?? []; const open = tasks.filter((t) => t.status === "todo" || t.status === "in_progress"); const done = tasks.filter((t) => t.status === "completed" || t.status === "missed");
  return (
    <Pane title={title} count={q.data?.meta.total} action={can("tasks.create") && <Button variant="secondary" size="sm" onClick={() => ui.openCreate("task", fk(scope))}><Plus /> Add task</Button>}>
      {q.isLoading ? <Loading /> : !tasks.length ? <EmptyState compact icon={<CheckCircle2 />} title="No tasks" description="Create a task so the next step never slips." /> : (
        <><ul>{open.map((t) => <TaskRow key={t.id} t={t} onToggle={(x) => toggle.mutate(x)} />)}</ul>{done.length > 0 && <details><summary className="cursor-pointer px-2 text-xs font-medium text-fg-subtle">Completed ({done.length})</summary><ul className="mt-2">{done.map((t) => <TaskRow key={t.id} t={t} onToggle={(x) => toggle.mutate(x)} />)}</ul></details>}</>)}
    </Pane>
  );
}

export function EmailsTab({ scope, defaults }: { scope: Scope; defaults: Record<string, unknown> }) {
  const q = useList<EmailMsg>("emails", "/api/v1/emails", scope, { sort: "-created_at" }); const ui = useUI(); const { can } = useAccess(); const [open, setOpen] = React.useState<string | null>(null);
  return (
    <div className="space-y-4">
      {can("emails.create") && <Button variant="secondary" size="sm" onClick={() => ui.openCompose({ ...defaults, [`${scope.entity}_id`]: scope.id })}><Mail /> New email</Button>}
      {q.isLoading ? <Loading /> : !q.data?.data.length ? <EmptyState compact icon={<Mail />} title="No emails yet" description="Emails you send from here — or log — appear on this record." /> : (
        <ul className="divide-y divide-border rounded-xl border border-border bg-surface">{q.data.data.map((e) => (
          <li key={e.id}><button className="flex w-full items-start gap-3 px-4 py-3.5 text-left hover:bg-surface-hover" onClick={() => setOpen(open === e.id ? null : e.id)}>
            <span className={cn("mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-full", e.direction === "inbound" ? "bg-success-soft text-success" : "bg-info-soft text-info")}><Mail className="size-4" /></span>
            <span className="min-w-0 flex-1"><span className="flex items-center justify-between gap-3"><span className="truncate text-sm font-medium">{e.subject}</span><span className="shrink-0 text-xs text-fg-subtle">{timeAgo(e.sent_at ?? e.created_at)}</span></span>
              <span className="mt-0.5 flex items-center gap-2 text-xs text-fg-muted">{e.direction === "inbound" ? `From ${e.from_address}` : `To ${e.to_addresses.join(", ")}`}{e.status === "scheduled" && <Badge tone="warning">Scheduled {formatDate(e.scheduled_at, "datetime")}</Badge>}{e.status === "failed" && <Badge tone="danger">Failed</Badge>}{e.opens > 0 && <Badge tone="success">Opened {e.opens}×</Badge>}</span>
              {open === e.id && <span translate="no" className="mt-3 block whitespace-pre-line rounded-lg bg-bg-subtle p-3 text-[0.8125rem] text-fg-muted">{e.body}</span>}</span></button></li>))}</ul>)}
    </div>
  );
}

/** Plays a call's recording. The server fetches it from the calling provider when asked (its links expire), so nothing is stored. */
function RecordingPlayer({ callId }: { callId: string }) {
  const [src, setSrc] = React.useState<string | null>(null); const [busy, setBusy] = React.useState(false); const [err, setErr] = React.useState<string | null>(null);
  React.useEffect(() => () => { if (src) URL.revokeObjectURL(src); }, [src]);
  const load = async () => {
    setBusy(true); setErr(null);
    try {
      const r = await api.raw("GET", `/api/v1/calls/${callId}/recording`);
      if (!r.ok) { const j = await r.json().catch(() => null); setErr(j?.error?.message ?? "Couldn't load the recording."); return; }
      setSrc(URL.createObjectURL(await r.blob()));
    } catch { setErr("Couldn't load the recording."); } finally { setBusy(false); }
  };
  if (src) return <audio className="mt-2 h-9 w-full max-w-sm" controls autoPlay src={src} aria-label="Call recording" />;
  return (
    <div className="mt-2 flex flex-wrap items-center gap-2">
      <Button variant="secondary" size="xs" onClick={load} loading={busy}><Play /> Play recording</Button>
      {err && <span className="text-xs text-danger">{err}</span>}
    </div>
  );
}

export function CallsTab({ scope }: { scope: Scope }) {
  const q = useList<Call>("calls", "/api/v1/calls", scope, { sort: "-created_at" }); const ui = useUI(); const { can } = useAccess();
  const out = (o: string | null) => CALL_OUTCOMES.find(([k]) => k === o)?.[1];
  return (
    <div className="space-y-4">
      {can("meetings.create") && <Button variant="secondary" size="sm" onClick={() => ui.openCreate("call", fk(scope))}><Phone /> Log or schedule a call</Button>}
      {q.isLoading ? <Loading /> : !q.data?.data.length ? <EmptyState compact icon={<Phone />} title="No calls logged" description="Log calls with an outcome so follow-ups are never missed." /> : (
        <ul className="divide-y divide-border rounded-xl border border-border bg-surface">{q.data.data.map((c) => (
          <li key={c.id} className="flex gap-3 px-4 py-3.5"><span className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-full bg-success-soft text-success"><Phone className="size-4" /></span>
            <div className="min-w-0 flex-1"><p className="flex flex-wrap items-center gap-2 text-sm font-medium">{label(c.direction)} call{c.status === "scheduled" ? <Badge tone="warning">Scheduled {formatDate(c.scheduled_at, "datetime")}</Badge> : c.status === "dialled" ? <><Badge>Not logged</Badge>{can("meetings.update") && <Button size="xs" variant="ghost" onClick={() => ui.openCreate("call", { ...fk(scope), id: c.id, when: c.occurred_at, status: "completed", direction: "outbound" })}>Log it</Button>}</> : c.outcome && <ColorChip color={c.outcome === "not_interested" ? "#ef4444" : c.outcome === "no_answer" ? "#94a3b8" : "#10b981"}>{out(c.outcome)}</ColorChip>}</p>
              {c.notes && <p className="mt-1 text-[0.8125rem] text-fg-muted">{c.notes}</p>}<p className="mt-1 text-xs text-fg-subtle">{c.owner?.name} · {formatDate(c.occurred_at ?? c.scheduled_at, "datetime")}{c.duration_seconds ? ` · ${Math.round(c.duration_seconds / 60)} min` : ""}</p>{c.has_recording && <RecordingPlayer callId={c.id} />}{c.has_recording && <CallAiNotes callId={c.id} initial={c.data?.ai} taskDefaults={fk(scope)} />}</div></li>))}</ul>)}
    </div>
  );
}

/** `visit`: what a new site visit is filled in with; without it the button books any meeting. */
export function MeetingsTab({ scope, title, visit }: { scope: Scope; title?: string; visit?: Record<string, unknown> }) {
  const q = useMeetings(scope); const ui = useUI(); const { can, has } = useAccess(); const qc = useQueryClient(); const toast = useToast();
  const done = useMutation({ mutationFn: (m: Meeting) => api.patch<Meeting>(`/api/v1/meetings/${m.id}`, { status: "completed" }), onSuccess: (m) => { qc.invalidateQueries({ queryKey: ["meetings"] }); qc.invalidateQueries({ queryKey: ["timeline"] }); qc.invalidateQueries({ queryKey: ["tasks"] }); if (m?.feedback?.status === "pending") toast.success("Visit done", "Now add the client's feedback — it takes a minute."); } });
  const sum = useMutation({ mutationFn: (m: Meeting) => api.post<{ summary: string }>("/api/v1/ai/meeting-summary", { meeting_id: m.id }), onError: (e) => toast.error("Couldn't summarize", (e as Error).message) });
  const [summaries, setSummaries] = React.useState<Record<string, string>>({});
  const [recording, setRecording] = React.useState<Meeting | null>(null); const fbOpen = useFeedbackOpener();
  const reload = () => { void qc.invalidateQueries({ queryKey: ["meetings"] }); void qc.invalidateQueries({ queryKey: ["files"] }); void qc.invalidateQueries({ queryKey: ["timeline"] }); };
  return (
    <Pane title={title} count={q.data?.meta.total} action={can("meetings.create") && <Button variant="secondary" size="sm" onClick={() => ui.openCreate("meeting", { ...fk(scope), ...visit })}><Calendar /> {visit ? "New visit" : "Schedule meeting"}</Button>}>
      {q.isLoading ? <Loading /> : !q.data?.data.length ? <EmptyState compact icon={<Calendar />} title="No meetings" description="Schedule a meeting and it'll appear on your calendar." /> : (
        <ul className="divide-y divide-border rounded-xl border border-border bg-surface">{q.data.data.map((m) => (
          <li key={m.id} className="px-4 py-3.5"><div className="flex items-start gap-3"><span className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-full bg-primary-soft text-primary"><Calendar className="size-4" /></span>
            <div className="min-w-0 flex-1"><p className="flex flex-wrap items-center gap-2 text-sm font-medium">{m.title}<Badge tone={m.status === "completed" ? "success" : m.status === "canceled" ? "neutral" : "primary"}>{label(m.status)}</Badge>{m.feedback && <FeedbackBadge stage={m.feedback.stage} label={m.feedback.label} />}</p><p className="mt-0.5 text-xs text-fg-muted">{formatDate(m.starts_at, "datetime")} – {formatDate(m.ends_at, "time")}{m.meeting_url && <> · <a className="text-primary hover:underline" href={m.meeting_url} target="_blank" rel="noreferrer">Join link</a></>}</p>
              {(summaries[m.id] ?? m.summary) && !(m.ai?.status === "done" && !summaries[m.id]) && <p className="mt-2 whitespace-pre-line rounded-lg bg-bg-subtle p-3 text-[0.8125rem] text-fg-muted">{summaries[m.id] ?? m.summary}</p>}
              <MeetingRecording meetingId={m.id} fileId={m.recording_file_id ?? null} ai={m.ai ?? null} taskDefaults={fk(scope)} onChanged={reload} /></div>
            <div className="flex shrink-0 gap-1">{can("meetings.update") && m.status !== "canceled" && <Button variant="ghost" size="xs" onClick={() => setRecording(m)} aria-label="Record this meeting"><Mic /> {m.recording_file_id ? "Record again" : "Record"}</Button>}{m.status === "scheduled" && can("meetings.update") && <Button variant="ghost" size="xs" onClick={() => done.mutate(m)}>Mark done</Button>}{m.feedback && can("meetings.update") && <Button variant={m.feedback.status === "pending" ? "soft" : "ghost"} size="xs" onClick={() => void fbOpen.open(m.feedback!.id)}>{m.feedback.status === "pending" ? "Give feedback" : "Feedback"}</Button>}{has("ai_assistant") && m.summary && <Button variant="ghost" size="xs" loading={sum.isPending} onClick={async () => { const r = await sum.mutateAsync(m); setSummaries((s) => ({ ...s, [m.id]: r.summary })); }}>Summarize</Button>}</div></div></li>))}</ul>)}
      {fbOpen.form}
      {recording && <MeetingRecorder meetingId={recording.id} title={recording.title} open={!!recording} onOpenChange={(o) => !o && setRecording(null)} onSaved={reload} />}
    </Pane>
  );
}

export function DealsTab({ scope, title }: { scope: Scope; title?: string }) {
  const q = useDeals(scope); const ui = useUI(); const { can } = useAccess();
  const defaults = { ...fk(scope), ...(scope.entity === "lead" ? { _lead_label: scope.label } : { _company_label: scope.label }) };
  return (
    <Pane title={title} count={q.data?.meta.total} action={can("deals.create") && <Button variant="secondary" size="sm" onClick={() => ui.openCreate("deal", defaults)}><Plus /> New deal</Button>}>
      {q.isLoading ? <Loading /> : !q.data?.data.length ? <EmptyState compact title="No deals" description="Deals linked to this record show up here." /> : (
        <ul className="divide-y divide-border rounded-xl border border-border bg-surface">{q.data.data.map((d) => <li key={d.id}><Link href={`/app/deals/${d.id}`} className="flex items-center justify-between gap-3 px-4 py-3.5 hover:bg-surface-hover"><span className="min-w-0"><span className="block truncate text-sm font-medium">{d.name}</span><span className="text-xs text-fg-muted">{d.expected_close_date ? `Close ${formatDate(d.expected_close_date + "T00:00:00")}` : "No close date"}</span></span><span className="flex items-center gap-3"><ColorChip color={d.stage.color}>{d.stage.name}</ColorChip><span className="tabular text-sm font-semibold">{formatMoney(d.value, d.currency)}</span></span></Link></li>)}</ul>)}
    </Pane>
  );
}

type FileRow = { id: string; filename: string; size_bytes: number; mime_type: string; created_at: string; uploader: { name: string } | null };
export function FilesTab({ scope, title }: { scope: Scope; title?: string }) {
  const q = useFiles(scope); const qc = useQueryClient(); const toast = useToast(); const { can } = useAccess();
  const [drag, setDrag] = React.useState(false); const [busy, setBusy] = React.useState(false); const input = React.useRef<HTMLInputElement>(null); const [del, setDel] = React.useState<FileRow | null>(null);
  const upload = async (files: FileList | File[]) => {
    setBusy(true);
    for (const f of Array.from(files)) { const fd = new FormData(); fd.append("file", f); for (const [k, v] of Object.entries(fk(scope))) fd.append(k, v as string); try { await api.upload("/api/v1/files", fd); } catch (e) { toast.error(`Couldn't upload ${f.name}`, (e as Error).message); } }
    setBusy(false); qc.invalidateQueries({ queryKey: ["files"] }); qc.invalidateQueries({ queryKey: ["timeline"] });
  };
  const open = async (f: FileRow) => { const r = await api.get<{ url: string }>(`/api/v1/files/${f.id}/url`); window.open(r.url, "_blank"); };
  const size = (b: number) => (b > 1e6 ? `${(b / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(b / 1e3))} KB`);
  return (
    <Pane title={title} count={q.data?.length}>
      {can("files.create") && <div onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)} onDrop={(e) => { e.preventDefault(); setDrag(false); upload(e.dataTransfer.files); }} className={cn("flex flex-col items-center gap-2 rounded-xl border-2 border-dashed p-6 text-center transition-colors", drag ? "border-primary bg-primary-soft/40" : "border-border")}>
        <UploadCloud className="size-6 text-fg-subtle" /><p className="text-sm text-fg-muted">Drag files here or <button className="font-medium text-primary hover:underline" onClick={() => input.current?.click()}>browse</button></p><p className="text-xs text-fg-subtle">PDF, images, Office docs, CSV — up to 25 MB</p>
        <input ref={input} type="file" multiple hidden onChange={(e) => e.target.files && upload(e.target.files)} />{busy && <p className="text-xs text-primary">Uploading…</p>}</div>}
      {q.isLoading ? <Loading /> : !q.data?.length ? <EmptyState compact icon={<Paperclip />} title="No files" description="Attach contracts, proposals and more." /> : (
        <ul className="divide-y divide-border rounded-xl border border-border bg-surface">{q.data.map((f) => <li key={f.id} className="flex items-center gap-3 px-4 py-3"><FileText className="size-5 shrink-0 text-fg-subtle" /><div className="min-w-0 flex-1"><p className="truncate text-sm font-medium">{f.filename}</p><p className="text-xs text-fg-subtle">{size(f.size_bytes)} · {f.uploader?.name} · {timeAgo(f.created_at)}</p></div><Button variant="ghost" size="icon-sm" aria-label={`Download ${f.filename}`} onClick={() => open(f)}><Download /></Button>{can("files.delete") && <Button variant="ghost" size="icon-sm" aria-label="Delete file" onClick={() => setDel(f)}><Trash2 /></Button>}</li>)}</ul>)}
      <ConfirmDialog open={!!del} onOpenChange={(o) => !o && setDel(null)} title={`Delete ${del?.filename}?`} description="The file will no longer be accessible." confirmLabel="Delete" onConfirm={async () => { await api.delete(`/api/v1/files/${del!.id}`); qc.invalidateQueries({ queryKey: ["files"] }); toast.success("File deleted"); }} />
    </Pane>
  );
}
export { Input };
