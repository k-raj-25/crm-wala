"use client";
import { GitBranch, GitCommitHorizontal, Rocket, Undo2 } from "lucide-react";
import * as React from "react";
import { Badge, Button, Card, CardHeader, ConfirmDialog, ErrorState, Skeleton, formatDate, timeAgo } from "@crm/ui";
import { PageHeader } from "@/components/bits";
import { HelperNotice, TaskTable, useOps, useTaskRunner, useTasks } from "@/components/ops";
import { useCan } from "@/lib/hooks";

type Ask = "redeploy" | "pull" | "rollback";

export default function Page() {
  const can = useCan();
  const q = useOps();
  const tasks = useTasks(undefined, 60);
  const runner = useTaskRunner();
  const [ask, setAsk] = React.useState<Ask | null>(null);
  if (!can()) return <ErrorState kind="permission" />;
  if (q.isError) return <ErrorState kind="unavailable" onRetry={() => q.refetch()} />;
  const d = q.data;
  const s = d?.server && d.helper.connected ? d.server : null;
  const v = s?.version;
  const auto = v && !v.can_pull;
  const runnerState = s?.services.deploy_runner;

  const TEXT: Record<Ask, { title: string; body: string; label: string }> = {
    redeploy: { title: "Rebuild and restart this version?", label: "Redeploy", body: "Rebuilds the CRM from the code already on the server, backs up the database, runs any database updates and restarts. The CRM is offline for a few seconds at the end. If the new start fails, it goes back to the version running now by itself." },
    pull: { title: "Get the newest code and deploy it?", label: "Deploy", body: "Fetches the newest code, backs up the database, rebuilds (about 10 minutes on this server), runs database updates and restarts. If the new start fails, it goes back to the version running now by itself." },
    rollback: { title: "Go back to the previous version?", label: "Roll back", body: "Starts the app version that ran before the last deploy. Takes under a minute. Database changes made by the last deploy are not undone (they are made to work with the older version); to undo data, restore a backup." },
  };

  return (
    <>
      <PageHeader title="Releases" description="Which version of the CRM is running, and deploys or roll-backs in one click" />
      {d && <HelperNotice helper={d.helper} />}
      {!d && <Skeleton className="h-40" />}
      {s && v && <>
        <div className="mb-4 grid gap-4 xl:grid-cols-[1.4fr_1fr]">
          <Card>
            <CardHeader title="Running now" />
            <div className="space-y-3 px-5 pb-5 text-sm">
              <p className="flex items-start gap-2"><GitCommitHorizontal className="mt-0.5 size-4 shrink-0 text-fg-muted" /><span><span className="font-medium">{v.subject ?? "Unknown"}</span><br />
                <span className="text-fg-muted"><span className="font-mono">{v.short}</span> · {v.author} · {v.committed_at ? `${formatDate(v.committed_at, "datetime")} (${timeAgo(v.committed_at)})` : ""}</span></span></p>
              <p className="flex items-center gap-2"><GitBranch className="size-4 text-fg-muted" />Branch <span className="font-mono">{v.branch ?? "—"}</span></p>
              <p className="text-fg-muted">App built {Object.entries(v.images_built_at).map(([k, t]) => `${k} ${t ? timeAgo(t) : "never"}`).join(" · ")}</p>
              <div className="flex flex-wrap gap-2 pt-2">
                <Button variant="secondary" onClick={() => setAsk("redeploy")}><Rocket /> Redeploy this version</Button>
                {v.can_pull && <Button onClick={() => setAsk("pull")}><Rocket /> Get newest code and deploy</Button>}
                <Button variant="danger-soft" onClick={() => setAsk("rollback")} disabled={!v.can_rollback}><Undo2 /> Roll back</Button>
              </div>
            </div>
          </Card>
          <Card>
            <CardHeader title="How new code arrives" />
            <div className="space-y-2 px-5 pb-5 text-sm text-fg-muted">
              {auto ? <>
                <p className="flex flex-wrap items-center gap-2 text-fg">Automatic deploys are set up <Badge tone={runnerState === "active" ? "success" : "danger"} dot>{runnerState === "active" ? "runner online" : `runner ${runnerState}`}</Badge></p>
                <p>Merging the development branch into <b className="text-fg">main</b> on GitHub deploys it here within about 15 minutes. The code on this server belongs to those automatic deploys, so this page doesn&apos;t fetch code itself; it can rebuild what is here and roll back.</p>
                <p>The automatic deploy&apos;s own log is under Logs, &quot;Automatic deploys&quot;, and in GitHub Actions.</p>
              </> : <p>Automatic deploys aren&apos;t set up, so use Get newest code and deploy after merging into main. See the deploy guide to switch them on.</p>}
            </div>
          </Card>
        </div>
        <Card><CardHeader title="Deploy history" description="Deploys and roll-backs started from here" /><TaskTable tasks={tasks.data?.filter((t) => t.action === "deploy" || t.action === "rollback")} onView={(t) => runner.view(t.id, "Task log")} empty="No deploys started from the Admin panel yet." /></Card>
      </>}
      <ConfirmDialog open={!!ask} onOpenChange={(o) => !o && setAsk(null)} tone={ask === "rollback" ? "danger" : "primary"} title={ask ? TEXT[ask].title : ""} description={ask ? TEXT[ask].body : ""} confirmLabel={ask ? TEXT[ask].label : ""}
        onConfirm={() => ask === "rollback" ? runner.start({ action: "rollback" }, "Roll back") : runner.start({ action: "deploy", pull: ask === "pull" }, ask === "pull" ? "Deploy newest code" : "Redeploy", { note: "You can close this window: the deploy keeps going on the server." })} />
      {runner.dialog}
    </>
  );
}
