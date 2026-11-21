"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, Play, RefreshCw } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { Badge, Button, Card, CardHeader, Dialog, DialogContent, ErrorState, Skeleton, Table, TBody, TD, TH, THead, TR, cn, formatDate, timeAgo, useToast } from "@crm/ui";
import { PageHeader, StatusBadge } from "@/components/bits";
import { useOps } from "@/components/ops";
import { A, api } from "@/lib/api";
import { useCan } from "@/lib/hooks";

type Run = { id: string; name: string; status: string; created_at: string; duration_ms: number | null; error: string | null; detail: Record<string, unknown> };
type Job = { name: string; description: string; schedule: string; every_s: number | null; runs_24h: number; failed_24h: number; avg_ms: number | null; last: Run | null; late: boolean };
type Data = { jobs: Job[]; workers: number | null; failures: Run[] };

const ms = (v: number | null | undefined) => v == null ? "—" : v < 1000 ? `${v} ms` : `${(v / 1000).toFixed(1)} s`;
const TITLES: Record<string, string> = { send_wa_campaigns: "Send WhatsApp campaigns", send_welcome_messages: "Send welcome messages", sync_99acres: "Sync 99acres", ops_alerts: "Server alerts", fetch_whatsapp_media: "Fetch WhatsApp media" };
const pretty = (n: string) => TITLES[n] ?? n.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

export default function Page() {
  const can = useCan();
  const q = useQuery({ queryKey: ["app-jobs"], queryFn: () => api.get<Data>(`${A}/ops/app-jobs`), refetchInterval: 30_000, enabled: can() });
  const ops = useOps();
  const [runs, setRuns] = React.useState<string | null>(null);
  const [running, setRunning] = React.useState<string | null>(null);
  const toast = useToast(); const qc = useQueryClient();
  if (!can()) return <ErrorState kind="permission" />;
  if (q.isError) return <ErrorState kind="unavailable" onRetry={() => q.refetch()} />;
  const d = q.data;
  const late = d?.jobs.filter((j) => j.late) ?? [];
  const s = ops.data?.server && ops.data.helper.connected ? ops.data.server : null;

  const run = async (name: string) => {
    setRunning(name);
    try {
      const r = await api.post<{ mode: string; detail?: Record<string, unknown> }>(`${A}/ops/app-jobs/${name}/run`);
      toast.success(r.mode === "worker" ? `${pretty(name)} started` : `${pretty(name)} finished`, r.mode === "worker" ? "The background worker is running it now." : undefined);
      setTimeout(() => qc.invalidateQueries({ queryKey: ["app-jobs"] }), r.mode === "worker" ? 3000 : 0);
    } catch (e) { toast.error("Couldn't run it", (e as Error).message); } finally { setRunning(null); }
  };

  return (
    <>
      <PageHeader title="Background jobs" description="Everything the CRM does by itself on a timer: reminders, campaigns, billing, clean-ups, and the server's own backups."
        actions={<>{d && <Badge tone={d.workers === null ? "neutral" : d.workers > 0 ? "success" : "danger"} dot>{d.workers === null ? "Runs inside the API (no worker here)" : d.workers > 0 ? `${d.workers} worker online` : "No worker answering"}</Badge>}
          <Button variant="secondary" size="sm" onClick={() => q.refetch()} loading={q.isFetching}><RefreshCw /> Refresh</Button></>} />

      {d && d.workers === 0 && <Card className="mb-4 border-danger/50 p-4 text-sm"><p className="font-medium text-danger">The background worker isn&apos;t answering</p><p className="text-fg-muted">Reminders, campaigns and other timed work stop until it is back. Restart it on the <Link className="text-primary hover:underline" href="/server">Server</Link> page (Background worker, Restart) and look at its log under Logs.</p></Card>}
      {late.length > 0 && <Card className="mb-4 border-warning/50 p-4 text-sm"><p className="font-medium text-warning">{late.length} job{late.length > 1 ? "s haven't" : " hasn't"} run when expected</p><p className="text-fg-muted">{late.map((j) => pretty(j.name)).join(", ")}. Usually the worker is stopped or overloaded.</p></Card>}

      <Card className="mb-4">
        <CardHeader title="CRM jobs" description="Last 24 hours" />
        {!d ? <div className="p-4"><Skeleton className="h-60" /></div> : (
          <div className="overflow-x-auto"><Table>
            <THead><TR><TH>Job</TH><TH>When it runs</TH><TH>Last run</TH><TH className="text-right">Runs</TH><TH className="text-right">Failed</TH><TH className="text-right">Usually takes</TH><TH /></TR></THead>
            <TBody>{d.jobs.map((j) => (
              <TR key={j.name}>
                <TD><p className="font-medium">{pretty(j.name)}</p><p className="text-xs text-fg-muted">{j.description}</p></TD>
                <TD className="whitespace-nowrap text-fg-muted">{j.schedule}</TD>
                <TD className="whitespace-nowrap">{j.last ? <span className="flex items-center gap-2"><StatusBadge status={j.last.status === "success" ? "succeeded" : j.last.status} /><span className="text-fg-muted" title={formatDate(j.last.created_at, "datetime")}>{timeAgo(j.last.created_at)}</span>{j.late && <Badge tone="warning">late</Badge>}</span> : <span className="text-fg-subtle">Not yet</span>}</TD>
                <TD className="tabular text-right text-fg-muted">{j.runs_24h.toLocaleString("en-IN")}</TD>
                <TD className={cn("tabular text-right", j.failed_24h ? "font-medium text-danger" : "text-fg-muted")}>{j.failed_24h}</TD>
                <TD className="tabular text-right text-fg-muted">{ms(j.avg_ms)}</TD>
                <TD className="whitespace-nowrap text-right">
                  <Button size="xs" variant="ghost" onClick={() => setRuns(j.name)}>History</Button>
                  {j.every_s != null && <Button size="xs" variant="ghost" loading={running === j.name} onClick={() => run(j.name)}><Play /> Run now</Button>}
                </TD>
              </TR>))}</TBody>
          </Table></div>)}
      </Card>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader title="Server jobs" description="Run by the server helper on the VPS" />
          {!s ? <p className="px-5 pb-5 text-sm text-fg-muted">{ops.data?.helper.reason === "not_installed" ? "Only on the VPS install." : "The server helper isn't connected."}</p> : (
            <ul className="divide-y divide-border">
              {[
                { name: "Nightly database backup", when: s.settings.backup_enabled ? `Every night at ${s.settings.backup_time}` : "Off", last: s.last_backup },
                { name: "Backup restore check", when: s.settings.verify_weekly ? "Sundays, after the backup" : "Off", last: s.last_verify },
                { name: "Disk clean-up", when: s.settings.cleanup_weekly ? "Sundays at 04:30" : "Off", last: s.last_cleanup },
              ].map((x) => (
                <li key={x.name} className="flex items-center justify-between gap-3 px-5 py-3 text-sm">
                  <span className="flex items-center gap-2.5"><CalendarClock className="size-4 text-fg-muted" /><span><span className="block font-medium">{x.name}</span><span className="block text-xs text-fg-muted">{x.when} ({s.host.timezone})</span></span></span>
                  {x.last ? <span className="flex items-center gap-2"><StatusBadge status={x.last.status} /><span className="text-fg-muted">{x.last.finished_at ? timeAgo(x.last.finished_at) : ""}</span></span> : <span className="text-fg-subtle">Not yet</span>}
                </li>))}
              <li className="flex items-center justify-between gap-3 px-5 py-3 text-sm"><span className="flex items-center gap-2.5"><CalendarClock className="size-4 text-fg-muted" /><span><span className="block font-medium">HTTPS certificate renewal</span><span className="block text-xs text-fg-muted">Twice a day by certbot; renews 30 days before expiry</span></span></span>{s.cert ? <Badge tone={s.cert.days_left < 20 ? "warning" : "success"}>{s.cert.days_left} days left</Badge> : <span className="text-fg-subtle">Not set up</span>}</li>
              <li className="px-5 py-3 text-xs text-fg-muted">Change times on <Link className="text-primary hover:underline" href="/backups">Backups</Link>. Server alerts are emailed to superadmins by the Server alerts job above.</li>
            </ul>)}
        </Card>
        <Card>
          <CardHeader title="Recent failures" description="Newest first" />
          {!d ? <Skeleton className="m-4 h-32" /> : !d.failures.length ? <p className="px-5 pb-5 text-sm text-fg-muted">No failed runs.</p> : (
            <ul className="divide-y divide-border">{d.failures.slice(0, 10).map((f) => (
              <li key={f.id} className="px-5 py-2.5 text-sm"><p className="flex justify-between gap-3"><span className="font-medium">{pretty(f.name)}</span><span className="text-fg-muted">{timeAgo(f.created_at)}</span></p><p className="truncate font-mono text-xs text-danger" title={f.error ?? ""}>{f.error}</p></li>))}</ul>)}
        </Card>
      </div>
      <RunsDialog name={runs} onClose={() => setRuns(null)} />
    </>
  );
}

function RunsDialog({ name, onClose }: { name: string | null; onClose: () => void }) {
  const q = useQuery({ queryKey: ["app-job-runs", name], queryFn: () => api.get<Run[]>(`${A}/ops/app-jobs/${name}/runs`), enabled: !!name });
  return (
    <Dialog open={!!name} onOpenChange={(o) => !o && onClose()}>
      <DialogContent title={name ? pretty(name) : ""} description="The last 50 runs" size="lg">
        {!q.data ? <Skeleton className="h-40" /> : !q.data.length ? <p className="text-sm text-fg-muted">It hasn&apos;t run yet.</p> : (
          <div className="max-h-[60vh] overflow-auto"><Table>
            <THead><TR><TH>When</TH><TH>Result</TH><TH className="text-right">Took</TH><TH>Details</TH></TR></THead>
            <TBody>{q.data.map((r) => (
              <TR key={r.id}>
                <TD className="whitespace-nowrap text-fg-muted">{formatDate(r.created_at, "datetime")}</TD>
                <TD><StatusBadge status={r.status === "success" ? "succeeded" : r.status} /></TD>
                <TD className="tabular text-right text-fg-muted">{ms(r.duration_ms)}</TD>
                <TD className="max-w-[320px] truncate font-mono text-xs text-fg-muted" title={r.error ?? JSON.stringify(r.detail)}>{r.error ?? (Object.keys(r.detail || {}).length ? JSON.stringify(r.detail) : "—")}</TD>
              </TR>))}</TBody>
          </Table></div>)}
      </DialogContent>
    </Dialog>
  );
}
