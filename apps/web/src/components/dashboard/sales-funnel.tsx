"use client";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ArrowRight, CalendarCheck, CheckCircle2, ChevronDown, ChevronRight, Filter, Handshake, BadgeCheck, Network, PhoneCall, PhoneOff, PhoneOutgoing, Users, XCircle } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { Button, Card, CardBody, Input, Segmented, cn, formatNumber, useLocalStorage } from "@crm/ui";
import { api } from "@/lib/api";
import { FUNNEL_LABELS, funnelDates, funnelLabel, share, type FunnelPipeline, type SalesFunnel } from "@/lib/sales-funnel";

const RANGES = [{ value: "today", label: "Today" }, { value: "7d", label: "7 days" }, { value: "30d", label: "30 days" }, { value: "custom", label: "Custom" }];
const COLOR = { potential: "var(--series-1)", hot: "var(--series-2)" };
const HINT = { potential: "Connected, lead score under 70", hot: "Lead score 70 or more, or tagged hot" };
const LAYOUTS = [{ value: "funnel", label: "Funnel", icon: <Filter /> }, { value: "flow", label: "Flow", icon: <Network /> }];
const STAGE_ICON: Record<string, React.ElementType> = { follow_up: PhoneOutgoing, site_visit: CalendarCheck, negotiation: Handshake, token_paid: BadgeCheck, closed: CheckCircle2 };
type Href = (key: string) => string;

/** All leads -> Connected / Not connected -> Potential / Hot -> the sales stages. Every number opens exactly the leads it counts. */
export function SalesFunnelCard({ scope, memberId }: { scope: "team" | "mine" | "member"; memberId?: string }) {
  const [range, setRange] = React.useState("30d");
  const [from, setFrom] = React.useState(""); const [to, setTo] = React.useState("");
  const [layout, setLayout] = useLocalStorage("sales-funnel-layout", "funnel");
  const custom = range === "custom";
  const q = useQuery({
    queryKey: ["dashboard", "sales-funnel", range, custom && from, custom && to, scope, memberId], enabled: !custom || !!(from || to),
    queryFn: () => api.get<SalesFunnel>("/api/v1/dashboard/sales-funnel", { ...(custom ? { from: from || undefined, to: to || undefined } : { range }), scope, member_id: memberId }),
    // someone may just have changed a lead on another page (or another phone), so never show old numbers for long
    placeholderData: keepPreviousData, staleTime: 0, refetchInterval: 60_000, refetchOnWindowFocus: true,
  });
  const d = q.data;
  const href: Href = (key) => `/app/leads${api.qs({ funnel: key, funnel_from: d?.from ?? undefined, funnel_to: d?.to ?? undefined, owner_id: scope === "mine" ? "me" : memberId })}`;
  return (
    <Card className="@container" data-dash="sales-funnel">
      {/* The filters drop under the title when the card is narrow (phones), so neither gets squeezed. */}
      <div className="flex flex-col gap-3 px-5 pt-5 @3xl:flex-row @3xl:items-start @3xl:justify-between">
        <div className="min-w-0">
          <h2 className="text-[0.9375rem] font-semibold tracking-tight">Sales funnel</h2>
          <p className="mt-0.5 text-[0.8125rem] text-fg-muted">{d ? `Leads from ${funnelDates(d.from, d.to) || "any time"}, and how far they have got. Tap a number to see them.` : "From first enquiry to closed deal"}</p>
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-2">
          <Segmented size="sm" value={layout} onChange={setLayout} options={LAYOUTS} />
          <Segmented size="sm" value={range} onChange={(v) => { if (v === "custom" && d) { setFrom(d.from ?? ""); setTo(d.to ?? ""); } setRange(v); }} options={RANGES} />
          {custom && <div className="flex items-center gap-2 @3xl:-order-1"><Input type="date" className="h-8 w-36" value={from} max={to || undefined} onChange={(e) => setFrom(e.target.value)} aria-label="From" /><span className="text-fg-subtle">–</span><Input type="date" className="h-8 w-36" value={to} min={from || undefined} onChange={(e) => setTo(e.target.value)} aria-label="To" /></div>}
        </div>
      </div>
      <CardBody className="pt-3">
        {q.isError ? <div className="flex flex-wrap items-center justify-between gap-3 py-6 text-sm"><p>The sales funnel couldn't load.</p><Button variant="secondary" size="sm" onClick={() => q.refetch()} loading={q.isFetching}>Try again</Button></div>
          : !d ? <div className="skeleton h-96 rounded-xl" />
          : layout === "flow" ? <div className={cn("transition-opacity", q.isPlaceholderData && "opacity-60")}><Flow d={d} href={href} /></div>
          : <div className={cn("space-y-3 transition-opacity", q.isPlaceholderData && "opacity-60")}>
              <div className="grid grid-cols-2 gap-3 @2xl:grid-cols-3">
                <Tile href={href("all")} icon={Users} label={FUNNEL_LABELS.all} n={d.total} className="col-span-2 @2xl:col-span-1" />
                <Tile href={href("connected")} icon={PhoneCall} label={FUNNEL_LABELS.connected} n={d.connected} note={share(d.connected, d.total, "of all leads")} />
                <Tile href={href("not_connected")} icon={PhoneOff} label={FUNNEL_LABELS.not_connected} n={d.not_connected} note={share(d.not_connected, d.total, "of all leads")} />
              </div>
              <div className="grid gap-3 @4xl:grid-cols-2">{d.pipelines.map((p) => <Pipeline key={p.key} p={p} connected={d.connected} href={href} />)}</div>
            </div>}
      </CardBody>
    </Card>
  );
}

function Tile({ href, icon: Icon, label, n, note, tone, className }: { href: string; icon: React.ElementType; label: string; n: number; note?: string; tone?: string; className?: string }) {
  return (
    <Link href={href} className={cn("group flex min-w-0 items-center gap-3 rounded-xl border border-border bg-surface px-3.5 py-3 transition-colors hover:border-primary/40 hover:bg-surface-hover", className)}>
      <Icon className={cn("hidden size-5 shrink-0 @md:block", tone ?? "text-fg-subtle")} />
      <span className="min-w-0 flex-1">
        <span className="block text-[0.8125rem] font-medium text-fg-muted">{label}</span>
        <span className="flex flex-wrap items-baseline gap-x-2"><span className="tabular text-xl font-semibold leading-tight">{formatNumber(n)}</span>{note && <span className="text-xs text-fg-subtle">{note}</span>}</span>
      </span>
      <ChevronRight className="hidden size-4 shrink-0 text-fg-subtle opacity-0 @md:block transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100" />
    </Link>
  );
}

function Pipeline({ p, connected, href }: { p: FunnelPipeline; connected: number; href: Href }) {
  const steps = p.stages.filter((s) => s.key !== "closed"), closed = p.stages[p.stages.length - 1];
  const width = (n: number) => (n ? Math.max(6, (n / p.total) * 100) : 0);
  return (
    <section aria-label={FUNNEL_LABELS[p.key]} className="min-w-0 rounded-xl border border-border p-3.5">
      <Link href={href(p.key)} className="group flex items-start justify-between gap-3">
        <span className="min-w-0"><span className="flex items-center gap-2 text-sm font-semibold group-hover:text-primary"><span className="size-2.5 shrink-0 rounded-full" style={{ background: COLOR[p.key] }} />{FUNNEL_LABELS[p.key]}</span><span className="mt-0.5 block text-xs text-fg-subtle">{HINT[p.key]}</span></span>
        <span className="shrink-0 text-right"><span className="tabular block text-xl font-semibold leading-tight">{formatNumber(p.total)}</span><span className="block text-xs text-fg-subtle">{share(p.total, connected, "of connected")}</span></span>
      </Link>
      <ol className="mt-3 space-y-1">
        {steps.map((s, i) => {
          const w = width(s.count), next = width(steps[i + 1]?.count ?? s.count), before = steps[i - 1];
          return (
            <li key={s.key} className="grid grid-cols-[minmax(0,1fr)_6.5rem] items-center gap-2">
              <Link href={href(`${p.key}.${s.key}`)} aria-label={`${funnelLabel(`${p.key}.${s.key}`)}: ${s.count}`} className="grid grid-cols-[5.5rem_minmax(0,1fr)] items-center gap-3 @md:grid-cols-[6.5rem_minmax(0,1fr)] rounded-lg px-1.5 py-1 transition-colors hover:bg-surface-hover">
                <span className="min-w-0"><span className="block truncate text-[0.8125rem] font-medium">{FUNNEL_LABELS[s.key]}</span><span className="tabular block text-base font-semibold leading-tight">{formatNumber(s.count)}</span></span>
                <span className="relative block h-10">
                  {w > 0 ? <span className="absolute inset-0" style={{ background: COLOR[p.key], opacity: 1 - i * 0.12, clipPath: `polygon(${(100 - w) / 2}% 0, ${(100 + w) / 2}% 0, ${(100 + (next || 2)) / 2}% 100%, ${(100 - (next || 2)) / 2}% 100%)` }} />
                    : <span className="absolute inset-x-[47%] top-1/2 h-px bg-border-strong" />}
                </span>
              </Link>
              <span className="whitespace-nowrap text-right text-xs leading-snug">
                {!!before?.count && <span className="block text-fg-muted"><b className="tabular font-semibold text-fg">{Math.round((s.count / before.count) * 100)}%</b> moved on</span>}
                {s.now > 0 ? <Link href={href(`${p.key}.${s.key}.now`)} className="tabular block font-medium text-primary hover:underline">{formatNumber(s.now)} here now</Link> : <span className="block text-fg-subtle">0 here now</span>}
              </span>
            </li>
          );
        })}
      </ol>
      <div className="mt-3 grid grid-cols-2 gap-2">
        <Tile href={href(`${p.key}.closed`)} icon={CheckCircle2} tone="text-success" label={FUNNEL_LABELS.closed} n={closed.count} note={share(closed.count, steps[steps.length - 1].count, "of token paid")} />
        <Tile href={href(`${p.key}.lost`)} icon={XCircle} tone="text-danger" label={FUNNEL_LABELS.lost} n={p.lost} note={share(p.lost, p.total, `of ${p.key}`)} />
      </div>
    </section>
  );
}

const LINE = "absolute border-border-strong";
const Arrow = ({ className }: { className: string }) => <ChevronDown className={cn("absolute -bottom-1.5 size-3.5 -translate-x-1/2 text-fg-subtle", className)} />;

/** The same numbers as a branching chart: one box per step, joined by lines. Boxes sit at a quarter and three quarters of the width, so the lines always meet them. */
function Flow({ d, href }: { d: SalesFunnel; href: Href }) {
  return (
    <div>
      <Tile href={href("all")} icon={Users} label={FUNNEL_LABELS.all} n={d.total} className="mx-auto w-1/2 max-w-72" />
      <div aria-hidden className="relative h-8">
        <span className={cn(LINE, "left-1/2 top-0 h-1/2 border-l")} /><span className={cn(LINE, "inset-x-1/4 bottom-0 top-1/2 rounded-t-lg border-x border-t")} />
        <Arrow className="left-1/4" /><Arrow className="left-3/4" />
      </div>
      <div className="grid grid-cols-2">
        <div className="px-1.5"><Tile href={href("connected")} icon={PhoneCall} label={FUNNEL_LABELS.connected} n={d.connected} note={share(d.connected, d.total, "of all leads")} className="mx-auto h-full max-w-72" /></div>
        <div className="px-1.5"><Tile href={href("not_connected")} icon={PhoneOff} label={FUNNEL_LABELS.not_connected} n={d.not_connected} note={share(d.not_connected, d.total, "of all leads")} className="mx-auto h-full max-w-72" /></div>
      </div>
      <div aria-hidden className="relative h-8">
        <span className={cn(LINE, "inset-y-0 left-1/4 border-l")} /><span className={cn(LINE, "inset-x-1/4 bottom-0 top-1/2 hidden rounded-tr-lg border-r border-t @[58rem]:block")} />
        <Arrow className="left-1/4" /><Arrow className="left-3/4 hidden @[58rem]:block" />
      </div>
      <div className="grid gap-3 @[58rem]:grid-cols-2">{d.pipelines.map((p) => <FlowPipeline key={p.key} p={p} connected={d.connected} href={href} />)}</div>
    </div>
  );
}

function FlowPipeline({ p, connected, href }: { p: FunnelPipeline; connected: number; href: Href }) {
  return (
    <section aria-label={FUNNEL_LABELS[p.key]} className="@container min-w-0 overflow-hidden rounded-xl border border-border">
      <Link href={href(p.key)} title={HINT[p.key]} className="group flex flex-wrap items-baseline gap-x-2 px-3.5 py-2.5" style={{ background: `color-mix(in srgb, ${COLOR[p.key]} 12%, transparent)` }}>
        <span className="size-2.5 shrink-0 self-center rounded-full" style={{ background: COLOR[p.key] }} /><span className="text-sm font-semibold group-hover:text-primary">{FUNNEL_LABELS[p.key]}</span>
        <span className="tabular text-xl font-semibold leading-tight">{formatNumber(p.total)}</span><span className="text-xs text-fg-muted">{share(p.total, connected, "of connected")}</span>
      </Link>
      {/* Side by side when there is room for five boxes, else one under the other. */}
      <ol className="flex flex-col gap-1.5 p-3 @md:flex-row @md:gap-4">
        {p.stages.map((s, i) => {
          const Icon = STAGE_ICON[s.key], closed = s.key === "closed";
          return (
            <li key={s.key} className="relative min-w-0 flex-1">
              {i > 0 && <ArrowRight aria-hidden className="absolute -left-3.5 top-1/2 hidden size-3 -translate-y-1/2 text-fg-subtle @md:block" />}
              <Link href={href(`${p.key}.${s.key}`)} aria-label={`${funnelLabel(`${p.key}.${s.key}`)}: ${s.count}`}
                className={cn("flex h-full items-center gap-2.5 rounded-lg border px-3 py-2 transition-colors @md:flex-col @md:gap-0.5 @md:px-0.5 @md:py-2.5 @md:text-center", closed ? "border-success/40 bg-success-soft hover:border-success" : "border-border bg-surface hover:border-primary/40 hover:bg-surface-hover")}>
                <Icon className={cn("size-4 shrink-0", closed && "text-success")} style={closed ? undefined : { color: COLOR[p.key] }} />
                <span className="flex-1 whitespace-nowrap text-xs font-medium @md:mt-0.5 @md:flex-none">{FUNNEL_LABELS[s.key]}</span>
                <span className="tabular text-lg font-semibold leading-tight">{formatNumber(s.count)}</span>
                <span className="tabular w-10 text-right text-xs text-fg-muted @md:w-auto">{share(s.count, p.total, "") ?? "–"}</span>
              </Link>
            </li>
          );
        })}
      </ol>
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 px-3.5 pb-3 text-xs text-fg-subtle">
        <Link href={href(`${p.key}.lost`)} className="group flex items-center gap-1.5"><XCircle className="size-3.5 text-danger" /><span className="font-medium text-fg-muted group-hover:text-primary">{FUNNEL_LABELS.lost}</span><b className="tabular text-sm font-semibold text-fg">{formatNumber(p.lost)}</b><span>{share(p.lost, p.total, `of ${p.key}`)}</span></Link>
        <span>{p.key === "hot" ? "Shown as % of all hot leads" : "Shown as % of all potential leads"}</span>
      </div>
    </section>
  );
}
