"use client";
/** Mandatory tasks, the owner's side of Today's Plan: daily tasks such as time on 99acres or the day's lead follow-ups that land
 *  on each person's plan every working day by themselves, locked. The owner and admins add, change, pause and remove them here;
 *  a change reaches today's copies nobody has started yet. */
import { useQuery } from "@tanstack/react-query";
import { CalendarDays, CircleCheck, Clock3, Lightbulb, Link2, Lock, PencilLine, Plus, Timer, Trash2, Users } from "lucide-react";
import * as React from "react";
import { ApiError, Badge, Button, Card, Checkbox, ConfirmDialog, Dialog, DialogContent, DialogFooter, EmptyState, ErrorState, Field, Input, Progress, Segmented, Select, SkeletonRows, Switch, Textarea, cn, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { PRIORITIES, label } from "@/lib/constants";
import { NAV, navActive } from "@/lib/nav";
import { useMembers } from "@/lib/queries";
import type { Task, TaskRoutine } from "@/lib/types";
import { addDays, clockLabel, dayShort, useRefreshTasks } from "./plan-kit";

type RMeta = { roles: { key: string; name: string }[]; working_days: string[]; end_time: string; portal_url: string | null; timezone: string; today: string };
type Draft = { id?: string; title: string; description: string; assign_mode: TaskRoutine["assign_mode"]; role_keys: string[]; user_ids: string[]; days: string[]; due_time: string; target_minutes: string; priority: Task["priority"]; link: string; active: boolean };
const WEEK = [["mon", "Mon"], ["tue", "Tue"], ["wed", "Wed"], ["thu", "Thu"], ["fri", "Fri"], ["sat", "Sat"], ["sun", "Sun"]] as const;

/** Words joined with commas, each in its own piece so the screen's language can translate every one. */
function Joined({ words, sep = ", ", keep }: { words: string[]; sep?: string; keep?: boolean }) {
  return <>{words.map((w, i) => <React.Fragment key={i}>{i > 0 && <span aria-hidden>{sep}</span>}<span translate={keep ? "no" : undefined}>{w}</span></React.Fragment>)}</>;
}
/** Mon – Sat · Mon, Wed, Fri · Every day */
function DaysText({ days }: { days: string[] }) {
  if (days.length === 7) return <span>Every day</span>;
  const idx = days.map((d) => WEEK.findIndex(([k]) => k === d)).filter((i) => i >= 0).sort((a, b) => a - b);
  if (idx.length > 2 && idx.every((v, i) => !i || v === idx[i - 1] + 1)) return <Joined words={[WEEK[idx[0]][1], WEEK[idx[idx.length - 1]][1]]} sep=" – " />;
  return <Joined words={idx.map((i) => WEEK[i][1])} />;
}
function WhoText({ r, roles }: { r: TaskRoutine; roles: RMeta["roles"] }) {
  if (r.assign_mode === "everyone") return <span>Everyone</span>;
  if (r.assign_mode === "roles") return r.role_keys.length ? <Joined words={r.role_keys.map((k) => roles.find((x) => x.key === k)?.name ?? label(k))} /> : <span>No role picked</span>;
  return r.people.length ? <Joined words={r.people.map((p) => p.name)} keep /> : <span>Nobody picked</span>;
}
/** Where a task's link goes: the page's menu name ("Leads") for a CRM page, the site ("99acres.com") for a website. */
function LinkPlace({ link }: { link: string }) {
  if (link.startsWith("/")) {
    const path = link.split(/[?#]/)[0];
    const page = NAV.filter((n) => n.href !== "/app" && navActive(n.href, path)).sort((a, b) => b.href.length - a.href.length)[0];
    return page ? <span className="truncate">{page.label}</span> : <span className="truncate" translate="no">{link}</span>;
  }
  let host = link; try { host = new URL(link).hostname.replace(/^www\./, ""); } catch { /* shown as typed */ }
  return <span className="truncate" translate="no">{host}</span>;
}

/** A 99acres link (or the workspace's own 99acres page): the task ticks itself when its person presses Open on it. Same rule as the server. */
function portalLink(link: string | null | undefined, portal: string | null) {
  if (!link || !/^https?:/.test(link)) return false;
  const h = (u: string) => { try { return new URL(u).hostname.replace(/^www\./, ""); } catch { return ""; } };
  const host = h(link);
  return [ "99acres.com", portal ? h(portal) : "" ].some((x) => !!x && (host === x || host.endsWith(`.${x}`)));
}

/** Ready-made ideas for the first mandatory tasks, each one click away from the form. */
const ideas = (m: RMeta): Partial<Draft>[] => [
  ...(m.roles.some((r) => r.key === "manager") ? [{ title: "Managers: open and check 99acres", description: "Open 99acres, check the new enquiries and that each one has reached the CRM. It ticks itself when you press Open 99acres on this task.", assign_mode: "roles" as const, role_keys: ["manager"], due_time: "11:00", link: m.portal_url || "https://www.99acres.com/" }] : []),
  { title: "Spend 30 minutes on 99acres", description: "Check new enquiries, reply to buyers and refresh your listings.", target_minutes: "30", due_time: "11:00", link: m.portal_url || "https://www.99acres.com/" },
  { title: "Follow up with every lead due today", description: "Call or WhatsApp each lead whose follow-up is today, and set the next date.", due_time: "13:00", link: "/app/leads" },
  { title: "Reply to all new WhatsApp messages", description: "Open each lead with an unread WhatsApp message and reply.", due_time: "17:00", link: "/app/leads" },
  { title: "Update today's lead statuses before you leave", due_time: m.end_time || "19:00", link: "/app/leads" },
];

const blank = (m: RMeta): Draft => ({ title: "", description: "", assign_mode: "everyone", role_keys: [], user_ids: [], days: [...m.working_days], due_time: "11:00", target_minutes: "", priority: "high", link: "", active: true });
const toDraft = (r: TaskRoutine): Draft => ({ id: r.id, title: r.title, description: r.description ?? "", assign_mode: r.assign_mode, role_keys: r.role_keys, user_ids: r.user_ids, days: r.days, due_time: r.due_time, target_minutes: r.target_minutes ? String(r.target_minutes) : "", priority: r.priority, link: r.link ?? "", active: r.active });

/** What the owner is told after saving: whose plan it reached today, or when it starts. */
function reach(r: TaskRoutine, today: string) {
  const n = r.made_today ?? 0;
  if (n > 0) return `${n === 1 ? "Added to 1 person's plan for today." : `Added to ${n} people's plans for today.`}${r.made_late ? " Today's deadline had passed, so today it's due by 11:59 PM." : ""}`;
  if (!r.active) return "It's paused, so nobody gets it until you turn it back on.";
  if (r.next_on && r.next_on > today) return r.next_on === addDays(today, 1) ? "It starts tomorrow." : `It starts on ${dayShort(r.next_on)}.`;
  return undefined;
}

function RoutineDialog({ draft, meta, onClose, onSaved }: { draft: Draft | null; meta: RMeta; onClose: () => void; onSaved: (r: TaskRoutine, created: boolean) => void }) {
  const [v, setV] = React.useState<Draft | null>(draft);
  const [errors, setErrors] = React.useState<Record<string, string>>({}); const [formError, setFormError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false); const [find, setFind] = React.useState("");
  const members = useMembers();
  React.useEffect(() => { setV(draft); setErrors({}); setFormError(null); setFind(""); }, [draft]);
  if (!v) return null;
  const set = <K extends keyof Draft>(k: K, x: Draft[K]) => { setV({ ...v, [k]: x }); setErrors((e) => ({ ...e, [k]: "" })); };
  const toggle = (k: "role_keys" | "user_ids" | "days", x: string) => set(k, v[k].includes(x) ? v[k].filter((y) => y !== x) : [...v[k], x]);
  const people = (members.data ?? []).filter((m) => m.status === "active" && (!find || m.name.toLowerCase().includes(find.toLowerCase())));
  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    const errs: Record<string, string> = {};
    if (!v.title.trim()) errs.title = "Give it a title";
    if (!v.days.length) errs.days = "Pick at least one day";
    if (v.assign_mode === "roles" && !v.role_keys.length) errs.role_keys = "Pick at least one role";
    if (v.assign_mode === "people" && !v.user_ids.length) errs.user_ids = "Pick at least one person";
    if (Object.keys(errs).length) { setErrors(errs); return; }
    setBusy(true); setFormError(null);
    const body = { title: v.title.trim(), description: v.description.trim() || null, assign_mode: v.assign_mode, role_keys: v.role_keys, user_ids: v.user_ids, days: v.days, due_time: v.due_time,
      target_minutes: v.target_minutes ? Number(v.target_minutes) : null, priority: v.priority, link: v.link.trim() || null, active: v.active };
    try {
      const r = v.id ? await api.patch<TaskRoutine>(`/api/v1/plan/routines/${v.id}`, body) : await api.post<TaskRoutine>("/api/v1/plan/routines", body);
      onSaved(r, !v.id);
    } catch (x) {
      const d = x instanceof ApiError ? x.details ?? {} : {};
      setErrors(d); setFormError(Object.keys(d).length ? null : (x as Error).message);
    } finally { setBusy(false); }
  };
  return (
    <Dialog open={!!draft} onOpenChange={(o) => !o && onClose()}>
      <DialogContent size="lg" title={v.id ? "Change mandatory task" : "New mandatory task"} description="It shows up on each person's plan every day you pick, locked: they can start it and mark it done, but not delete or change it.">
        <form onSubmit={save} className="space-y-5">
          <Field label="Task" required error={errors.title}><Input value={v.title} onChange={(e) => set("title", e.target.value)} placeholder="Spend 30 minutes on 99acres" autoFocus invalid={!!errors.title} /></Field>
          <Field label="Who does it" error={errors.role_keys || errors.user_ids}>
            <Segmented size="sm" value={v.assign_mode} onChange={(m) => set("assign_mode", m)} options={[{ value: "everyone", label: "Everyone" }, { value: "roles", label: "By role" }, { value: "people", label: "Pick people" }]} />
            {v.assign_mode === "everyone" && <p className="mt-2 text-xs text-fg-subtle">Everyone in the team who works on tasks, except the owner.</p>}
            {v.assign_mode === "roles" && (
              <div className="mt-3 flex flex-wrap gap-2">{meta.roles.map((r) => (
                <label key={r.key} className={cn("flex cursor-pointer items-center gap-2 rounded-full border px-3 py-1.5 text-[0.8125rem]", v.role_keys.includes(r.key) ? "border-primary bg-primary-soft text-primary" : "border-border")}>
                  <Checkbox checked={v.role_keys.includes(r.key)} onCheckedChange={() => toggle("role_keys", r.key)} aria-label={r.name} /><span>{r.name}</span></label>))}</div>)}
            {v.assign_mode === "people" && (
              <div className="mt-3 rounded-xl border border-border">
                {(members.data?.length ?? 0) > 8 && <div className="border-b border-border p-2"><Input value={find} onChange={(e) => setFind(e.target.value)} placeholder="Find a person…" aria-label="Find a person" /></div>}
                <ul className="max-h-56 overflow-y-auto p-1.5">{people.map((m) => (
                  <li key={m.user_id}><label className="flex cursor-pointer items-center gap-3 rounded-lg px-2 py-1.5 hover:bg-surface-hover">
                    <Checkbox checked={v.user_ids.includes(m.user_id)} onCheckedChange={() => toggle("user_ids", m.user_id)} aria-label={m.name} />
                    <span className="min-w-0 flex-1 truncate text-sm" translate="no">{m.name}</span><span className="text-xs text-fg-subtle">{m.role.name}</span></label></li>))}
                  {!people.length && <li className="px-2 py-3 text-center text-xs text-fg-subtle">Nobody matches.</li>}</ul>
              </div>)}
          </Field>
          <Field label="Days" error={errors.days} hint="Holidays, weekly offs and approved full-day leave are skipped by themselves.">
            <div className="flex flex-wrap gap-1.5">{WEEK.map(([k, l]) => (
              <button key={k} type="button" aria-pressed={v.days.includes(k)} onClick={() => toggle("days", k)}
                className={cn("h-9 min-w-12 rounded-full border px-3 text-[0.8125rem] font-medium transition-colors", v.days.includes(k) ? "border-primary bg-primary text-primary-fg" : "border-border text-fg-muted hover:border-border-strong")}>{l}</button>))}</div>
          </Field>
          <div className="grid gap-4 sm:grid-cols-3">
            <Field label="Done by" error={errors.due_time} hint="After this it's late."><Input type="time" value={v.due_time} onChange={(e) => set("due_time", e.target.value)} invalid={!!errors.due_time} /></Field>
            <Field label="Time to spend (minutes)" error={errors.target_minutes}><Input type="number" min={1} max={600} inputMode="numeric" value={v.target_minutes} onChange={(e) => set("target_minutes", e.target.value)} placeholder="Optional" /></Field>
            <Field label="Priority"><Select value={v.priority} onValueChange={(p) => set("priority", p as Task["priority"])} options={PRIORITIES.map(([value, l]) => ({ value, label: l }))} /></Field>
          </div>
          <Field label="Link to open" error={errors.link} hint={portalLink(v.link, meta.portal_url) ? (v.target_minutes ? "A 99acres link: pressing Open on the task starts its clock by itself. They press Done after." : "A 99acres link: pressing Open on the task marks it done by itself.") : "A website like https://www.99acres.com, or a CRM page like /app/leads."}><Input value={v.link} onChange={(e) => set("link", e.target.value)} placeholder="https://www.99acres.com/" invalid={!!errors.link} /></Field>
          <Field label="Steps or notes"><Textarea rows={3} value={v.description} onChange={(e) => set("description", e.target.value)} placeholder="What a good job looks like, in a line or two" /></Field>
          {formError && <p role="alert" className="text-[0.8125rem] text-danger">{formError}</p>}
          <DialogFooter><Button type="button" variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" loading={busy}>{v.id ? "Save changes" : "Add mandatory task"}</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function RoutineCard({ r, meta, onEdit, onDelete, onActive }: { r: TaskRoutine; meta: RMeta; onEdit: () => void; onDelete: () => void; onActive: (on: boolean) => void }) {
  const starts = r.active && r.next_on && r.next_on > meta.today && !r.today.total;
  return (
    <Card className={cn("relative overflow-hidden p-4 pl-5", !r.active && "opacity-70")} data-routine={r.id}>
      <span aria-hidden className={cn("absolute inset-y-0 left-0 w-1", r.active ? "bg-warning" : "bg-border-strong")} />
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <p className="flex items-center gap-2 font-medium"><Lock className="size-4 shrink-0 text-warning" /><span>{r.title}</span>{!r.active && <Badge tone="neutral">Paused</Badge>}{r.priority !== "high" && <Badge tone={r.priority === "urgent" ? "danger" : "neutral"}>{label(r.priority)}</Badge>}</p>
          <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1.5 text-[0.8125rem] text-fg-muted">
            <li className="inline-flex items-center gap-1.5"><Users className="size-3.5" /><span><WhoText r={r} roles={meta.roles} /></span></li>
            <li className="inline-flex items-center gap-1.5"><CalendarDays className="size-3.5" /><span><DaysText days={r.days} /></span></li>
            <li className="inline-flex items-center gap-1.5"><Clock3 className="size-3.5" /><span>{`Done by ${clockLabel(r.due_time)}`}</span></li>
            {r.target_minutes ? <li className="inline-flex items-center gap-1.5"><Timer className="size-3.5" /><span>{`${r.target_minutes} min`}</span></li> : null}
            {r.link && <li className="inline-flex min-w-0 items-center gap-1.5" title={r.link}><Link2 className="size-3.5" /><LinkPlace link={r.link} /></li>}
            {portalLink(r.link, meta.portal_url) && <li className="inline-flex items-center gap-1.5 text-success"><CircleCheck className="size-3.5" /><span>{r.target_minutes ? "Clock starts on Open" : "Ticks itself on Open"}</span></li>}
          </ul>
          {r.description && <p className="mt-2 line-clamp-2 text-[0.8125rem] text-fg-subtle">{r.description}</p>}
        </div>
        <label className="flex items-center gap-2 text-xs font-medium text-fg-muted"><span>{r.active ? "On" : "Off"}</span><Switch checked={r.active} onCheckedChange={onActive} aria-label={r.active ? "Pause this mandatory task" : "Turn this mandatory task back on"} /></label>
      </div>
      <div className="mt-3.5 flex flex-wrap items-center justify-between gap-3 border-t border-border pt-3">
        {r.today.total > 0 ? (
          <div className="flex min-w-[200px] flex-1 items-center gap-3 sm:max-w-sm"><span className="text-xs font-medium text-fg-muted">Today</span><Progress value={r.today.done} max={r.today.total} tone={r.today.done === r.today.total ? "success" : "primary"} className="flex-1" label="Done today" /><span className="text-xs tabular text-fg-muted">{`${r.today.done} of ${r.today.total} done`}</span></div>
        ) : <p className="text-xs text-fg-subtle">{!r.active ? "Paused. Nobody gets it until you turn it back on." : starts ? (r.next_on === addDays(meta.today, 1) ? "Starts tomorrow" : `Starts on ${dayShort(r.next_on!)}`) : "Nobody has it today."}</p>}
        <div className="flex items-center gap-1"><Button variant="ghost" size="sm" onClick={onEdit}><PencilLine />Change</Button><Button variant="ghost" size="sm" className="text-danger" onClick={onDelete}><Trash2 />Remove</Button></div>
      </div>
    </Card>
  );
}

export function RoutinesView() {
  const q = useQuery({ queryKey: ["plan-routines"], queryFn: () => api.page<TaskRoutine>("/api/v1/plan/routines") });
  const meta = q.data?.meta as unknown as RMeta | undefined;
  const [draft, setDraft] = React.useState<Draft | null>(null); const [del, setDel] = React.useState<TaskRoutine | null>(null);
  const toast = useToast(); const refresh = useRefreshTasks();
  const rows = q.data?.data ?? [];
  if (q.isError) return <ErrorState compact onRetry={() => q.refetch()} />;
  if (!meta) return <SkeletonRows rows={4} />;
  const saved = (r: TaskRoutine, created: boolean) => { setDraft(null); refresh(); toast.success(created ? "Mandatory task added" : "Mandatory task saved", reach(r, meta.today)); };
  const setActive = async (r: TaskRoutine, active: boolean) => {
    try { const x = await api.patch<TaskRoutine>(`/api/v1/plan/routines/${r.id}`, { active }); refresh(); toast.success(active ? "Turned back on" : "Paused", active ? reach(x, meta.today) : "Today's copies nobody has started are taken off the plans."); }
    catch (e) { toast.error("Couldn't change it", (e as Error).message); }
  };
  const used = new Set(rows.map((r) => r.title.toLowerCase()));
  const left = ideas(meta).filter((i) => !used.has(i.title!.toLowerCase()));
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <p className="max-w-2xl text-[0.8125rem] text-fg-muted">Mandatory tasks land on each person&apos;s plan every day you pick, with a <span className="inline-flex items-center gap-0.5 font-medium text-warning"><Lock className="size-3" />Mandatory</span> label. They can start them and mark them done, but they can&apos;t delete or change them. One not done by the end of its day counts as missed.</p>
        <Button onClick={() => setDraft(blank(meta))}><Plus />New mandatory task</Button>
      </div>
      {!rows.length ? (
        <EmptyState icon={<Lock />} title="No mandatory tasks yet" description="Add the work every person must do each day. Start from an idea below, or write your own." action={<Button onClick={() => setDraft(blank(meta))}><Plus />New mandatory task</Button>} />
      ) : <div className="grid gap-3 xl:grid-cols-2">{rows.map((r) => <RoutineCard key={r.id} r={r} meta={meta} onEdit={() => setDraft(toDraft(r))} onDelete={() => setDel(r)} onActive={(on) => setActive(r, on)} />)}</div>}
      {left.length > 0 && (
        <section aria-label="Ideas">
          <h3 className="mb-2 flex items-center gap-1.5 text-[0.8125rem] font-semibold text-fg-muted"><Lightbulb className="size-4" />Ideas</h3>
          <div className="flex flex-wrap gap-2">{left.map((i) => <Button key={i.title} variant="secondary" size="sm" onClick={() => setDraft({ ...blank(meta), ...i })}><Plus /><span>{i.title}</span></Button>)}</div>
        </section>)}
      <RoutineDialog draft={draft} meta={meta} onClose={() => setDraft(null)} onSaved={saved} />
      <ConfirmDialog open={!!del} onOpenChange={(o) => !o && setDel(null)} title="Remove this mandatory task?" description="It stops from now on. Today's copies nobody has started are taken off the plans. Finished and past ones stay in the reports." confirmLabel="Remove"
        onConfirm={async () => { await api.delete(`/api/v1/plan/routines/${del!.id}`); refresh(); toast.success("Mandatory task removed"); }} />
    </div>
  );
}
