"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Ban, Copy, MoreHorizontal, Pause, Play, Trash2 } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import * as React from "react";
import {
  Button, Card, ConfirmDialog, DropdownContent, DropdownItem, DropdownMenu, DropdownTrigger, EmptyState, ErrorState, Input, Progress, Segmented, Skeleton, formatDate, timeAgo,
  useDebounce, useToast,
} from "@crm/ui";
import { PageContainer, PageHeader } from "@/components/shell/page";
import { api } from "@/lib/api";
import { CampaignCreator } from "./creator";
import { PhonePreview, Stat, StatusBadge, fillBody, nf, pct, rupees, tplLabel, withSamples, type Campaign } from "./shared";

type Recipient = {
  id: string; name: string; phone: string; lead_id: string | null; contact_id: string | null; status: string; detail: string | null;
  sent_at: string | null; delivered_at: string | null; read_at: string | null; replied_at: string | null;
};
type Page = { data: Recipient[]; meta: { page: number; pages: number; total: number } };
type View = "all" | "replied" | "read" | "waiting" | "failed" | "opted_out";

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
  if (!q.data) return <PageContainer><Skeleton className="mb-6 h-12 w-72" /><Skeleton className="h-96 rounded-2xl" /></PageContainer>;
  return q.data.status === "draft" ? <CampaignCreator key={q.data.id} c={q.data} /> : <CampaignReport c={q.data} />;
}

function CampaignReport({ c }: { c: Campaign }) {
  const qc = useQueryClient(); const toast = useToast(); const router = useRouter();
  const [confirm, setConfirm] = React.useState<"cancel" | "delete" | null>(null); const [busy, setBusy] = React.useState(false);
  const n = c.counts ?? { total: c.total, sent: 0, delivered: 0, read: 0, replied: 0, failed: 0, opted_out: 0, skipped: 0, waiting: c.total };
  const act = async (path: string, ok: string) => {
    setBusy(true);
    try { const r = await api.post<Campaign>(`/api/v1/wa-campaigns/campaigns/${c.id}/${path}`); qc.setQueryData(["wa-campaigns", "one", c.id], r); qc.invalidateQueries({ queryKey: ["wa-campaigns"] }); toast.success(ok); return r; }
    catch (e) { toast.error("Couldn't do that", (e as Error).message); } finally { setBusy(false); }
  };
  const copy = async () => { const r = await act("copy", "Copied as a new draft"); if (r) router.push(`/app/campaigns/${r.id}`); };
  const t = c.template;
  const notSent = (n.failed ?? 0) + (n.skipped ?? 0);
  const when = c.status === "scheduled" && c.scheduled_at ? `Goes out ${formatDate(c.scheduled_at, "datetime")}` : c.finished_at ? `Finished ${formatDate(c.finished_at, "datetime")}`
    : c.started_at ? `Started ${formatDate(c.started_at, "datetime")}` : "";
  return (
    <PageContainer>
      <PageHeader title={c.name} back={<Button variant="link" asChild className="mb-2 text-fg-muted"><Link href="/app/campaigns"><ArrowLeft /> Campaigns</Link></Button>}
        description={<span className="flex flex-wrap items-center gap-2"><StatusBadge status={c.status} />{when}{c.launched_by_name ? ` · by ${c.launched_by_name}` : ""}</span>}
        actions={<>
          {(c.status === "sending" || c.status === "scheduled") && <Button variant="secondary" loading={busy} onClick={() => act("pause", "Paused")}><Pause /> Pause</Button>}
          {c.status === "paused" && <Button loading={busy} onClick={() => act("resume", "Resumed")}><Play /> Resume</Button>}
          <DropdownMenu><DropdownTrigger asChild><Button variant="ghost" size="icon" aria-label="More"><MoreHorizontal /></Button></DropdownTrigger><DropdownContent>
            <DropdownItem icon={<Copy />} onSelect={copy}>Copy as a new campaign</DropdownItem>
            {["sending", "scheduled", "paused"].includes(c.status) && <DropdownItem icon={<Ban />} danger onSelect={() => setConfirm("cancel")}>Cancel the rest</DropdownItem>}
            {["done", "cancelled"].includes(c.status) && <DropdownItem icon={<Trash2 />} danger onSelect={() => setConfirm("delete")}>Delete</DropdownItem>}
          </DropdownContent></DropdownMenu>
        </>} />

      {c.status === "paused" && c.paused_reason && <p className="mb-4 rounded-xl bg-warning-soft/60 px-4 py-2.5 text-[0.8125rem] text-warning">{c.paused_reason}</p>}
      {c.note && <p className="mb-4 rounded-xl bg-bg-subtle px-4 py-2.5 text-[0.8125rem] text-fg-muted">{c.note}</p>}
      {c.receipts_note && <p className="mb-4 rounded-xl bg-warning-soft/60 px-4 py-2.5 text-[0.8125rem] text-warning">{c.receipts_note}</p>}

      <Card className="mb-5 p-5">
        <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2 text-sm"><span><b className="tabular">{nf(n.sent)}</b> of {nf(n.total)} sent</span>
          {n.waiting > 0 && <span className="text-xs text-fg-muted">{nf(n.waiting)} waiting their turn</span>}</div>
        <Progress value={n.sent + notSent + (n.opted_out ?? 0)} max={n.total || 1} tone={c.status === "paused" ? "warning" : "primary"} label="Progress" />
        <div className="mt-5 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          <Stat label="Delivered" value={nf(n.delivered)} sub={`${pct(n.delivered, n.sent)}% of sent`} />
          <Stat label="Read" value={nf(n.read)} sub={`${pct(n.read, n.delivered)}% of delivered`} hint="Counted only for people who keep WhatsApp read receipts (blue ticks) on. Anyone who has turned them off never shows as read, even after reading." />
          <Stat label="Replied" value={nf(n.replied)} sub={`${pct(n.replied, n.delivered)}% of delivered`} tone={n.replied ? "success" : undefined} />
          <Stat label="Not sent" value={nf(notSent)} sub="failed or skipped" tone={notSent ? "danger" : undefined} />
          <Stat label="Stopped offers" value={nf(n.opted_out ?? 0)} sub="won't get campaigns" tone={(n.opted_out ?? 0) > 0 ? "warning" : undefined} />
          <Stat label="Cost so far" value={rupees(c.spent ?? 0)} sub="incl. GST, delivered only" />
        </div>
      </Card>

      <div className="grid gap-5 lg:grid-cols-[1fr_320px]">
        <Recipients c={c} />
        <aside className="min-w-0 space-y-2 lg:sticky lg:top-4 lg:self-start">
          <p className="text-xs font-medium text-fg-muted">{t ? <span translate="no">{`${tplLabel(t.name)} (${t.language})`}</span> : "Message"}</p>
          {t && <PhonePreview header={t.header} headerText={t.header_text} headerFile={c.header_file?.filename} body={fillBody(t.body, t.param_names, c.params.map((x) => withSamples(x)))} footer={t.footer} buttons={t.buttons} />}
        </aside>
      </div>
      <ConfirmDialog open={confirm === "cancel"} onOpenChange={(o) => !o && setConfirm(null)} title="Cancel the rest of this campaign?" confirmLabel="Cancel campaign"
        description={`${nf(n.waiting)} people who haven't got it yet won't. Messages already sent stay sent.`} onConfirm={async () => { await act("cancel", "Campaign cancelled"); setConfirm(null); }} />
      <ConfirmDialog open={confirm === "delete"} onOpenChange={(o) => !o && setConfirm(null)} title="Delete this campaign?" confirmLabel="Delete"
        description="Its report goes away. Messages stay in each buyer's WhatsApp chat." onConfirm={async () => { await api.delete(`/api/v1/wa-campaigns/campaigns/${c.id}`); qc.invalidateQueries({ queryKey: ["wa-campaigns"] }); router.push("/app/campaigns"); }} />
    </PageContainer>
  );
}

const LABEL: Record<string, string> = { queued: "Waiting", sending: "Sending", sent: "Sent", failed: "Not sent", skipped: "Skipped", opted_out: "Stopped offers" };

function Recipients({ c }: { c: Campaign }) {
  const [view, setView] = React.useState<View>("all"); const [page, setPage] = React.useState(1);
  const [search, setSearch] = React.useState(""); const q = useDebounce(search, 300);
  React.useEffect(() => setPage(1), [view, q]);
  const res = useQuery({ queryKey: ["wa-campaigns", "recipients", c.id, view, q, page], placeholderData: (p) => p, refetchInterval: liveEvery(c, 8_000), refetchOnWindowFocus: true,
    queryFn: () => api.raw("GET", `/api/v1/wa-campaigns/campaigns/${c.id}/recipients${api.qs({ view: view === "all" ? undefined : view, q: q || undefined, page })}`).then((r) => r.json() as Promise<Page>) });
  const d = res.data;
  return (
    <Card className="min-w-0 overflow-hidden">
      <div className="flex flex-wrap items-center gap-2 border-b border-border p-3">
        <Segmented size="sm" value={view} onChange={setView} options={[{ value: "all", label: "Everyone" }, { value: "replied", label: "Replied" }, { value: "read", label: "Read" },
          { value: "waiting", label: "Waiting" }, { value: "failed", label: "Not sent" }, { value: "opted_out", label: "Stopped" }]} className="max-w-full overflow-x-auto" />
        <div className="w-full sm:ml-auto sm:w-48"><Input className="h-8" placeholder="Search name" value={search} onChange={(e) => setSearch(e.target.value)} aria-label="Search name" /></div>
      </div>
      {res.isError ? <ErrorState compact onRetry={() => res.refetch()} /> : !d ? <Skeleton className="m-3 h-48" /> : !d.data.length ? (
        <EmptyState compact title="Nobody here" description={view === "replied" ? "Replies show here as they come in. Each one also lands in that buyer's WhatsApp chat." : "Try another filter."} />
      ) : <>
        <ul className="divide-y divide-border">{d.data.map((r) => {
          const href = r.lead_id ? `/app/leads/${r.lead_id}` : r.contact_id ? `/app/contacts/${r.contact_id}` : null;
          const state = r.replied_at && r.status !== "opted_out" ? "Replied" : r.read_at ? "Read" : r.delivered_at ? "Delivered" : LABEL[r.status] ?? r.status;
          const tone = state === "Replied" ? "text-success" : ["Not sent", "Stopped offers"].includes(state) ? "text-danger" : "text-fg-muted";
          const at = r.replied_at ?? r.read_at ?? r.delivered_at ?? r.sent_at;
          return (
            <li key={r.id} className="flex items-center gap-3 px-4 py-2.5 text-sm">
              <div className="min-w-0 flex-1">
                {href ? <Link href={href} className="block truncate font-medium hover:underline">{r.name}</Link> : <p className="truncate font-medium">{r.name}</p>}
                <p className="truncate text-xs text-fg-subtle">{r.phone}{r.detail ? ` · ${r.detail}` : ""}</p>
              </div>
              <div className="shrink-0 text-right"><p className={`text-xs font-medium ${tone}`}>{state}</p>{at && <p className="text-[0.6875rem] text-fg-subtle" title={formatDate(at, "datetime")}>{timeAgo(at)}</p>}</div>
            </li>);
        })}</ul>
        {d.meta.pages > 1 && <div className="flex items-center justify-between border-t border-border px-4 py-2 text-xs text-fg-muted">
          <span>{nf(d.meta.total)} people · page {d.meta.page} of {d.meta.pages}</span>
          <span className="flex gap-1"><Button size="xs" variant="ghost" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button><Button size="xs" variant="ghost" disabled={page >= d.meta.pages} onClick={() => setPage(page + 1)}>Next</Button></span>
        </div>}
      </>}
    </Card>
  );
}
