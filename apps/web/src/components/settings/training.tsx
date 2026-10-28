"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BellRing, BookOpen, Check, Eye, Lock } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { Avatar, Badge, Button, Card, Checkbox, ErrorState, Progress, Segmented, Skeleton, Switch, Table, TBody, TD, TH, THead, TR, Tooltip, cn, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { useMe, useRoles } from "@/lib/queries";
import { ICONS, type Tutorial } from "@/components/training/training";
import { Divided, FieldRow, SettingsSection } from "./ui";

type Settings = { enabled: boolean; tutorials: string[]; roles: string[]; mode: "gate" | "remind"; everyone: boolean };
type Person = {
  user_id: string; name: string; email: string; avatar_url: string | null; role: { key: string; name: string }; joined_at: string; last_seen_at: string | null;
  required: boolean; not_asked: "off" | "role" | "existing" | null; status: "not_started" | "in_progress" | "done" | "not_required"; done: number; total: number; percent: number;
  started_at: string | null; completed_at: string | null; nudged_at: string | null;
  tutorials: Record<string, { completed_at: string | null; attempts: number; score: number | null }>;
};
type View = { settings: Settings; library: Tutorial[]; team: Person[] };

const KEY = ["training", "settings"];
const STATUS: Record<Person["status"], [string, "neutral" | "primary" | "success" | "warning"]> = {
  not_started: ["Not started", "warning"], in_progress: ["In progress", "primary"], done: ["Done", "success"], not_required: ["Not asked", "neutral"],
};
const NOT_ASKED = { off: "Training is off", role: "Their role isn't asked", existing: "Joined before training; turn on Existing team too" };
const day = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short" }) : "–");
const HOUR = 3_600_000;

/** Settings → Training (owner only): which tutorials the team must finish, who must, and how far each person is. */
export function TrainingSettings() {
  const { data: me } = useMe(); const owner = me?.role?.key === "owner";
  const qc = useQueryClient(); const toast = useToast(); const roles = useRoles();
  const q = useQuery({ queryKey: KEY, queryFn: () => api.get<View>("/api/v1/training/settings"), enabled: owner });
  const [busy, setBusy] = React.useState<string | null>(null);

  if (!owner) return <SettingsSection title="Training" description="Short tutorials the owner gives the team."><p className="flex items-center gap-2 text-sm text-fg-muted"><Lock className="size-4" />Only the owner chooses the team's training. Your own tutorials are in <Link href="/app/training" className="font-medium text-primary hover:underline">Training</Link>.</p></SettingsSection>;
  if (q.error) return <ErrorState onRetry={() => q.refetch()} />;
  if (!q.data) return <div className="space-y-4"><Skeleton className="h-64" /><Skeleton className="h-80" /></div>;
  const { settings: s, library, team } = q.data;

  const save = async (ch: Partial<Settings>) => {
    const before = q.data!;
    qc.setQueryData<View>(KEY, { ...before, settings: { ...before.settings, ...ch } });
    try { const r = await api.put<{ settings: Settings; team: Person[] }>("/api/v1/training/settings", ch); qc.setQueryData<View>(KEY, { ...before, ...r }); qc.invalidateQueries({ queryKey: ["training", "me"] }); }
    catch (e) { qc.setQueryData(KEY, before); toast.error("Couldn't save", (e as Error).message); }
  };
  const remind = async (p: Person) => {
    setBusy(p.user_id);
    try { const r = await api.post<{ team: Person[] }>(`/api/v1/training/team/${p.user_id}/remind`); qc.setQueryData<View>(KEY, { ...q.data!, team: r.team }); toast.success(`Reminded ${p.name.split(" ")[0]}`, "They get it in the CRM and by email."); }
    catch (e) { toast.error("Couldn't send the reminder", (e as Error).message); } finally { setBusy(null); }
  };
  const toggleTut = (id: string, on: boolean) => save({ tutorials: on ? [...s.tutorials, id] : s.tutorials.filter((x) => x !== id) });
  const toggleRole = (key: string, on: boolean) => save({ roles: on ? [...s.roles, key] : s.roles.filter((x) => x !== key) });
  const minutes = library.filter((t) => s.tutorials.includes(t.id)).reduce((a, t) => a + t.minutes, 0);
  const asked = team.filter((p) => p.required); const finished = asked.filter((p) => p.status === "done").length;
  const canRemind = (p: Person) => p.required && p.status !== "done" && (!p.nudged_at || Date.now() - new Date(p.nudged_at).getTime() >= HOUR);

  return (
    <div className="space-y-6">
      <SettingsSection title="Training for your team" description="Short tutorials on the basics, built from the Help guide. People you ask must finish them after they first sign in.">
        <Divided>
          <FieldRow label="Ask for training" hint={s.enabled ? "The roles below must finish the tutorials you pick." : "Nobody is asked, but anyone can still take the tutorials from Help."}>
            <label className="flex items-center gap-3 text-sm"><Switch checked={s.enabled} onCheckedChange={(v) => save({ enabled: v })} aria-label="Ask for training" />{s.enabled ? "On" : "Off"}</label>
          </FieldRow>
          {s.enabled && <>
            <FieldRow label="Who must do it" hint="The owner is never asked.">
              <div className="flex flex-wrap gap-2">{(roles.data ?? []).filter((r) => r.key !== "owner").map((r) => {
                const on = s.roles.includes(r.key);
                return <button key={r.id} type="button" role="checkbox" aria-checked={on} onClick={() => toggleRole(r.key, !on)} className={cn("flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-[0.8125rem] font-medium transition-colors", on ? "border-primary bg-primary-soft text-primary" : "border-border text-fg-muted hover:border-border-strong")}>{on && <Check className="size-3.5" strokeWidth={3} />}{r.name}</button>;
              })}</div>
            </FieldRow>
            <FieldRow label="Until they finish" hint="Help, their profile and Training stay open either way. Pop-ups for new leads still show.">
              <Segmented value={s.mode} onChange={(v) => save({ mode: v })} options={[{ value: "gate", label: "Training first" }, { value: "remind", label: "Just remind" }]} />
              <p className="mt-2 text-xs text-fg-muted">{s.mode === "gate" ? "The CRM opens on Training, and other pages wait until every tutorial is done." : "They can use the CRM, with a reminder at the top of every page."}</p>
            </FieldRow>
            <FieldRow label="Existing team too" hint={s.everyone ? "Everyone in those roles is asked, including people already working here." : "Only people who join from now on are asked."}>
              <label className="flex items-center gap-3 text-sm"><Switch checked={s.everyone} onCheckedChange={(v) => save({ everyone: v })} aria-label="Ask the existing team too" />{s.everyone ? "Everyone in those roles" : "New people only"}</label>
            </FieldRow>
          </>}
        </Divided>
      </SettingsSection>

      {s.enabled && (
        <SettingsSection title="Tutorials" description={s.tutorials.length ? `${s.tutorials.length} picked, about ${minutes} minutes in all. Fewer is better: start with the basics.` : "Pick at least one tutorial, or nobody is asked."}>
          <ul className="-my-1 divide-y divide-border">{library.map((t) => {
            const on = s.tutorials.includes(t.id); const I = ICONS[t.icon] ?? BookOpen;
            return (
              <li key={t.id} className="flex items-center gap-3 py-3">
                <Checkbox id={`tut-${t.id}`} checked={on} onCheckedChange={(v) => toggleTut(t.id, v)} aria-label={t.title} />
                <label htmlFor={`tut-${t.id}`} className="flex min-w-0 flex-1 cursor-pointer items-center gap-3">
                  <span className="hidden size-9 shrink-0 items-center justify-center rounded-xl bg-primary-soft text-primary sm:flex"><I className="size-4" /></span>
                  <span className="min-w-0"><span className="block text-sm font-medium">{t.title}</span><span className="block text-[0.8125rem] text-fg-muted">{t.blurb} · {t.minutes} min{t.walkthrough ? " · try-it" : ""}</span></span>
                </label>
                <Button size="sm" variant="ghost" asChild><Link href={`/app/training?t=${t.id}`} aria-label={`Preview ${t.title}`}><Eye /><span className="hidden sm:inline">Preview</span></Link></Button>
              </li>
            );
          })}</ul>
        </SettingsSection>
      )}

      <Card>
        <div className="flex flex-wrap items-end justify-between gap-3 border-b border-border px-5 py-4">
          <div><h2 className="text-base font-semibold">Team progress</h2><p className="mt-0.5 text-[0.8125rem] text-fg-muted">{asked.length ? `${finished} of ${asked.length} asked have finished.` : "Nobody is asked yet."}</p></div>
        </div>
        {!team.length ? <p className="px-5 py-8 text-center text-sm text-fg-muted">Invite your team in <Link href="/app/settings/team" className="font-medium text-primary hover:underline">Settings, Team</Link> and their progress shows here.</p> : (
          <>
            <ul className="divide-y divide-border md:hidden">{team.map((p) => (
              <li key={p.user_id} className="space-y-2.5 px-4 py-3.5">
                <div className="flex items-center gap-3"><Avatar name={p.name} src={p.avatar_url} size={32} /><div className="min-w-0 flex-1"><p className="truncate text-sm font-medium">{p.name}</p><p className="truncate text-xs text-fg-muted">{p.role.name}</p></div><Badge tone={STATUS[p.status][1]}>{STATUS[p.status][0]}</Badge></div>
                {!p.required && <p className="text-xs text-fg-subtle">{NOT_ASKED[p.not_asked ?? "role"]}</p>}
                {p.required && <><div className="flex items-center gap-3"><Progress value={p.percent} tone={p.status === "done" ? "success" : "primary"} label={`${p.name}: ${p.percent}%`} /><span className="shrink-0 text-xs font-medium tabular">{p.done}/{p.total}</span></div>
                  <Dots p={p} library={library} tutorials={s.tutorials} />
                  <div className="flex items-center justify-between gap-3 text-xs text-fg-muted"><span>{p.completed_at ? `Finished ${day(p.completed_at)}` : p.started_at ? `Started ${day(p.started_at)}` : `Joined ${day(p.joined_at)}`}</span>
                    {p.status !== "done" && <RemindButton p={p} can={canRemind(p)} busy={busy === p.user_id} onClick={() => remind(p)} />}</div></>}
              </li>))}</ul>
            <div className="hidden overflow-x-auto md:block">
              <Table>
                <THead><TR><TH className="pl-5">Person</TH><TH>Status</TH><TH className="w-[220px]">Done</TH><TH>Started</TH><TH>Finished</TH><TH className="pr-5 text-right"><span className="sr-only">Remind</span></TH></TR></THead>
                <TBody>{team.map((p) => (
                  <TR key={p.user_id}>
                    <TD className="pl-5"><div className="flex items-center gap-3"><Avatar name={p.name} src={p.avatar_url} size={32} /><div className="min-w-0"><p className="truncate font-medium">{p.name}</p><p className="truncate text-xs text-fg-muted">{p.role.name}</p></div></div></TD>
                    <TD><Badge tone={STATUS[p.status][1]}>{STATUS[p.status][0]}</Badge></TD>
                    <TD>{p.required ? <div className="space-y-1.5"><div className="flex items-center gap-3"><Progress value={p.percent} tone={p.status === "done" ? "success" : "primary"} label={`${p.name}: ${p.percent}%`} /><span className="w-10 shrink-0 text-right text-xs font-medium tabular">{p.percent}%</span></div><Dots p={p} library={library} tutorials={s.tutorials} /></div> : <span className="text-xs text-fg-subtle">{NOT_ASKED[p.not_asked ?? "role"]}</span>}</TD>
                    <TD className="text-fg-muted tabular">{day(p.started_at)}</TD>
                    <TD className="text-fg-muted tabular">{day(p.completed_at)}</TD>
                    <TD className="pr-5 text-right">{p.required && p.status !== "done" && <RemindButton p={p} can={canRemind(p)} busy={busy === p.user_id} onClick={() => remind(p)} />}</TD>
                  </TR>))}</TBody>
              </Table>
            </div>
          </>
        )}
      </Card>
    </div>
  );
}

/** One dot per tutorial: green when done, with how many tries the questions took. */
function Dots({ p, library, tutorials }: { p: Person; library: Tutorial[]; tutorials: string[] }) {
  return (
    <div className="flex flex-wrap gap-1">{tutorials.map((id) => {
      const t = library.find((x) => x.id === id); const r = p.tutorials[id]; const done = !!r?.completed_at;
      const tip = `${t?.title ?? id}: ${done ? `done ${day(r!.completed_at)}${r!.attempts > 1 ? `, ${r!.attempts} tries` : ", first try"}` : r ? "opened, not finished" : "not opened"}`;
      return <Tooltip key={id} content={tip}><span tabIndex={0} aria-label={tip} className={cn("block size-2.5 rounded-full", done ? "bg-success" : r ? "bg-primary/50" : "bg-border-strong")} /></Tooltip>;
    })}</div>
  );
}

function RemindButton({ p, can, busy, onClick }: { p: Person; can: boolean; busy: boolean; onClick: () => void }) {
  const b = <Button size="sm" variant="secondary" onClick={onClick} loading={busy} disabled={!can}>{can ? <><BellRing />Remind</> : <><Check />Reminded</>}</Button>;
  return can ? b : <Tooltip content={`Reminded at ${new Date(p.nudged_at!).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" })}. You can remind again after an hour.`}><span>{b}</span></Tooltip>;
}
