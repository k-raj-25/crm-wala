"use client";
import { useQuery } from "@tanstack/react-query";
import { motion } from "framer-motion";
import {
  ArrowDownRight, ArrowUpRight, BarChart3, Building2, CalendarRange, ChevronLeft, ChevronRight, Download, Eye, FileUp, Handshake, IndianRupee, Megaphone, MessageCircle,
  Minus, MousePointerClick, Plus, Settings2, Sparkles, Table2, Target, UserPlus, Wallet, Zap,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { BarsChart, Button, Card, CardBody, CardHeader, EmptyState, ErrorState, Input, Segmented, Skeleton, cn, formatMoney, formatMoneyCompact, formatNumber, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { label as sourceLabel } from "@/lib/constants";
import { useAccess } from "@/lib/queries";
import { BudgetDialog, ImportDialog, SpendDialog, dayLabel, iso, lastOfMonth, num, platformColor, usePlatforms, type FeedState } from "./marketing-shared";

type Row = {
  id: string; key: string; name: string; kind: string; kind_label: string; spend_feed: FeedState; lead_feed: FeedState;
  budget: number | null; spend: number | null; remaining: number | null; used_pct: number | null; impressions: number | null; clicks: number | null; messages: number | null; platform_leads: number | null;
  leads: number; qualified: number; site_visits: number; bookings: number; sales: number; revenue: number;
  cost_per_lead: number | null; cost_per_visit: number | null; cost_per_sale: number | null; return_per_rupee: number | null; roi_pct: number | null; ctr: number | null;
};
type Totals = Omit<Row, "id" | "key" | "name" | "kind" | "kind_label" | "spend_feed" | "lead_feed"> & { paid_platforms: number; platforms: number; paid_leads: number; paid_revenue: number; with: Record<string, number> };
type Overview = {
  range: { from: string; to: string; days: number }; currency: string; totals: Totals; platforms: Row[]; bucket: string;
  previous: { from: string; to: string } & Partial<Record<"budget" | "spend" | "leads" | "qualified" | "site_visits" | "bookings" | "sales" | "revenue" | "cost_per_lead" | "return_per_rupee" | "remaining", number | null>>;
  funnel: { key: string; label: string; value: number | null; platforms_with_data: number | null }[];
  spend_series: Record<string, number | string>[]; series: { key: string; label: string }[];
  other_sources: { source: string | null; leads: number; site_visits: number; sales: number; revenue: number }[];
  campaigns: { platform: string; platform_key: string; campaign: string; spend: number | null; impressions: number | null; clicks: number | null; messages: number | null; platform_leads: number | null; cost_per_platform_lead: number | null; ctr: number | null }[];
  messages: { connected: boolean; status: string; attempted: number; sent: number; delivered: number; read: number; replied: number; failed: number; blocked: number; held_back: number; campaigns: { id: string; name: string; sent: number; delivered: number; replied: number; not_delivered: number }[] };
  settings: { revenue_basis: string; commission_pct: number };
};

type Mode = "month" | "year" | "fy" | "custom";
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

/** Month / calendar year / Indian financial year (April to March) / any dates, with arrows to step back and forward. */
function usePeriod() {
  const now = new Date();
  const [mode, setMode] = React.useState<Mode>("month");
  const [anchor, setAnchor] = React.useState(() => new Date(now.getFullYear(), now.getMonth(), 1));
  const [from, setFrom] = React.useState(iso(new Date(now.getFullYear(), now.getMonth(), 1))); const [to, setTo] = React.useState(iso(now));
  const fyStart = (d: Date) => (d.getMonth() >= 3 ? d.getFullYear() : d.getFullYear() - 1);
  let a: Date, b: Date, label: string;
  if (mode === "month") { a = anchor; b = lastOfMonth(anchor); label = `${MONTHS[a.getMonth()]} ${a.getFullYear()}`; }
  else if (mode === "year") { a = new Date(anchor.getFullYear(), 0, 1); b = new Date(anchor.getFullYear(), 11, 31); label = String(anchor.getFullYear()); }
  else if (mode === "fy") { const y = fyStart(anchor); a = new Date(y, 3, 1); b = new Date(y + 1, 2, 31); label = `FY ${y}-${String((y + 1) % 100).padStart(2, "0")}`; }
  else { a = new Date(`${from}T00:00:00`); b = new Date(`${to}T00:00:00`); label = ""; }
  const step = (dir: 1 | -1) => setAnchor((d) => mode === "month" ? new Date(d.getFullYear(), d.getMonth() + dir, 1) : new Date(d.getFullYear() + dir, d.getMonth(), 1));
  const future = mode !== "custom" && (mode === "month" ? new Date(anchor.getFullYear(), anchor.getMonth() + 1, 1) > now : mode === "year" ? anchor.getFullYear() >= now.getFullYear() : fyStart(anchor) >= fyStart(now));
  return { mode, setMode: (m: Mode) => { setMode(m); setAnchor(new Date(now.getFullYear(), now.getMonth(), 1)); }, label, step, future, from: iso(a), to: iso(b), setFrom, setTo, customFrom: from, customTo: to };
}

const tint = (n: string, pct = 14) => `color-mix(in oklab, ${n} ${pct}%, transparent)`;

function Trend({ cur, prev, better = "up", money, cur$ }: { cur: number | null; prev: number | null | undefined; better?: "up" | "down" | "none"; money?: boolean; cur$?: string }) {
  if (cur == null || prev == null) return null;
  const diff = prev === 0 ? (cur > 0 ? Infinity : 0) : Math.round(((cur - prev) / Math.abs(prev)) * 1000) / 10;
  const flat = diff === 0; const up = diff > 0; const good = flat || better === "none" ? null : better === "down" ? !up : up; // spending more is neither good nor bad by itself
  const Icon = flat ? Minus : up ? ArrowUpRight : ArrowDownRight;
  const before = money ? formatMoneyCompact(prev, cur$) : formatNumber(Math.round(prev * 100) / 100);
  return <span title={`Before: ${before}`} className={cn("inline-flex items-center gap-0.5 rounded-full px-1.5 py-0.5 text-xs font-semibold", good == null ? "bg-bg-subtle text-fg-muted" : good ? "bg-success-soft text-success" : "bg-danger-soft text-danger")}><Icon className="size-3.5" />{flat ? "same" : Number.isFinite(diff) ? `${Math.abs(diff)}%` : "new"}</span>;
}

/** Shown in place of a figure nobody has given us. */
function NotAdded({ children = "Not added", onClick }: { children?: React.ReactNode; onClick?: () => void }) {
  return onClick ? <button type="button" onClick={onClick} className="text-[0.9375rem] font-medium text-primary hover:underline">{children}</button> : <span className="text-[0.9375rem] font-medium text-fg-subtle">{children}</span>;
}

function Stat({ icon: Icon, tone, label, value, sub, trend, empty, i }: { icon: LucideIcon; tone: number; label: string; value: React.ReactNode | null; sub?: React.ReactNode; trend?: React.ReactNode; empty?: React.ReactNode; i: number }) {
  return (
    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.03 }}>
      <Card className="relative h-full overflow-hidden p-3 sm:p-4">
        <span className="absolute inset-y-0 left-0 w-1" style={{ background: `var(--series-${tone})` }} />
        <div className="flex flex-wrap items-start justify-between gap-x-2 gap-y-1">
          <p className="flex items-center gap-1.5 text-[0.8125rem] font-medium text-fg-muted"><Icon className="size-3.5" style={{ color: `var(--series-${tone})` }} />{label}</p>{trend}
        </div>
        <div className="mt-2 min-h-[30px]">{value == null ? empty ?? <NotAdded /> : <p className="tabular text-[22px] font-semibold leading-none tracking-tight sm:text-[26px]">{value}</p>}</div>
        {sub && <p className="mt-2 text-xs leading-snug text-fg-subtle">{sub}</p>}
      </Card>
    </motion.div>
  );
}

function FeedBadge({ r }: { r: Row }) {
  const f = r.spend_feed;
  if (f?.status === "connected") return <span className="rounded-full bg-success-soft px-2 py-0.5 text-[0.6875rem] font-semibold text-success">Automatic</span>;
  if (f && (f.status === "error" || f.status === "reconnect")) return <span title={f.last_error ?? undefined} className="rounded-full bg-danger-soft px-2 py-0.5 text-[0.6875rem] font-semibold text-danger">Sync problem</span>;
  return <span className="rounded-full bg-bg-subtle px-2 py-0.5 text-[0.6875rem] font-medium text-fg-muted">{r.lead_feed?.status === "connected" ? "Leads automatic · spend typed in" : "Typed in / imported"}</span>;
}

export function MarketingDashboard() {
  const { can, me } = useAccess(); const toast = useToast();
  const manage = can("marketing.manage");
  const cur = me?.workspace?.currency ?? "INR";
  const p = usePeriod();
  const [only, setOnly] = React.useState<string | null>(null);
  const [dlg, setDlg] = React.useState<null | "spend" | "import" | "budget">(null);
  const [view, setView] = React.useState<"table" | "chart">("table");
  const plats = usePlatforms();
  const ready = p.mode !== "custom" || (!!p.customFrom && !!p.customTo && p.customFrom <= p.customTo);
  const q = useQuery({ queryKey: ["marketing", "overview", p.from, p.to, only], enabled: ready, placeholderData: (x) => x,
    queryFn: () => api.get<Overview>("/api/v1/marketing/overview", { from: p.from, to: p.to, platform: only ?? undefined }) });
  const d = q.data; const t = d?.totals; const all = plats.data?.platforms ?? [];
  const money = (v: number | null | undefined) => (v == null ? null : formatMoneyCompact(v, cur));
  const exact = (v: number) => formatMoney(v, cur);
  const download = async () => {
    const res = await api.raw("GET", `/api/v1/marketing/overview/export.csv${api.qs({ from: p.from, to: p.to })}`);
    if (!res.ok) { toast.error("Export failed", "Please try again."); return; }
    const u = URL.createObjectURL(await res.blob()); const a = document.createElement("a"); a.href = u; a.download = `marketing-roi-${p.from}-${p.to}.csv`; a.click(); URL.revokeObjectURL(u);
  };
  const nothing = t && t.spend == null && t.budget == null;

  return (
    <div className="space-y-4">
      {/* the question, the dates and the platforms */}
      <section className="overflow-hidden rounded-2xl border border-border bg-surface">
        <div className="flex flex-wrap items-center gap-x-6 gap-y-3 p-4 sm:p-5" style={{ background: `linear-gradient(110deg, ${tint("var(--series-3)", 13)}, transparent 70%)` }}>
          <div className="flex min-w-0 items-center gap-3.5">
            <span className="grid size-12 shrink-0 place-items-center rounded-xl bg-surface shadow-sm" style={{ color: "var(--series-3)" }}><Megaphone className="size-6" /></span>
            <div className="min-w-0"><h2 className="text-xl font-semibold tracking-tight">Marketing & ROI</h2><p className="text-sm text-fg-muted">Where is my money going, and what is it bringing back?</p></div>
          </div>
          <div className="ml-auto flex flex-wrap items-center gap-2">
            <Segmented size="sm" value={p.mode} onChange={p.setMode} options={[{ value: "month", label: "Month" }, { value: "year", label: "Year" }, { value: "fy", label: "Financial year" }, { value: "custom", label: "Custom" }]} />
            {p.mode === "custom" ? (
              <><Input type="date" className="h-8 w-36" value={p.customFrom} onChange={(e) => p.setFrom(e.target.value)} aria-label="From" /><span className="text-fg-subtle">→</span><Input type="date" className="h-8 w-36" value={p.customTo} min={p.customFrom} onChange={(e) => p.setTo(e.target.value)} aria-label="To" /></>
            ) : (
              <div className="flex items-center gap-1 rounded-full border border-border bg-surface px-1 py-0.5">
                <Button variant="ghost" size="icon-xs" aria-label="Earlier" onClick={() => p.step(-1)}><ChevronLeft /></Button>
                <span className="min-w-[8.5rem] text-center text-[0.8125rem] font-semibold tabular">{p.label}</span>
                <Button variant="ghost" size="icon-xs" aria-label="Later" disabled={p.future} onClick={() => p.step(1)}><ChevronRight /></Button>
              </div>
            )}
          </div>
        </div>
        <div className="space-y-3 border-t border-border px-4 py-3 sm:px-5">
          <nav aria-label="Platforms" className="hide-scrollbar -mx-1 flex gap-1.5 overflow-x-auto px-1 py-0.5 sm:flex-wrap sm:overflow-visible">
            <Chip on={!only} onClick={() => setOnly(null)}>All platforms</Chip>
            {all.filter((x) => x.active).map((x) => <Chip key={x.id} on={only === x.id} color={platformColor(all, x.key)} onClick={() => setOnly(only === x.id ? null : x.id)}>{x.name}</Chip>)}
          </nav>
          <div className="flex flex-wrap items-center gap-2">
            {manage && <><Button size="sm" onClick={() => setDlg("spend")} disabled={!all.length}><Plus /> Add spend</Button><Button size="sm" variant="secondary" onClick={() => setDlg("import")} disabled={!all.length}><FileUp /> Import report</Button><Button size="sm" variant="secondary" onClick={() => setDlg("budget")} disabled={!all.length}><Wallet /> Set budget</Button></>}
            <Button size="sm" variant="ghost" asChild><Link href="/app/reports/marketing"><Settings2 /> {manage ? "Manage data" : "See entries"}</Link></Button>
            {can("data.export") && <Button size="sm" variant="ghost" onClick={download} disabled={!d}><Download /> CSV</Button>}
          </div>
        </div>
        {d && t && (
          <div className="flex items-start gap-2.5 border-t border-border px-4 py-3 sm:px-5">
            <Sparkles className="mt-0.5 size-4 shrink-0" style={{ color: "var(--series-3)" }} />
            <p className="text-[0.90625rem] leading-snug"><span className="font-semibold">In short: </span>{insight(d, cur)}</p>
          </div>
        )}
      </section>

      {q.isError ? <ErrorState kind="unavailable" onRetry={() => q.refetch()} />
        : !d || !t ? <div className="space-y-4"><div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">{[0, 1, 2, 3, 4, 5, 6, 7].map((i) => <Skeleton key={i} className="h-28" />)}</div><Skeleton className="h-72" /></div>
        : (
          <div className={cn("space-y-4 transition-opacity", q.isFetching && "opacity-70")}>
            {nothing && manage && (
              <Card className="border-dashed p-4 sm:p-5">
                <p className="font-semibold">Add what you spend to see your returns</p>
                <p className="mt-1 text-sm text-fg-muted">Leads, site visits and sales below come from your CRM already. Money spent, budgets, impressions and clicks show as “Not added” until you give them, so nothing here is guessed.</p>
                <div className="mt-3 flex flex-wrap gap-2"><Button size="sm" onClick={() => setDlg("spend")}><Plus /> Type in spend</Button><Button size="sm" variant="secondary" onClick={() => setDlg("import")}><FileUp /> Import a Meta, Google or portal report</Button><Button size="sm" variant="secondary" asChild><Link href="/app/reports/marketing?tab=connections"><Zap /> Connect Meta Ads</Link></Button></div>
              </Card>
            )}

            <div className="grid grid-cols-2 gap-2.5 sm:gap-3 lg:grid-cols-4">
              <Stat i={0} icon={Wallet} tone={1} label="Budget" value={money(t.budget)} empty={<NotAdded onClick={manage ? () => setDlg("budget") : undefined}>{manage ? "Set a budget" : "Not added"}</NotAdded>}
                sub={t.budget != null ? `For ${t.with.budget} platform${t.with.budget === 1 ? "" : "s"}` : "No budget for these dates"} trend={<Trend cur={t.budget} prev={d.previous.budget} money cur$={cur} better="none" />} />
              <Stat i={1} icon={IndianRupee} tone={8} label="Money spent" value={money(t.spend)} empty={<NotAdded onClick={manage ? () => setDlg("spend") : undefined}>{manage ? "Add spend" : "Not added"}</NotAdded>}
                sub={t.spend != null ? `On ${t.paid_platforms} of ${t.platforms} platforms` : "No spend added for these dates"} trend={<Trend cur={t.spend} prev={d.previous.spend} money cur$={cur} better="none" />} />
              <Stat i={2} icon={Target} tone={4} label="Budget left" value={money(t.remaining)} empty={<NotAdded>{t.budget == null ? "No budget" : "Spend not added"}</NotAdded>}
                sub={t.used_pct != null ? <span className="block"><span className="mb-1 block h-1.5 overflow-hidden rounded-full bg-bg-subtle"><span className="block h-full rounded-full" style={{ width: `${Math.min(t.used_pct, 100)}%`, background: t.used_pct > 100 ? "var(--danger)" : "var(--series-4)" }} /></span>{t.used_pct}% used{t.used_pct > 100 ? ": over budget" : ""}</span> : undefined} />
              <Stat i={3} icon={UserPlus} tone={2} label="Leads from marketing" value={formatNumber(t.leads)} sub={`${formatNumber(t.qualified)} interested, ${formatNumber(t.site_visits)} visited a site`} trend={<Trend cur={t.leads} prev={d.previous.leads} />} />
              <Stat i={4} icon={Target} tone={5} label="Cost per lead" value={money(t.cost_per_lead)} empty={<NotAdded>{t.spend == null ? "Needs spend" : "No leads yet"}</NotAdded>}
                sub={t.cost_per_lead != null ? `From ${formatNumber(t.paid_leads)} leads on platforms with spend` : undefined} trend={<Trend cur={t.cost_per_lead} prev={d.previous.cost_per_lead} money cur$={cur} better="down" />} />
              <Stat i={5} icon={Handshake} tone={3} label="Sales" value={formatNumber(t.sales)} sub={`${formatNumber(t.bookings)} booked (token paid or sold)`} trend={<Trend cur={t.sales} prev={d.previous.sales} />} />
              <Stat i={6} icon={IndianRupee} tone={6} label={d.settings.revenue_basis === "commission" ? "Commission earned" : "Revenue"} value={money(t.revenue)}
                sub={d.settings.revenue_basis === "commission" ? `${d.settings.commission_pct}% of the deal value of sales` : "Value of the deals these leads closed"} trend={<Trend cur={t.revenue} prev={d.previous.revenue} money cur$={cur} />} />
              <Stat i={7} icon={Zap} tone={7} label="Return on spend" value={t.return_per_rupee != null ? `${formatMoneyCompact(t.return_per_rupee, cur, { exact: t.return_per_rupee < 100 })}` : null}
                empty={<NotAdded>{t.spend == null ? "Needs spend" : "Not added"}</NotAdded>} sub={t.return_per_rupee != null ? `back for every ${formatMoney(1, cur)} spent${t.roi_pct != null ? ` (ROI ${t.roi_pct > 0 ? "+" : ""}${formatNumber(t.roi_pct)}%)` : ""}` : undefined}
                trend={<Trend cur={t.return_per_rupee} prev={d.previous.return_per_rupee} />} />
            </div>

            <div className="grid gap-4 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
              <Card>
                <CardHeader title="From ad to sale" description="Leads from these dates and what they have become so far. Sales can take months, so recent dates keep growing." />
                <CardBody><Funnel steps={d.funnel} total={t.platforms} /></CardBody>
              </Card>
              <Card>
                <CardHeader title={`Money spent, ${d.bucket === "month" ? "month" : d.bucket === "week" ? "week" : "day"} by ${d.bucket === "month" ? "month" : d.bucket === "week" ? "week" : "day"}`} description={`${dayLabel(d.range.from)} → ${dayLabel(d.range.to)}. A package bought for a month is spread over its days.`} />
                <CardBody>
                  {!d.series.length ? <EmptyState compact icon={<CalendarRange />} title="No spend added for these dates" description="Add or import spend to see where your money went over time." action={manage ? <Button size="sm" onClick={() => setDlg("spend")}><Plus /> Add spend</Button> : undefined} />
                    : <BarsChart data={d.spend_series} xKey="period" stacked height={280} series={d.series.map((s) => ({ ...s, color: platformColor(all, s.key) }))} format={(v) => formatMoneyCompact(v, cur)} xFormat={(v) => periodLabel(v, d.bucket)} />}
                </CardBody>
              </Card>
            </div>

            <Card>
              <CardHeader title="Platform by platform" description="Compare what each one cost and what it brought. Blank cells were not added."
                actions={<Segmented size="sm" value={view} onChange={setView} options={[{ value: "table", label: "Table", icon: <Table2 /> }, { value: "chart", label: "Chart", icon: <BarChart3 /> }]} />} />
              <CardBody>{view === "table" ? <PlatformTable rows={d.platforms} all={all} cur={cur} highlight={only} /> : <PlatformCharts rows={d.platforms} all={all} cur={cur} />}</CardBody>
            </Card>

            <div className="grid gap-4 lg:grid-cols-2">
              <Portals rows={d.platforms.filter((r) => r.kind === "portal")} all={all} cur={cur} />
              <Messages m={d.messages} />
            </div>

            {(d.other_sources.length > 0 || d.campaigns.length > 0) && (
              <div className="grid gap-4 lg:grid-cols-2">
                {d.other_sources.length > 0 && (
                  <Card>
                    <CardHeader title="Leads you didn't pay for" description="Sources that aren't a platform: walk-ins, referrals, calls and more." />
                    <CardBody>
                      <ul className="divide-y divide-border text-sm">{d.other_sources.slice(0, 8).map((o) => (
                        <li key={o.source ?? "none"} className="flex items-center justify-between gap-3 py-2"><span className="text-fg-muted">{o.source ? sourceLabel(o.source) : "No source"}</span>
                          <span className="tabular text-right"><span className="font-semibold">{formatNumber(o.leads)}</span> leads · {formatNumber(o.sales)} sold{o.revenue ? ` · ${formatMoneyCompact(o.revenue, cur)}` : ""}</span></li>))}</ul>
                    </CardBody>
                  </Card>
                )}
                {d.campaigns.length > 0 && (
                  <Card>
                    <CardHeader title="Campaigns" description="As each platform reported them. Leads here are the platform's own count." />
                    <CardBody>
                      <div className="max-h-80 overflow-auto rounded-lg border border-border"><table className="w-full text-[0.8125rem]">
                        <thead className="sticky top-0 bg-surface-solid text-left text-xs text-fg-subtle"><tr><th className="px-2.5 py-2 font-medium">Campaign</th><th className="px-2.5 py-2 text-right font-medium">Spent</th><th className="px-2.5 py-2 text-right font-medium">Clicks</th><th className="px-2.5 py-2 text-right font-medium">Leads</th><th className="px-2.5 py-2 text-right font-medium">Per lead</th></tr></thead>
                        <tbody>{d.campaigns.map((c, i) => (
                          <tr key={i} className="border-t border-border"><td className="px-2.5 py-1.5"><span className="mr-1.5 inline-block size-2 rounded-full" style={{ background: platformColor(all, c.platform_key) }} />{c.campaign}<span className="block text-xs text-fg-subtle">{c.platform}</span></td>
                            <td className="tabular px-2.5 py-1.5 text-right">{c.spend == null ? "—" : formatMoneyCompact(c.spend, cur)}</td><td className="tabular px-2.5 py-1.5 text-right">{num(c.clicks)}</td>
                            <td className="tabular px-2.5 py-1.5 text-right">{num(c.platform_leads)}</td><td className="tabular px-2.5 py-1.5 text-right">{c.cost_per_platform_lead == null ? "—" : formatMoneyCompact(c.cost_per_platform_lead, cur)}</td></tr>))}</tbody>
                      </table></div>
                    </CardBody>
                  </Card>
                )}
              </div>
            )}
          </div>
        )}
      {all.length > 0 && <>
        <SpendDialog open={dlg === "spend"} onOpenChange={(o) => setDlg(o ? "spend" : null)} platforms={all} currency={cur} initial={only ? { platform_id: only } : null} />
        <ImportDialog open={dlg === "import"} onOpenChange={(o) => setDlg(o ? "import" : null)} platforms={all} currency={cur} />
        <BudgetDialog open={dlg === "budget"} onOpenChange={(o) => setDlg(o ? "budget" : null)} platforms={all} />
      </>}
    </div>
  );
}

function Chip({ on, color, onClick, children }: { on: boolean; color?: string; onClick: () => void; children: React.ReactNode }) {
  return (
    <button type="button" aria-pressed={on} onClick={onClick} className={cn("inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border px-3 py-1 text-[0.8125rem] font-medium transition-colors", on ? "border-transparent text-fg shadow-sm" : "border-border bg-surface text-fg-muted hover:text-fg")}
      style={on ? { background: tint(color ?? "var(--series-3)", 16), boxShadow: `inset 0 0 0 1.5px ${color ?? "var(--series-3)"}` } : undefined}>
      {color && <span className="size-2 rounded-full" style={{ background: color }} />}{children}
    </button>
  );
}

const periodLabel = (v: string, bucket: string) => {
  const d = new Date(`${v}T00:00:00`);
  return bucket === "month" ? d.toLocaleDateString("en-IN", { month: "short", year: "2-digit" }) : d.toLocaleDateString("en-IN", { day: "numeric", month: "short" });
};

const STEP_ICON: Record<string, LucideIcon> = { impressions: Eye, clicks: MousePointerClick, messages: MessageCircle, leads: UserPlus, qualified: Target, site_visits: Building2, bookings: Wallet, sales: Handshake };
const STEP_HINT: Record<string, string> = { impressions: "Import an ad report or connect Meta Ads", clicks: "Import an ad report or connect Meta Ads", messages: "From click-to-WhatsApp ads, when added" };

/** The journey, top to bottom. A step nobody gave figures for says so instead of showing zero. Bars use a log scale so a
 *  handful of sales stays visible next to lakhs of impressions; the number and the step-to-step rate carry the meaning. */
function Funnel({ steps, total }: { steps: Overview["funnel"]; total: number }) {
  const known = steps.filter((s) => s.value != null && s.value > 0);
  const max = Math.max(...known.map((s) => s.value as number), 1);
  const width = (v: number) => (v <= 0 ? 0 : Math.max(6, (Math.log10(v + 1) / Math.log10(max + 1)) * 100));
  let prev: number | null = null;
  return (
    <ol className="space-y-2.5">
      {steps.map((s, i) => {
        const Icon = STEP_ICON[s.key] ?? Target; const v = s.value;
        const rate = v != null && prev ? Math.round((v / prev) * 1000) / 10 : null;
        if (v != null && v > 0) prev = v;
        return (
          <li key={s.key}>
            <div className="mb-1 flex items-center justify-between gap-2 text-[0.8125rem]">
              <span className="flex items-center gap-1.5 font-medium"><Icon className="size-3.5 text-fg-subtle" />{s.label}</span>
              {v == null ? <span className="text-fg-subtle" title={STEP_HINT[s.key]}>Not added</span>
                : <span className="tabular"><span className="font-semibold">{formatNumber(v)}</span>{rate != null && <span className="ml-2 text-xs text-fg-subtle">{rate}%</span>}
                  {s.platforms_with_data != null && s.platforms_with_data < total && <span className="ml-2 text-xs text-fg-subtle" title="Only some platforms gave this figure">{s.platforms_with_data} of {total}<span className="hidden sm:inline"> platforms</span></span>}</span>}
            </div>
            <div className={cn("h-2.5 overflow-hidden rounded-full", v == null ? "border border-dashed border-border-strong" : "bg-bg-subtle")}>
              {v != null && <motion.div className="h-full rounded-full" style={{ background: `var(--seq-${Math.max(1, 5 - Math.floor(i / 2))})` }} initial={{ width: 0 }} animate={{ width: `${width(v)}%` }} transition={{ duration: 0.6, delay: i * 0.05 }} />}
            </div>
          </li>
        );
      })}
    </ol>
  );
}

function PlatformTable({ rows, all, cur, highlight }: { rows: Row[]; all: { key: string }[]; cur: string; highlight: string | null }) {
  const m = (v: number | null) => (v == null ? <span className="text-fg-subtle">—</span> : formatMoneyCompact(v, cur));
  const cols: [string, string][] = [["budget", "Budget"], ["spend", "Spent"], ["remaining", "Left"], ["impressions", "Impressions"], ["clicks", "Clicks"], ["leads", "Leads"], ["cost_per_lead", "Per lead"],
    ["site_visits", "Visits"], ["bookings", "Booked"], ["sales", "Sold"], ["revenue", "Revenue"], ["return_per_rupee", "Return"]];
  const MONEY = new Set(["budget", "spend", "remaining", "cost_per_lead", "revenue"]);
  return (
    <div className="overflow-x-auto rounded-lg border border-border">
      <table className="w-full min-w-[920px] text-[0.8125rem]">
        <thead className="bg-surface-solid text-left text-xs text-fg-subtle"><tr><th className="sticky left-0 bg-surface-solid px-3 py-2 font-medium">Platform</th>{cols.map(([k, l]) => <th key={k} className="px-2.5 py-2 text-right font-medium">{l}</th>)}</tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id} className={cn("border-t border-border", highlight === r.id && "bg-primary-soft/40")}>
              <td className="sticky left-0 bg-surface px-3 py-2"><span className="flex items-center gap-2 font-medium"><span className="size-2.5 shrink-0 rounded-full" style={{ background: platformColor(all, r.key) }} />{r.name}</span><span className="mt-0.5 block"><FeedBadge r={r} /></span></td>
              {cols.map(([k]) => {
                const v = r[k as keyof Row] as number | null;
                return <td key={k} className={cn("tabular whitespace-nowrap px-2.5 py-2 text-right", k === "remaining" && v != null && v < 0 && "font-semibold text-danger")}>{k === "return_per_rupee" ? (v == null ? <span className="text-fg-subtle">—</span> : <span className={cn("font-semibold", v >= 1 ? "text-success" : "text-danger")}>{formatMoneyCompact(v, cur, { exact: v < 100 })}</span>) : MONEY.has(k) ? m(v) : v == null ? <span className="text-fg-subtle">—</span> : formatNumber(v)}</td>;
              })}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="border-t border-border px-3 py-2 text-xs text-fg-subtle">Return = revenue for every {formatMoney(1, cur)} spent. Green: it paid for itself. “—” = not added.</p>
    </div>
  );
}

/** Two charts on the same platforms in the same colours, not one chart with two scales: spend is usually far smaller than revenue. */
function PlatformCharts({ rows, all, cur }: { rows: Row[]; all: { key: string }[]; cur: string }) {
  const spent = rows.filter((r) => r.spend != null); const earned = rows.filter((r) => r.revenue > 0); const leads = rows.filter((r) => r.leads > 0);
  const chart = (data: Row[], key: "spend" | "revenue" | "leads", title: string, fmt: (v: number) => string) => (
    <div className="min-w-0">
      <p className="mb-2 text-sm font-semibold">{title}</p>
      {!data.length ? <p className="py-6 text-sm text-fg-subtle">{key === "spend" ? "No spend added for these dates." : key === "leads" ? "No leads from platforms yet." : "No sales from platforms yet."}</p>
        : <BarsChart data={data.map((r) => ({ name: r.name, [key]: r[key] ?? 0 }))} xKey="name" horizontal height={Math.max(120, data.length * 44)} series={[{ key, label: title }]} colorByPoint={data.map((r) => platformColor(all, r.key))} format={fmt} />}
    </div>
  );
  return (
    <div className="grid gap-6 md:grid-cols-3">
      {chart(spent, "spend", "Money spent", (v) => formatMoneyCompact(v, cur))}
      {chart(leads, "leads", "Leads", (v) => formatNumber(v))}
      {chart(earned, "revenue", "Revenue", (v) => formatMoneyCompact(v, cur))}
    </div>
  );
}

function Portals({ rows, all, cur }: { rows: Row[]; all: { key: string }[]; cur: string }) {
  return (
    <Card>
      <CardHeader title="Property portals" description="99acres, MagicBricks, Housing.com and any portal you add: spend against leads and sales." />
      <CardBody>
        {!rows.length ? <p className="text-sm text-fg-subtle">No portals in your platform list. Add one under Manage data.</p> : (
          <ul className="space-y-3">
            {rows.map((r) => (
              <li key={r.id} className="rounded-xl border border-border p-3">
                <div className="flex items-center justify-between gap-3"><span className="flex items-center gap-2 text-sm font-semibold"><span className="size-2.5 rounded-full" style={{ background: platformColor(all, r.key) }} />{r.name}</span><FeedBadge r={r} /></div>
                <dl className="mt-2.5 grid grid-cols-3 gap-2 text-xs sm:grid-cols-6">
                  <Metric label="Spent" value={r.spend == null ? null : formatMoneyCompact(r.spend, cur)} />
                  <Metric label="Leads" value={formatNumber(r.leads)} hint={r.platform_leads != null ? `${formatNumber(r.platform_leads)} reported` : undefined} />
                  <Metric label="Per lead" value={r.cost_per_lead == null ? null : formatMoneyCompact(r.cost_per_lead, cur)} />
                  <Metric label="Visits" value={formatNumber(r.site_visits)} />
                  <Metric label="Sold" value={formatNumber(r.sales)} />
                  <Metric label="Revenue" value={formatMoneyCompact(r.revenue, cur)} />
                </dl>
              </li>
            ))}
          </ul>
        )}
      </CardBody>
    </Card>
  );
}

const Metric = ({ label, value, hint }: { label: string; value: string | null; hint?: string }) => (
  <div className="min-w-0"><dt className="text-fg-subtle">{label}</dt><dd className={cn("tabular mt-0.5 truncate text-sm font-semibold", value == null && "font-medium text-fg-subtle")} title={hint}>{value ?? "Not added"}</dd>{hint && <dd className="truncate text-[0.6875rem] text-fg-subtle">{hint}</dd>}</div>
);

function Messages({ m }: { m: Overview["messages"] }) {
  const steps: [string, number, string][] = [["Sent", m.sent, "var(--series-1)"], ["Delivered", m.delivered, "var(--series-2)"], ["Read", m.read, "var(--series-4)"], ["Replied", m.replied, "var(--series-3)"]];
  const max = Math.max(m.sent, 1);
  return (
    <Card>
      <CardHeader title="WhatsApp messages" description="Campaign messages that went out in these dates." actions={<Button size="sm" variant="ghost" asChild><Link href="/app/campaigns">Campaigns</Link></Button>} />
      <CardBody>
        {!m.connected && !m.attempted ? <EmptyState compact icon={<MessageCircle />} title="WhatsApp not connected" description="Connect WhatsApp Business in Integrations to send campaigns and see sent, delivered, failed and replies here." action={<Button size="sm" variant="secondary" asChild><Link href="/app/integrations">Integrations</Link></Button>} />
          : !m.attempted ? <EmptyState compact icon={<MessageCircle />} title="No campaign messages in these dates" description="Messages you send from Campaigns show here: sent, delivered, read, replies, failed and blocked." />
            : (
              <div className="space-y-3">
                <ul className="space-y-2">{steps.map(([l, v, c]) => (
                  <li key={l}><div className="mb-1 flex justify-between text-[0.8125rem]"><span className="font-medium">{l}</span><span className="tabular"><span className="font-semibold">{formatNumber(v)}</span>{l !== "Sent" && m.sent ? <span className="ml-2 text-xs text-fg-subtle">{Math.round((v / m.sent) * 100)}%</span> : null}</span></div>
                    <div className="h-2 overflow-hidden rounded-full bg-bg-subtle"><div className="h-full rounded-full" style={{ width: `${Math.max((v / max) * 100, v ? 2 : 0)}%`, background: c }} /></div></li>))}</ul>
                <div className="grid grid-cols-3 gap-2 text-center">
                  <div className="rounded-lg bg-danger-soft p-2"><p className="tabular text-lg font-semibold text-danger">{formatNumber(m.failed)}</p><p className="text-xs text-fg-muted">Failed</p></div>
                  <div className="rounded-lg bg-bg-subtle p-2"><p className="tabular text-lg font-semibold">{formatNumber(m.blocked)}</p><p className="text-xs text-fg-muted">Blocked / stopped</p></div>
                  <div className="rounded-lg bg-bg-subtle p-2"><p className="tabular text-lg font-semibold">{formatNumber(m.held_back)}</p><p className="text-xs text-fg-muted">Held back by WhatsApp</p></div>
                </div>
                {m.campaigns.length > 0 && <ul className="divide-y divide-border text-[0.8125rem]">{m.campaigns.map((c) => <li key={c.id} className="flex justify-between gap-3 py-1.5"><Link href={`/app/campaigns/${c.id}`} className="truncate hover:underline">{c.name}</Link><span className="tabular shrink-0 text-fg-muted">{formatNumber(c.sent)} sent · {formatNumber(c.replied)} replied</span></li>)}</ul>}
              </div>
            )}
      </CardBody>
    </Card>
  );
}

/** One plain sentence, so nobody has to read a chart to get the point. */
function insight(d: Overview, cur: string): string {
  const t = d.totals; const m = (v: number) => formatMoneyCompact(v, cur);
  const s = (n: number, w: string) => `${formatNumber(n)} ${w}${n === 1 ? "" : "s"}`;
  if (t.spend == null) {
    const top = [...d.platforms].sort((a, b) => b.leads - a.leads)[0];
    return t.leads ? `${s(t.leads, "lead")} came from your platforms${top?.leads ? `, most from ${top.name} (${formatNumber(top.leads)})` : ""}. Add what you spent to see the cost per lead and your return.` : "No leads from your platforms in these dates yet, and no spend added.";
  }
  const paid = d.platforms.filter((r) => r.spend);
  const best = [...paid].filter((r) => r.return_per_rupee != null && r.sales > 0).sort((a, b) => (b.return_per_rupee ?? 0) - (a.return_per_rupee ?? 0))[0];
  const cheap = [...paid].filter((r) => r.cost_per_lead != null).sort((a, b) => (a.cost_per_lead ?? 0) - (b.cost_per_lead ?? 0))[0];
  let out = `You spent ${m(t.spend)} on ${s(t.paid_platforms, "platform")} and got ${s(t.paid_leads, "lead")}${t.cost_per_lead != null ? ` (${m(t.cost_per_lead)} each)` : ""}.`;
  out += t.paid_revenue ? ` They have brought ${m(t.paid_revenue)} in sales so far: ${formatMoneyCompact(t.return_per_rupee ?? 0, cur, { exact: true })} back for every ${formatMoney(1, cur)}.` : " No sales from them yet.";
  if (best) out += ` ${best.name} gives the best return.`;
  else if (cheap && paid.length > 1) out += ` ${cheap.name} brings the cheapest leads.`;
  if (t.used_pct != null && t.used_pct > 100) out += " You are over budget.";
  return out;
}
