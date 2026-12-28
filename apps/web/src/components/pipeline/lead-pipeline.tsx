"use client";
import { ArrowRightLeft, BellRing, Flame, Kanban, Mail, RotateCcw } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { Avatar, Badge, Button, ColorChip, ConfirmDialog, DropdownContent, DropdownItem, DropdownMenu, DropdownTrigger, cn, formatNumber, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { INTENTS } from "@/lib/constants";
import { LEADS } from "@/lib/entities";
import { useAccess, useInvalidate, usePipelines } from "@/lib/queries";
import { money } from "@/lib/realestate";
import { FUNNEL_LABELS, STAGE_COLOR, share } from "@/lib/sales-funnel";
import type { Deal, Lead, Pipeline } from "@/lib/types";
import { useDial } from "../calls/dial";
import { DueCell } from "../list/cells";
import { EntityList, type Cards } from "../list/entity-list";
import type { EntityConfig } from "../list/types";
import { celebrateDeal, useMotivationPrefs } from "../motivation/celebration";
import { PhoneText, isMasked } from "../records/phone-field";
import { useUI } from "../shell/ui-context";

type Place = { stage: string; hot: boolean; deal: { id: string; pipeline_id: string; status: "open" | "won" | "lost"; lost_reason: string | null } | null };
type Card = Lead & { name: string; lost_reason: string | null; place: Place };
type Numbers = { segments: Record<string, number>; stages: { key: string; now: number; reached: number }[] };

const SEGMENTS = ["all", "connected", "not_connected", "potential", "hot"];
const STAGES = ["not_connected", "follow_up", "site_visit", "negotiation", "token_paid", "closed"];
const CONFIG: EntityConfig = {
  ...LEADS,
  filters: [{ kind: "select", param: "stage", label: "Current stage", options: STAGES.map((k) => ({ value: k, label: FUNNEL_LABELS[k] })) }, ...LEADS.filters,
    { kind: "date", param: "next_follow_up_at", label: "Follow-up date" }],
};
const SORTS = [{ value: "-created_at", label: "Newest first" }, { value: "created_at", label: "Oldest first" }, { value: "overdue", label: "Overdue first" }];

/** The deal stage that stands for a pipeline step. The same chances of closing as services/sales_stages.py. */
const dealStage = (p: Pipeline | undefined, key: string) => {
  const [lo, hi] = { follow_up: [0, 30], site_visit: [30, 70], negotiation: [70, 90], token_paid: [90, 101] }[key] ?? [];
  return p?.stages.find((s) => (key === "closed" ? s.kind === "won" : key === "lost" ? s.kind === "lost" : s.kind === "open" && s.probability >= lo! && s.probability < hi!));
};

/** Every lead from first enquiry to closed or dead, as cards. A lead's place comes from its calls, visits and deal, the same way as Home's sales funnel. */
export function LeadPipeline() {
  const { can } = useAccess();
  const cards: Cards = {
    params: { pipeline: "all" }, sorts: SORTS, render: (r) => <LeadCard lead={r as Card} />,
    top: ({ meta, params, setParams }) => <Journey d={meta as unknown as Numbers | undefined} segment={params.get("pipeline") ?? "all"} stage={params.get("stage")} pick={setParams} />,
  };
  return <EntityList cfg={CONFIG} heading="Pipeline" cards={cards} actions={can("deals.read") ? <Button variant="secondary" asChild><Link href="/app/pipeline/deals"><Kanban /> Deals board</Link></Button> : undefined} />;
}

function Journey({ d, segment, stage, pick }: { d?: Numbers; segment: string; stage: string | null; pick: (p: Record<string, string | null>) => void }) {
  const n = (k: string) => (d ? formatNumber(d.segments[k]) : "–");
  const pill = (k: string, label: string, className?: string) => {
    const on = segment === k;
    return <button key={k} type="button" aria-pressed={on} onClick={() => { pick({ pipeline: k === "all" ? null : k, stage: null }); window.scrollTo({ top: 0 }); }} className={cn("flex shrink-0 items-center gap-1.5 rounded-full px-3.5 py-2 text-[0.8125rem] font-medium transition-colors max-sm:flex-col max-sm:justify-center max-sm:gap-0 max-sm:rounded-lg max-sm:px-1 max-sm:py-1 max-sm:text-xs", on ? "bg-fg text-bg" : "text-fg-muted hover:bg-surface-hover hover:text-fg", className)}>
      {k === "hot" && <Flame className="size-3.5 max-sm:hidden" />}<span>{label}</span><span className="tabular opacity-70">{n(k)}</span></button>;
  };
  return (
    <>
      <nav aria-label="Pipeline filters" data-pipeline-filters className="glass-pop sticky top-[calc(4.75rem+env(safe-area-inset-top))] z-20 mb-4 flex items-center gap-1 rounded-xl max-sm:grid max-sm:grid-cols-3 border border-border p-1 shadow-sm ai:top-16">
        {SEGMENTS.map((k) => pill(k, FUNNEL_LABELS[k]))}
        <span className="ml-auto h-5 w-px shrink-0 bg-border max-sm:hidden" aria-hidden />
        {pill("dead", "Dead leads", "px-2.5 text-xs")}
      </nav>
      {!!d?.stages.length && (
        <ol aria-label="Stages" className="mb-4 grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-flow-col lg:auto-cols-fr lg:grid-cols-none">
          {d.stages.map((s, i) => {
            const c = STAGE_COLOR[s.key], on = stage === s.key, act = s.key === "follow_up";
            return (
              <li key={s.key}>
                <button type="button" aria-pressed={on} onClick={() => pick({ stage: on ? null : s.key })} data-stage={s.key}
                  className={cn("flex h-full w-full flex-col rounded-xl border px-3.5 py-3 text-left transition-shadow hover:shadow-md", on && "ring-2 ring-fg")}
                  style={{ background: `color-mix(in srgb, ${c} ${act ? 24 : 12}%, var(--surface-solid))`, borderColor: `color-mix(in srgb, ${c} ${act ? 90 : 35}%, transparent)` }}>
                  <span className="flex w-full items-center justify-between gap-2 text-[0.8125rem] font-medium"><span>{FUNNEL_LABELS[s.key]}</span>{act && <BellRing className="size-4 shrink-0" aria-hidden />}</span>
                  <span className="tabular text-xl font-semibold leading-tight">{formatNumber(s.now)}</span>
                  <span className="text-xs text-fg-muted">{act ? "Act on these first" : i > 0 && share(s.reached, d.stages[i - 1].reached, "moved on")}</span>
                  {act && i > 0 && <span className="text-xs text-fg-muted">{share(s.reached, d.stages[i - 1].reached, "connected")}</span>}
                </button>
              </li>
            );
          })}
        </ol>
      )}
    </>
  );
}

function LeadCard({ lead }: { lead: Card }) {
  const { can } = useAccess(); const dial = useDial();
  const { stage, hot, deal } = lead.place, c = STAGE_COLOR[stage], dead = stage === "lost";
  const wants = [lead.bhk, INTENTS.find((i) => i[0] === lead.intent)?.[1]].filter(Boolean).join(" · ");
  const budget = lead.budget_min && lead.budget_max ? `${money(lead.budget_min)} – ${money(lead.budget_max)}` : lead.budget_max ? `Up to ${money(lead.budget_max)}` : lead.budget_min ? `From ${money(lead.budget_min)}` : "No budget yet";
  const reason = lead.lost_reason || deal?.lost_reason;
  return (
    <article data-lead-card={stage} className="relative flex h-full flex-col gap-3 rounded-xl border p-4 transition-shadow hover:shadow-md"
      style={{ background: `color-mix(in srgb, ${c} 14%, var(--surface-solid))`, borderColor: `color-mix(in srgb, ${c} 40%, transparent)` }}>
      <div className="flex flex-wrap items-center gap-1.5">
        <ColorChip color={c}>{dead ? "Dead lead" : FUNNEL_LABELS[stage]}</ColorChip>
        {stage !== "not_connected" && <Badge tone={hot ? "danger" : "neutral"}>{hot && <Flame className="size-3" />}{hot ? "Hot" : "Potential"}</Badge>}
      </div>
      <div className="min-w-0">
        {/* the link covers the whole card; the buttons and phone link sit above it */}
        <Link href={`/app/leads/${lead.id}`} translate="no" className="block truncate font-semibold after:absolute after:inset-0 after:rounded-xl hover:text-primary">{lead.name}</Link>
        <div className="mt-1 space-y-0.5 text-[0.8125rem] text-fg-muted">
          {lead.phone && <PhoneText value={lead.phone} className={cn("tabular block w-fit", !isMasked(lead.phone) && "relative z-[1] hover:text-primary")} onClick={() => dial({ entity: "lead", id: lead.id, name: lead.name })} />}
          {lead.email && <p className="truncate"><Mail className="mr-1 inline size-3 align-[-1px]" />{lead.email}</p>}
          {!lead.phone && !lead.email && <p>No contact details</p>}
        </div>
      </div>
      <div className="text-[0.8125rem]">
        <p className="truncate font-medium">{wants || "Requirement not added"}</p>
        <p className="tabular">{budget}</p>
        {(lead.project_name || lead.location) && <p className="truncate text-fg-muted">{lead.project_name ?? lead.location}</p>}
      </div>
      {dead ? <p className="text-[0.8125rem]"><span className="text-fg-muted">Reason: </span><span translate="no" className="font-medium">{reason || "not noted"}</span></p>
        : <p className="flex items-center gap-1.5 text-[0.8125rem]"><span className="text-fg-muted">Next follow-up:</span>{lead.next_follow_up_at ? <DueCell iso={lead.next_follow_up_at} done={stage === "closed" || lead.status === "converted"} /> : <span className="text-fg-muted">not set</span>}</p>}
      <div className="mt-auto flex items-center justify-between gap-2">
        <span className="flex min-w-0 items-center gap-2 text-[0.8125rem]">{lead.owner ? <><Avatar name={lead.owner.name} src={lead.owner.avatar_url} size={22} /><span className="truncate">{lead.owner.name}</span></> : <span className="text-fg-muted">Unassigned</span>}</span>
        {can("leads.update") && stage !== "closed" && <CardActions lead={lead} />}
      </div>
    </article>
  );
}

function CardActions({ lead }: { lead: Card }) {
  const { can } = useAccess(); const ui = useUI(); const toast = useToast(); const inv = useInvalidate(); const cheer = useMotivationPrefs(); const pipelines = usePipelines();
  const [start, setStart] = React.useState<string | null>(null); const [dying, setDying] = React.useState(false); const [busy, setBusy] = React.useState(false);
  const { stage, deal } = lead.place;
  const p = pipelines.data?.find((x) => (deal ? x.id === deal.pipeline_id : x.is_default)) ?? pipelines.data?.[0];
  const refresh = () => inv(["leads"], ["deals"], ["board"], ["contacts"], ["dashboard"], ["timeline"], ["record"]);
  const run = async (work: () => Promise<unknown>) => {
    setBusy(true);
    try { await work(); } catch (e) { toast.error("Couldn't move this lead", (e as Error).message); }
    refresh(); setBusy(false);
  };
  const setLead = (patch: Record<string, unknown>) => api.patch(`/api/v1/leads/${lead.id}`, patch);
  const moveDeal = (key: string, lost_reason?: string) => api.post<Deal>(`/api/v1/deals/${deal!.id}/move`, { stage_id: dealStage(p, key)?.id, lost_reason });
  const moved = (key: string) => toast.success(`Moved to ${FUNNEL_LABELS[key]}`);

  if (stage === "lost") {
    if (deal && (!can("deals.update") || !dealStage(p, "follow_up"))) return null;
    return <Button size="sm" variant="secondary" className="relative z-[1]" loading={busy} onClick={() => run(async () => {
      if (deal) await moveDeal("follow_up");
      if (["lost", "unqualified"].includes(lead.status)) await setLead({ status: "contacted" });
      toast.success("Lead reopened");
    })}><RotateCcw /> Reopen</Button>;
  }

  const open = can("deals.update") && deal, fresh = !deal && can("deals.create") && (lead.converted_contact_id || can("leads.convert"));
  const go: [string, () => void][] = [];
  if (stage === "not_connected") go.push(["follow_up", () => run(async () => { await setLead({ status: "qualified" }); moved("follow_up"); })]);
  for (const k of ["site_visit", "negotiation", "token_paid", "closed"]) {
    if (k === stage || !dealStage(p, k)) continue;
    if (open && (k !== "closed" || can("deals.close"))) go.push([k, () => run(async () => { const r = await moveDeal(k); if (r.status === "won") celebrateDeal(r, cheer, toast); else moved(k); })]);
    else if (fresh && (k === "negotiation" || k === "token_paid")) go.push([k, () => setStart(k)]);
  }
  const visit = !deal && stage !== "site_visit" && can("meetings.create");
  const dead = deal ? open && can("deals.close") && dealStage(p, "lost") : lead.status !== "converted";
  if (!go.length && !visit && !dead) return null;
  return (
    <>
      <DropdownMenu>
        <DropdownTrigger asChild><Button size="sm" variant="secondary" className="relative z-[1]" loading={busy} aria-label={`Move lead ${lead.name}`}><ArrowRightLeft /> Move</Button></DropdownTrigger>
        <DropdownContent align="end">
          {visit && <DropdownItem onSelect={() => ui.openCreate("meeting", { lead_id: lead.id, kind: "site_visit", title: `Site visit with ${lead.name}`, ...(lead.unit_id ? { unit_id: lead.unit_id } : {}) })}><ColorChip color={STAGE_COLOR.site_visit}>Plan a site visit</ColorChip></DropdownItem>}
          {go.map(([k, act]) => <DropdownItem key={k} onSelect={act}><ColorChip color={STAGE_COLOR[k]}>{FUNNEL_LABELS[k]}</ColorChip></DropdownItem>)}
          {dead && <DropdownItem onSelect={() => setDying(true)}><ColorChip color={STAGE_COLOR.lost}>Dead lead</ColorChip></DropdownItem>}
        </DropdownContent>
      </DropdownMenu>
      <ConfirmDialog open={!!start} onOpenChange={(o) => !o && setStart(null)} tone="primary" title={`Start a deal for ${lead.name}?`} confirmLabel="Start deal"
        description={`${start ? FUNNEL_LABELS[start] : ""} needs a deal. We'll create one${lead.converted_contact_id ? "" : ` and make ${lead.name} a client`}. The lead and its history stay as they are.`}
        onConfirm={async () => {
          const at = { pipeline_id: p!.id, stage_id: dealStage(p, start!)!.id };
          if (lead.converted_contact_id) await api.post("/api/v1/deals", { ...at, name: `${lead.name} — New deal`, contact_id: lead.converted_contact_id, owner_id: lead.owner_id, unit_id: lead.unit_id, project_id: lead.project_id });
          else await api.post(`/api/v1/leads/${lead.id}/convert`, { ...at, create_company: can("companies.create"), create_deal: true });
          moved(start!); refresh();
        }} />
      <ConfirmDialog open={dying} onOpenChange={setDying} title={`Mark ${lead.name} as a dead lead?`} description="It moves to Dead leads, and you can reopen it any time." confirmLabel="Mark as dead" requireReason
        onConfirm={async ({ reason }) => { const why = reason.trim().slice(0, 200); if (deal) await moveDeal("lost", why); else await setLead({ status: "lost", lost_reason: why }); toast.success("Moved to Dead leads"); refresh(); }} />
    </>
  );
}
