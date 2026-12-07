"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import * as React from "react";
import { Badge, Skeleton, Switch, useToast } from "@crm/ui";
import { MultiPick } from "@/components/campaigns/shared";
import { api } from "@/lib/api";
import { Divided, FieldRow, SettingsSection } from "./ui";

type Person = { user_id: string; name: string; role: string; group: "manager" | "rep"; project_ids: string[] };
type View = { settings: { enabled: boolean }; can_edit: boolean; limited: boolean; people: Person[]; projects: { id: string; name: string }[] };
const KEY = ["project-access"];

/** Settings > Project access: the owner gives each manager and sales rep the projects they work on. */
export function ProjectAccessSettings() {
  const qc = useQueryClient(); const toast = useToast();
  const q = useQuery({ queryKey: KEY, queryFn: () => api.get<View>("/api/v1/project-access/settings") });
  const v = q.data;
  const [busy, setBusy] = React.useState<string | null>(null);
  const after = (next: View) => { qc.setQueryData(KEY, next); ["projects", "units"].forEach((k) => qc.invalidateQueries({ queryKey: [k] })); };
  const toggle = async (enabled: boolean) => {
    setBusy("toggle");
    try { after(await api.put<View>("/api/v1/project-access/settings", { enabled })); toast.success(enabled ? "Reps and managers now see only their projects" : "Everyone sees every project again"); }
    catch (e) { toast.error("Couldn't save", (e as Error).message); } finally { setBusy(null); }
  };
  const assign = async (p: Person, ids: string[]) => {
    const prev = qc.getQueryData<View>(KEY);
    if (prev) qc.setQueryData<View>(KEY, { ...prev, people: prev.people.map((x) => (x.user_id === p.user_id ? { ...x, project_ids: ids } : x)) });
    setBusy(p.user_id);
    try { after(await api.put<View>(`/api/v1/project-access/people/${p.user_id}`, { project_ids: ids })); toast.success(`Saved ${p.name}'s projects`); }
    catch (e) { if (prev) qc.setQueryData(KEY, prev); toast.error("Couldn't save", (e as Error).message); } finally { setBusy(null); }
  };
  const options = (v?.projects ?? []).map((p) => ({ value: p.id, label: p.name }));
  return (
    <SettingsSection title="Project access" description="Choose which projects each manager and sales rep works on. They see only those projects. Every flat still shows on the Inventory page, but flats of other projects open as view only.">
      {!v ? <Skeleton className="h-72" /> : !v.can_edit ? (
        <p className="rounded-xl bg-bg-subtle px-3 py-2 text-[0.8125rem] text-fg-muted">Only the owner can change these. {v.limited ? "You see the projects assigned to you." : "You see every project."}</p>
      ) : <Divided>
        <FieldRow label="Only show assigned projects" hint="When off, everyone sees every project and can change any flat.">
          <label className="flex items-center gap-3 text-sm"><Switch checked={v.settings.enabled} disabled={busy === "toggle"} onCheckedChange={toggle} aria-label="Only show managers and sales reps their assigned projects" />
            {v.settings.enabled ? "On: managers and sales reps see only their projects" : "Off: everyone sees every project"}</label>
        </FieldRow>
        <FieldRow label="Owner and admins" hint="Always see and change every project.">
          <Badge tone="success">Every project</Badge>
        </FieldRow>
        <FieldRow label="Managers and sales reps" hint={v.projects.length ? "Pick the projects for each person. A manager doesn't get their team's projects automatically." : ""} className="sm:grid-cols-[220px_1fr]">
          {!v.projects.length ? <p className="text-sm text-fg-muted">No projects yet. <Link href="/app/projects" className="text-primary hover:underline">Add one</Link> first.</p>
            : !v.people.length ? <p className="text-sm text-fg-muted">No managers or sales reps on the team yet. <Link href="/app/settings/team" className="text-primary hover:underline">Invite someone</Link>.</p>
            : <ul className="grid gap-2">
              {v.people.map((p) => (
                <li key={p.user_id} className="grid items-center gap-2 rounded-xl border border-border p-3 sm:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)]">
                  <span className="min-w-0"><span className="block truncate text-sm font-medium" translate="no">{p.name}</span><span className="block text-xs text-fg-muted">{p.role}{!p.project_ids.length && v.settings.enabled ? " · sees no projects yet" : ""}</span></span>
                  <MultiPick label="Projects" options={options} value={p.project_ids} onChange={(ids) => assign(p, ids)} empty="None" />
                </li>))}
            </ul>}
        </FieldRow>
        <FieldRow label="Good to know">
          <ul className="list-disc space-y-1.5 pl-4 text-[0.8125rem] text-fg-muted">
            <li>It applies to the Projects list, project pages, the Map, search and society sharing.</li>
            <li>On the Inventory page they see every flat. A flat of a project that isn&apos;t theirs shows a lock and opens view only: no status changes, edits, remarks or files.</li>
            <li>A flat you assign to someone by name stays theirs to work on, even in a project they aren&apos;t assigned.</li>
            <li>A sales rep who adds a new project gets it automatically.</li>
          </ul>
        </FieldRow>
      </Divided>}
    </SettingsSection>
  );
}
