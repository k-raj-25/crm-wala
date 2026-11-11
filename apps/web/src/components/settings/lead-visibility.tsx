"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Eye, UserRound, Users, UsersRound } from "lucide-react";
import * as React from "react";
import { Badge, Radio, Skeleton, cn, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { Divided, FieldRow, SettingsSection } from "./ui";

type Level = "own" | "team" | "all";
type Group = "manager" | "rep";
type View = { settings: Record<Group, Level>; defaults: Record<Group, Level>; people: Record<Group, number>; mine: Level; can_edit: boolean };
const KEY = ["lead-visibility"];

const LEVELS: { key: Level; icon: typeof Eye; title: string; body: (g: Group) => string }[] = [
  { key: "own", icon: UserRound, title: "Own and unassigned leads", body: () => "Only the leads assigned to them, plus every lead nobody has been given yet. They can't see anyone else's leads." },
  { key: "team", icon: UsersRound, title: "Their team and unassigned leads", body: (g) => (g === "manager"
      ? "Their own leads and the leads of the people who report to them (or are on their team), plus unassigned leads."
      : "Their own leads and their teammates' (people under the same manager or on the same team), plus unassigned leads.") },
  { key: "all", icon: Users, title: "Every lead", body: () => "All the company's leads, whoever they are assigned to." },
];
const GROUPS: { key: Group; label: string; hint: string }[] = [
  { key: "manager", label: "Managers", hint: "People with the Manager role, or a custom role ranked like one." },
  { key: "rep", label: "Sales reps", hint: "Sales Representatives, Viewers and custom roles ranked below a Manager." },
];

export function LeadVisibilitySettings() {
  const qc = useQueryClient(); const toast = useToast();
  const q = useQuery({ queryKey: KEY, queryFn: () => api.get<View>("/api/v1/lead-visibility/settings") });
  const v = q.data; const off = !v?.can_edit;
  const save = async (ch: Partial<Record<Group, Level>>) => {
    const prev = qc.getQueryData<View>(KEY);
    if (prev) qc.setQueryData<View>(KEY, { ...prev, settings: { ...prev.settings, ...ch } });
    try { qc.setQueryData(KEY, await api.put<View>("/api/v1/lead-visibility/settings", ch)); toast.success("Saved"); }
    catch (e) { if (prev) qc.setQueryData(KEY, prev); toast.error("Couldn't save", (e as Error).message); }
  };
  return (
    <SettingsSection title="Lead visibility" description="Who gets to see which leads. A lead belongs to the person it is assigned to; leads nobody has been given yet are open to everyone, so anyone can pick one up.">
      {!v ? <Skeleton className="h-96" /> : <>
        {off && <p className="mb-2 rounded-xl bg-bg-subtle px-3 py-2 text-[0.8125rem] text-fg-muted">Only the owner can change these. You currently see {v.mine === "all" ? "every lead" : v.mine === "team" ? "your team's leads and unassigned leads" : "your own leads and unassigned leads"}.</p>}
        <Divided>
          <FieldRow label="Owner and admins" hint="Always see every lead.">
            <Badge tone="success">Every lead</Badge>
          </FieldRow>
          {GROUPS.map((g) => (
            <FieldRow key={g.key} label={g.label} hint={`${g.hint} ${v.people[g.key]} ${v.people[g.key] === 1 ? "person" : "people"} now.`} className="sm:grid-cols-[220px_1fr]">
              <div role="radiogroup" aria-label={`${g.label} see`} className="grid gap-2">
                {LEVELS.map(({ key, icon: I, title, body }) => (
                  <label key={key} className={cn("flex cursor-pointer gap-3 rounded-xl border p-3 transition-colors", v.settings[g.key] === key ? "border-primary bg-primary-soft" : "border-border hover:bg-surface-hover", off && "cursor-default opacity-80")}>
                    <Radio name={`lead-visibility-${g.key}`} checked={v.settings[g.key] === key} disabled={off} onChange={() => save({ [g.key]: key })} className="mt-0.5" />
                    <span><span className="flex flex-wrap items-center gap-2 text-sm font-medium"><I className="size-4" />{title}{v.defaults[g.key] === key && <Badge tone="neutral">Default</Badge>}</span>
                      <span className="mt-1 block text-[0.8125rem] text-fg-muted">{body(g.key)}</span></span>
                  </label>))}
              </div>
            </FieldRow>))}
          <FieldRow label="Good to know" hint="">
            <ul className="list-disc space-y-1.5 pl-4 text-[0.8125rem] text-fg-muted">
              <li>It applies everywhere: the Leads list and its search, filters and export, the lead page and direct links, reports, the home screen, WhatsApp, calls and the AI assistant.</li>
              <li>A team is the people who report to someone (Settings &gt; Team), or share a team.</li>
              <li>Changing who a lead is assigned to moves it at once: the new person sees it, the old one no longer does.</li>
              <li>Contacts, companies and deals are not affected.</li>
            </ul>
          </FieldRow>
        </Divided>
      </>}
    </SettingsSection>
  );
}
