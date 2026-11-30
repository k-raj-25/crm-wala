"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { PartyPopper, RotateCcw } from "lucide-react";
import * as React from "react";
import { Button, Input, PriceInput, Skeleton, Switch, formatMoneyCompact, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { keys } from "@/lib/queries";
import { celebrate, type MotivationPrefs } from "../motivation/celebration";
import { Divided, FieldRow, SettingsSection } from "./ui";

type Target = { value: number; deals: number };
type Company = MotivationPrefs & { leaderboard: boolean; target_value: number; target_deals: number; targets: Record<string, Target> };
type View = { settings: Company; mine: Partial<MotivationPrefs>; effective: MotivationPrefs; can_edit: boolean; members: { id: string; name: string }[]; currency: string };
const KEY = ["motivation-settings"];
const SWITCHES: [keyof MotivationPrefs, string, string][] = [
  ["celebrate", "Money celebration", "Notes and coins fall and a card shows the amount when a deal is won. Less motion keeps the card but leaves out the falling money."],
  ["sound", "Cash-register sound", "A short “cha-ching” with the celebration. Your phone or computer must not be on silent."],
  ["team_wins", "Teammates' wins", "A small pop-up when someone else in the team wins a deal."],
];

export function MotivationSettings() {
  const q = useQuery({ queryKey: KEY, queryFn: () => api.get<View>("/api/v1/motivation/settings") });
  const qc = useQueryClient(); const toast = useToast();
  const v = q.data;
  const after = (next: View) => { qc.setQueryData(KEY, next); qc.invalidateQueries({ queryKey: keys.me }); qc.invalidateQueries({ queryKey: ["my-month"] }); qc.invalidateQueries({ queryKey: ["leaderboard"] }); };
  const saveMine = async (ch: Partial<Record<keyof MotivationPrefs, boolean | null>>) => {
    try { after(await api.put<View>("/api/v1/motivation/me", ch)); } catch (e) { toast.error("Couldn't save", (e as Error).message); }
  };
  const saveCompany = async (ch: Partial<Omit<Company, "targets">> & { targets?: Record<string, Target | null> }) => {
    const prev = qc.getQueryData<View>(KEY);
    if (prev) { const { targets: _t, ...rest } = ch; qc.setQueryData<View>(KEY, { ...prev, settings: { ...prev.settings, ...rest } }); }
    try { after(await api.put<View>("/api/v1/motivation/settings", ch)); } catch (e) { if (prev) qc.setQueryData(KEY, prev); toast.error("Couldn't save", (e as Error).message); }
  };
  const preview = () => celebrate({ title: "Deal won", value: 4_500_000, currency: v?.currency ?? "INR", name: "Skyline Heights · Flat 1203", lines: ["First sale of the day for the team", "64% of the monthly target"], badges: [{ key: "high_five", title: "High five" }] }, v?.effective);
  if (!v) return <Skeleton className="h-96" />;
  const s = v.settings;
  return (
    <div className="space-y-6">
      <SettingsSection title="Celebrations for you" description="What you see and hear when a deal is won. Only on your own account."
        actions={<Button variant="secondary" size="sm" onClick={preview} disabled={!v.effective.celebrate}><PartyPopper /> Try it</Button>}>
        <Divided>
          {SWITCHES.map(([k, label, hint]) => (
            <FieldRow key={k} label={label} hint={hint}>
              <div className="flex items-center gap-3">
                <Switch checked={v.effective[k]} disabled={!s[k]} onCheckedChange={(x) => saveMine({ [k]: x })} aria-label={label} />
                <span className="text-sm">{!s[k] ? "Turned off for everyone" : v.effective[k] ? "On" : "Off"}</span>
              </div>
            </FieldRow>
          ))}
        </Divided>
      </SettingsSection>

      <SettingsSection title="For the whole team" description="Switch these off and nobody gets them. Each person can still turn off what is on.">
        {!v.can_edit && <p className="mb-2 rounded-xl bg-bg-subtle px-3 py-2 text-[0.8125rem] text-fg-muted">Only the owner or an admin can change these.</p>}
        <Divided>
          {SWITCHES.map(([k, label]) => (
            <FieldRow key={k} label={label}><Switch checked={s[k]} disabled={!v.can_edit} onCheckedChange={(x) => saveCompany({ [k]: x })} aria-label={`${label} for the team`} /></FieldRow>
          ))}
          <FieldRow label="Leaderboard for everyone" hint="This month's top sellers on everyone's home page. Off: only the owner and admins see it.">
            <Switch checked={s.leaderboard} disabled={!v.can_edit} onCheckedChange={(x) => saveCompany({ leaderboard: x })} aria-label="Leaderboard for everyone" />
          </FieldRow>
        </Divided>
      </SettingsSection>

      {v.can_edit && <Targets v={v} save={saveCompany} />}
    </div>
  );
}

function Amount({ value, onSave, label, currency, deals, placeholder = "No target" }: { value: number; onSave: (n: number) => void; label: string; currency: string; deals?: boolean; placeholder?: string }) {
  const [text, setText] = React.useState(value ? String(value) : "");
  React.useEffect(() => { setText(value ? String(value) : ""); }, [value]);
  const n = Number(text.replace(/[^\d]/g, "")) || 0;
  return (
    <div className="flex min-w-0 items-center gap-2">
      {deals
        ? <div className="w-24 shrink-0"><Input inputMode="numeric" value={text} placeholder={placeholder} aria-label={label}
            onChange={(e) => setText(e.target.value.replace(/[^\d]/g, ""))} onBlur={() => n !== value && onSave(n)} onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()} /></div>
        : <div className="w-48 shrink-0"><PriceInput currency={currency} value={text} placeholder={placeholder} aria-label={label}
            onValueChange={(x) => setText(x.replace(/\..*$/, ""))} onBlur={() => n !== value && onSave(n)} onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()} /></div>}
    </div>
  );
}

function Targets({ v, save }: { v: View; save: (ch: { target_value?: number; target_deals?: number; targets?: Record<string, Target | null> }) => void }) {
  const s = v.settings;
  return (
    <SettingsSection title="Monthly targets" description="Each person sees how close they are on their home page and in the celebration. Leave empty for no target.">
      <Divided>
        <FieldRow label="Sales value, each person" hint="In rupees, for one calendar month.">
          <Amount value={s.target_value} currency={v.currency} label="Monthly sales value target" onSave={(n) => save({ target_value: n })} />
        </FieldRow>
        <FieldRow label="Deals, each person" hint="Used when there is no value target.">
          <Amount value={s.target_deals} currency={v.currency} deals label="Monthly deals target" onSave={(n) => save({ target_deals: n })} />
        </FieldRow>
      </Divided>
      <div className="mt-4 border-t border-border pt-4">
        <p className="text-sm font-medium">Different for someone</p>
        <p className="mt-0.5 text-xs text-fg-muted">A new joiner or a team lead can have their own target.</p>
        <div className="mt-3 hidden gap-x-3 text-xs font-medium text-fg-subtle sm:flex"><span className="flex-1" /><span className="w-[13.5rem]">Sales value</span><span className="w-24">Deals</span><span className="w-[7.5rem]" /></div>
        <ul className="divide-y divide-border">
          {v.members.map((m) => {
            const own = s.targets[m.id];
            return (
              <li key={m.id} className="flex flex-wrap items-center gap-x-3 gap-y-2 py-2.5">
                <span className="min-w-[8rem] flex-1 truncate text-sm font-medium" translate="no">{m.name}</span>
                <Amount value={own?.value ?? 0} currency={v.currency} label={`${m.name} sales value target`} placeholder={s.target_value ? `Team: ${formatMoneyCompact(s.target_value, v.currency)}` : "No target"} onSave={(n) => save({ targets: { [m.id]: { value: n, deals: own?.deals ?? 0 } } })} />
                <Amount value={own?.deals ?? 0} currency={v.currency} deals label={`${m.name} deals target`} placeholder={s.target_deals ? `Team: ${s.target_deals}` : "No target"} onSave={(n) => save({ targets: { [m.id]: { value: own?.value ?? 0, deals: n } } })} />
                {own ? <Button variant="ghost" size="sm" onClick={() => save({ targets: { [m.id]: null } })}><RotateCcw /> Same as team</Button> : <span className="w-[7.5rem] text-xs text-fg-subtle">Same as team</span>}
              </li>
            );
          })}
        </ul>
      </div>
    </SettingsSection>
  );
}
