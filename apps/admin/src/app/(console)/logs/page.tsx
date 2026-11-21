"use client";
import { Download, RefreshCw, Search } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { Button, Card, ErrorState, Input, NativeSelect, Segmented, Switch, cn, timeAgo } from "@crm/ui";
import { PageHeader } from "@/components/bits";
import { HelperNotice, useOps, useTaskRunner, type Task } from "@/components/ops";
import { A, api } from "@/lib/api";
import { useCan } from "@/lib/hooks";

const SOURCES: { value: string; label: string; group: string }[] = [
  { value: "api", label: "API (Flask)", group: "CRM" }, { value: "worker", label: "Background worker (Celery)", group: "CRM" }, { value: "web", label: "CRM app (Next.js)", group: "CRM" },
  { value: "admin", label: "Admin panel (Next.js)", group: "CRM" }, { value: "postgres", label: "Database (Postgres)", group: "CRM" }, { value: "redis", label: "Redis", group: "CRM" },
  { value: "nginx_access", label: "Web server: every request", group: "Server" }, { value: "nginx_error", label: "Web server: errors", group: "Server" },
  { value: "coturn", label: "Call relay (coturn)", group: "Server" }, { value: "security", label: "Sign-ins to the server (SSH, fail2ban)", group: "Server" },
  { value: "system", label: "Ubuntu warnings and errors", group: "Server" }, { value: "helper", label: "Server helper (backups, schedule)", group: "Server" },
  { value: "deploy_runner", label: "Automatic deploys (GitHub runner)", group: "Server" },
];
const BAD = /\b(error|errors|exception|traceback|fatal|critical|panic|failed|denied|refused|killed|oom)\b|"\s5\d\d\s|\s5\d\d\s\d/i;

export default function Page() {
  const can = useCan();
  const q = useOps();
  const runner = useTaskRunner();
  const [source, setSource] = React.useState("api");
  const [lines, setLines] = React.useState<"300" | "1000" | "5000">("300");
  const [filter, setFilter] = React.useState("");
  const [onlyBad, setOnlyBad] = React.useState(false);
  const [live, setLive] = React.useState(false);
  const [text, setText] = React.useState<string | null>(null);
  const [at, setAt] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);
  const [err, setErr] = React.useState<string | null>(null);
  const box = React.useRef<HTMLPreElement>(null);
  const connected = !!q.data?.helper.connected;

  const load = React.useCallback(async () => {
    setBusy(true); setErr(null);
    try {
      const t = await runner.start({ action: "logs", source, lines: Number(lines) }, "Logs", { quiet: true });
      for (let i = 0; i < 60; i++) {  // the server answers in a second or two
        await new Promise((r) => setTimeout(r, i < 5 ? 400 : 1000));
        const j = await api.get<Task & { log: string }>(`${A}/ops/tasks/${t.id}`);
        if (j.status === "succeeded" || j.status === "failed") {
          setText(j.log.split("\n").filter((l) => !l.startsWith("$ docker compose") && !l.startsWith("$ journalctl")).join("\n")); setAt(new Date().toISOString());
          if (j.status === "failed") setErr(j.error ?? "The server couldn't read this log.");
          return;
        }
      }
      setErr("The server didn't answer in time.");
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }, [source, lines, runner.start]); // eslint-disable-line react-hooks/exhaustive-deps

  React.useEffect(() => { if (connected) load(); }, [source, lines, connected]); // eslint-disable-line react-hooks/exhaustive-deps
  React.useEffect(() => { if (!live || !connected) return; const t = setInterval(() => { if (!busy) load(); }, 10_000); return () => clearInterval(t); }, [live, connected, busy, load]);
  React.useEffect(() => { const el = box.current; if (el) el.scrollTop = el.scrollHeight; }, [text]);

  if (!can()) return <ErrorState kind="permission" />;
  if (q.isError) return <ErrorState kind="unavailable" onRetry={() => q.refetch()} />;
  const needle = filter.trim().toLowerCase();
  const shown = (text ?? "").split("\n").filter((l) => (!needle || l.toLowerCase().includes(needle)) && (!onlyBad || BAD.test(l)));
  const save = () => {
    const url = URL.createObjectURL(new Blob([shown.join("\n")], { type: "text/plain" }));
    const a = document.createElement("a"); a.href = url; a.download = `crmwala-${source}-${new Date().toISOString().slice(0, 16).replace(/[:T]/g, "-")}.log`; a.click(); URL.revokeObjectURL(url);
  };

  return (
    <>
      <PageHeader title="Logs" description={<>Live output of every part of the CRM and the server. App errors, failed jobs and sign-in problems are also on <Link href="/system" className="text-primary hover:underline">System health</Link>.</>} />
      {q.data && <HelperNotice helper={q.data.helper} />}
      {connected && (
        <Card className="p-4">
          <div className="mb-3 flex flex-wrap items-end gap-3">
            <label className="min-w-[240px] flex-1 text-[13px] text-fg-muted">Log
              <NativeSelect className="mt-1" value={source} onChange={(e) => setSource(e.target.value)}>
                {["CRM", "Server"].map((g) => <optgroup key={g} label={g}>{SOURCES.filter((s) => s.group === g).map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}</optgroup>)}
              </NativeSelect></label>
            <Segmented size="sm" value={lines} onChange={setLines} options={[{ value: "300", label: "300 lines" }, { value: "1000", label: "1,000" }, { value: "5000", label: "5,000" }]} />
            <div className="relative min-w-[200px] flex-1"><Input icon={<Search />} value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Find in log…" /></div>
            <label className="flex h-9 items-center gap-2 text-sm"><Switch checked={onlyBad} onCheckedChange={setOnlyBad} aria-label="Errors only" />Errors only</label>
            <label className="flex h-9 items-center gap-2 text-sm"><Switch checked={live} onCheckedChange={setLive} aria-label="Refresh every 10 seconds" />Every 10 s</label>
            <Button variant="secondary" size="sm" onClick={load} loading={busy}><RefreshCw /> Refresh</Button>
            <Button variant="ghost" size="sm" onClick={save} disabled={!text}><Download /> Save</Button>
          </div>
          {err && <p role="alert" className="mb-2 text-sm text-danger">{err}</p>}
          <pre ref={box} className="h-[64vh] overflow-auto rounded-lg bg-[#0d0f1f] p-3 font-mono text-[12px] leading-relaxed text-white/85">
            {text == null ? "Loading…" : shown.length && shown.some(Boolean) ? shown.map((l, i) => <div key={i} className={cn("whitespace-pre-wrap break-all", BAD.test(l) && "text-red-300")}>{l || " "}</div>) : "Nothing matches."}
          </pre>
          <p className="mt-2 text-xs text-fg-subtle">{at ? `Read ${timeAgo(at)} · ${shown.length.toLocaleString("en-IN")} lines shown · ` : ""}Times are in UTC for the CRM parts and server time for the rest.</p>
        </Card>
      )}
    </>
  );
}
