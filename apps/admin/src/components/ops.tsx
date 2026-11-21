"use client";
/* Shared pieces of the Server pages: types, the server state query, and the task dialog that follows a backup, restore
   or deploy as it runs on the VPS (it keeps polling through the minute the API is offline during a restore). */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Download, Info, Loader2, PlugZap, TriangleAlert, XCircle } from "lucide-react";
import * as React from "react";
import { ApiError, Badge, Button, Card, Dialog, DialogContent, DialogFooter, Table, TBody, TD, TH, THead, TR, cn, formatDate, timeAgo, useToast } from "@crm/ui";
import { useStepUp } from "@/components/step-up";
import { A, api } from "@/lib/api";

export type Alert = { key: string; level: "critical" | "warning"; title: string; detail: string };
export type TaskStatus = "sent" | "queued" | "running" | "succeeded" | "failed";
export type Task = {
  id: string; action: string; args: Record<string, unknown>; requested_by?: string; requested_at?: string; started_at?: string; finished_at?: string;
  status: TaskStatus; exit_code?: number; error?: string; result: Record<string, unknown>;
};
export type BackupFile = { file: string; size: number; created_at: string; verified?: { ok: boolean; at: string; counts: Record<string, number> } | null };
export type Container = { service: string; name: string; state: string; health: string; status: string; image: string; cpu?: string; mem?: string; mem_pct?: string };
export type Settings = { backup_enabled: boolean; backup_time: string; keep_days: number; verify_weekly: boolean; cleanup_weekly: boolean };
export type ServerState = {
  agent: { heartbeat: string; busy: boolean; queued: number };
  host: {
    hostname: string; os: string; cpus: number; cpu_pct: number | null; load1: number; load5: number; load15: number; mem_total: number; mem_available: number;
    swap_total: number; swap_used: number; disk_total: number; disk_used: number; disk_free: number; disk_used_pct: number; net_rx_kbps: number | null; net_tx_kbps: number | null;
    uptime_s: number; time: string; timezone: string;
  };
  containers: Container[]; services: Record<string, string>;
  version: { commit?: string; short?: string; subject?: string; committed_at?: string; author?: string; branch?: string | null; code_owner: string; can_pull: boolean; can_rollback: boolean; images_built_at: Record<string, string | null> };
  backups: { files: BackupFile[]; dir: string; offsite: { configured: boolean; remote: string | null; rclone_installed: boolean } };
  settings: Settings; schedule_done: Record<string, string>; last_backup: Task | null; last_verify: Task | null; last_cleanup: Task | null; log_sources: string[];
  uploads_bytes?: number | null; docker?: { Type: string; TotalCount: string; Size: string; Reclaimable: string }[]; cert?: { expires_at: string; days_left: number } | null;
  updates?: { pending: number | null; reboot_required: boolean }; alerts: Alert[];
};
export type AppChecks = { db_size?: number; db_connections?: number; db_tables?: { name: string; bytes: number; rows: number }[]; db_error?: string; redis?: { used: number; max: number | null; queue: number } | null; jobs_failed_24h: number; last_job_at: string | null };
export type OpsState = { helper: { connected: boolean; reason: "ok" | "not_installed" | "not_running" | "stale"; heartbeat_age_s?: number | null }; server: ServerState | null; app: AppChecks; time: string };
export type TaskBody = { action: string; file?: string; service?: string; source?: string; lines?: number; pull?: boolean; confirm?: string; note?: string };

export const ACTION_LABEL: Record<string, string> = {
  backup: "Backup", restore: "Restore", verify_backup: "Backup check", deploy: "Deploy", rollback: "Roll back", restart: "Restart", cleanup: "Disk clean-up",
  renew_cert: "Certificate renewal", logs: "Logs", prepare_download: "Backup download",
};

export const bytes = (n: number | null | undefined) => {
  if (n == null) return "—";
  const u = ["B", "KB", "MB", "GB", "TB"]; let i = 0; let v = n;
  while (v >= 1024 && i < u.length - 1) { v /= 1024; i++; }
  return `${v >= 100 || i === 0 ? Math.round(v) : v.toFixed(1)} ${u[i]}`;
};
export const duration = (s: number | null | undefined) => {
  if (s == null || !isFinite(s)) return "—";
  if (s < 60) return `${Math.max(0, Math.round(s))}s`;
  if (s < 3600) return `${Math.floor(s / 60)}m ${Math.round(s % 60)}s`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ${Math.floor((s % 3600) / 60)}m`;
  return `${Math.floor(s / 86400)}d ${Math.floor((s % 86400) / 3600)}h`;
};
export const taskSeconds = (t: Task) => t.started_at ? ((t.finished_at ? new Date(t.finished_at) : new Date()).getTime() - new Date(t.started_at).getTime()) / 1000 : null;

export function useOps() {
  return useQuery({ queryKey: ["ops-state"], queryFn: () => api.get<OpsState>(`${A}/ops/state`), refetchInterval: 15_000, staleTime: 0 });
}

export function useTasks(action?: string, limit = 30) {
  return useQuery({ queryKey: ["ops-tasks", action ?? "all", limit], queryFn: () => api.get<Task[]>(`${A}/ops/tasks`, { action, limit }), refetchInterval: 10_000 });
}

const TONE: Record<TaskStatus, "success" | "danger" | "info" | "warning" | "neutral"> = { succeeded: "success", failed: "danger", running: "info", queued: "warning", sent: "neutral" };
const WORD: Record<TaskStatus, string> = { succeeded: "Done", failed: "Failed", running: "Running", queued: "Waiting its turn", sent: "Sending to server" };
export function TaskBadge({ status }: { status: TaskStatus }) {
  return <Badge tone={TONE[status] ?? "neutral"} dot>{WORD[status] ?? status}</Badge>;
}

/** Shown instead of the server tools when the VPS server helper isn't reachable. */
export function HelperNotice({ helper }: { helper: OpsState["helper"] }) {
  if (helper.connected) return null;
  const text = {
    not_installed: { title: "Server tools work on the VPS install", body: "This copy of the CRM isn't running on the Hostinger server (for example the Render development server), so backups, restores, deploys and server logs aren't available here. The app checks below still work." },
    not_running: { title: "The server helper isn't running", body: "Backups, restores, deploys and server logs need it. On the server run: sudo bash deploy/hostinger/install-ops-agent.sh" },
    stale: { title: "The server helper stopped answering", body: `No update for ${duration(helper.heartbeat_age_s ?? null)}. Scheduled backups and monitoring are paused until it is back. On the server run: sudo systemctl restart crmwala-ops` },
    ok: { title: "", body: "" },
  }[helper.reason];
  const warn = helper.reason !== "not_installed";
  return (
    <Card className={cn("mb-5 flex gap-3 p-4", warn && "border-warning/50")}>
      {warn ? <PlugZap className="mt-0.5 size-5 shrink-0 text-warning" /> : <Info className="mt-0.5 size-5 shrink-0 text-info" />}
      <div><p className="text-sm font-medium">{text.title}</p><p className="mt-0.5 text-sm text-fg-muted">{text.body}</p></div>
    </Card>
  );
}

export function AlertList({ alerts }: { alerts: Alert[] }) {
  if (!alerts.length) return null;
  return (
    <div className="mb-5 grid gap-2 md:grid-cols-2">
      {alerts.map((a) => (
        <Card key={a.key} className={cn("flex gap-3 p-3.5", a.level === "critical" ? "border-danger/50 bg-danger-soft/40" : "border-warning/50 bg-warning-soft/40")}>
          <TriangleAlert className={cn("mt-0.5 size-4.5 shrink-0", a.level === "critical" ? "text-danger" : "text-warning")} />
          <div className="min-w-0"><p className="text-sm font-medium">{a.title}</p>{a.detail && <p className="text-[13px] text-fg-muted">{a.detail}</p>}</div>
        </Card>
      ))}
    </div>
  );
}

type Open = { id: string; title: string; note?: string };

/** Start server tasks and follow them. `start` asks for a fresh authenticator code when the API wants one. */
export function useTaskRunner() {
  const stepUp = useStepUp();
  const toast = useToast();
  const qc = useQueryClient();
  const [open, setOpen] = React.useState<Open | null>(null);
  const start = React.useCallback(async (body: TaskBody, title: string, opts: { note?: string; quiet?: boolean } = {}) => {
    try {
      const t = await stepUp(() => api.post<Task>(`${A}/ops/tasks`, body));
      if (!opts.quiet) setOpen({ id: t.id, title, note: opts.note });
      qc.invalidateQueries({ queryKey: ["ops-tasks"] });
      return t;
    } catch (e) {
      if ((e as Error).message !== "Verification cancelled") toast.error(`${title}: not started`, (e as Error).message);
      throw e;
    }
  }, [stepUp, toast, qc]);
  const view = React.useCallback((id: string, title: string) => setOpen({ id, title }), []);
  const dialog = <TaskDialog task={open} onClose={() => { setOpen(null); qc.invalidateQueries({ queryKey: ["ops-tasks"] }); qc.invalidateQueries({ queryKey: ["ops-state"] }); }} />;
  return { start, view, dialog };
}

/** Poll a task until it ends, appending its output. Network errors mean the API is restarting (restore, deploy): keep trying. */
export function useFollowTask(id: string | null) {
  const [task, setTask] = React.useState<Task | null>(null);
  const [log, setLog] = React.useState("");
  const [offline, setOffline] = React.useState(false);
  React.useEffect(() => {
    if (!id) return;
    let stop = false; let offset = 0; let away = false; let timer: ReturnType<typeof setTimeout>;
    setTask(null); setLog(""); setOffline(false);
    const tick = async () => {
      let done = false;
      try {
        const t = await api.get<Task & { log: string; next_offset: number }>(`${A}/ops/tasks/${id}`, { offset });
        if (stop) return;
        away = false; setOffline(false);
        if (t.log) setLog((l) => (offset === 0 ? t.log : l + t.log));
        offset = t.next_offset || offset;
        const { log: _l, next_offset: _n, ...meta } = t;
        setTask(meta);
        done = meta.status === "succeeded" || meta.status === "failed";
      } catch (e) {
        if (stop) return;
        if (!(e instanceof ApiError && e.status === 404)) { away = true; setOffline(true); }
      }
      if (!done && !stop) timer = setTimeout(tick, away ? 3000 : 1500);
    };
    tick();
    return () => { stop = true; clearTimeout(timer); };
  }, [id]);
  return { task, log, offline };
}

function TaskDialog({ task: open, onClose }: { task: Open | null; onClose: () => void }) {
  const { task, log, offline } = useFollowTask(open?.id ?? null);
  const pre = React.useRef<HTMLPreElement>(null);
  React.useEffect(() => { const el = pre.current; if (el) el.scrollTop = el.scrollHeight; }, [log]);
  const status = task?.status ?? "sent";
  const finished = status === "succeeded" || status === "failed";
  const secs = task ? taskSeconds(task) : null;
  const download = task?.status === "succeeded" && typeof task.result?.download === "string" ? `${A}/ops/downloads/${task.id}` : null;
  return (
    <Dialog open={!!open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent title={open?.title ?? ""} description={open?.note} size="lg">
        <div className="mb-3 flex flex-wrap items-center gap-2 text-sm">
          {finished ? (status === "succeeded" ? <CheckCircle2 className="size-5 text-success" /> : <XCircle className="size-5 text-danger" />) : <Loader2 className="size-5 animate-spin text-primary" />}
          <TaskBadge status={status} />
          {secs != null && <span className="tabular text-fg-muted">{duration(secs)}</span>}
          {task?.requested_by && <span className="text-fg-subtle">· by {task.requested_by}</span>}
        </div>
        {offline && !finished && (
          <p className="mb-3 rounded-lg bg-warning-soft p-3 text-[13px] text-warning">The CRM is restarting, so the Admin panel can&apos;t reach it for a moment. This window reconnects by itself. If the restored data is older than your sign-in, you&apos;ll be asked to sign in again; the result stays on this page.</p>
        )}
        {task?.error && <p className="mb-3 rounded-lg bg-danger-soft p-3 text-[13px] text-danger">{task.error}</p>}
        <pre ref={pre} className="h-[46vh] overflow-auto whitespace-pre-wrap break-words rounded-lg bg-[#0d0f1f] p-3 font-mono text-[12px] leading-relaxed text-white/85">{log || (finished ? "(no output)" : "Waiting for the server…")}</pre>
        <DialogFooter>
          {open && log && <Button variant="ghost" asChild><a href={`${A}/ops/tasks/${open.id}/log`}><Download /> Save log</a></Button>}
          {download && <Button asChild><a href={download}><Download /> Download backup</a></Button>}
          <Button variant="secondary" onClick={onClose}>{finished ? "Close" : "Close (keeps running)"}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export function TaskTable({ tasks, onView, empty = "Nothing has run yet." }: { tasks: Task[] | undefined; onView: (t: Task) => void; empty?: string }) {
  if (!tasks) return <div className="p-5"><Loader2 className="size-4 animate-spin text-fg-muted" /></div>;
  if (!tasks.length) return <p className="px-5 py-6 text-sm text-fg-muted">{empty}</p>;
  return (
    <div className="overflow-x-auto">
      <Table>
        <THead><TR><TH>Task</TH><TH>Status</TH><TH>Started by</TH><TH>When</TH><TH className="text-right">Took</TH><TH /></TR></THead>
        <TBody>
          {tasks.map((t) => (
            <TR key={t.id}>
              <TD><span className="font-medium">{ACTION_LABEL[t.action] ?? t.action}</span>{detailOf(t) && <span className="ml-1.5 text-xs text-fg-muted">{detailOf(t)}</span>}</TD>
              <TD><TaskBadge status={t.status} /></TD>
              <TD className="max-w-[180px] truncate text-fg-muted">{t.requested_by || "—"}</TD>
              <TD className="whitespace-nowrap text-fg-muted" title={t.requested_at ? formatDate(t.requested_at, "datetime") : undefined}>{t.requested_at ? timeAgo(t.requested_at) : "—"}</TD>
              <TD className="tabular text-right text-fg-muted">{duration(taskSeconds(t))}</TD>
              <TD className="text-right"><Button size="xs" variant="ghost" onClick={() => onView(t)}>View log</Button></TD>
            </TR>
          ))}
        </TBody>
      </Table>
    </div>
  );
}

function detailOf(t: Task) {
  const a = t.args || {};
  if (typeof a.file === "string") return a.file;
  if (typeof a.service === "string") return a.service === "all" ? "all services" : a.service;
  if (t.action === "deploy") return a.pull ? "new code" : "same code";
  if (t.action === "backup" && typeof t.result?.file === "string") return String(t.result.file);
  return "";
}
