"use client";
import { useQuery } from "@tanstack/react-query";
import { Eye, EyeOff, SlidersHorizontal } from "lucide-react";
import * as React from "react";
import { Avatar, AreaTrend, BarsChart, Button, Card, CardBody, CardHeader, FunnelBars, FunnelDiagram, LineTrend, Popover, PopoverContent, PopoverTrigger, Segmented, Select, Switch, cn, formatMoneyCompact, formatNumber, formatPercent } from "@crm/ui";
import { ActivityFeed, GettingStarted, Metric, NextBestActions, TodaysFocus, type Focus } from "@/components/dashboard/widgets";
import { SalesFunnelCard } from "@/components/dashboard/sales-funnel";
import { InventorySnapshot } from "@/components/dashboard/inventory";
import { DoThisNext } from "@/components/leads/next-action";
import { FirstCallReport } from "@/components/leads/first-call";
import { MyDayCard } from "@/components/ai/my-day";
import { MyMonthButton } from "@/components/motivation/my-month";
import { PageContainer, PageHeader, Stagger, StaggerItem } from "@/components/shell/page";
import { useUI } from "@/components/shell/ui-context";
import { useAiFeature } from "@/lib/ai";
import { api } from "@/lib/api";
import { useAccess, useInvalidate, useMembers, keys } from "@/lib/queries";
import type { Activity } from "@/lib/types";
import { Banknote, Gauge, Handshake, Target, TrendingUp, UserPlus, XCircle, ListChecks } from "lucide-react";

type Dash = {
  range: { from: string; to: string; bucket: string };
  metrics: Record<"revenue" | "pipeline_value" | "deals_won" | "deals_lost" | "conversion_rate" | "new_leads" | "active_deals" | "tasks_due_today", { value: number; delta?: number | null; weighted?: number }>;
  revenue_series: { period: string; revenue: number; deals: number }[];
  pipeline_by_stage: { stage: string; color: string; deals: number; value: number; weighted: number }[];
  lead_funnel: { key: string; label: string; count: number }[]; sales_funnel: { stage: string; count: number }[];
  deal_velocity: { period: string; avg_days: number; deals: number }[]; forecast: { period: string; best_case: number; weighted: number; commit: number; deals: number }[];
  activity_feed: Activity[]; focus: Focus;
};
const WIDGETS = [["next", "Do this next"], ["first_call", "First-call speed"], ["focus", "Today's Focus"], ["inventory", "Your inventory"], ["metrics", "Key metrics"], ["funnel", "Sales funnel"], ["revenue", "Sales over time"], ["pipeline", "Deals in progress"], ["lead_funnel", "Lead conversion"], ["sales_funnel", "Deal funnel"], ["velocity", "Deal velocity"], ["forecast", "Sales forecast"], ["activity", "Recent activity"], ["nba", "Next best actions"]] as const;
/** Starter mode: widgets that belong to an add-on pack. */
const WIDGET_FEATURE: Record<string, string> = { first_call: "reminders", funnel: "advanced_reports", revenue: "advanced_reports", pipeline: "advanced_reports", lead_funnel: "advanced_reports", sales_funnel: "advanced_reports", velocity: "advanced_reports", forecast: "advanced_reports", activity: "advanced_reports", nba: "ai_assistant" };
const LATE = ["next", "first_call", "funnel"]; // widgets added after people had saved theirs
const fmtDay = (iso: string) => new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
const fmtMonth = (iso: string) => new Date(iso).toLocaleDateString("en-IN", { month: "short", year: "2-digit" });

export default function Home() {
  const { me, can, has } = useAccess();
  const ui = useUI(); const inv = useInvalidate(); const dayOn = useAiFeature("briefing");
  const [days, setDays] = React.useState("30");
  // Whose numbers Home shows. Only the owner can pick: "team" (everyone), "mine", or a team member's user id. Everyone else is always "mine"
  // (the server refuses anything else), so they get no switch at all.
  const isOwner = me?.role?.key === "owner";
  const [pick, setPick] = React.useState("team");
  const members = useMembers();
  const people = (members.data ?? []).filter((m) => m.status === "active" && m.user_id !== me?.user.id);
  const person = isOwner ? people.find((m) => m.user_id === pick) : undefined;
  const scope: "team" | "mine" | "member" = !isOwner ? "mine" : person ? "member" : pick === "mine" ? "mine" : "team";
  const memberId = person?.user_id;
  const saved = me?.user.preferences.dashboard_widgets;
  // "Do this next", "First-call speed" and "Sales funnel" came after people had saved their widgets, so they are on unless hidden ("hide:next") rather than off unless listed.
  const enabled = new Set([...(saved ?? WIDGETS.map(([k]) => k)).filter((k) => !LATE.includes(k) && !k.startsWith("hide:")), ...LATE.filter((k) => !saved?.includes(`hide:${k}`))]);
  const canReports = can("reports.read");
  const q = useQuery({ queryKey: ["dashboard", days, scope, memberId], enabled: canReports && (!isOwner || !!members.data), queryFn: () => api.get<Dash>("/api/v1/dashboard", { days, scope, member_id: memberId }), refetchInterval: 120_000 });
  const nba = useQuery({ queryKey: ["nba"], enabled: has("ai_insights") && can("ai.use"), queryFn: () => api.get<{ kind: string; title: string; reason: string; url: string; cta: string }[]>("/api/v1/ai/next-best-actions") });
  const counts = useQuery({ queryKey: ["onboard-counts"], enabled: canReports, queryFn: async () => ({ projects: can("projects.read") ? (await api.page("/api/v1/projects", { per_page: 1 })).meta.total : 1, leads: (await api.page("/api/v1/leads", { per_page: 1 })).meta.total, deals: (await api.page("/api/v1/deals", { per_page: 1 })).meta.total, won: (await api.page("/api/v1/deals", { per_page: 1, status: "won" })).meta.total, converted: (await api.page("/api/v1/leads", { per_page: 1, status: "converted" })).meta.total, team: (await api.get<unknown[]>("/api/v1/team/members")).length }), staleTime: 60_000 });
  const toggle = async (k: string) => { const next = new Set(enabled); next.has(k) ? next.delete(k) : next.add(k); const hidden = LATE.filter((w) => !next.has(w)).map((w) => `hide:${w}`); LATE.forEach((w) => next.delete(w)); await api.patch("/api/v1/me/preferences", { dashboard_widgets: [...next, ...hidden] }); inv(keys.me); };
  const d = q.data; const m = d?.metrics; const cur = me?.workspace?.currency ?? "INR";
  const hour = new Date().getHours();
  const first = me?.user.name.split(" ")[0];
  const loading = q.isLoading;
  const failed = !d && q.isError; // a failed dashboard request shows a note, never a crashed page
  const wait = (h: number) => failed ? <p className="text-center text-sm text-fg-muted" style={{ paddingBlock: h / 2 - 10 }}>Couldn't load this right now</p> : <div className="skeleton" style={{ height: h }} />;
  const widgetOn = (k: string) => !WIDGET_FEATURE[k] || has(WIDGET_FEATURE[k]);
  const show = (k: string) => enabled.has(k) && widgetOn(k);
  const reports = has("advanced_reports"); // Starter mode: 4 plain numbers, the money ones and charts come with Reports
  const nextOn = show("next") && can("leads.read"); const focusOn = show("focus") && !failed;
  const acts = nextOn || focusOn; const stock = show("inventory") && can("projects.read");
  const steps = counts.data ? [
    { done: counts.data.projects > 0, title: "Add your first project", description: "Draw the building and see every flat.", href: "/app/projects?new=1", cta: "Add a project" },
    { done: counts.data.leads > 0, title: "Add an enquiry", description: "Who is looking, for what, and the budget.", href: "/app/leads", cta: "Add a lead" },
    
    { done: counts.data.deals > 0, title: "Start a deal", description: "Link a client to the flat they want.", href: "/app/pipeline/deals", cta: "Open deals board" },
    { done: counts.data.won > 0, title: "Close a sale", description: "Drag it to Closed — the flat turns sold on the building.", href: "/app/pipeline/deals", cta: "Go to deals board" },
    { done: counts.data.team > 1, title: "Invite your team", description: "Share one live view of inventory.", href: "/app/settings/team", cta: "Invite people" },
  ] : [];

  if (!canReports) return <PageContainer><PageHeader title={`Good ${hour < 12 ? "morning" : hour < 18 ? "afternoon" : "evening"}, ${first}`} actions={has("motivation") ? <MyMonthButton /> : undefined} /><div className="space-y-5">{can("leads.read") && <DoThisNext />}{dayOn && <div className="max-w-2xl"><MyDayCard /></div>}</div></PageContainer>;
  return (
    <PageContainer>
      <PageHeader title={<>Good {hour < 12 ? "morning" : hour < 18 ? "afternoon" : "evening"}, {first} 👋</>}
        actions={<>
          {isOwner && <div className="w-44" data-tour="home-view"><Select size="sm" ariaLabel="Whose numbers to show" value={person ? person.user_id : pick === "mine" ? "mine" : "team"} onValueChange={setPick}
            options={[{ value: "team", label: "All team" }, { value: "mine", label: "Me" }, ...people.map((m) => ({ value: m.user_id, label: <span className="flex items-center gap-2"><Avatar name={m.name} size={18} />{m.name}</span> }))]} /></div>}
          <Segmented size="sm" value={days} onChange={setDays} options={[{ value: "7", label: "7d" }, { value: "30", label: "30d" }, { value: "90", label: "90d" }]} />
          {has("motivation") && <MyMonthButton />}
          <Popover><PopoverTrigger asChild><Button variant="secondary" size="sm"><SlidersHorizontal /> Customize</Button></PopoverTrigger>
            <PopoverContent align="end" className="w-64"><p className="mb-3 text-sm font-semibold">Dashboard widgets</p><ul className="space-y-2.5">{WIDGETS.filter(([k]) => widgetOn(k)).map(([k, l]) => <li key={k} className="flex items-center justify-between text-sm"><span className="flex items-center gap-2 text-fg-muted">{enabled.has(k) ? <Eye className="size-4" /> : <EyeOff className="size-4" />}{l}</span><Switch checked={enabled.has(k)} onCheckedChange={() => toggle(k)} aria-label={`Show ${l}`} /></li>)}</ul></PopoverContent></Popover>
        </>} />
      {/* Layout, top to bottom: the key numbers in one strip (eight across when there is room for them at the chosen text size, else 4 + 4), the sales funnel, then what to act on today (Do this next + Today's Focus) beside
          the inventory, then the charts in a three-column grid. Every row is a grid with equal-height cards, so nothing
          leaves a wide empty band; each widget still follows Customize. */}
      <Stagger className="space-y-4">
        {failed && <StaggerItem><Card><CardBody className="flex flex-wrap items-center justify-between gap-3"><p className="text-sm">The dashboard numbers couldn't load. The rest of Home still works.</p><Button variant="secondary" size="sm" onClick={() => q.refetch()} loading={q.isFetching}>Try again</Button></CardBody></Card></StaggerItem>}
        {steps.length > 0 && <StaggerItem><GettingStarted steps={steps} /></StaggerItem>}
        {show("metrics") && (
          <StaggerItem className="@container"><div className={cn("grid grid-cols-2 gap-3 @xl:grid-cols-4", reports && "@[84rem]:grid-cols-8")} data-dash="metrics">
            {reports && <><Metric icon={Banknote} label="Sales value" loading={loading} value={failed ? "—" : formatMoneyCompact(m?.revenue.value, cur)} delta={m?.revenue.delta} sub={`last ${days} days`} />
            <Metric icon={TrendingUp} label="Deals in progress" loading={loading} value={failed ? "—" : formatMoneyCompact(m?.pipeline_value.value, cur)} sub={`${formatMoneyCompact(m?.pipeline_value.weighted, cur)} weighted`} href="/app/pipeline/deals" /></>}
            <Metric icon={Handshake} label="Deals closed" loading={loading} value={failed ? "—" : formatNumber(m?.deals_won.value)} delta={m?.deals_won.delta} sub={`last ${days} days`} />
            {reports && <><Metric icon={XCircle} label="Deals lost" loading={loading} value={failed ? "—" : formatNumber(m?.deals_lost.value)} delta={m?.deals_lost.delta} invert sub={`last ${days} days`} />
            <Metric icon={Gauge} label="Closing rate" loading={loading} value={failed ? "—" : formatPercent(m?.conversion_rate.value)} delta={m?.conversion_rate.delta} deltaSuffix=" pts" sub="closed ÷ decided" /></>}
            <Metric icon={UserPlus} label="New enquiries" loading={loading} value={failed ? "—" : formatNumber(m?.new_leads.value)} delta={m?.new_leads.delta} sub={`last ${days} days`} href="/app/leads" />
            <Metric icon={Target} label="Open deals" loading={loading} value={failed ? "—" : formatNumber(m?.active_deals.value)} href="/app/deals" sub="open right now" />
            <Metric icon={ListChecks} label="To-dos today" loading={loading} value={failed ? "—" : formatNumber(m?.tasks_due_today.value)} href="/app/tasks" sub={scope === "mine" ? "assigned to you" : person ? `assigned to ${person.name.split(" ")[0]}` : "across the team"} />
          </div></StaggerItem>)}
        {show("funnel") && can("leads.read") && (!isOwner || !!members.data) && <StaggerItem><SalesFunnelCard scope={scope} memberId={memberId} /></StaggerItem>}
        {(acts || stock) && (
          <div className="grid grid-cols-1 gap-4 xl:grid-cols-12" data-dash="today">
            {acts && <div className={cn("flex min-w-0 flex-col gap-4", stock ? "xl:col-span-8" : "xl:col-span-12")}>
              {nextOn && <StaggerItem className="*:h-full flex-1"><DoThisNext scope={scope} memberId={memberId} /></StaggerItem>}
              {focusOn && <StaggerItem className="*:h-full flex-1"><TodaysFocus focus={d?.focus} loading={loading} name={scope === "team" ? undefined : person ? person.name.split(" ")[0] : first} /></StaggerItem>}
            </div>}
            {stock && <StaggerItem className={cn("min-w-0 *:h-full", acts ? "xl:col-span-4" : "xl:col-span-12")}><InventorySnapshot /></StaggerItem>}
          </div>)}
        <div className="grid grid-cols-1 gap-4 xl:grid-flow-row-dense xl:grid-cols-3" data-dash="charts">
          {dayOn && <StaggerItem><MyDayCard /></StaggerItem>}
          {show("first_call") && can("leads.read") && <StaggerItem className="xl:col-span-2"><FirstCallReport compact /></StaggerItem>}
          {show("revenue") && <StaggerItem className="xl:col-span-2"><Card className="h-full"><CardHeader title="Sales over time" description="Value of deals closed" /><CardBody>{!d ? wait(260) : <AreaTrend data={d.revenue_series} xKey="period" series={[{ key: "revenue", label: "Revenue" }]} format={(v) => formatMoneyCompact(v, cur)} xFormat={d.range.bucket === "month" ? fmtMonth : fmtDay} height={260} />}</CardBody></Card></StaggerItem>}
          {show("pipeline") && <StaggerItem><Card className="h-full"><CardHeader title="Deals in progress" description="Open deals by stage" /><CardBody>{!d ? wait(260) : d.pipeline_by_stage.every((s) => !s.deals) ? <p className="py-20 text-center text-sm text-fg-muted">No open deals yet</p> : <BarsChart horizontal data={d.pipeline_by_stage} xKey="stage" series={[{ key: "value", label: "Value" }, { key: "weighted", label: "Weighted" }]} format={(v) => formatMoneyCompact(v, cur)} height={260} />}</CardBody></Card></StaggerItem>}
          {show("lead_funnel") && <StaggerItem><Card className="h-full"><CardHeader title="Lead conversion" description="New leads and how far they got" /><CardBody>{!d ? wait(220) : !d.lead_funnel[0]?.count ? <p className="py-16 text-center text-sm text-fg-muted">No new leads in these dates</p> : <FunnelDiagram compact steps={d.lead_funnel.map((s) => ({ key: s.key, label: s.label, value: s.count }))} />}</CardBody></Card></StaggerItem>}
          {show("sales_funnel") && <StaggerItem><Card className="h-full"><CardHeader title="Deal funnel" description="Deals reaching each stage" /><CardBody>{!d ? wait(220) : <FunnelBars steps={d.sales_funnel.map((s) => ({ label: s.stage, value: s.count }))} />}</CardBody></Card></StaggerItem>}
          {show("velocity") && <StaggerItem><Card className="h-full"><CardHeader title="Deal velocity" description="Average days to close" /><CardBody>{!d ? wait(220) : d.deal_velocity.length < 2 ? <p className="py-16 text-center text-sm text-fg-muted">Close a few deals to see how fast you sell</p> : <LineTrend data={d.deal_velocity} xKey="period" series={[{ key: "avg_days", label: "Avg days" }]} format={(v) => `${v}d`} xFormat={fmtMonth} height={220} />}</CardBody></Card></StaggerItem>}
          {show("forecast") && <StaggerItem className="xl:col-span-2"><Card className="h-full"><CardHeader title="Sales forecast" description="Next 6 months, from expected close dates" /><CardBody>{!d ? wait(240) : <BarsChart data={d.forecast} xKey="period" series={[{ key: "commit", label: "Commit (≥70%)" }, { key: "weighted", label: "Weighted" }, { key: "best_case", label: "Best case" }]} format={(v) => formatMoneyCompact(v, cur)} xFormat={fmtMonth} height={240} />}</CardBody></Card></StaggerItem>}
          {/* Beside the forecast, the feed takes the chart's height and scrolls inside instead of stretching the row. */}
          {show("activity") && !failed && <StaggerItem className={cn(show("forecast") && "xl:relative xl:min-h-[22rem]")}><div className={cn("h-full", show("forecast") && "xl:absolute xl:inset-0")}><ActivityFeed items={d?.activity_feed} loading={loading} fill={show("forecast")} /></div></StaggerItem>}
          {show("nba") && has("ai_insights") && <StaggerItem className="xl:col-span-3"><NextBestActions items={nba.data} loading={nba.isLoading} wide /></StaggerItem>}
        </div>
      </Stagger>
    </PageContainer>
  );
}
