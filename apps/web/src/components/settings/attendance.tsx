"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { Button, Input, NativeSelect, Segmented, Skeleton, Switch, cn, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { Divided, FieldRow, SettingsSection } from "./ui";

type Day = "mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "sun";
type Cfg = {
  enabled: boolean; start_time: string; end_time: string; grace_minutes: number; half_day_hours: number; weekly_off: Day[];
  location: "off" | "ask" | "require"; allowances: Record<"casual" | "sick" | "earned" | "comp_off", number>; holidays: { date: string; name: string }[];
  track_every: 0 | 15 | 30 | 60; track_when: "always" | "checked_in"; portal_minutes: 0 | 5 | 10 | 15; portal_url: string;
};
type View = { settings: Cfg; leave_kinds: Record<string, string>; can_edit: boolean; can_view_team: boolean; timezone: string };

const KEY = ["attendance-settings"];
const DAYS: [Day, string][] = [["mon", "Mon"], ["tue", "Tue"], ["wed", "Wed"], ["thu", "Thu"], ["fri", "Fri"], ["sat", "Sat"], ["sun", "Sun"]];
const GRACE = [0, 5, 10, 15, 30, 45, 60];
const HALF = [2, 3, 4, 5, 6];

export function AttendanceSettings() {
  const qc = useQueryClient(); const toast = useToast();
  const q = useQuery({ queryKey: KEY, queryFn: () => api.get<View>("/api/v1/attendance/settings") });
  const [hol, setHol] = React.useState({ date: "", name: "" });
  const v = q.data; const s = v?.settings; const off = !v?.can_edit; const dis = off || !s?.enabled;
  const save = async (ch: Partial<Cfg>) => {
    const prev = qc.getQueryData<View>(KEY);
    if (prev) qc.setQueryData<View>(KEY, { ...prev, settings: { ...prev.settings, ...ch } });
    try { qc.setQueryData(KEY, await api.put<View>("/api/v1/attendance/settings", ch)); qc.invalidateQueries({ queryKey: ["attendance"] }); qc.invalidateQueries({ queryKey: ["attendance-today"] }); }
    catch (e) { if (prev) qc.setQueryData(KEY, prev); toast.error("Couldn't save", (e as Error).message); }
  };
  return (
    <SettingsSection title="Attendance" description="Office hours, weekly offs, holidays and leave for the whole team. Everyone checks in and out from the button at the top of the CRM."
      actions={s && <Switch checked={s.enabled} disabled={off} onCheckedChange={(x) => save({ enabled: x })} aria-label="Attendance on" />}>
      {!s ? <Skeleton className="h-96" /> : <>
        {off && <p className="mb-2 rounded-xl bg-bg-subtle px-3 py-2 text-[0.8125rem] text-fg-muted">Only the owner or an admin can change these.</p>}
        <Divided>
          <FieldRow label="Office hours" hint={`In ${v.timezone.replace("_", " ")}, the workspace's time zone.`}>
            <div className="flex items-center gap-2">
              <div className="w-36"><Input type="time" value={s.start_time} disabled={dis} onChange={(e) => e.target.value && save({ start_time: e.target.value })} aria-label="Starts" /></div>
              <span className="text-fg-muted">to</span>
              <div className="w-36"><Input type="time" value={s.end_time} disabled={dis} onChange={(e) => e.target.value && save({ end_time: e.target.value })} aria-label="Ends" /></div>
            </div>
          </FieldRow>
          <FieldRow label="Late after" hint="A check-in this long after the start counts as late.">
            <NativeSelect value={String(s.grace_minutes)} disabled={dis} onChange={(e) => save({ grace_minutes: Number(e.target.value) })} aria-label="Late after">{GRACE.map((n) => <option key={n} value={n}>{n ? `${n} minutes` : "Straight away"}</option>)}</NativeSelect>
          </FieldRow>
          <FieldRow label="Half day" hint="A day with fewer hours than this, from check-in to check-out, counts as half.">
            <NativeSelect value={String(s.half_day_hours)} disabled={dis} onChange={(e) => save({ half_day_hours: Number(e.target.value) })} aria-label="Half day">{HALF.map((n) => <option key={n} value={n}>Under {n} hours</option>)}</NativeSelect>
          </FieldRow>
          <FieldRow label="Weekly off" hint="Sales teams often work weekends and take a weekday off. Tap the days nobody is expected in.">
            <div className="flex flex-wrap gap-1.5">{DAYS.map(([k, l]) => {
              const on = s.weekly_off.includes(k);
              return <button key={k} disabled={dis} aria-pressed={on} onClick={() => save({ weekly_off: on ? s.weekly_off.filter((d) => d !== k) : [...s.weekly_off, k] })}
                className={cn("h-8 min-w-11 rounded-full border px-3 text-[0.8125rem] font-medium transition-colors disabled:opacity-50", on ? "border-transparent bg-primary text-primary-fg" : "border-border text-fg-muted hover:border-border-strong hover:text-fg")}>{l}</button>;
            })}</div>
          </FieldRow>
          <FieldRow label="Location at check-in" hint="Saved from the phone or browser, so you can see a field rep really was at the site.">
            <Segmented value={s.location} onChange={(x) => !dis && save({ location: x })} options={[{ value: "off", label: "Don't ask" }, { value: "ask", label: "Ask" }, { value: "require", label: "Required" }]} />
          </FieldRow>
          <FieldRow label="Location through the day" hint="While someone has the CRM open, their location is noted this often. Only the owner and admins see it, under Attendance → Locations. The owner isn't tracked.">
            <div className="flex flex-wrap items-center gap-2">
              <NativeSelect value={String(s.track_every ?? 30)} disabled={off} onChange={(e) => save({ track_every: Number(e.target.value) as Cfg["track_every"] })} aria-label="How often">
                <option value="0">Don&apos;t track</option><option value="15">Every 15 minutes</option><option value="30">Every 30 minutes</option><option value="60">Every hour</option>
              </NativeSelect>
              {(s.track_every ?? 30) > 0 && <Segmented value={s.track_when ?? "always"} onChange={(x) => !off && save({ track_when: x })} options={[{ value: "always", label: "Whenever it's open" }, { value: "checked_in", label: "Only while checked in" }]} />}
            </div>
          </FieldRow>
          <FieldRow label="99acres time" hint="After their first check-in of the day, sales reps see only a stopwatch, an Open 99acres button and the steps to do there for this long, then the CRM opens. Managers, admins and you skip it.">
            <div className="space-y-2">
              <NativeSelect value={String(s.portal_minutes ?? 0)} disabled={dis} onChange={(e) => save({ portal_minutes: Number(e.target.value) as Cfg["portal_minutes"] })} aria-label="99acres time">
                <option value="0">Off</option><option value="5">5 minutes</option><option value="10">10 minutes</option><option value="15">15 minutes</option>
              </NativeSelect>
              {(s.portal_minutes ?? 0) > 0 && <Input type="url" disabled={dis} defaultValue={s.portal_url} key={s.portal_url} aria-label="99acres page to open" placeholder="https://www.99acres.com/"
                onBlur={(e) => { const u = e.target.value.trim(); if (u !== s.portal_url) save({ portal_url: u }); }} />}
              {(s.portal_minutes ?? 0) > 0 && <p className="text-xs text-fg-subtle">The CRM can only time it and note when they pressed Open 99acres; it can&apos;t see what they do on 99acres.</p>}
            </div>
          </FieldRow>
          <FieldRow label="Leave each year" hint="Paid days per person per year. Set 0 for a kind you don't give. Unpaid leave has no limit.">
            <div className="grid grid-cols-2 gap-3">{(["casual", "sick", "earned", "comp_off"] as const).map((k) => (
              <label key={k} className="text-[0.8125rem] text-fg-muted">{v.leave_kinds[k]}
                <Input type="number" min={0} max={60} className="mt-1" disabled={dis} defaultValue={s.allowances[k]} key={`${k}-${s.allowances[k]}`}
                  onBlur={(e) => { const n = Math.max(0, Math.min(60, Number(e.target.value) || 0)); if (n !== s.allowances[k]) save({ allowances: { ...s.allowances, [k]: n } }); }} /></label>))}
            </div>
          </FieldRow>
          <FieldRow label="Holidays" hint="Nobody is marked absent on these days.">
            <div className="space-y-2">
              {s.holidays.length ? <ul className="divide-y divide-border rounded-xl border border-border">{s.holidays.map((h) => (
                <li key={h.date} className="flex items-center gap-3 px-3 py-2 text-sm"><span className="tabular w-24 text-fg-muted">{new Date(`${h.date}T00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}</span><span className="flex-1 truncate">{h.name}</span>
                  {!dis && <Button variant="ghost" size="icon-xs" aria-label={`Remove ${h.name}`} onClick={() => save({ holidays: s.holidays.filter((x) => x.date !== h.date) })}><Trash2 /></Button>}</li>))}</ul>
                : <p className="text-[0.8125rem] text-fg-muted">No holidays added yet.</p>}
              {!dis && <div className="flex gap-2">
                <Input type="date" className="w-40" value={hol.date} onChange={(e) => setHol({ ...hol, date: e.target.value })} aria-label="Holiday date" />
                <Input className="flex-1" placeholder="e.g. Diwali" value={hol.name} maxLength={60} onChange={(e) => setHol({ ...hol, name: e.target.value })} aria-label="Holiday name" />
                <Button variant="secondary" size="icon" aria-label="Add holiday" disabled={!hol.date || !hol.name.trim()}
                  onClick={() => { save({ holidays: [...s.holidays.filter((x) => x.date !== hol.date), { date: hol.date, name: hol.name.trim() }] }); setHol({ date: "", name: "" }); }}><Plus /></Button>
              </div>}
            </div>
          </FieldRow>
        </Divided>
        {v.can_view_team && <p className="mt-4 text-[0.8125rem] text-fg-muted">See who&apos;s in, the monthly register and leave requests on the <Link href="/app/attendance?tab=team" className="text-primary hover:underline">Attendance page</Link>.</p>}
      </>}
    </SettingsSection>
  );
}
