"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Inbox, UserCheck } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { Avatar, Badge, Checkbox, Skeleton, cn, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { Divided, FieldRow, SettingsSection } from "./ui";

type Mode = "auto" | "review";
type Person = { id: string; name: string; role: string; open_leads: number; on_leave: boolean; in_rotation: boolean };
type View = { settings: { mode: Mode; pool: string[] }; people: Person[]; can_edit: boolean };
const KEY = ["lead-routing"];

/** "auto" unless the owner chose to review portal leads first; Integrations uses it to say where new enquiries go. */
export function useLeadRoutingMode(): Mode {
  const q = useQuery({ queryKey: KEY, queryFn: () => api.get<View>("/api/v1/lead-routing/settings"), staleTime: 60_000 });
  return q.data?.settings.mode ?? "auto";
}

/** Toast text for "n new leads just came in", worded for the workspace's mode. */
export const newLeadsText = (n: number, mode: Mode) => `${n} new lead${n === 1 ? "" : "s"} ${mode === "review" ? "waiting for review" : "given to your team"}`;

const MODES: { key: Mode; icon: typeof UserCheck; title: string; body: string }[] = [
  { key: "auto", icon: UserCheck, title: "Assign automatically", body: "Each new enquiry goes straight to a salesperson, who gets a notification. You still see every lead." },
  { key: "review", icon: Inbox, title: "Review portal leads first", body: "Enquiries from 99acres and other portals wait in Awaiting review until you pick who handles them." },
];

export function LeadRoutingSettings() {
  const qc = useQueryClient(); const toast = useToast();
  const q = useQuery({ queryKey: KEY, queryFn: () => api.get<View>("/api/v1/lead-routing/settings") });
  const v = q.data; const s = v?.settings; const off = !v?.can_edit;
  const save = async (ch: Partial<View["settings"]>) => {
    const prev = qc.getQueryData<View>(KEY);
    if (prev) qc.setQueryData<View>(KEY, { ...prev, settings: { ...prev.settings, ...ch } });
    try { qc.setQueryData(KEY, await api.put<View>("/api/v1/lead-routing/settings", ch)); }
    catch (e) { if (prev) qc.setQueryData(KEY, prev); toast.error("Couldn't save", (e as Error).message); }
  };
  const ticked = new Set(s?.pool ?? []);
  const toggle = (id: string, on: boolean) => save({ pool: (v?.people ?? []).filter((p) => (p.id === id ? on : ticked.has(p.id))).map((p) => p.id) });
  return (
    <SettingsSection title="Lead assignment" description="What happens when a lead arrives on its own: from 99acres and other portals, your website form, or a new WhatsApp chat.">
      {!s || !v ? <Skeleton className="h-72" /> : <>
        {off && <p className="mb-2 rounded-xl bg-bg-subtle px-3 py-2 text-[0.8125rem] text-fg-muted">Only the owner or an admin can change these.</p>}
        <div role="radiogroup" aria-label="New leads" className="grid gap-3 sm:grid-cols-2">
          {MODES.map(({ key, icon: I, title, body }) => (
            <label key={key} className={cn("flex cursor-pointer gap-3 rounded-xl border p-4 transition-colors", s.mode === key ? "border-primary bg-primary-soft" : "border-border hover:bg-surface-hover", off && "cursor-default opacity-80")}>
              <input type="radio" name="lead-routing-mode" checked={s.mode === key} disabled={off} onChange={() => save({ mode: key })} className="mt-1 accent-[var(--toggle)]" />
              <span><span className="flex items-center gap-2 text-sm font-medium"><I className="size-4" />{title}{key === "auto" && <Badge tone="neutral">Default</Badge>}</span>
                <span className="mt-1 block text-[0.8125rem] text-fg-muted">{body}</span></span>
            </label>))}
        </div>
        {s.mode === "review" && <p className="mt-3 text-[0.8125rem] text-fg-muted">Website and WhatsApp leads stay unassigned until someone takes them. <Link href="/app/leads?status=pending_review" className="text-primary hover:underline">Open leads awaiting review</Link></p>}
        {s.mode === "auto" && <Divided>
          <FieldRow label="Who gets them" hint="Tick people to choose who gets new leads, managers included. With nobody ticked, all Sales reps get them; managers, then the owner and admins, only when there are no reps.">
            <ul className="space-y-2">{v.people.map((p) => (
              <li key={p.id}><label className="flex items-center gap-3 text-sm">
                <Checkbox checked={ticked.has(p.id)} disabled={off} onCheckedChange={(x) => toggle(p.id, !!x)} aria-label={`Give new leads to ${p.name}`} />
                <Avatar name={p.name} size={26} />
                <span className="min-w-0 flex-1"><span className="block truncate font-medium">{p.name}</span><span className="block text-xs text-fg-muted">{p.role} · {p.open_leads} open lead{p.open_leads === 1 ? "" : "s"}</span></span>
                {p.on_leave ? <Badge tone="warning">On leave today</Badge> : p.in_rotation && <Badge tone="success">Getting leads</Badge>}
              </label></li>))}</ul>
          </FieldRow>
          <FieldRow label="How we choose" hint="Checked in this order for every new lead.">
            <ol className="list-decimal space-y-1.5 pl-4 text-[0.8125rem] text-fg-muted">
              <li>The buyer enquired before: it goes to whoever already handles them.</li>
              <li>The enquiry names one of your projects: it goes to that project's owner, if they get leads.</li>
              <li>Otherwise, the person with the fewest open leads. On a tie, whoever got a new lead longest ago.</li>
            </ol>
            <p className="mt-2 text-xs text-fg-subtle">People on approved leave today are skipped. An automation that assigns on “Lead created” runs first and wins. If nobody can take a portal lead, it waits in Awaiting review.</p>
          </FieldRow>
        </Divided>}
      </>}
    </SettingsSection>
  );
}
