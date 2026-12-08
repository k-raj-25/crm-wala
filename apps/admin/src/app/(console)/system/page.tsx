"use client";
import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, ChevronRight, Download, History, RefreshCw, Search, XCircle } from "lucide-react";
import { Fragment, useRef, useState } from "react";
import { Badge, Button, Card, CardHeader, EmptyState, ErrorState, Input, NativeSelect, Segmented, Skeleton, SkeletonRows, Table, TBody, TD, TH, THead, TR, timeAgo, useDebounce, ColumnsTable } from "@crm/ui";
import { PageHeader, Pager, StatusBadge } from "@/components/bits";
import { A, api } from "@/lib/api";
import type { Meta } from "@/lib/types";

type Row = Record<string, string | number | null | undefined>;
type Sys = {
  checks: Record<string, { ok: boolean; pending?: number | null; backend?: string; provider?: string; error?: string }>; time: string;
  jobs: { recent: Row[]; failed: Row[] }; email: { last_24h: Record<string, number>; failures: Row[] }; webhooks: { last_7d: Record<string, number>; recent: Row[]; failures: Row[] };
  api_errors: { last_24h: number; recent: Row[] }; integration_errors: Row[]; auth_events: Row[];
};
type Kind = "email" | "jobs" | "webhooks" | "api_errors" | "auth" | "integrations";
const NAMES: Record<string, string> = { database: "Database", redis: "Redis", job_queue: "Job queue", storage: "File storage", billing_provider: "Billing provider", email_provider: "Email provider", ai_provider: "AI provider" };
const KINDS: { value: Kind; label: string }[] = [
  { value: "email", label: "Emails" }, { value: "jobs", label: "Background jobs" }, { value: "webhooks", label: "Payment webhooks" },
  { value: "api_errors", label: "API errors" }, { value: "integrations", label: "Integrations" }, { value: "auth", label: "Sign-in events" },
];
/** Columns shown per history type, then every other field appears when a row is opened. */
const COLS: Record<Kind, { key: string; label: string; mono?: boolean }[]> = {
  email: [{ key: "status", label: "Status" }, { key: "to_address", label: "To" }, { key: "subject", label: "Subject" }, { key: "workspace_name", label: "Workspace" }, { key: "error", label: "Error" }],
  jobs: [{ key: "name", label: "Job", mono: true }, { key: "status", label: "Status" }, { key: "duration_ms", label: "Duration" }, { key: "error", label: "Error" }],
  webhooks: [{ key: "provider", label: "Provider" }, { key: "event_type", label: "Event", mono: true }, { key: "status", label: "Status" }, { key: "error", label: "Error" }],
  api_errors: [{ key: "status", label: "Code" }, { key: "path", label: "Route", mono: true }, { key: "workspace_name", label: "Workspace" }, { key: "message", label: "Error" }],
  integrations: [{ key: "provider", label: "Connection" }, { key: "status", label: "Status" }, { key: "workspace_name", label: "Workspace" }, { key: "error", label: "Error" }],
  auth: [{ key: "event", label: "Event" }, { key: "email", label: "Account" }, { key: "ip", label: "IP", mono: true }, { key: "realm", label: "Area" }],
};
const LABELS: Record<string, string> = { created_at: "Time", updated_at: "Updated", to_address: "To", template_key: "Template", workspace_name: "Workspace", workspace_id: "Workspace id", duration_ms: "Duration (ms)", event_type: "Event", event_id: "Event id", processed_at: "Processed", request_id: "Request id", user_agent: "Browser / device", subject_id: "Account id", account_label: "Account", last_synced_at: "Last synced" };

/** Full date and time with seconds, in the viewer's time zone, e.g. "8 Dec 2026, 1:46:05 pm". */
const stamp = (iso: unknown) => {
  if (!iso) return "—";
  const d = new Date(String(iso));
  return isNaN(+d) ? String(iso) : d.toLocaleString("en-IN", { day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit", second: "2-digit" });
};
const isTime = (k: string) => k.endsWith("_at");
const ms = (v: unknown) => v == null || v === "" ? "—" : Number(v) < 1000 ? `${v} ms` : `${(Number(v) / 1000).toFixed(1)} s`;
const txt = (v: unknown) => v == null || v === "" ? "—" : String(v);

function When({ iso }: { iso: unknown }) {
  return <span className="whitespace-nowrap" title={iso ? String(iso) : undefined}><span className="text-fg">{stamp(iso)}</span>{!!iso && <span className="block text-[0.6875rem] text-fg-subtle">{timeAgo(String(iso))}</span>}</span>;
}
function Empty({ text }: { text: string }) { return <p className="px-5 py-6 text-sm text-fg-muted">{text}</p>; }
function HistoryBtn({ onClick, label = "History" }: { onClick: () => void; label?: string }) {
  return <Button variant="ghost" size="sm" onClick={onClick}><History /> {label}</Button>;
}

function Details({ row }: { row: Row }) {
  const keys = Object.keys(row).filter((k) => k !== "id" && row[k] != null && row[k] !== "");
  return (
    <dl className="grid gap-x-6 gap-y-2 text-xs sm:grid-cols-2">
      {keys.map((k) => <div key={k} className={k === "error" || k === "message" || k === "user_agent" ? "sm:col-span-2" : ""}>
        <dt className="text-fg-subtle">{LABELS[k] ?? k.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase())}</dt>
        <dd className={`break-words ${k === "error" || k === "message" ? "whitespace-pre-wrap font-mono text-danger" : ""}`}>{isTime(k) ? stamp(row[k]) : k === "duration_ms" ? ms(row[k]) : txt(row[k])}</dd>
      </div>)}
    </dl>
  );
}

function HistoryPanel({ kind, setKind }: { kind: Kind; setKind: (k: Kind) => void }) {
  const [q, setQ] = useState(""); const [status, setStatus] = useState(""); const [from, setFrom] = useState(""); const [to, setTo] = useState("");
  const [everything, setEverything] = useState(false); const [page, setPage] = useState(1); const [open, setOpen] = useState<string | null>(null);
  const dq = useDebounce(q, 300);
  const params = { kind, q: dq, status, from, to, page, per_page: 50, only_bad: everything ? "0" : "1" };
  const h = useQuery({ queryKey: ["system-history", params], queryFn: () => api.page<Row>(`${A}/system/history`, params), placeholderData: (p) => p });
  const reset = (fn: () => void) => { fn(); setPage(1); setOpen(null); };
  const counts = (h.data?.meta.status_counts ?? {}) as Record<string, number>;
  const csv = `${A}/system/history${api.qs({ ...params, page: undefined, per_page: undefined, format: "csv" })}`;
  const cols = COLS[kind];
  const statusKey = kind === "auth" ? "event" : "status";
  const tone = (v: string) => /fail|error|lockout|reuse|reconnect/.test(v) || /^5\d\d$/.test(v) ? "danger" : /sent|success|processed|connected|logged/.test(v) ? "success" : "neutral";
  return (
    <Card className="mt-6">
      <CardHeader title="History" description="Every recorded entry, newest first. Filter by type, status, date and text, then export what you see."
        actions={<Button variant="secondary" size="sm" asChild><a href={csv} download><Download /> Export CSV</a></Button>} />
      <div className="px-5 pt-3"><Segmented value={kind} onChange={(v) => reset(() => { setKind(v); setStatus(""); })} options={KINDS} size="sm" /></div>
      <div className="flex flex-wrap items-center gap-2 border-b border-border p-3 px-5">
        <div className="min-w-[220px] flex-1"><Input icon={<Search />} placeholder="Search address, subject, route, error, IP…" value={q} onChange={(e) => reset(() => setQ(e.target.value))} aria-label="Search history" /></div>
        <div className="w-48"><NativeSelect value={status} onChange={(e) => reset(() => setStatus(e.target.value))} aria-label="Status">
          <option value="">{kind === "auth" ? "All events" : "All statuses"}</option>
          {Object.entries(counts).map(([k, n]) => <option key={k} value={k}>{k.replace(/_/g, " ")} ({n})</option>)}
        </NativeSelect></div>
        <div className="w-40"><Input type="date" value={from} onChange={(e) => reset(() => setFrom(e.target.value))} aria-label="From date" /></div>
        <div className="w-40"><Input type="date" value={to} onChange={(e) => reset(() => setTo(e.target.value))} aria-label="To date" /></div>
        {(kind === "auth" || kind === "integrations") && <label className="flex items-center gap-2 text-sm text-fg-muted"><input type="checkbox" checked={everything} onChange={(e) => reset(() => setEverything(e.target.checked))} />{kind === "auth" ? "Include successful sign-ins" : "Include healthy connections"}</label>}
        {(q || status || from || to) && <Button variant="ghost" size="sm" onClick={() => reset(() => { setQ(""); setStatus(""); setFrom(""); setTo(""); })}>Clear filters</Button>}
      </div>
      {Object.keys(counts).length > 0 && <div className="flex flex-wrap gap-2 px-5 pt-3">{Object.entries(counts).map(([k, n]) => <button key={k} type="button" onClick={() => reset(() => setStatus(status === k ? "" : k))} className={status && status !== k ? "opacity-50" : ""}><Badge tone={tone(k)}>{k.replace(/_/g, " ")}: {n}</Badge></button>)}</div>}
      {h.isError ? <ErrorState compact kind="unavailable" onRetry={() => h.refetch()} /> : h.isLoading ? <div className="p-4"><SkeletonRows rows={8} /></div> : !h.data?.data.length ? <EmptyState compact title="Nothing found" description="No entries match those filters." /> : (
        <div className="mt-2 overflow-x-auto"><Table>
          <THead><TR><TH className="w-8" /><TH>Time</TH>{cols.map((c) => <TH key={c.key}>{c.label}</TH>)}</TR></THead>
          <TBody>{h.data.data.map((r) => {
            const id = String(r.id); const isOpen = open === id;
            return (
              <Fragment key={id}>
                <TR className="cursor-pointer hover:bg-surface-hover" onClick={() => setOpen(isOpen ? null : id)}>
                  <TD><ChevronRight className={`size-4 text-fg-subtle transition-transform ${isOpen ? "rotate-90" : ""}`} /></TD>
                  <TD className="text-xs"><When iso={r.created_at} /></TD>
                  {cols.map((c) => <TD key={c.key} className={`max-w-[320px] text-xs ${c.mono ? "font-mono" : ""} ${c.key === "error" || c.key === "message" ? "text-danger" : "text-fg-muted"}`}>
                    {c.key === statusKey ? <Badge tone={tone(String(r[c.key]))}>{txt(r[c.key]).replace(/_/g, " ")}</Badge>
                      : c.key === "duration_ms" ? ms(r[c.key])
                      : c.key === "path" ? `${txt(r.method)} ${txt(r.path)}`
                      : <span className="line-clamp-2 break-words" title={txt(r[c.key])}>{txt(r[c.key])}</span>}
                  </TD>)}
                </TR>
                {isOpen && <tr className="bg-bg-subtle"><td colSpan={cols.length + 2} className="px-6 py-3"><Details row={r} /></td></tr>}
              </Fragment>);
          })}</TBody></Table></div>)}
      <Pager meta={h.data?.meta as Meta | undefined} onPage={(p) => { setPage(p); setOpen(null); }} />
    </Card>
  );
}

export default function Page() {
  const q = useQuery({ queryKey: ["system"], queryFn: () => api.get<Sys>(`${A}/system`), refetchInterval: 30_000, staleTime: 0 });
  const [kind, setKind] = useState<Kind>("email");
  const histRef = useRef<HTMLDivElement>(null);
  const show = (k: Kind) => { setKind(k); requestAnimationFrame(() => histRef.current?.scrollIntoView({ behavior: "smooth", block: "start" })); };
  const s = q.data;
  if (q.isError) return <ErrorState kind="unavailable" onRetry={() => q.refetch()} />;
  const allOk = s && Object.values(s.checks).every((c) => c.ok);
  return (
    <>
      <PageHeader title="System health" description={s ? `Last checked ${stamp(s.time)} (${timeAgo(s.time)}) · refreshes every 30s` : "Checking…"}
        actions={<><Badge tone={allOk ? "success" : "danger"} dot>{s ? (allOk ? "All systems operational" : "Degraded") : "…"}</Badge><Button variant="secondary" size="sm" onClick={() => q.refetch()} loading={q.isFetching}><RefreshCw /> Refresh</Button></>} />
      <div className="mb-6 grid grid-cols-2 gap-3 md:grid-cols-4">
        {!s ? Array.from({ length: 7 }).map((_, i) => <Skeleton key={i} className="h-20" />) : Object.entries(s.checks).map(([k, c]) => (
          <Card key={k} className="flex items-center gap-3 p-4">
            {c.ok ? <CheckCircle2 className="size-5 shrink-0 text-success" /> : <XCircle className="size-5 shrink-0 text-danger" />}
            <div className="min-w-0"><p className="text-sm font-medium">{NAMES[k] ?? k}</p><p className="truncate text-xs text-fg-muted">{c.error ?? c.provider ?? c.backend ?? (k === "job_queue" ? `${c.pending ?? 0} pending` : c.ok ? "OK" : "Down")}</p></div>
          </Card>))}
      </div>
      <div className="grid gap-4 xl:grid-cols-2">
        <Card><CardHeader title="Background jobs" description="Latest 8 runs" actions={<HistoryBtn onClick={() => show("jobs")} />} />
          <div className="mt-2 overflow-x-auto">{!s ? <Skeleton className="m-4 h-32" /> : !s.jobs.recent.length ? <Empty text="No jobs have run yet." /> : <ColumnsTable id="admin-system-1" columns={[{ key: "job", label: "Job", locked: true }, { key: "status", label: "Status" }, { key: "when", label: "When" }, { key: "duration", label: "Duration" }]}><Table><THead><TR><TH col="job">Job</TH><TH col="status">Status</TH><TH col="when">When</TH><TH col="duration" className="text-right">Duration</TH></TR></THead><TBody>{s.jobs.recent.slice(0, 8).map((j) => <TR key={String(j.id)}><TD col="job" className="font-mono text-xs">{j.name}</TD><TD col="status"><StatusBadge status={String(j.status) === "success" ? "succeeded" : String(j.status)} /></TD><TD col="when" className="text-xs"><When iso={j.created_at} /></TD><TD col="duration" className="tabular text-right text-fg-muted">{ms(j.duration_ms)}</TD></TR>)}</TBody></Table></ColumnsTable>}</div>
          {s && s.jobs.failed.length > 0 && <div className="border-t border-border p-4"><div className="mb-2 flex items-center justify-between"><p className="text-sm font-medium text-danger">Latest failed runs (any date)</p><HistoryBtn label="All failures" onClick={() => show("jobs")} /></div><ul className="space-y-1.5 text-xs text-fg-muted">{s.jobs.failed.slice(0, 5).map((j) => <li key={String(j.id)}><span className="font-mono">{j.name}</span> · <span className="text-fg">{stamp(j.created_at)}</span> · <span title={txt(j.error)}>{String(j.error ?? "").slice(0, 140)}</span></li>)}</ul></div>}</Card>
        <Card><CardHeader title="Email delivery" description="Counts are for the last 24 hours" actions={<HistoryBtn onClick={() => show("email")} />} />
          <div className="p-5 pt-3">{!s ? <Skeleton className="h-24" /> : <>
            <div className="flex flex-wrap gap-2">{Object.entries(s.email.last_24h).map(([k, v]) => <Badge key={k} tone={k === "failed" ? "danger" : k === "sent" ? "success" : "neutral"}>{k}: {v}</Badge>)}{!Object.keys(s.email.last_24h).length && <span className="text-sm text-fg-muted">No emails in the last 24 hours.</span>}</div>
            {s.email.failures.length > 0 && <><p className="mt-4 text-xs font-medium text-fg-muted">Latest {s.email.failures.length} failures (any date)</p>
              <ul className="mt-2 space-y-2 text-xs text-fg-muted">{s.email.failures.map((e) => <li key={String(e.id)} className="min-w-0">
                <p className="truncate"><span className="text-danger">failed</span> · <span className="text-fg">{stamp(e.created_at)}</span> <span className="text-fg-subtle">({timeAgo(String(e.created_at))})</span> → {txt(e.to_address)}</p>
                <p className="truncate text-fg-subtle" title={`${txt(e.subject)} · ${txt(e.error)}`}>{txt(e.subject)}{e.template_key ? ` · ${e.template_key}` : ""}{e.workspace_name ? ` · ${e.workspace_name}` : ""} · via {txt(e.provider)} · {txt(e.error)}</p>
              </li>)}</ul></>}</>}</div></Card>
        <Card><CardHeader title="Payment webhooks" description="Counts are for the last 7 days" actions={<HistoryBtn onClick={() => show("webhooks")} />} />
          <div className="p-5 pt-3">{!s ? <Skeleton className="h-24" /> : <>
            <div className="mb-3 flex flex-wrap gap-2">{Object.entries(s.webhooks.last_7d).map(([k, v]) => <Badge key={k} tone={k === "failed" ? "danger" : k === "processed" ? "success" : "neutral"}>{k}: {v}</Badge>)}{!Object.keys(s.webhooks.last_7d).length && <span className="text-sm text-fg-muted">No webhooks received.</span>}</div>
            <ul className="space-y-1.5 text-xs text-fg-muted">{s.webhooks.recent.slice(0, 6).map((w) => <li key={String(w.id)} className="flex items-center justify-between gap-3"><span className="min-w-0 truncate"><span className="text-fg">{stamp(w.created_at)}</span> · <span className="font-mono">{String(w.provider)} · {String(w.event_type ?? "")}</span>{w.error ? <span className="text-danger"> · {String(w.error).slice(0, 80)}</span> : null}</span><StatusBadge status={String(w.status)} /></li>)}</ul></>}</div></Card>
        <Card><CardHeader title="API errors" description={s ? `${s.api_errors.last_24h} in the last 24 hours · latest 8 below` : undefined} actions={<HistoryBtn onClick={() => show("api_errors")} />} />
          <div className="mt-2 overflow-x-auto">{!s ? <Skeleton className="m-4 h-32" /> : !s.api_errors.recent.length ? <Empty text="No server errors recorded." /> : <ColumnsTable id="admin-system-2" columns={[{ key: "when", label: "When", locked: true }, { key: "route", label: "Route" }, { key: "error", label: "Error" }, { key: "workspace", label: "Workspace" }]}><Table><THead><TR><TH col="when">When</TH><TH col="route">Route</TH><TH col="error">Error</TH><TH col="workspace">Workspace</TH></TR></THead><TBody>{s.api_errors.recent.slice(0, 8).map((e) => <TR key={String(e.id)}><TD col="when" className="text-xs"><When iso={e.created_at} /></TD><TD col="route" className="font-mono text-xs">{String(e.status ?? "")} {String(e.method ?? "")} {String(e.path ?? "")}</TD><TD col="error" className="max-w-[240px] truncate text-xs text-danger" title={String(e.message ?? "")}>{String(e.message ?? "")}</TD><TD col="workspace" className="text-xs text-fg-muted">{txt(e.workspace_name)}</TD></TR>)}</TBody></Table></ColumnsTable>}</div></Card>
        <Card><CardHeader title="Integration errors" description="Workspaces whose connections need attention" actions={<HistoryBtn onClick={() => show("integrations")} />} />
          <div className="mt-2">{!s ? <Skeleton className="m-4 h-24" /> : !s.integration_errors.length ? <Empty text="All integrations healthy." /> : <ul className="divide-y divide-border">{s.integration_errors.map((i, n) => <li key={n} className="flex items-center justify-between gap-3 px-5 py-2.5 text-sm"><div className="min-w-0"><p className="font-medium capitalize">{String(i.provider).replace(/_/g, " ")}{i.workspace_name ? <span className="font-normal normal-case text-fg-muted"> · {i.workspace_name}</span> : null}</p><p className="truncate text-xs text-fg-muted" title={txt(i.error)}>{stamp(i.updated_at)} · {i.error ?? "Needs re-authorisation"}</p></div><StatusBadge status={String(i.status)} /></li>)}</ul>}</div></Card>
        <Card><CardHeader title="Security signals" description="Latest failed sign-ins, lockouts, token reuse" actions={<HistoryBtn onClick={() => show("auth")} />} />
          <div className="mt-2 overflow-x-auto">{!s ? <Skeleton className="m-4 h-24" /> : !s.auth_events.length ? <Empty text="No suspicious authentication events." /> : <ColumnsTable id="admin-system-3" columns={[{ key: "when", label: "When", locked: true }, { key: "event", label: "Event" }, { key: "account", label: "Account" }, { key: "ip", label: "IP" }]}><Table><THead><TR><TH col="when">When</TH><TH col="event">Event</TH><TH col="account">Account</TH><TH col="ip">IP</TH></TR></THead><TBody>{s.auth_events.map((e) => <TR key={String(e.id)}><TD col="when" className="text-xs"><When iso={e.created_at} /></TD><TD col="event"><Badge tone={e.event === "login_failed" ? "warning" : "danger"}>{String(e.event).replace(/_/g, " ")}</Badge></TD><TD col="account" className="max-w-[180px] truncate text-xs" title={txt(e.user_agent)}>{String(e.email ?? "")}{e.realm === "admin" ? " (admin)" : ""}</TD><TD col="ip" className="font-mono text-xs text-fg-muted">{String(e.ip ?? "")}</TD></TR>)}</TBody></Table></ColumnsTable>}</div></Card>
      </div>
      <div ref={histRef} className="scroll-mt-4"><HistoryPanel kind={kind} setKind={setKind} /></div>
    </>
  );
}
