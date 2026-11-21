"use client";
import { useQuery } from "@tanstack/react-query";
import { BrushCleaning, CheckCircle2, HardDrive, LockKeyhole, RefreshCw, RotateCw, XCircle } from "lucide-react";
import * as React from "react";
import { AreaTrend, Badge, Button, Card, CardHeader, ConfirmDialog, ErrorState, LineTrend, Progress, Segmented, Skeleton, Table, TBody, TD, TH, THead, TR, cn, formatDate, timeAgo } from "@crm/ui";
import { PageHeader, Stat } from "@/components/bits";
import { AlertList, HelperNotice, TaskTable, bytes, duration, useOps, useTaskRunner, useTasks } from "@/components/ops";
import { A, api } from "@/lib/api";
import { useCan } from "@/lib/hooks";

type Metric = { t: string; cpu: number | null; load: number | null; mem: number | null; swap: number | null; disk: number | null; rx: number | null; tx: number | null };
const SERVICE_NAMES: Record<string, string> = { nginx: "Web server (nginx)", coturn: "Call relay (coturn)", docker: "Docker", fail2ban: "Login protection (fail2ban)", "crmwala-ops": "Server helper", deploy_runner: "Automatic deploys (GitHub runner)" };
const CONTAINER_NAMES: Record<string, string> = { api: "API", worker: "Background worker", web: "CRM app", admin: "Admin panel", postgres: "Database", redis: "Redis" };

export default function Page() {
  const can = useCan();
  const q = useOps();
  const [hours, setHours] = React.useState<"24" | "168">("24");
  const m = useQuery({ queryKey: ["ops-metrics", hours], queryFn: () => api.get<Metric[]>(`${A}/ops/metrics`, { hours }), refetchInterval: 60_000, enabled: can() && !!q.data?.server });
  const tasks = useTasks(undefined, 10);
  const runner = useTaskRunner();
  const [confirm, setConfirm] = React.useState<{ service: string } | null>(null);
  if (!can()) return <ErrorState kind="permission" />;
  if (q.isError) return <ErrorState kind="unavailable" onRetry={() => q.refetch()} />;
  const d = q.data;
  const s = d?.server && d.helper.connected ? d.server : null;
  const h = s?.host;
  const memUsed = h ? h.mem_total - h.mem_available : 0;
  const fmtX = (v: string) => new Date(v).toLocaleString("en-IN", hours === "24" ? { hour: "2-digit", minute: "2-digit" } : { day: "numeric", month: "short", hour: "2-digit" });
  const mbps = (v: number | null) => (v != null ? Math.round(v / 10) / 100 : null);
  const rows = (m.data ?? []).map((r) => ({ ...r, rx: mbps(r.rx), tx: mbps(r.tx) }));
  const critical = s?.alerts.filter((a) => a.level === "critical").length ?? 0;

  return (
    <>
      <PageHeader title="Server" description={s ? `${h!.hostname} · ${h!.os} · ${h!.cpus} CPU · updated ${timeAgo(s.agent.heartbeat)}` : "Health of the VPS and the CRM running on it"}
        actions={<>{s && <Badge tone={critical ? "danger" : s.alerts.length ? "warning" : "success"} dot>{critical ? `${critical} problem${critical > 1 ? "s" : ""}` : s.alerts.length ? `${s.alerts.length} to look at` : "All good"}</Badge>}
          <Button variant="secondary" size="sm" onClick={() => q.refetch()} loading={q.isFetching}><RefreshCw /> Refresh</Button></>} />
      {d && <HelperNotice helper={d.helper} />}
      {s && <AlertList alerts={s.alerts} />}

      {s && h && <>
        <div className="mb-5 grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
          <Stat label="CPU" value={h.cpu_pct != null ? `${Math.round(h.cpu_pct)}%` : "—"} hint={`Load ${h.load1} · ${h.load15} (15 min)`} tone={h.load15 > h.cpus * 2 ? "warning" : undefined} />
          <Stat label="Memory" value={`${Math.round((100 * memUsed) / h.mem_total)}%`} hint={`${bytes(memUsed)} of ${bytes(h.mem_total)}`} tone={h.mem_available < 300 * 2 ** 20 ? "danger" : undefined} />
          <Stat label="Swap in use" value={bytes(h.swap_used)} hint={h.swap_total ? `of ${bytes(h.swap_total)}` : "No swap"} tone={h.swap_used > 2 ** 30 ? "warning" : undefined} />
          <Stat label="Disk" value={`${h.disk_used_pct}%`} hint={`${bytes(h.disk_free)} free of ${bytes(h.disk_total)}`} tone={h.disk_used_pct >= 90 ? "danger" : h.disk_used_pct >= 80 ? "warning" : undefined} />
          <Stat label="Network" value={h.net_tx_kbps != null ? `${Math.round(h.net_tx_kbps)} kb/s` : "—"} hint={`out · ${h.net_rx_kbps != null ? Math.round(h.net_rx_kbps) : "—"} kb/s in`} />
          <Stat label="Up for" value={duration(h.uptime_s)} hint={s.updates?.reboot_required ? "Restart needed for updates" : `${s.updates?.pending ?? 0} updates waiting`} tone={s.updates?.reboot_required ? "warning" : undefined} />
        </div>

        <Card className="mb-5">
          <CardHeader title="Load over time" description="Peak CPU and memory in use, as % of the server" actions={<Segmented size="sm" value={hours} onChange={setHours} options={[{ value: "24", label: "24 hours" }, { value: "168", label: "7 days" }]} />} />
          <div className="grid gap-4 px-4 pb-4 lg:grid-cols-2">
            {!m.data ? <><Skeleton className="h-[220px]" /><Skeleton className="h-[220px]" /></> : rows.length < 2 ? <p className="p-4 text-sm text-fg-muted">Charts fill in over the first few minutes.</p> : <>
              <AreaTrend data={rows} xKey="t" height={220} xFormat={fmtX} format={(v) => `${v}%`} series={[{ key: "cpu", label: "CPU" }, { key: "mem", label: "Memory" }, { key: "disk", label: "Disk" }]} />
              <LineTrend data={rows} xKey="t" height={220} xFormat={fmtX} format={(v) => `${v} Mb/s`} series={[{ key: "tx", label: "Sent" }, { key: "rx", label: "Received" }]} />
            </>}
          </div>
        </Card>
      </>}

      <div className="grid gap-4 xl:grid-cols-2">
        {s && <Card>
          <CardHeader title="CRM parts" description="Each runs in its own container" actions={<Button size="sm" variant="secondary" onClick={() => setConfirm({ service: "all" })}><RotateCw /> Restart all</Button>} />
          <div className="overflow-x-auto"><Table>
            <THead><TR><TH>Part</TH><TH>State</TH><TH className="text-right">CPU</TH><TH>Memory</TH><TH /></TR></THead>
            <TBody>{s.containers.map((c) => {
              const okay = c.state === "running" && c.health !== "unhealthy";
              return (
                <TR key={c.name}>
                  <TD><p className="font-medium">{CONTAINER_NAMES[c.service] ?? c.service}</p><p className="text-xs text-fg-subtle">{c.status}</p></TD>
                  <TD><Badge tone={okay ? "success" : "danger"} dot>{c.state === "running" ? (c.health || "running") : c.state}</Badge></TD>
                  <TD className="tabular text-right text-fg-muted">{c.cpu ?? "—"}</TD>
                  <TD className="min-w-[150px]">{c.mem_pct ? <><Progress value={parseFloat(c.mem_pct)} tone={parseFloat(c.mem_pct) > 90 ? "danger" : parseFloat(c.mem_pct) > 75 ? "warning" : "primary"} /><p className="mt-1 text-[11px] text-fg-subtle">{c.mem}</p></> : "—"}</TD>
                  <TD className="text-right">{["api", "worker", "web", "admin"].includes(c.service) && <Button size="xs" variant="ghost" onClick={() => setConfirm({ service: c.service })}>Restart</Button>}</TD>
                </TR>);
            })}</TBody>
          </Table></div>
        </Card>}

        {s && <Card>
          <CardHeader title="Services on the server" />
          <ul className="divide-y divide-border">
            {Object.entries(s.services).map(([k, v]) => (
              <li key={k} className="flex items-center justify-between gap-3 px-5 py-2.5 text-sm">
                <span className="flex items-center gap-2">{v === "active" ? <CheckCircle2 className="size-4 text-success" /> : <XCircle className={cn("size-4", v === "not installed" || v === "unknown" ? "text-fg-subtle" : "text-danger")} />}{SERVICE_NAMES[k] ?? k}</span>
                <Badge tone={v === "active" ? "success" : v === "not installed" || v === "unknown" ? "neutral" : "danger"}>{v}</Badge>
              </li>))}
            <li className="flex items-center justify-between gap-3 px-5 py-3 text-sm">
              <span className="flex items-center gap-2"><LockKeyhole className="size-4 text-fg-muted" />HTTPS certificate{s.cert ? <span className="text-fg-muted">· renews by itself, expires {formatDate(s.cert.expires_at)}</span> : <span className="text-fg-muted">· not set up yet</span>}</span>
              <span className="flex items-center gap-2">{s.cert && <Badge tone={s.cert.days_left < 7 ? "danger" : s.cert.days_left < 20 ? "warning" : "success"}>{s.cert.days_left} days left</Badge>}
                <Button size="xs" variant="ghost" onClick={() => runner.start({ action: "renew_cert" }, "Renew HTTPS certificate").catch(() => null)}>Renew</Button></span>
            </li>
          </ul>
        </Card>}

        {s && <Card>
          <CardHeader title="Disk" description={`${bytes(s.host.disk_used)} used of ${bytes(s.host.disk_total)}`} actions={<Button size="sm" variant="secondary" onClick={() => runner.start({ action: "cleanup" }, "Free disk space").catch(() => null)}><BrushCleaning /> Free disk space</Button>} />
          <div className="px-5 pb-5">
            <Progress value={s.host.disk_used_pct} tone={s.host.disk_used_pct >= 90 ? "danger" : s.host.disk_used_pct >= 80 ? "warning" : "primary"} label="Disk used" />
            <dl className="mt-4 grid grid-cols-2 gap-x-6 gap-y-2 text-sm">
              <dt className="text-fg-muted">Uploaded files</dt><dd className="tabular text-right">{bytes(s.uploads_bytes)}</dd>
              <dt className="text-fg-muted">Database</dt><dd className="tabular text-right">{bytes(d?.app.db_size)}</dd>
              <dt className="text-fg-muted">Backups ({s.backups.files.length})</dt><dd className="tabular text-right">{bytes(s.backups.files.reduce((a, f) => a + f.size, 0))}</dd>
              {(s.docker ?? []).map((x) => <React.Fragment key={x.Type}><dt className="text-fg-muted">Docker {x.Type.toLowerCase()}</dt><dd className="tabular text-right">{x.Size} <span className="text-xs text-fg-subtle">({x.Reclaimable} can be freed)</span></dd></React.Fragment>)}
            </dl>
            <p className="mt-3 text-xs text-fg-subtle">Free disk space removes old app versions and build leftovers, trims system logs, and runs by itself every Sunday at 04:30. {s.last_cleanup?.finished_at ? `Last run ${timeAgo(s.last_cleanup.finished_at)}.` : ""}</p>
          </div>
        </Card>}

        <Card>
          <CardHeader title="Database and queue" description="Measured by the API, so this works on every server" />
          <div className="px-5 pb-5 text-sm">
            {!d ? <Skeleton className="h-28" /> : <>
              <dl className="grid grid-cols-2 gap-x-6 gap-y-2">
                <dt className="text-fg-muted">Database size</dt><dd className="tabular text-right">{bytes(d.app.db_size)}</dd>
                <dt className="text-fg-muted">Open connections</dt><dd className="tabular text-right">{d.app.db_connections ?? "—"}</dd>
                <dt className="text-fg-muted">Redis memory</dt><dd className="tabular text-right">{d.app.redis ? `${bytes(d.app.redis.used)}${d.app.redis.max ? ` of ${bytes(d.app.redis.max)}` : ""}` : "unreachable"}</dd>
                <dt className="text-fg-muted">Jobs waiting in the queue</dt><dd className="tabular text-right">{d.app.redis?.queue ?? "—"}</dd>
                <dt className="text-fg-muted">Background jobs failed (24 h)</dt><dd className={cn("tabular text-right", d.app.jobs_failed_24h > 0 && "text-danger")}>{d.app.jobs_failed_24h}</dd>
              </dl>
              {!!d.app.db_tables?.length && <><p className="mb-1.5 mt-4 flex items-center gap-1.5 text-xs font-medium text-fg-muted"><HardDrive className="size-3.5" />Biggest tables</p>
                <ul className="space-y-1">{d.app.db_tables.slice(0, 6).map((t) => <li key={t.name} className="flex justify-between gap-3 text-[13px]"><span className="truncate font-mono text-xs">{t.name}</span><span className="tabular text-fg-muted">{bytes(t.bytes)} · {t.rows.toLocaleString("en-IN")} rows</span></li>)}</ul></>}
            </>}
          </div>
        </Card>
      </div>

      {s && <Card className="mt-4"><CardHeader title="Recent server tasks" description="Backups, restores, deploys, restarts and clean-ups, newest first" /><TaskTable tasks={tasks.data} onView={(t) => runner.view(t.id, `Task: ${t.action}`)} /></Card>}

      <ConfirmDialog open={!!confirm} onOpenChange={(o) => !o && setConfirm(null)} tone="primary" confirmLabel="Restart"
        title={confirm?.service === "all" ? "Restart the CRM?" : `Restart ${CONTAINER_NAMES[confirm?.service ?? ""] ?? confirm?.service}?`}
        description="It is offline for about half a minute while it starts again. People may see a short error and need to retry what they were doing."
        onConfirm={() => runner.start({ action: "restart", service: confirm!.service }, confirm!.service === "all" ? "Restart the CRM" : `Restart ${CONTAINER_NAMES[confirm!.service]}`)} />
      {runner.dialog}
    </>
  );
}
