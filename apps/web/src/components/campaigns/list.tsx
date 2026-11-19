"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { FileText, GitBranch, Megaphone, PencilLine, Plus, Search, Settings2, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import * as React from "react";
import {
  Badge, Button, Card, Dialog, DialogContent, DialogFooter, EmptyState, ErrorState, Field, Input, NativeSelect, Progress, Segmented, Skeleton, WhatsAppIcon, cn, formatDate, useToast,
} from "@crm/ui";
import { TagInput } from "@/components/forms/fields";
import { PageContainer, PageHeader } from "@/components/shell/page";
import { api } from "@/lib/api";
import { AiMarkBadge } from "@/components/ai/ai-mark";
import { JourneyBar, OVERVIEW_KEY, QUALITY, StatusBadge, hourLabel, nf, pct, rupees, tierLabel, tplLabel, useOverview, whenLine, type Campaign, type CampaignSettings, type Overview } from "./shared";

type View = "all" | "active" | "drafts" | "finished";

/** WhatsApp is connected and healthy, or a plain line on what's wrong. */
export function ConnectionStrip({ o }: { o: Overview }) {
  const q = o.health?.quality ? QUALITY[o.health.quality] : null;
  const tier = tierLabel(o.health?.limit_tier ?? null);
  const s = o.settings;
  return (
    <div className="mb-5 grid gap-3 sm:grid-cols-3">
      <div className="rounded-xl border border-border px-4 py-3">
        <p className="text-xs text-fg-muted">Sent today</p>
        <p className="mt-0.5 text-lg font-semibold tabular">{nf(o.sent_today)} <span className="text-sm font-normal text-fg-muted">of {nf(s.daily_limit)}</span></p>
        <Progress className="mt-2" value={o.sent_today} max={s.daily_limit} tone={o.sent_today >= s.daily_limit ? "warning" : "primary"} label="Today's limit used" />
      </div>
      <div className="rounded-xl border border-border px-4 py-3">
        <p className="text-xs text-fg-muted">Sending hours</p>
        <p className="mt-0.5 text-lg font-semibold">{s.quiet_start === 0 && s.quiet_end === 24 ? "All day" : `${hourLabel(s.quiet_start)} to ${hourLabel(s.quiet_end)}`}</p>
        <p className="text-xs text-fg-subtle">{o.quiet_now ? "Quiet now: campaigns wait until the window opens" : "Open now"}</p>
      </div>
      <div className="rounded-xl border border-border px-4 py-3">
        <p className="text-xs text-fg-muted">WhatsApp number</p>
        <p className="mt-0.5 flex flex-wrap items-center gap-2 text-sm font-medium"><span className="truncate">{o.account_label}</span></p>
        <p className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-fg-subtle">
          <ShieldCheck className="size-3.5" />Quality {q ? <Badge tone={q.tone}>{q.label}</Badge> : "not reported"}{tier && <span className="min-w-0">· Meta allows {tier}</span>}
        </p>
      </div>
    </div>
  );
}

export function CampaignsPage() {
  const router = useRouter(); const toast = useToast();
  const [view, setView] = React.useState<View>("all"); const [search, setSearch] = React.useState("");
  const [settings, setSettings] = React.useState(false); const [creating, setCreating] = React.useState(false);
  const ov = useOverview();
  const list = useQuery({ queryKey: ["wa-campaigns", "list", view], enabled: !!ov.data?.connected, refetchInterval: (q) => (q.state.data?.some((c) => c.status === "sending") ? 5_000 : false),
    queryFn: () => api.get<Campaign[]>("/api/v1/wa-campaigns/campaigns", { view: view === "all" ? undefined : view }) });
  const create = async () => {
    setCreating(true);
    try { const c = await api.post<Campaign>("/api/v1/wa-campaigns/campaigns", { name: `Campaign ${formatDate(new Date().toISOString())}` }); router.push(`/app/campaigns/${c.id}`); }
    catch (e) { toast.error("Couldn't start a campaign", (e as Error).message); setCreating(false); }
  };
  const o = ov.data;
  const by = o?.campaigns ?? {}; const k = (...st: string[]) => st.reduce((a, x) => a + (by[x] ?? 0), 0);
  const tabCount: Record<View, number> = { all: k("draft", "scheduled", "sending", "paused", "done", "cancelled"), active: k("scheduled", "sending", "paused"), drafts: k("draft"), finished: k("done", "cancelled") };
  const term = search.trim().toLowerCase();
  const shown = (list.data ?? []).filter((c) => !term || c.name.toLowerCase().includes(term) || (c.template?.name ?? "").replace(/_/g, " ").toLowerCase().includes(term));
  return (
    <PageContainer>
      <PageHeader title="Campaigns"
        more={o?.connected ? <>
          <Button variant="ghost" onClick={() => setSettings(true)}><Settings2 /> Settings</Button>
          <Button variant="secondary" asChild><Link href="/app/campaigns/templates"><FileText /> Templates</Link></Button>
          <Button variant="secondary" asChild><Link href="/app/campaigns/flows"><GitBranch /> WhatsApp Automation</Link></Button>
        </> : undefined}
        actions={o?.connected ? <Button onClick={create} loading={creating}><Plus /> New campaign</Button> : undefined} />
      {ov.isError ? <ErrorState onRetry={() => ov.refetch()} description={(ov.error as Error).message} /> : !o ? <Skeleton className="h-72 rounded-2xl" /> : !o.connected ? (
        <Card><EmptyState icon={<WhatsAppIcon />} title="Connect WhatsApp first" description="Campaigns go out from your WhatsApp Business number. Connect it in Integrations, then come back here."
          action={<Button asChild><Link href="/app/integrations?connect=whatsapp">Open Integrations</Link></Button>} /></Card>
      ) : <>
        <ConnectionStrip o={o} />
        {view === "all" && list.data && <Totals list={list.data} />}
        <div className="mb-4 flex flex-wrap items-center gap-3">
          <Segmented value={view} onChange={setView} className="max-w-full overflow-x-auto" options={([["all", "All"], ["active", "Running"], ["drafts", "Drafts"], ["finished", "Finished"]] as const).map(([v, l]) => (
            { value: v, label: <>{l}<span className="tabular text-fg-subtle">{tabCount[v]}</span></> }))} />
          <div className="w-full sm:ml-auto sm:w-64"><Input className="h-9" icon={<Search />} placeholder="Search campaigns" value={search} onChange={(e) => setSearch(e.target.value)} aria-label="Search campaigns" /></div>
        </div>
        {list.isError ? <ErrorState onRetry={() => list.refetch()} /> : !list.data ? <div className="grid gap-4 grid-cols-[repeat(auto-fill,minmax(min(100%,24rem),1fr))]">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-52 rounded-2xl" />)}</div> : !list.data.length ? (
          <Card><EmptyState icon={<Megaphone />} title={view === "all" ? "No campaigns yet" : "Nothing here"}
            description="Write a template, pick who gets it, and send it now or at a time you choose. Only buyers who allowed WhatsApp offers (or enquired recently, if you choose) get it."
            action={<Button onClick={create} loading={creating}><Plus /> New campaign</Button>}
            secondary={<Button variant="ghost" asChild><Link href="/app/campaigns/templates">Write a template</Link></Button>} /></Card>
        ) : !shown.length ? <Card><EmptyState compact title="No campaign matches" description="Try another name." /></Card> : (
          <ul className="grid gap-4 grid-cols-[repeat(auto-fill,minmax(min(100%,24rem),1fr))]" data-testid="campaign-cards">{shown.map((c) => <CampaignCard key={c.id} c={c} />)}</ul>
        )}
      </>}
      {o && <SettingsDialog open={settings} onOpenChange={setSettings} s={o.settings} />}
    </PageContainer>
  );
}

/** Headline numbers across the campaigns that went out in the last 30 days. */
function Totals({ list }: { list: Campaign[] }) {
  const since = Date.now() - 30 * 86400_000;
  const recent = list.filter((c) => c.status !== "draft" && c.counts && c.counts.sent > 0 && new Date(c.started_at ?? c.created_at).getTime() >= since);
  if (!recent.length) return null;
  const sum = (f: (n: NonNullable<Campaign["counts"]>) => number) => recent.reduce((a, c) => a + f(c.counts!), 0);
  const sent = sum((n) => n.sent), delivered = sum((n) => n.delivered), read = sum((n) => n.read), replied = sum((n) => n.replied);
  const spent = recent.reduce((a, c) => a + (c.spent ?? 0), 0);
  const tiles = [
    { l: "Campaigns sent", v: nf(recent.length), s: "in the last 30 days" },
    { l: "People reached", v: nf(delivered), s: `${pct(delivered, sent)}% of ${nf(sent)} sent` },
    { l: "Read it", v: `${pct(read, delivered)}%`, s: `${nf(read)} people` },
    { l: "Replied", v: nf(replied), s: `${pct(replied, delivered)}% of reached` },
    { l: "Spent", v: rupees(spent), s: "incl. GST" },
  ];
  return (
    <section aria-label="Last 30 days" className="mb-5 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
      {tiles.map((t, i) => (
        <div key={t.l} className={cn("min-w-0 rounded-xl border border-border bg-surface px-4 py-3", i === 0 && "col-span-2 sm:col-span-1")}>
          <p className="truncate text-xs text-fg-muted">{t.l}</p><p className="mt-0.5 text-xl font-semibold tabular">{t.v}</p><p className="truncate text-xs text-fg-subtle">{t.s}</p>
        </div>))}
    </section>
  );
}

function CampaignCard({ c }: { c: Campaign }) {
  const n = c.counts;
  const started = !!n && n.sent > 0;
  return (
    <li className="min-w-0">
      <Link href={`/app/campaigns/${c.id}`} className="glass flex h-full flex-col rounded-lg border border-border bg-surface p-4 shadow-sm transition-colors hover:border-border-strong hover:bg-surface-hover sm:p-5">
        <div className="flex items-start justify-between gap-3">
          <p translate="no" className="min-w-0 truncate font-semibold">{c.name}</p>{c.ai && <AiMarkBadge ai={c.ai} compact />}<StatusBadge status={c.status} />
        </div>
        <p className="mt-0.5 truncate text-xs text-fg-muted">{c.template ? <span translate="no">{tplLabel(c.template.name)}</span> : "No template yet"} · {whenLine(c)}</p>
        {c.status === "draft" ? (
          <div className="mt-4 flex flex-1 items-end"><p className="flex items-center gap-1.5 text-sm text-primary"><PencilLine className="size-4" />Not sent yet. Open to finish it and launch.</p></div>
        ) : !n || !n.total ? <p className="mt-4 text-sm text-fg-muted">Nobody in it.</p> : <>
          <div className="mt-4">
            <div className="mb-1.5 flex items-baseline justify-between gap-2 text-xs text-fg-muted">
              <span><b className="tabular text-fg">{nf(n.sent)}</b> of {nf(n.total)} sent</span>
              {n.waiting > 0 && <span>{c.status === "scheduled" ? "All waiting for the start time" : `${nf(n.waiting)} waiting`}</span>}
            </div>
            <JourneyBar n={n} />
          </div>
          <dl className="mt-4 grid grid-cols-4 gap-2 text-xs">
            <Num label="Delivered" v={started ? `${pct(n.delivered, n.sent)}%` : "–"} />
            <Num label="Read" v={started ? `${pct(n.read, n.delivered)}%` : "–"} />
            <Num label="Replied" v={started ? nf(n.replied) : "–"} good={n.replied > 0} />
            <Num label="Spent" v={started ? rupees(c.spent ?? 0) : "–"} />
          </dl>
          {c.status === "paused" && c.paused_reason && <p className="mt-3 line-clamp-2 text-xs text-warning" title={c.paused_reason}>Paused: {c.paused_reason}</p>}
          {(n.not_sent ?? 0) > 0 && <p className="mt-3 flex flex-wrap gap-x-3 text-xs">
            {!!n.failed && <span className="text-danger">{nf(n.failed)} couldn&apos;t be delivered</span>}
            {!!n.opted_out && <span className="text-warning">{nf(n.opted_out)} stopped offers</span>}
            {!!n.skipped && <span className="text-fg-muted">{nf(n.skipped)} skipped</span>}
            {n.failed === undefined && <span className="text-danger">{nf(n.not_sent!)} didn&apos;t get it</span>}
          </p>}
        </>}
      </Link>
    </li>
  );
}
const Num = ({ label, v, good }: { label: string; v: string; good?: boolean }) => (
  <div className="min-w-0"><dt className="truncate text-fg-subtle">{label}</dt><dd className={cn("text-base font-semibold tabular text-fg", good && "text-success")}>{v}</dd></div>
);

const LIMITS = [100, 250, 500, 1000, 2000, 5000, 10000];

export function SettingsDialog({ open, onOpenChange, s }: { open: boolean; onOpenChange: (o: boolean) => void; s: CampaignSettings }) {
  const qc = useQueryClient(); const toast = useToast();
  const [f, setF] = React.useState(s); const [busy, setBusy] = React.useState(false);
  React.useEffect(() => { if (open) setF(s); }, [open, s]);
  const set = (ch: Partial<CampaignSettings>) => setF((x) => ({ ...x, ...ch }));
  const save = async () => {
    setBusy(true);
    try {
      const r = await api.put<Overview>("/api/v1/wa-campaigns/settings", { daily_limit: f.daily_limit, quiet_start: f.quiet_start, quiet_end: f.quiet_end, gap_days: f.gap_days,
        exclude_tags: f.exclude_tags, price_marketing: Number(f.price_marketing), price_utility: Number(f.price_utility), gst: Number(f.gst) });
      qc.setQueryData(OVERVIEW_KEY, r); qc.invalidateQueries({ queryKey: ["wa-campaigns"] }); toast.success("Campaign settings saved"); onOpenChange(false);
    } catch (e) { toast.error("Couldn't save", (e as Error).message); } finally { setBusy(false); }
  };
  const hours = Array.from({ length: 25 }, (_, h) => h);
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title="Campaign settings" description="These apply to every campaign. Messages over the daily limit or outside sending hours wait and go out next time.">
        <div className="space-y-4">
          <Field label="Most messages a day" hint="Across all campaigns, counted in your time zone. Keep it within the limit Meta gives your number.">
            <NativeSelect value={String(f.daily_limit)} onChange={(e) => set({ daily_limit: Number(e.target.value) })}>
              {[...new Set([...LIMITS, f.daily_limit])].sort((a, b) => a - b).map((n) => <option key={n} value={n}>{nf(n)} a day</option>)}
            </NativeSelect>
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Send from"><NativeSelect value={String(f.quiet_start)} onChange={(e) => set({ quiet_start: Number(e.target.value) })}>{hours.slice(0, 24).map((h) => <option key={h} value={h}>{hourLabel(h)}</option>)}</NativeSelect></Field>
            <Field label="Until"><NativeSelect value={String(f.quiet_end)} onChange={(e) => set({ quiet_end: Number(e.target.value) })}>{hours.slice(1).map((h) => <option key={h} value={h}>{h === 24 ? "Midnight" : hourLabel(h)}</option>)}</NativeSelect></Field>
          </div>
          <Field label="Leave a gap between campaigns" hint="Someone who got any campaign this recently is left out of the next one, so nobody feels spammed.">
            <NativeSelect value={String(f.gap_days)} onChange={(e) => set({ gap_days: Number(e.target.value) })}>
              {[0, 1, 3, 7, 14, 30].map((n) => <option key={n} value={n}>{n === 0 ? "No gap" : `${n} ${n === 1 ? "day" : "days"}`}</option>)}
            </NativeSelect>
          </Field>
          <Field label="Never send to these tags" hint="New campaigns start with these left out; you can change it per campaign."><TagInput value={f.exclude_tags} onChange={(v) => set({ exclude_tags: v })} /></Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Meta's price per offer message (₹)" hint="India, before GST. GST is added on top in the cost estimate."><Input inputMode="decimal" value={String(f.price_marketing)} onChange={(e) => set({ price_marketing: e.target.value.replace(/[^\d.]/g, "") as unknown as number })} /></Field>
            <Field label="Per update message (₹)" hint="Utility templates."><Input inputMode="decimal" value={String(f.price_utility)} onChange={(e) => set({ price_utility: e.target.value.replace(/[^\d.]/g, "") as unknown as number })} /></Field>
          </div>
          <Field label="GST on Meta's price (%)" hint="Meta adds this on its bill. Cost estimates show the total with GST and the price before it. India is 18%; use 0 to see prices before GST only.">
            <Input inputMode="decimal" value={String(f.gst)} onChange={(e) => set({ gst: e.target.value.replace(/[^\d.]/g, "") as unknown as number })} />
          </Field>
        </div>
        <DialogFooter><Button variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button><Button onClick={save} loading={busy}>Save</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
