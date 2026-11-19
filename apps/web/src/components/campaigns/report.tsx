"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ArrowLeft, Ban, CheckCircle2, CircleSlash, Clock, Copy, Eye, IndianRupee, Info, MessageCircleReply, MoreHorizontal, Pause, Play, Search, Send, Trash2, Users } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import * as React from "react";
import {
  AreaTrend, Badge, Button, Card, CardHeader, ConfirmDialog, DropdownContent, DropdownItem, DropdownMenu, DropdownTrigger, EmptyState, ErrorState, Input, MetaIcon, Progress, Segmented, Skeleton,
  Table, TBody, TD, TH, THead, TR, Tooltip, cn, formatDate, timeAgo, useDebounce, useToast,
} from "@crm/ui";
import { PageContainer, PageHeader } from "@/components/shell/page";
import { api } from "@/lib/api";
import { CampaignCreator } from "./creator";
import {
  JourneyBar, PhonePreview, STEP_COLOR, StatusBadge, fillBody, nf, pct, rupees, tplLabel, useOverview, whenLine, withSamples, type Campaign, type Counts, type FlowReport, type Insights, type Reason,
} from "./shared";

type Recipient = {
  id: string; name: string; phone: string; lead_id: string | null; contact_id: string | null; status: string; detail: string | null; detail_from_meta?: boolean;
  sent_at: string | null; delivered_at: string | null; read_at: string | null; replied_at: string | null;
};
const META_NOTE = "This reason is Meta's own wording (WhatsApp), not the CRM's";
type Page = { data: Recipient[]; meta: { page: number; pages: number; total: number } };
type View = "all" | "replied" | "read" | "no_reply" | "waiting" | "not_sent" | "failed" | "skipped" | "opted_out";

/** Delivered / read receipts and replies keep arriving long after the last message goes out, so a finished
 *  campaign keeps refreshing for three days instead of freezing the moment sending ends. */
const RECEIPTS_FOR = 3 * 24 * 3600_000;
function liveEvery(c: Campaign | undefined, sending: number): number | false {
  if (!c) return false;
  if (c.status === "sending") return sending;
  if (c.status === "scheduled") return 30_000;
  const since = c.finished_at ?? c.started_at;
  return since && Date.now() - new Date(since).getTime() < RECEIPTS_FOR ? 15_000 : false;
}

/** /app/campaigns/[id]: the creator while it's a draft, the live report once it's launched. */
export function CampaignPage() {
  const { id } = useParams<{ id: string }>();
  const q = useQuery({ queryKey: ["wa-campaigns", "one", id], queryFn: () => api.get<Campaign>(`/api/v1/wa-campaigns/campaigns/${id}`),
    refetchInterval: (x) => liveEvery(x.state.data, 4_000), refetchOnWindowFocus: true });
  if (q.isError) return <PageContainer><ErrorState onRetry={() => q.refetch()} description={(q.error as Error).message} /></PageContainer>;
  if (!q.data) return <PageContainer><Skeleton className="mb-6 h-12 w-72" /><Skeleton className="mb-5 h-56 rounded-2xl" /><Skeleton className="h-96 rounded-2xl" /></PageContainer>;
  return q.data.status === "draft" ? <CampaignCreator key={q.data.id} c={q.data} /> : <CampaignReport c={q.data} />;
}

/** The whole story in one sentence, for an owner who only glances. */
function headline(c: Campaign, n: Counts) {
  if (c.status === "scheduled") return `${nf(n.total)} people will get it ${c.scheduled_at ? formatDate(c.scheduled_at, "datetime") : "soon"}.`;
  if (!n.sent) return c.status === "paused" ? "Paused before anything went out." : "Nothing has gone out yet.";
  const parts = [`${nf(n.delivered)} of ${nf(n.total)} people got it`];
  if (n.read) parts.push(`${nf(n.read)} read it`);
  parts.push(n.replied ? `${nf(n.replied)} replied` : "nobody has replied yet");
  const s = parts.length > 2 ? `${parts.slice(0, -1).join(", ")} and ${parts.at(-1)}` : parts.join(" and ");
  return `${s}.${n.waiting ? ` ${nf(n.waiting)} still waiting their turn.` : ""}`;
}

function CampaignReport({ c }: { c: Campaign }) {
  const qc = useQueryClient(); const toast = useToast(); const router = useRouter();
  const [confirm, setConfirm] = React.useState<"cancel" | "delete" | null>(null); const [busy, setBusy] = React.useState(false);
  const [view, setView] = React.useState<View>("all");
  const tableRef = React.useRef<HTMLDivElement>(null);
  const n: Counts = c.counts ?? { total: c.total, sent: 0, delivered: 0, read: 0, replied: 0, failed: 0, opted_out: 0, skipped: 0, waiting: c.total };
  const ins = useQuery({ queryKey: ["wa-campaigns", "insights", c.id], queryFn: () => api.get<Insights>(`/api/v1/wa-campaigns/campaigns/${c.id}/insights`),
    refetchInterval: liveEvery(c, 15_000), refetchOnWindowFocus: true, placeholderData: (p) => p });
  const act = async (path: string, ok: string) => {
    setBusy(true);
    try { const r = await api.post<Campaign>(`/api/v1/wa-campaigns/campaigns/${c.id}/${path}`); qc.setQueryData(["wa-campaigns", "one", c.id], r); qc.invalidateQueries({ queryKey: ["wa-campaigns"] }); toast.success(ok); return r; }
    catch (e) { toast.error("Couldn't do that", (e as Error).message); } finally { setBusy(false); }
  };
  const copy = async () => { const r = await act("copy", "Copied as a new draft"); if (r) router.push(`/app/campaigns/${r.id}`); };
  const show = (v: View) => { setView(v); requestAnimationFrame(() => tableRef.current?.scrollIntoView({ behavior: "smooth", block: "start" })); };
  const t = c.template;
  return (
    <PageContainer>
      <PageHeader title={c.name} ai={c.ai} back={<Button variant="link" asChild className="mb-2 text-fg-muted"><Link href="/app/campaigns"><ArrowLeft /> Campaigns</Link></Button>}
        description={<span className="flex flex-wrap items-center gap-2"><StatusBadge status={c.status} /><span>{whenLine(c)}{c.launched_by_name ? ` by ${c.launched_by_name}` : ""}</span></span>}
        actions={<>
          {(c.status === "sending" || c.status === "scheduled") && <Button variant="secondary" loading={busy} onClick={() => act("pause", "Paused")}><Pause /> Pause</Button>}
          {c.status === "paused" && <Button loading={busy} onClick={() => act("resume", "Resumed")}><Play /> Resume</Button>}
          <DropdownMenu><DropdownTrigger asChild><Button variant="ghost" size="icon" aria-label="More"><MoreHorizontal /></Button></DropdownTrigger><DropdownContent>
            <DropdownItem icon={<Copy />} onSelect={copy}>Copy as a new campaign</DropdownItem>
            {["sending", "scheduled", "paused"].includes(c.status) && <DropdownItem icon={<Ban />} danger onSelect={() => setConfirm("cancel")}>Cancel the rest</DropdownItem>}
            {["done", "cancelled"].includes(c.status) && <DropdownItem icon={<Trash2 />} danger onSelect={() => setConfirm("delete")}>Delete</DropdownItem>}
          </DropdownContent></DropdownMenu>
        </>} />

      {c.status === "paused" && c.paused_reason && <Callout tone="warning" title="Why it's paused">{c.paused_reason}</Callout>}
      {c.note && <Callout tone="info">{c.note}</Callout>}
      {c.receipts_note && <Callout tone="warning" title="No receipts from WhatsApp yet">{c.receipts_note}</Callout>}

      <Card className="mb-5 p-5" data-testid="campaign-summary">
        <p className="text-base font-semibold sm:text-lg">{headline(c, n)}</p>
        <JourneyBar n={n} className="mt-3 h-2.5" />
        <Funnel n={n} />
        <div className="mt-3 flex flex-wrap gap-2 text-xs">
          <Chip icon={<Clock />} label="Waiting their turn" value={n.waiting} onClick={n.waiting ? () => show("waiting") : undefined} />
          <Chip icon={<CircleSlash />} label="Didn't get it" value={(n.failed ?? 0) + (n.skipped ?? 0)} tone="danger" onClick={(n.failed ?? 0) + (n.skipped ?? 0) ? () => show("not_sent") : undefined} />
          <Chip icon={<Ban />} label="Stopped offers" value={n.opted_out ?? 0} tone="warning" onClick={n.opted_out ? () => show("opted_out") : undefined}
            hint="Replied STOP, tapped Stop promotions, or turned off your offers in WhatsApp. They won't get campaigns again." />
        </div>
      </Card>

      <div className="mb-5 grid gap-5 lg:grid-cols-[minmax(0,1fr)_360px]">
        <TimelineCard ins={ins.data} loading={ins.isLoading} />
        <div className="min-w-0 space-y-5">
          <CostCard c={c} />
          <Card className="p-4">
            <p className="mb-2 text-xs font-medium text-fg-muted">{t ? <>The message · <span translate="no">{`${tplLabel(t.name)} (${t.language})`}</span></> : "The message"}</p>
            {t && <PhonePreview header={t.header} headerText={t.header_text} headerFile={c.header_file?.filename} body={fillBody(t.body, t.param_names, c.params.map((x) => withSamples(x)))} footer={t.footer} buttons={t.buttons} />}
          </Card>
        </div>
      </div>

      {ins.data?.flow && <FlowCard f={ins.data.flow} />}

      <ReasonsCard reasons={ins.data?.reasons} sent={n.sent} onShow={show} />

      <div ref={tableRef} className="scroll-mt-4"><Recipients c={c} n={n} view={view} setView={setView} /></div>

      <ConfirmDialog open={confirm === "cancel"} onOpenChange={(o) => !o && setConfirm(null)} title="Cancel the rest of this campaign?" confirmLabel="Cancel campaign"
        description={`${nf(n.waiting)} people who haven't got it yet won't. Messages already sent stay sent.`} onConfirm={async () => { await act("cancel", "Campaign cancelled"); setConfirm(null); }} />
      <ConfirmDialog open={confirm === "delete"} onOpenChange={(o) => !o && setConfirm(null)} title="Delete this campaign?" confirmLabel="Delete"
        description="Its report goes away. Messages stay in each buyer's WhatsApp chat." onConfirm={async () => { await api.delete(`/api/v1/wa-campaigns/campaigns/${c.id}`); qc.invalidateQueries({ queryKey: ["wa-campaigns"] }); router.push("/app/campaigns"); }} />
    </PageContainer>
  );
}

function FlowCard({ f }: { f: FlowReport }) {
  return (
    <Card className="mb-5" data-testid="campaign-flow">
      <CardHeader title={`WhatsApp Automation: ${f.flow.name ?? ""}`} description={`${nf(f.answered)} of ${nf(f.sent)} people tapped an answer. ${nf(f.handed_over)} chats were handed to a rep.${f.followups_sent ? ` ${nf(f.followups_sent)} got a follow-up.` : ""}`} />
      <div className="space-y-4 px-5 pb-5">
        {f.steps.map((s) => (
          <div key={s.id}>
            <p className="flex items-baseline justify-between gap-2 text-sm font-medium"><span className="truncate">{s.opening ? "Opening message" : s.name}</span><span className="tabular text-xs font-normal text-fg-muted">{nf(s.reached)} {s.reached === 1 ? "person" : "people"}{s.followups_sent ? ` · ${nf(s.followups_sent)} followed up` : ""}</span></p>
            {s.options.length > 0 && <ul className="mt-1.5 space-y-1.5">
              {s.options.map((o) => (
                <li key={o.id} className="text-xs">
                  <div className="flex justify-between gap-2"><span className="truncate">{o.label}</span><span className="tabular text-fg-muted">{nf(o.taps)} tapped{s.reached ? ` · ${pct(o.taps, s.reached)}%` : ""}</span></div>
                  <div className="mt-0.5 h-1.5 overflow-hidden rounded-full bg-bg-subtle"><div className="h-full rounded-full bg-primary" style={{ width: `${pct(o.taps, s.reached)}%` }} /></div>
                </li>))}
            </ul>}
          </div>))}
      </div>
    </Card>
  );
}

function Callout({ tone, title, children }: { tone: "warning" | "info"; title?: string; children: React.ReactNode }) {
  const Icon = tone === "warning" ? AlertTriangle : Info;
  return (
    <div role={tone === "warning" ? "alert" : "status"} className={cn("mb-4 flex gap-3 rounded-xl px-4 py-3 text-[0.8125rem]", tone === "warning" ? "bg-warning-soft/60 text-warning" : "bg-bg-subtle text-fg-muted")}>
      <Icon className="mt-0.5 size-4 shrink-0" />
      <div className="min-w-0">{title && <p className="font-semibold">{title}</p>}<p>{children}</p></div>
    </div>
  );
}

/** Audience → sent → delivered → read → replied, each with a plain meaning and how many of the step before made it. */
function Funnel({ n }: { n: Counts }) {
  const steps = [
    { k: "total", label: "In this campaign", what: "people picked to get it", v: n.total, of: null, icon: <Users />, color: "var(--fg-subtle)" },
    { k: "sent", label: "Sent", what: "left your WhatsApp number", v: n.sent, of: ["of the people", n.total] as const, icon: <Send />, color: STEP_COLOR.sent },
    { k: "delivered", label: "Delivered", what: "reached their phone", v: n.delivered, of: ["of sent", n.sent] as const, icon: <CheckCircle2 />, color: STEP_COLOR.delivered },
    { k: "read", label: "Read", what: "opened it (blue ticks)", v: n.read, of: ["of delivered", n.delivered] as const, icon: <Eye />, color: STEP_COLOR.read,
      hint: "Counted only for people who keep WhatsApp read receipts (blue ticks) on. Anyone who has turned them off never shows as read, even after reading." },
    { k: "replied", label: "Replied", what: "wrote back to you", v: n.replied, of: ["of delivered", n.delivered] as const, icon: <MessageCircleReply />, color: STEP_COLOR.replied },
  ];
  return (
    <ol className="mt-5 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5" aria-label="How far the message got">
      {steps.map((s, i) => (
        <li key={s.k} className={cn("relative min-w-0 overflow-hidden rounded-xl border border-border px-4 pb-3 pt-3.5", i === 0 && "col-span-2 sm:col-span-1")} data-step={s.k}>
          <span className="absolute inset-x-0 top-0 h-1" style={{ background: s.color, opacity: s.k === "total" ? 0.35 : 1 }} />
          <p className="flex items-center gap-1.5 text-xs font-medium text-fg-muted [&_svg]:size-3.5">{s.icon}{s.label}
            {s.hint && <Tooltip content={s.hint}><button type="button" aria-label={s.hint} className="text-fg-subtle hover:text-fg-muted"><Info /></button></Tooltip>}</p>
          <p className="mt-1 text-2xl font-semibold tabular">{nf(s.v)}</p>
          <p className="truncate text-xs text-fg-subtle">{s.of ? <><b className="font-semibold text-fg-muted">{pct(s.v, s.of[1])}%</b> {s.of[0]}</> : s.what}</p>
          {s.of && <p className="truncate text-[0.6875rem] text-fg-subtle">{s.what}</p>}
        </li>
      ))}
    </ol>
  );
}

function Chip({ icon, label, value, tone, onClick, hint }: { icon: React.ReactNode; label: string; value: number; tone?: "danger" | "warning"; onClick?: () => void; hint?: string }) {
  const body = <>
    <span className={cn("[&_svg]:size-3.5", value && tone === "danger" ? "text-danger" : value && tone === "warning" ? "text-warning" : "text-fg-subtle")}>{icon}</span>
    <span className="text-fg-muted">{label}</span><b className="tabular text-fg">{nf(value)}</b>{onClick && <span className="text-primary">See who</span>}
  </>;
  const cls = "inline-flex items-center gap-1.5 rounded-full border border-border px-3 py-1";
  const el = onClick ? <button type="button" onClick={onClick} className={cn(cls, "hover:bg-surface-hover")}>{body}</button> : <span className={cls}>{body}</span>;
  return hint ? <Tooltip content={hint}>{el}</Tooltip> : el;
}

const SERIES = [
  { key: "sent", label: "Sent", color: STEP_COLOR.sent }, { key: "delivered", label: "Delivered", color: STEP_COLOR.delivered },
  { key: "read", label: "Read", color: STEP_COLOR.read }, { key: "replied", label: "Replied", color: STEP_COLOR.replied },
];

function TimelineCard({ ins, loading }: { ins?: Insights; loading: boolean }) {
  const [mode, setMode] = React.useState<"each" | "total">("total");
  const tl = ins?.timeline;
  const data = React.useMemo(() => {
    if (!tl) return [];
    const run = { sent: 0, delivered: 0, read: 0, replied: 0 };
    return tl.points.map((p) => {
      if (mode === "each") return p;
      (Object.keys(run) as (keyof typeof run)[]).forEach((k) => { run[k] += p[k]; });
      return { at: p.at, ...run };
    });
  }, [tl, mode]);
  const fmtX = React.useCallback((v: string) => {
    const d = new Date(v.slice(0, 19)); // already in the workspace's time zone; drop the offset so it isn't shifted again
    return tl?.unit === "day" ? d.toLocaleDateString("en-IN", { day: "numeric", month: "short" })
      : d.toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", hour12: true });
  }, [tl?.unit]);
  // Under ~2 hours of activity there is nothing to chart: say so in a sentence and show the totals.
  const pts = tl?.points ?? [];
  const hasData = pts.some((p) => p.sent || p.delivered || p.read || p.replied);
  const compact = hasData && pts.length < 3;
  const totals = pts.reduce((t, p) => ({ sent: t.sent + p.sent, delivered: t.delivered + p.delivered, read: t.read + p.read, replied: t.replied + p.replied }), { sent: 0, delivered: 0, read: 0, replied: 0 });
  const when = pts.length < 2 ? "in the first hour" : "in the first two hours";
  const showChart = !loading && hasData && !compact;
  return (
    <Card className="min-w-0">
      <CardHeader title="Over time" description={compact ? `Everything happened ${when}, so there is no trend to draw yet.` : tl?.unit === "day" ? "Day by day, in your time zone." : "Hour by hour, in your time zone."}
        actions={showChart ? <Segmented size="sm" value={mode} onChange={setMode} options={[{ value: "total", label: "Running total" }, { value: "each", label: tl?.unit === "day" ? "Each day" : "Each hour" }]} /> : undefined} />
      <div className="px-3 pb-4 pt-3 sm:px-5">
        {loading ? <Skeleton className="h-24" /> : !hasData ? (
          <EmptyState compact title="Nothing to chart yet" description="The chart fills in as messages go out and receipts come back." />
        ) : compact ? (
          <div className="grid grid-cols-2 gap-3 py-1 sm:grid-cols-4">{SERIES.map((s) => (
            <div key={s.key} className="text-center"><p className="text-2xl font-semibold tabular" style={{ color: s.color }}>{nf(totals[s.key as keyof typeof totals])}</p><p className="text-xs text-fg-muted">{s.label} {when}</p></div>))}
          </div>
        ) : <AreaTrend data={data} xKey="at" series={SERIES} height={340} format={(v) => nf(v)} xFormat={fmtX} />}
      </div>
    </Card>
  );
}

function CostCard({ c }: { c: Campaign }) {
  const ov = useOverview(); const gst = Number(ov.data?.settings.gst ?? 18);
  const spent = c.spent ?? 0; const est = Math.max(c.estimate ?? spent, spent);
  const before = (x: number) => x / (1 + gst / 100);
  return (
    <Card className="p-4" data-testid="campaign-cost">
      <p className="flex items-center gap-1.5 text-xs font-medium text-fg-muted"><IndianRupee className="size-3.5" />Cost</p>
      <div className="mt-1 flex flex-wrap items-baseline justify-between gap-x-3">
        <p className="text-2xl font-semibold tabular">{rupees(spent)} <span className="text-sm font-normal text-fg-muted">spent</span></p>
        <p className="text-sm text-fg-muted">of about <b className="tabular text-fg">{rupees(est)}</b></p>
      </div>
      <Progress className="mt-2" value={spent} max={est || 1} label="Spent of the expected total" />
      <ul className="mt-3 space-y-1 text-xs text-fg-muted">
        <li className="flex justify-between gap-3"><span>Each delivered message</span><span className="tabular">{rupees(c.price_each ?? 0)}</span></li>
        {gst > 0 && <li className="flex justify-between gap-3"><span>Spent before {gst}% GST</span><span className="tabular">{rupees(before(spent))}</span></li>}
      </ul>
      <p className="mt-2 text-[0.6875rem] text-fg-subtle">Includes {gst}% GST. Meta charges only for delivered messages. The expected total counts everyone still waiting or not yet confirmed.</p>
    </Card>
  );
}

const REASON_VIEW: Record<Reason["status"], View> = { failed: "failed", skipped: "skipped", opted_out: "opted_out" };

function ReasonsCard({ reasons, sent, onShow }: { reasons?: Reason[]; sent: number; onShow: (v: View) => void }) {
  if (!reasons) return null;
  if (!reasons.length) {
    if (!sent) return null;
    return <div className="mb-5 flex items-center gap-2 rounded-xl bg-success-soft px-4 py-3 text-[0.8125rem] text-success"><CheckCircle2 className="size-4" />No problems so far: every message that went out was accepted by WhatsApp.</div>;
  }
  const max = Math.max(...reasons.map((r) => r.count));
  return (
    <Card className="mb-5" data-testid="campaign-reasons">
      <CardHeader title="Why some people didn't get it" description="Grouped by the reason WhatsApp gave, biggest first, with what you can do." />
      <ul className="grid gap-3 p-5 pt-4 grid-cols-[repeat(auto-fill,minmax(min(100%,22rem),1fr))]">
        {reasons.map((r, i) => (
          <li key={i} className="flex min-w-0 flex-col rounded-xl border border-border p-4">
            <div className="flex items-start justify-between gap-3">
              <p className="flex min-w-0 items-start gap-1.5 text-sm font-medium">{r.from_meta && <MetaIcon className="mt-0.5 size-4 shrink-0" title={META_NOTE} />}<span>{r.reason}</span></p>
              <Badge tone={r.status === "opted_out" ? "warning" : r.status === "skipped" ? "neutral" : "danger"} className="shrink-0 tabular">{nf(r.count)}</Badge>
            </div>
            <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-bg-subtle"><div className="h-full rounded-full" style={{ width: `${(r.count / max) * 100}%`, background: r.status === "opted_out" ? STEP_COLOR.opted_out : r.status === "skipped" ? "var(--fg-subtle)" : STEP_COLOR.failed }} /></div>
            <p className="mt-2.5 flex-1 text-xs text-fg-muted"><b className="font-semibold text-fg">What to do: </b>{r.tip}</p>
            <button type="button" onClick={() => onShow(REASON_VIEW[r.status])} className="mt-2 self-start text-xs font-medium text-primary hover:underline">See these people</button>
          </li>
        ))}
      </ul>
    </Card>
  );
}

type RowState = { label: string; tone: "success" | "info" | "primary" | "neutral" | "danger" | "warning" | "outline" };
function rowState(r: Recipient): RowState {
  if (r.status === "opted_out") return { label: "Stopped offers", tone: "warning" };
  if (r.replied_at) return { label: "Replied", tone: "success" };
  if (r.status === "failed") return { label: "Didn't get it", tone: "danger" };
  if (r.status === "skipped") return { label: "Skipped", tone: "neutral" };
  if (r.read_at) return { label: "Read", tone: "info" };
  if (r.delivered_at) return { label: "Delivered", tone: "primary" };
  if (r.sent_at) return { label: "Sent", tone: "outline" };
  return { label: "Waiting", tone: "neutral" };
}

const When = ({ at }: { at: string | null }) => at ? <span className="whitespace-nowrap text-xs text-fg-muted" title={formatDate(at, "datetime")}>{timeAgo(at)}</span> : <span className="text-xs text-fg-subtle">–</span>;

function Recipients({ c, n, view, setView }: { c: Campaign; n: Counts; view: View; setView: (v: View) => void }) {
  const [page, setPage] = React.useState(1);
  const [search, setSearch] = React.useState(""); const q = useDebounce(search, 300);
  React.useEffect(() => setPage(1), [view, q]);
  const res = useQuery({ queryKey: ["wa-campaigns", "recipients", c.id, view, q, page], placeholderData: (p) => p, refetchInterval: liveEvery(c, 8_000), refetchOnWindowFocus: true,
    queryFn: () => api.raw("GET", `/api/v1/wa-campaigns/campaigns/${c.id}/recipients${api.qs({ view: view === "all" ? undefined : view, q: q || undefined, page })}`).then((r) => r.json() as Promise<Page>) });
  const d = res.data;
  const notSent = (n.failed ?? 0) + (n.skipped ?? 0);
  const views: { value: View; label: string; count?: number }[] = [
    { value: "all", label: "Everyone", count: n.total }, { value: "replied", label: "Replied", count: n.replied }, { value: "read", label: "Read", count: n.read },
    { value: "no_reply", label: "Got it, no reply" }, { value: "waiting", label: "Waiting", count: n.waiting },
    { value: "not_sent", label: "Didn't get it", count: notSent }, { value: "opted_out", label: "Stopped offers", count: n.opted_out ?? 0 },
  ];
  // a reason card can open a narrower view (only failed, only skipped); show it as its own pill
  if (view === "failed" || view === "skipped") views.splice(6, 0, { value: view, label: view === "failed" ? "Failed" : "Skipped", count: view === "failed" ? n.failed : n.skipped });
  return (
    <Card className="min-w-0 overflow-hidden" data-testid="campaign-recipients">
      <CardHeader title="Everyone in this campaign" description="Where each person's message got to. Open a name to see their WhatsApp chat." />
      <div className="flex flex-wrap items-center gap-2 border-b border-border px-5 pb-3 pt-3">
        <div className="-mx-1 flex max-w-full gap-1.5 overflow-x-auto px-1 pb-0.5" role="tablist" aria-label="Show">
          {views.map((v) => (
            <button key={v.value} role="tab" aria-selected={view === v.value} type="button" onClick={() => setView(v.value)}
              className={cn("inline-flex h-8 shrink-0 items-center gap-1.5 rounded-full border px-3 text-xs font-medium", view === v.value ? "border-primary bg-primary-soft text-primary" : "border-border text-fg-muted hover:bg-surface-hover hover:text-fg")}>
              {v.label}{v.count !== undefined && <span className="tabular opacity-75">{nf(v.count)}</span>}
            </button>))}
        </div>
        <div className="w-full sm:ml-auto sm:w-56"><Input className="h-8" icon={<Search />} placeholder="Search name" value={search} onChange={(e) => setSearch(e.target.value)} aria-label="Search name" /></div>
      </div>
      {res.isError ? <ErrorState compact onRetry={() => res.refetch()} /> : !d ? <Skeleton className="m-4 h-48" /> : !d.data.length ? (
        <EmptyState compact title="Nobody here" description={view === "replied" ? "Replies show here as they come in. Each one also lands in that buyer's WhatsApp chat." : q ? "No name matches that search." : "Try another filter."} />
      ) : <>
        <div className="overflow-x-auto">
          <Table>
            <THead><TR>
              <TH>Person</TH><TH>Where it got to</TH>
              <TH className="hidden md:table-cell">Sent</TH><TH className="hidden md:table-cell">Delivered</TH><TH className="hidden md:table-cell">Read</TH><TH className="hidden md:table-cell">Replied</TH>
              <TH className="hidden lg:table-cell">Note</TH>
            </TR></THead>
            <TBody>{d.data.map((r) => {
              const href = r.lead_id ? `/app/leads/${r.lead_id}` : r.contact_id ? `/app/contacts/${r.contact_id}` : null;
              const s = rowState(r); const latest = r.replied_at ?? r.read_at ?? r.delivered_at ?? r.sent_at;
              return (
                <TR key={r.id} className="hover:bg-surface-hover">
                  <TD className="max-w-[16rem]">
                    {href ? <Link href={href} className="block truncate font-medium hover:underline">{r.name}</Link> : <p className="truncate font-medium">{r.name}</p>}
                    <p className="truncate text-xs text-fg-subtle">{r.phone}</p>
                    {r.detail && <p className="flex items-center gap-1 truncate text-xs text-fg-subtle lg:hidden" title={r.detail}>{r.detail_from_meta && <MetaIcon className="size-3.5 shrink-0" title={META_NOTE} />}<span className="truncate">{r.detail}</span></p>}
                  </TD>
                  <TD><Badge tone={s.tone}>{s.label}</Badge>{latest && <span className="ml-2 md:hidden"><When at={latest} /></span>}</TD>
                  <TD className="hidden md:table-cell"><When at={r.sent_at} /></TD><TD className="hidden md:table-cell"><When at={r.delivered_at} /></TD>
                  <TD className="hidden md:table-cell"><When at={r.read_at} /></TD><TD className="hidden md:table-cell"><When at={r.replied_at} /></TD>
                  <TD className="hidden max-w-[22rem] lg:table-cell"><span className="line-clamp-2 text-xs text-fg-muted" title={r.detail ?? undefined}>{r.detail_from_meta && <MetaIcon className="mr-1 inline size-3.5 align-[-2px]" title={META_NOTE} />}{r.detail ?? ""}</span></TD>
                </TR>);
            })}</TBody>
          </Table>
        </div>
        <div className="flex items-center justify-between border-t border-border px-5 py-2.5 text-xs text-fg-muted">
          <span>{nf(d.meta.total)} {d.meta.total === 1 ? "person" : "people"}{d.meta.pages > 1 ? ` · page ${d.meta.page} of ${d.meta.pages}` : ""}</span>
          {d.meta.pages > 1 && <span className="flex gap-1"><Button size="xs" variant="ghost" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button><Button size="xs" variant="ghost" disabled={page >= d.meta.pages} onClick={() => setPage(page + 1)}>Next</Button></span>}
        </div>
      </>}
    </Card>
  );
}
