"use client";
import { CloudUpload, DatabaseBackup, Download, ListChecks, RotateCcw, Save } from "lucide-react";
import * as React from "react";
import { Badge, Button, Card, CardHeader, ConfirmDialog, ErrorState, Field, Input, Skeleton, Switch, Table, TBody, TD, TH, THead, TR, Tooltip, formatDate, timeAgo, useToast } from "@crm/ui";
import { PageHeader, Stat } from "@/components/bits";
import { AlertList, HelperNotice, TaskTable, bytes, useOps, useTaskRunner, useTasks, type BackupFile, type Settings } from "@/components/ops";
import { useStepUp } from "@/components/step-up";
import { A, api } from "@/lib/api";
import { useCan } from "@/lib/hooks";

const BACKUP_ACTIONS = new Set(["backup", "restore", "verify_backup", "prepare_download"]);

function nextRun(time: string) {
  const [hh, mm] = time.split(":").map(Number);
  const n = new Date(); const t = new Date(n); t.setHours(hh, mm, 0, 0);
  if (t <= n) t.setDate(t.getDate() + 1);
  return t;
}

export default function Page() {
  const can = useCan();
  const q = useOps();
  const tasks = useTasks(undefined, 60);
  const runner = useTaskRunner();
  const [restore, setRestore] = React.useState<BackupFile | null>(null);
  if (!can()) return <ErrorState kind="permission" />;
  if (q.isError) return <ErrorState kind="unavailable" onRetry={() => q.refetch()} />;
  const d = q.data;
  const s = d?.server && d.helper.connected ? d.server : null;
  const files = s?.backups.files ?? [];
  const newest = files[0];
  const lastVerify = s?.last_verify;
  const backupAlerts = s?.alerts.filter((a) => a.key.startsWith("backup") || a.key === "verify_failed" || a.key === "offsite") ?? [];

  return (
    <>
      <PageHeader title="Backups" description="Database backups are made on this server every night and checked every week. Restore any of them in one click."
        actions={s && <>
          <Button variant="secondary" onClick={() => runner.start({ action: "verify_backup" }, "Check the newest backup", { note: "Restores it into a separate, temporary database and counts the records. Your live data isn't touched." }).catch(() => null)} disabled={!files.length}><ListChecks /> Check newest</Button>
          <Button onClick={() => runner.start({ action: "backup" }, "Back up now", { note: "A full copy of the database, checked after it's written. Takes under a minute for most CRMs." }).catch(() => null)}><DatabaseBackup /> Back up now</Button>
        </>} />
      {d && <HelperNotice helper={d.helper} />}
      {s && <AlertList alerts={backupAlerts} />}
      {!d && <Skeleton className="h-40" />}

      {s && <>
        <div className="mb-5 grid grid-cols-2 gap-3 xl:grid-cols-4">
          <Stat label="Newest backup" value={newest ? timeAgo(newest.created_at) : "None yet"} hint={newest ? `${formatDate(newest.created_at, "datetime")} · ${bytes(newest.size)}` : "Use Back up now"} tone={!newest ? "warning" : undefined} />
          <Stat label="Next automatic backup" value={s.settings.backup_enabled ? formatDate(nextRun(s.settings.backup_time), "time") : "Off"} hint={s.settings.backup_enabled ? `Every night at ${s.settings.backup_time} (${s.host.timezone} server time), kept ${s.settings.keep_days} days` : "Turn it on below"} tone={!s.settings.backup_enabled ? "danger" : undefined} />
          <Stat label="Last restore check" value={lastVerify?.finished_at ? timeAgo(lastVerify.finished_at) : "Not yet"} tone={lastVerify?.status === "failed" ? "danger" : lastVerify ? "success" : undefined}
            hint={lastVerify ? (lastVerify.status === "succeeded" ? `Restored fine: ${countsText(lastVerify.result?.counts as Record<string, number> | undefined)}` : "It failed: open its log below") : "Runs every Sunday after the backup"} />
          <Stat label="Copy off this server" value={s.backups.offsite.configured ? "On" : "Off"} hint={s.backups.offsite.configured ? `Also copied to ${s.backups.offsite.remote} with uploads` : "A lost server would lose the backups too"} tone={s.backups.offsite.configured ? "success" : "warning"} />
        </div>

        <Card className="mb-4">
          <CardHeader title={`Backups on this server (${files.length})`} description={`${bytes(files.reduce((a, f) => a + f.size, 0))} in ${s.backups.dir}`} />
          {!files.length ? <p className="px-5 py-6 text-sm text-fg-muted">No backups yet. Use Back up now to make the first one.</p> : (
            <div className="overflow-x-auto"><Table>
              <THead><TR><TH>Made</TH><TH>Size</TH><TH>Checked</TH><TH className="text-right">Actions</TH></TR></THead>
              <TBody>{files.map((f, i) => (
                <TR key={f.file}>
                  <TD><p className="font-medium">{formatDate(f.created_at, "datetime")}{i === 0 && <Badge tone="primary" className="ml-2">Newest</Badge>}</p><p className="font-mono text-[11px] text-fg-subtle">{f.file}</p></TD>
                  <TD className="tabular text-fg-muted">{bytes(f.size)}</TD>
                  <TD>{f.verified ? <Tooltip content={countsText(f.verified.counts)}><span><Badge tone={f.verified.ok ? "success" : "danger"} dot>{f.verified.ok ? `Restores fine · ${timeAgo(f.verified.at)}` : "Failed to restore"}</Badge></span></Tooltip>
                    : <Button size="xs" variant="ghost" onClick={() => runner.start({ action: "verify_backup", file: f.file }, "Check this backup", { note: f.file }).catch(() => null)}>Check it</Button>}</TD>
                  <TD className="whitespace-nowrap text-right">
                    <Button size="xs" variant="ghost" onClick={() => runner.start({ action: "prepare_download", file: f.file }, "Download a backup", { note: "The file is ready to download for 30 minutes. It holds all CRM data: keep it somewhere safe." }).catch(() => null)}><Download /> Download</Button>
                    <Button size="xs" variant="danger-soft" onClick={() => setRestore(f)}><RotateCcw /> Restore</Button>
                  </TD>
                </TR>))}</TBody>
            </Table></div>)}
        </Card>

        <div className="mb-4 grid gap-4 xl:grid-cols-2">
          <Schedule initial={s.settings} timezone={s.host.timezone} onSaved={() => q.refetch()} />
          <Card>
            <CardHeader title="Copy off this server" description="So a dead disk or a deleted VPS doesn't take the backups with it" />
            <div className="space-y-3 px-5 pb-5 text-sm text-fg-muted">
              {s.backups.offsite.configured ? <p className="flex items-center gap-2 text-fg"><CloudUpload className="size-4 text-success" />Each nightly backup and all uploaded files are copied to <b>{s.backups.offsite.remote}</b>{!s.backups.offsite.rclone_installed && <Badge tone="danger">rclone missing</Badge>}</p> : <>
                <p>Not set up. A free Cloudflare R2 bucket (10 GB) is enough for most CRMs. Once, on the server:</p>
                <pre className="overflow-x-auto rounded-lg bg-bg-subtle p-3 font-mono text-xs text-fg">{"sudo apt install -y rclone\nsudo rclone config        # add a remote, e.g. r2\n# then in deploy/hostinger/.env:\nRCLONE_REMOTE=r2:crmwala-backups"}</pre>
                <p>The next nightly backup copies everything. Details are in the deploy guide, &quot;Moving files off the server&quot;.</p></>}
            </div>
          </Card>
        </div>
      </>}

      {s && <Card><CardHeader title="Backup history" description="Backups, checks, downloads and restores, newest first" /><TaskTable tasks={tasks.data?.filter((t) => BACKUP_ACTIONS.has(t.action))} onView={(t) => runner.view(t.id, "Task log")} /></Card>}

      <ConfirmDialog open={!!restore} onOpenChange={(o) => !o && setRestore(null)} title="Restore this backup?" confirmLabel="Restore" typeToConfirm="RESTORE" requireReason
        description={restore && <div className="space-y-2">
          <p>All CRM data is replaced with the backup from <b className="text-fg">{formatDate(restore.created_at, "datetime")}</b>. Anything added after that is lost from the live CRM.</p>
          <p>A safety backup of the data as it is now is made first, so you can go back. The CRM is offline for a minute or two. Uploaded files aren&apos;t changed.</p>
          <p>You may have to sign in to the Admin panel again afterwards.</p></div>}
        onConfirm={({ reason }) => runner.start({ action: "restore", file: restore!.file, confirm: "RESTORE", note: reason }, "Restore a backup", { note: restore!.file })} />
      {runner.dialog}
    </>
  );
}

function countsText(c: Record<string, number> | undefined) {
  if (!c) return "";
  const names: Record<string, string> = { workspaces: "workspaces", users: "users", leads: "leads", contacts: "clients", deals: "deals", projects: "projects", chat_messages: "chat messages" };
  return Object.entries(c).map(([k, v]) => `${v.toLocaleString("en-IN")} ${names[k] ?? k}`).join(", ");
}

function Schedule({ initial, timezone, onSaved }: { initial: Settings; timezone: string; onSaved: () => void }) {
  const [f, setF] = React.useState(initial);
  const [busy, setBusy] = React.useState(false);
  const stepUp = useStepUp(); const toast = useToast();
  React.useEffect(() => setF(initial), [initial.backup_enabled, initial.backup_time, initial.keep_days, initial.verify_weekly, initial.cleanup_weekly]); // eslint-disable-line react-hooks/exhaustive-deps
  const dirty = JSON.stringify(f) !== JSON.stringify(initial);
  const save = async () => {
    setBusy(true);
    try { await stepUp(() => api.put(`${A}/ops/settings`, f)); toast.success("Schedule saved", "The server picks it up within a minute."); onSaved(); }
    catch (e) { if ((e as Error).message !== "Verification cancelled") toast.error("Not saved", (e as Error).message); } finally { setBusy(false); }
  };
  const row = (label: string, hint: string, k: "backup_enabled" | "verify_weekly" | "cleanup_weekly") => (
    <label className="flex items-start justify-between gap-4 py-2.5"><span><span className="block text-sm font-medium">{label}</span><span className="block text-[13px] text-fg-muted">{hint}</span></span>
      <Switch checked={f[k]} onCheckedChange={(v) => setF((x) => ({ ...x, [k]: v }))} aria-label={label} /></label>
  );
  return (
    <Card>
      <CardHeader title="Schedule" description={`Runs on the server by itself, in server time (${timezone})`} actions={<Button size="sm" onClick={save} loading={busy} disabled={!dirty || f.keep_days < 1}><Save /> Save</Button>} />
      <div className="divide-y divide-border px-5 pb-3">
        {row("Nightly backup", "A full database backup every night", "backup_enabled")}
        <div className="grid grid-cols-2 gap-3 py-3">
          <Field label="Time"><Input type="time" value={f.backup_time} onChange={(e) => setF((x) => ({ ...x, backup_time: e.target.value }))} disabled={!f.backup_enabled} /></Field>
          <Field label="Keep for (days)" hint="Older ones are deleted"><Input type="number" min={1} max={365} value={f.keep_days} onChange={(e) => setF((x) => ({ ...x, keep_days: Math.max(0, Math.min(365, Number(e.target.value) || 0)) }))} /></Field>
        </div>
        {row("Weekly restore check", "Every Sunday, restore the newest backup into a temporary database to prove it works", "verify_weekly")}
        {row("Weekly disk clean-up", "Every Sunday at 04:30, remove old app versions and trim logs", "cleanup_weekly")}
      </div>
    </Card>
  );
}
