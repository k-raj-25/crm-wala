"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BellRing, Play, Search } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { Avatar, Badge, Button, Checkbox, EmptyState, Input, NativeSelect, Skeleton, Switch, formatDate, useDebounce, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { useAccess } from "@/lib/queries";
import { ReminderDialog, playReminderSound, useUnlockAudio, type Reminder, type ReminderKind, type ReminderSettings as Cfg } from "../reminders/reminders";
import { Divided, FieldRow, SettingsSection } from "./ui";

type View = { settings: Cfg; kinds: Record<ReminderKind, string>; sounds: Cfg["sound_name"][]; can_edit: boolean; can_view_log: boolean };
type LogRow = { id: string; user_id: string; user_name: string; type: ReminderKind; title: string; due_at: string; action: "shown" | "dismissed" | "snoozed" | "opened" | "done"; seconds_open: number | null; record: { type: string; id: string; label: string } | null; created_at: string };

const LEAD = [[0, "At the time"], [5, "5 minutes before"], [10, "10 minutes before"], [15, "15 minutes before"], [30, "30 minutes before"], [60, "1 hour before"], [120, "2 hours before"]] as const;
const LOCK = [0, 3, 5, 10, 15, 20, 30];
const SNOOZE = [5, 10, 15, 30, 60];
const SOUND_LABEL: Record<Cfg["sound_name"], string> = { chime: "Chime (two soft notes)", bell: "Bell", soft: "Soft tone" };
const KEY = ["reminder-settings"];
const ORDER: ReminderKind[] = ["site_visit", "meeting", "follow_up", "call", "task"];

export function ReminderSettings() {
  const q = useQuery({ queryKey: KEY, queryFn: () => api.get<View>("/api/v1/reminders/settings") });
  return <div className="space-y-6"><ReminderConfig q={q} />{q.data?.can_view_log && <ReminderLog />}</div>;
}

function ReminderConfig({ q }: { q: ReturnType<typeof useQuery<View>> }) {
  const qc = useQueryClient(); const toast = useToast(); const [preview, setPreview] = React.useState(false);
  useUnlockAudio();
  const v = q.data; const s = v?.settings; const off = !v?.can_edit;
  const save = async (ch: Partial<Omit<Cfg, "kinds">> & { kinds?: Partial<Cfg["kinds"]> }) => {
    const prev = qc.getQueryData<View>(KEY);
    if (prev) qc.setQueryData<View>(KEY, { ...prev, settings: { ...prev.settings, ...ch, kinds: { ...prev.settings.kinds, ...ch.kinds } } as Cfg });
    try { qc.setQueryData(KEY, await api.put<View>("/api/v1/reminders/settings", ch)); qc.invalidateQueries({ queryKey: ["reminders-due"] }); }
    catch (e) { if (prev) qc.setQueryData(KEY, prev); toast.error("Couldn't save", (e as Error).message); }
  };
  const sample: Reminder = { key: "preview", type: "site_visit", id: "preview", title: "Site visit at Skyline Heights", at: new Date(Date.now() + (s?.lead_minutes ?? 10) * 60_000).toISOString(),
    missed: false, where: "Tower B, sales gallery", notes: "Bring the 3BHK floor plan and the price sheet.", record: { type: "lead", id: "preview", label: "Jasmine Kaur" }, link: "/app" };
  return (
    <SettingsSection title="Reminder pop-ups" description="A pop-up with a soft sound shortly before site visits, meetings and follow-ups. It goes to the person the visit, meeting or task belongs to. These settings apply to the whole team."
      actions={s && <div className="flex items-center gap-3"><Button variant="secondary" size="sm" onClick={() => { setPreview(true); if (s.sound) playReminderSound(s.sound_name, s.volume); }}><BellRing /> Preview</Button>
        <Switch checked={s.enabled} disabled={off} onCheckedChange={(x) => save({ enabled: x })} aria-label="Reminder pop-ups on" /></div>}>
      {!s ? <Skeleton className="h-72" /> : <>
        {off && <p className="mb-2 rounded-xl bg-bg-subtle px-3 py-2 text-[0.8125rem] text-fg-muted">Only the owner or an admin can change these.</p>}
        <Divided>
          <FieldRow label="Remind about">
            <div className="grid gap-2.5 sm:grid-cols-2">{ORDER.filter((k) => k in v.kinds).map((k) => <label key={k} className="flex items-center gap-2.5 text-sm"><Checkbox checked={s.kinds[k]} disabled={off || !s.enabled} onCheckedChange={(x) => save({ kinds: { [k]: x } })} />{v.kinds[k]}</label>)}</div>
          </FieldRow>
          <FieldRow label="When to pop up" hint="Missed ones still pop up for an hour after their time.">
            <NativeSelect value={String(s.lead_minutes)} disabled={off || !s.enabled} onChange={(e) => save({ lead_minutes: Number(e.target.value) })} aria-label="When to pop up">{LEAD.map(([m, l]) => <option key={m} value={m}>{l}</option>)}</NativeSelect>
          </FieldRow>
          <FieldRow label="Dismiss unlocks after" hint="The Dismiss and Snooze buttons stay locked this long, so the reminder gets read. Open and Mark done work straight away.">
            <NativeSelect value={String(s.dismiss_after_seconds)} disabled={off || !s.enabled} onChange={(e) => save({ dismiss_after_seconds: Number(e.target.value) })} aria-label="Dismiss unlocks after">{LOCK.map((n) => <option key={n} value={n}>{n ? `${n} seconds` : "Straight away"}</option>)}</NativeSelect>
          </FieldRow>
          <FieldRow label="Snooze for">
            <NativeSelect value={String(s.snooze_minutes)} disabled={off || !s.enabled} onChange={(e) => save({ snooze_minutes: Number(e.target.value) })} aria-label="Snooze for">{SNOOZE.map((n) => <option key={n} value={n}>{n} minutes</option>)}</NativeSelect>
          </FieldRow>
          <FieldRow label="Sound" hint="Plays once when a reminder pops up.">
            <div className="space-y-3">
              <div className="flex items-center gap-3"><Switch checked={s.sound} disabled={off || !s.enabled} onCheckedChange={(x) => save({ sound: x })} aria-label="Play a sound" /><span className="text-sm">{s.sound ? "On" : "Off"}</span></div>
              {s.sound && <>
                <div className="flex gap-2"><NativeSelect value={s.sound_name} disabled={off || !s.enabled} onChange={(e) => { const n = e.target.value as Cfg["sound_name"]; playReminderSound(n, s.volume); save({ sound_name: n }); }} aria-label="Which sound">{v.sounds.map((n) => <option key={n} value={n}>{SOUND_LABEL[n]}</option>)}</NativeSelect>
                  <Button variant="secondary" size="icon" onClick={() => playReminderSound(s.sound_name, s.volume)} aria-label="Play the sound"><Play /></Button></div>
                <label className="flex items-center gap-3 text-[0.8125rem] text-fg-muted">Volume
                  <input type="range" min={5} max={100} step={5} value={s.volume} disabled={off || !s.enabled} className="flex-1 accent-[var(--primary)]" aria-label="Volume"
                    onChange={(e) => qc.setQueryData<View>(KEY, { ...v, settings: { ...s, volume: Number(e.target.value) } })}
                    onPointerUp={() => { playReminderSound(s.sound_name, s.volume); save({ volume: s.volume }); }} onKeyUp={() => save({ volume: s.volume })} />
                  <span className="tabular w-9 text-right">{s.volume}%</span></label>
              </>}
            </div>
          </FieldRow>
        </Divided>
        {preview && <ReminderDialog r={sample} settings={s} index={0} count={1} onAction={() => setPreview(false)} />}
      </>}
    </SettingsSection>
  );
}

const ACTION: Record<LogRow["action"], { label: string; tone: "neutral" | "success" | "warning" | "info" | "danger" }> = {
  shown: { label: "Shown", tone: "neutral" }, dismissed: { label: "Dismissed", tone: "warning" }, snoozed: { label: "Snoozed", tone: "info" },
  opened: { label: "Opened", tone: "success" }, done: { label: "Marked done", tone: "success" },
};
const KIND_LABEL: Record<ReminderKind, string> = { site_visit: "Site visit", meeting: "Meeting", follow_up: "Follow-up", task: "Task", call: "Call" };
const PATH: Record<string, string> = { lead: "leads", contact: "contacts", company: "companies", deal: "deals" };

function ReminderLog() {
  const { can } = useAccess();
  const [user, setUser] = React.useState(""); const [action, setAction] = React.useState(""); const [search, setSearch] = React.useState(""); const dq = useDebounce(search);
  const [page, setPage] = React.useState(1);
  const r = useQuery({ queryKey: ["reminder-log", user, action, dq, page], queryFn: () => api.page<LogRow>("/api/v1/reminders/log", { user_id: user, action, q: dq, page, per_page: 30 }) });
  const people = (r.data?.meta as { people?: { id: string; name: string }[] } | undefined)?.people;
  const [names, setNames] = React.useState<{ id: string; name: string }[]>([]);
  React.useEffect(() => { if (people?.length) setNames(people); }, [people]);
  return (
    <SettingsSection title="Reminder log" description={`Every reminder pop-up, and the button each person pressed on it. ${can("settings.manage") ? "You see the whole team." : "You see the people who report to you."}`}>
      <div className="mb-3 flex flex-wrap gap-2">
        <NativeSelect className="h-9 w-44" value={user} onChange={(e) => { setUser(e.target.value); setPage(1); }} aria-label="Person"><option value="">Everyone</option>{names.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</NativeSelect>
        <NativeSelect className="h-9 w-40" value={action} onChange={(e) => { setAction(e.target.value); setPage(1); }} aria-label="Button"><option value="">All buttons</option>{Object.entries(ACTION).map(([k, a]) => <option key={k} value={k}>{a.label}</option>)}</NativeSelect>
        <div className="min-w-44 flex-1"><Input icon={<Search />} value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} placeholder="Search reminders…" aria-label="Search reminders" /></div>
      </div>
      {r.isLoading ? <Skeleton className="h-64" /> : !r.data?.data.length ? <EmptyState compact icon={<BellRing />} title="Nothing logged yet" description="Reminders show up here once they pop up for your team." /> : <>
        <ul className="divide-y divide-border">{r.data.data.map((l) => (
          <li key={l.id} className="flex items-start gap-3 py-3">
            <Avatar name={l.user_name} size={30} />
            <div className="min-w-0 flex-1">
              <p className="text-sm"><span className="font-medium">{l.user_name}</span> <Badge tone={ACTION[l.action].tone}>{ACTION[l.action].label}</Badge>{l.seconds_open != null && l.action !== "shown" && <span className="text-fg-muted"> after {l.seconds_open < 90 ? `${l.seconds_open}s` : `${Math.round(l.seconds_open / 60)} min`}</span>}</p>
              <p className="truncate text-[0.8125rem] text-fg-muted">{KIND_LABEL[l.type]}: {l.title}{l.record && <> · <Link href={`/app/${PATH[l.record.type]}/${l.record.id}`} className="hover:text-primary hover:underline">{l.record.label}</Link></>} · due {formatDate(l.due_at, "datetime")}</p>
            </div>
            <time className="tabular shrink-0 text-xs text-fg-subtle">{formatDate(l.created_at, "datetime")}</time>
          </li>))}</ul>
        <div className="mt-4 flex items-center justify-between text-[0.8125rem] text-fg-muted"><span>Page {r.data.meta.page} of {r.data.meta.pages}</span><div className="flex gap-2"><Button size="sm" variant="secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button><Button size="sm" variant="secondary" disabled={page >= r.data.meta.pages} onClick={() => setPage(page + 1)}>Next</Button></div></div>
      </>}
    </SettingsSection>
  );
}
