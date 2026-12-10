"use client";
import { useQuery } from "@tanstack/react-query";
import { Building2, ChevronRight, Download, Search, UserRound, Users, Zap } from "lucide-react";
import { Fragment, useMemo, useState } from "react";
import { Badge, Button, Card, EmptyState, ErrorState, Input, SkeletonRows, Table, TBody, TD, TH, THead, TR, formatDate, useDebounce, ColumnsTable } from "@crm/ui";
import { PageHeader, Pager } from "@/components/bits";
import { DateFilter, type DateRange, FacetFilter, type FacetOption } from "@/components/facet-filter";
import { A, api } from "@/lib/api";
import type { Meta } from "@/lib/types";

type Log = { id: string; created_at: string; actor_type: string; actor_label: string | null; action: string; entity_type: string | null; entity_id: string | null; workspace_name: string | null; summary: string | null; before: unknown; after: unknown; ip: string | null; user_agent: string | null; impersonator_id: string | null; impersonator_label: string | null };
const TONE = { admin: "warning", system: "neutral", user: "primary" } as const;

// Friendly names for the first part of an action code ("auth.login_failed" → Sign-ins).
const AREAS: Record<string, string> = {
  auth: "Sign-ins", admin: "Super Admin", lead: "Leads", contact: "Clients", company: "Builders", deal: "Deals", task: "Tasks", note: "Notes", call: "Calls",
  meeting: "Meetings", email: "Email", unit: "Flats", tower: "Towers", project: "Projects", team: "Team", role: "Roles", workspace: "Workspace settings",
  whatsapp: "WhatsApp", chat: "Chats", billing: "Billing", data: "Import & export", integration: "Integrations", automation: "Automations", pipeline: "Pipelines",
  site_visit: "Site visits", attendance: "Attendance", leave: "Leave", rental: "Rentals", marketing: "Marketing", learn: "Learn & Grow", ai: "AI assistant",
  user: "Account", phone: "Phone numbers", file: "Files", report: "Reports", broker_requirement: "Broker requirements", custom_field: "Custom fields",
};
const area = (a: string) => { const k = a.split(".")[0]; return AREAS[k] ?? k.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase()); };
const nice = (a: string) => { const rest = a.split(".").slice(1).join(" ") || a; return rest.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase()); };
type Facets = { actions: { value: string; count: number }[]; workspaces: FacetOption[]; people: (FacetOption & { type: string })[] };
const WHO: FacetOption[] = [{ value: "admin", label: "Super Admin staff" }, { value: "user", label: "Customers" }, { value: "system", label: "System" }];

export default function Page() {
  const [q, setQ] = useState(""); const [who, setWho] = useState<string[]>([]); const [actions, setActions] = useState<string[]>([]);
  const [workspaces, setWorkspaces] = useState<string[]>([]); const [people, setPeople] = useState<string[]>([]);
  const [dates, setDates] = useState<DateRange>({ from: "", to: "" }); const [page, setPage] = useState(1);
  const [open, setOpen] = useState<string | null>(null);
  const dq = useDebounce(q, 300);
  const params = { q: dq, actor_type: who[0], actions, workspace_ids: workspaces, actor_ids: people, from: dates.from, to: dates.to, page, per_page: 50 };
  const logs = useQuery({ queryKey: ["audit", params], queryFn: () => api.page<Log>(`${A}/audit-logs`, params), placeholderData: (p) => p });
  const facets = useQuery({ queryKey: ["audit-facets"], queryFn: () => api.get<Facets>(`${A}/audit-logs/facets`), staleTime: 60_000 });
  const actionOpts = useMemo<FacetOption[]>(() => (facets.data?.actions ?? []).map((a) => ({ value: a.value, label: nice(a.value), hint: a.value, count: a.count, group: area(a.value) }))
    .sort((x, y) => (x.group ?? "").localeCompare(y.group ?? "") || x.label.localeCompare(y.label)), [facets.data]);
  const peopleOpts = useMemo<FacetOption[]>(() => (facets.data?.people ?? []).filter((p) => !who.length || who.includes(p.type))
    .map((p) => ({ ...p, hint: [p.hint, p.type === "admin" ? "Super Admin" : p.type === "user" ? "Customer" : "System"].filter(Boolean).join(" · ") })), [facets.data, who]);
  const set = <T,>(fn: (v: T) => void) => (v: T) => { fn(v); setPage(1); };
  const any = !!(q || who.length || actions.length || workspaces.length || people.length || dates.from || dates.to);
  const clearAll = () => { setQ(""); setWho([]); setActions([]); setWorkspaces([]); setPeople([]); setDates({ from: "", to: "" }); setPage(1); };
  const csv = `${A}/audit-logs${api.qs({ ...params, page: undefined, per_page: undefined, format: "csv" })}`;
  const total = (logs.data?.meta as Meta | undefined)?.total;
  return (
    <>
      <PageHeader title="Audit logs" description="Append-only record of admin and customer actions." actions={<Button variant="secondary" asChild><a href={csv} download><Download /> Export CSV</a></Button>} />
      <Card>
        <div className="space-y-3 border-b border-border p-3">
          <Input icon={<Search />} placeholder="Search everything: summary, person or action…" value={q} onChange={(e) => set(setQ)(e.target.value)} aria-label="Search audit logs" />
          <div className="flex flex-wrap items-center gap-2">
            <FacetFilter label="Action" icon={<Zap />} options={actionOpts} selected={actions} onChange={set(setActions)} loading={facets.isLoading} searchPlaceholder="Search actions, e.g. sign in, deleted…" width={340} />
            <FacetFilter label="Workspace" icon={<Building2 />} options={facets.data?.workspaces ?? []} selected={workspaces} onChange={set(setWorkspaces)} loading={facets.isLoading} />
            <FacetFilter label="Person" icon={<UserRound />} options={peopleOpts} selected={people} onChange={set(setPeople)} loading={facets.isLoading} searchPlaceholder="Search name or email…" />
            <FacetFilter label="Done by" icon={<Users />} options={WHO} selected={who} onChange={set(setWho)} single />
            <DateFilter value={dates} onChange={set(setDates)} />
            {any && <button type="button" onClick={clearAll} className="ml-1 text-[13px] font-medium text-fg-muted hover:text-fg">Clear all</button>}
            {total !== undefined && <span className="tabular ml-auto text-xs text-fg-subtle">{total.toLocaleString()} {total === 1 ? "entry" : "entries"}</span>}
          </div>
        </div>
        {logs.isError ? <ErrorState compact kind="unavailable" onRetry={() => logs.refetch()} /> : logs.isLoading ? <div className="p-4"><SkeletonRows rows={10} /></div> : !logs.data?.data.length ? <EmptyState compact title="No log entries" description="Nothing matches those filters." /> : (
          <div className="overflow-x-auto"><ColumnsTable id="admin-audit" columns={[{ key: "time", label: "Time", locked: true }, { key: "actor", label: "Actor" }, { key: "action", label: "Action" }, { key: "summary", label: "Summary" }, { key: "workspace", label: "Workspace" }]}><Table>
            <THead><TR><TH className="w-8" /><TH col="time">Time</TH><TH col="actor">Actor</TH><TH col="action">Action</TH><TH col="summary">Summary</TH><TH col="workspace">Workspace</TH></TR></THead>
            <TBody>{logs.data.data.map((l) => {
              const has = !!(l.before || l.after || l.user_agent || l.ip || l.impersonator_id); const isOpen = open === l.id;
              return (
                <Fragment key={l.id}>
                  <TR className={has ? "cursor-pointer hover:bg-surface-hover" : ""} onClick={() => has && setOpen(isOpen ? null : l.id)}>
                    <TD>{has && <ChevronRight className={`size-4 text-fg-subtle transition-transform ${isOpen ? "rotate-90" : ""}`} />}</TD>
                    <TD col="time" className="whitespace-nowrap text-fg-muted">{formatDate(l.created_at, "datetime")}</TD>
                    <TD col="actor"><Badge tone={TONE[l.actor_type as keyof typeof TONE] ?? "neutral"}>{l.actor_type}</Badge> <span className="text-sm">{l.actor_label}</span>{l.impersonator_id && <> <Badge tone="danger">via support: {l.impersonator_label ?? "admin"}</Badge></>}</TD>
                    <TD col="action" className="font-mono text-xs">{l.action}</TD>
                    <TD col="summary" className="max-w-[420px] text-fg-muted"><span className="line-clamp-2">{l.summary}</span></TD>
                    <TD col="workspace" className="text-fg-muted">{l.workspace_name ?? "—"}</TD>
                  </TR>
                  {isOpen && <tr className="bg-bg-subtle"><td colSpan={6} className="px-6 py-3"><div className="grid gap-3 md:grid-cols-2">
                    {([["Before", l.before], ["After", l.after]] as const).map(([t, v]) => <div key={t}><p className="mb-1 text-xs font-medium uppercase text-fg-subtle">{t}</p><pre className="max-h-56 overflow-auto rounded-lg border border-border bg-surface p-3 text-xs">{v ? JSON.stringify(v, null, 2) : "—"}</pre></div>)}
                    <p className="text-xs text-fg-subtle md:col-span-2">IP {l.ip ?? "—"} · device {l.user_agent || "—"} · entity {l.entity_type ?? "—"} {l.entity_id ?? ""}{l.impersonator_id ? ` · done by support admin ${l.impersonator_label ?? l.impersonator_id} while impersonating` : ""}</p></div></td></tr>}
                </Fragment>);
            })}</TBody></Table></ColumnsTable></div>)}
        <Pager meta={logs.data?.meta as Meta | undefined} onPage={setPage} />
      </Card>
    </>
  );
}
