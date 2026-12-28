"use client";
import { DndContext, DragOverlay, MouseSensor, TouchSensor, pointerWithin, useDraggable, useDroppable, useSensor, useSensors, type CollisionDetection, type DragEndEvent } from "@dnd-kit/core";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowRightLeft, BellRing, Flame, Kanban, LayoutGrid, List, Mail, RotateCcw } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import * as React from "react";
import { createPortal } from "react-dom";
import { Avatar, Badge, Button, ColorChip, ConfirmDialog, DropdownContent, DropdownItem, DropdownMenu, DropdownTrigger, Segmented, cn, formatNumber, useLocalStorage, useMediaQuery, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { INTENTS } from "@/lib/constants";
import { LEADS } from "@/lib/entities";
import { useAccess, usePipelines } from "@/lib/queries";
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

type Place = { stage: string; hot: boolean; visited: boolean; deal: { id: string; pipeline_id: string; status: "open" | "won" | "lost"; lost_reason: string | null } | null };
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

/** Every lead from first enquiry to closed or dead, on a board or as cards. A lead's place comes from its calls, visits and deal, the same way as Home's sales funnel. */
export function LeadPipeline() {
  const { can } = useAccess();
  const [saved, setMode] = useLocalStorage<"board" | "cards">("lead-pipeline-mode", "board"); // remembered between visits
  const phone = useMediaQuery("(max-width: 767px)");
  const onBoard = !phone && saved === "board"; // columns don't fit a phone; the saved choice stays for bigger screens
  const segment = useSearchParams().get("pipeline") ?? "all", columns = onBoard && segment !== "dead";
  const cards: Cards = {
    params: { pipeline: "all", ...(columns ? { board: "1" } : {}) }, sorts: SORTS, render: (r) => <LeadCard lead={r as Card} />,
    top: ({ meta, params, setParams }) => <Journey d={meta as unknown as Numbers | undefined} segment={segment} stage={params.get("stage")} pick={setParams} boxes={!onBoard} />,
    board: columns ? ({ rows, meta, setParams }) => <Board leads={rows as Card[]} d={meta as unknown as Numbers} segment={segment} seeAll={(stage) => { setMode("cards"); setParams({ stage }); }} /> : undefined,
  };
  return <EntityList cfg={CONFIG} heading="Pipeline" cards={cards} actions={<>
    {!phone && <Segmented value={saved} onChange={setMode} options={[{ value: "board", label: "Board", icon: <LayoutGrid /> }, { value: "cards", label: "Cards", icon: <List /> }]} />}
    {can("deals.read") && <Button variant="secondary" asChild><Link href="/app/pipeline/deals"><Kanban /> Deals board</Link></Button>}
  </>} />;
}

function Journey({ d, segment, stage, pick, boxes }: { boxes: boolean; d?: Numbers; segment: string; stage: string | null; pick: (p: Record<string, string | null>) => void }) {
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
      {boxes && !!d?.stages.length && (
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

function LeadCard({ lead, inColumn }: { lead: Card; inColumn?: boolean }) {
  const { can } = useAccess(); const dial = useDial();
  const { stage, hot, deal } = lead.place, c = STAGE_COLOR[stage], dead = stage === "lost";
  const wants = [lead.bhk, INTENTS.find((i) => i[0] === lead.intent)?.[1]].filter(Boolean).join(" · ");
  const budget = lead.budget_min && lead.budget_max ? `${money(lead.budget_min)} – ${money(lead.budget_max)}` : lead.budget_max ? `Up to ${money(lead.budget_max)}` : lead.budget_min ? `From ${money(lead.budget_min)}` : "No budget yet";
  const reason = lead.lost_reason || deal?.lost_reason;
  return (
    <article data-lead-card={stage} className={cn("relative flex h-full flex-col rounded-xl border transition-shadow hover:shadow-md", inColumn ? "gap-2 p-3" : "gap-3 p-4")}
      style={{ background: `color-mix(in srgb, ${c} 14%, var(--surface-solid))`, borderColor: `color-mix(in srgb, ${c} 40%, transparent)` }}>
      {!(inColumn && stage === "not_connected") && <div className="flex flex-wrap items-center gap-1.5">
        {!inColumn && <ColorChip color={c}>{dead ? "Dead lead" : FUNNEL_LABELS[stage]}</ColorChip>}
        {stage !== "not_connected" && <Badge tone={hot ? "danger" : "neutral"}>{hot && <Flame className="size-3" />}{hot ? "Hot" : "Potential"}</Badge>}
      </div>}
      <div className="min-w-0">
        {/* the link covers the whole card; the buttons and phone link sit above it */}
        <Link href={`/app/leads/${lead.id}`} translate="no" draggable={false} className="block truncate font-semibold after:absolute after:inset-0 after:rounded-xl hover:text-primary">{lead.name}</Link>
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
        {/* its menu and dialogs must not start a drag */}<span onMouseDown={(e) => e.stopPropagation()} onTouchStart={(e) => e.stopPropagation()}><CardActions lead={lead} /></span>
      </div>
    </article>
  );
}

/** What can be done with a lead, for the Move menu and for dropping it in a column. A move that needs an answer first opens its dialog instead. */
function useMoves() {
  const { can } = useAccess(); const ui = useUI(); const toast = useToast(); const qc = useQueryClient(); const cheer = useMotivationPrefs(); const pipelines = usePipelines();
  const [start, setStart] = React.useState<{ lead: Card; to: string } | null>(null); const [dying, setDying] = React.useState<Card | null>(null);
  const pipelineOf = ({ place: { deal } }: Card) => pipelines.data?.find((x) => (deal ? x.id === deal.pipeline_id : x.is_default)) ?? pipelines.data?.[0];
  const refresh = () => Promise.all([["leads"], ["deals"], ["board"], ["contacts"], ["dashboard"], ["timeline"], ["record"]].map((queryKey) => qc.invalidateQueries({ queryKey })));
  const run = async (work: () => Promise<unknown>) => {
    try { await work(); } catch (e) { toast.error("Couldn't move this lead", (e as Error).message); }
    await refresh();
  };
  const setLead = (lead: Card, patch: Record<string, unknown>) => api.patch(`/api/v1/leads/${lead.id}`, patch);
  const moveDeal = (lead: Card, key: string, lost_reason?: string) => api.post<Deal>(`/api/v1/deals/${lead.place.deal!.id}/move`, { stage_id: dealStage(pipelineOf(lead), key)?.id, lost_reason });
  const moved = (key: string) => toast.success(`Moved to ${FUNNEL_LABELS[key]}`);

  /** Stage -> what moving there does, only for the stages this lead can go to. */
  const movesFor = (lead: Card): Record<string, () => Promise<void> | void> => {
    const { stage, deal, visited } = lead.place, p = pipelineOf(lead), go: Record<string, () => Promise<void> | void> = {};
    if (!can("leads.update") || stage === "closed") return go;
    if (stage === "lost") {
      if (!deal || (can("deals.update") && dealStage(p, "follow_up"))) go.reopen = () => run(async () => {
        if (deal) await moveDeal(lead, "follow_up");
        if (["lost", "unqualified"].includes(lead.status)) await setLead(lead, { status: "contacted" });
        toast.success("Lead reopened");
      });
      return go;
    }
    const open = can("deals.update") && deal, fresh = !deal && can("deals.create") && (lead.converted_contact_id || can("leads.convert"));
    if (stage === "not_connected") go.follow_up = () => run(async () => { await setLead(lead, { status: "qualified" }); moved("follow_up"); });
    if (!deal && stage !== "site_visit" && can("meetings.create")) go.site_visit = () => ui.openCreate("meeting", { lead_id: lead.id, kind: "site_visit", title: `Site visit with ${lead.name}`, ...(lead.unit_id ? { unit_id: lead.unit_id } : {}) });
    for (const k of ["follow_up", "site_visit", "negotiation", "token_paid", "closed"]) {
      if (k === stage || !dealStage(p, k) || (k === "follow_up" && visited)) continue; // a visit that took place can't be undone
      if (open && (k !== "closed" || can("deals.close"))) go[k] = () => run(async () => { const r = await moveDeal(lead, k); if (r.status === "won") celebrateDeal(r, cheer, toast); else moved(k); });
      else if (fresh && (k === "negotiation" || k === "token_paid")) go[k] = () => setStart({ lead, to: k });
    }
    if (deal ? open && can("deals.close") && dealStage(p, "lost") : lead.status !== "converted") go.lost = () => setDying(lead);
    return go;
  };

  const dialogs = (
    <>
      {start && <ConfirmDialog open onOpenChange={(o) => !o && setStart(null)} tone="primary" title={`Start a deal for ${start.lead.name}?`} confirmLabel="Start deal"
        description={`${FUNNEL_LABELS[start.to]} needs a deal. We'll create one${start.lead.converted_contact_id ? "" : ` and make ${start.lead.name} a client`}. The lead and its history stay as they are.`}
        onConfirm={async () => {
          const { lead, to } = start, p = pipelineOf(lead)!, at = { pipeline_id: p.id, stage_id: dealStage(p, to)!.id };
          if (lead.converted_contact_id) await api.post("/api/v1/deals", { ...at, name: `${lead.name} — New deal`, contact_id: lead.converted_contact_id, owner_id: lead.owner_id, unit_id: lead.unit_id, project_id: lead.project_id });
          else await api.post(`/api/v1/leads/${lead.id}/convert`, { ...at, create_company: can("companies.create"), create_deal: true });
          moved(to); void refresh();
        }} />}
      {dying && <ConfirmDialog open onOpenChange={(o) => !o && setDying(null)} title={`Mark ${dying.name} as a dead lead?`} description="It moves to Dead leads, and you can reopen it any time." confirmLabel="Mark as dead" requireReason
        onConfirm={async ({ reason }) => { const why = reason.trim().slice(0, 200); if (dying.place.deal) await moveDeal(dying, "lost", why); else await setLead(dying, { status: "lost", lost_reason: why }); toast.success("Moved to Dead leads"); void refresh(); }} />}
    </>
  );
  return { movesFor, dialogs };
}

function CardActions({ lead }: { lead: Card }) {
  const { movesFor, dialogs } = useMoves(); const [busy, setBusy] = React.useState(false);
  const go = movesFor(lead);
  const act = async (k: string) => { setBusy(true); await go[k](); setBusy(false); };
  if (go.reopen) return <Button size="sm" variant="secondary" className="relative z-[1]" loading={busy} onClick={() => act("reopen")}><RotateCcw /> Reopen</Button>;
  if (!Object.keys(go).length) return null;
  return (
    <>
      <DropdownMenu>
        <DropdownTrigger asChild><Button size="sm" variant="secondary" className="relative z-[1]" loading={busy} aria-label={`Move lead ${lead.name}`}><ArrowRightLeft /> Move</Button></DropdownTrigger>
        <DropdownContent align="end">
          {[...STAGES, "lost"].filter((k) => go[k]).map((k) => <DropdownItem key={k} onSelect={() => act(k)}><ColorChip color={STAGE_COLOR[k]}>{k === "lost" ? "Dead lead" : k === "site_visit" && !lead.place.deal ? "Plan a site visit" : FUNNEL_LABELS[k]}</ColorChip></DropdownItem>)}
        </DropdownContent>
      </DropdownMenu>
      {dialogs}
    </>
  );
}

/** The column under the pointer; the dead lead box lies on top of the columns, so it goes first. */
const under: CollisionDetection = (args) => { const hits = pointerWithin(args); return hits.filter((h) => h.id === "lost").concat(hits).slice(0, 1); };

/** The same leads as columns, one per stage; drag a card to move it. Search, filters and sorting come from the page. */
function Board({ leads, d, segment, seeAll }: { leads: Card[]; d: Numbers; segment: string; seeAll: (stage: string) => void }) {
  const toast = useToast(); const { movesFor, dialogs } = useMoves();
  const [active, setActive] = React.useState<Card | null>(null);
  const [going, setGoing] = React.useState<{ lead: Card; to: string } | null>(null); // shown in its new column while it is being saved
  const sensors = useSensors(useSensor(MouseSensor, { activationConstraint: { distance: 6 } }), useSensor(TouchSensor, { activationConstraint: { delay: 220, tolerance: 8 } }));
  const only = useSearchParams().get("stage");
  const stages = STAGES.filter((k) => (only ? k === only : segment === "all" || (segment === "not_connected") === (k === "not_connected")));
  const drop = async ({ over }: DragEndEvent) => {
    const lead = active, to = over && String(over.id); setActive(null);
    if (!lead || !to || to === lead.place.stage) return;
    const go = movesFor(lead)[to];
    if (!go) return toast.toast({ tone: "info", title: `Can't move to ${to === "lost" ? "Dead leads" : FUNNEL_LABELS[to]}`, description: whyNot(lead, to) });
    if (to === "site_visit" && !lead.place.deal) toast.toast({ tone: "info", title: "Book the visit first", description: "The lead moves to Site visit once the visit has taken place." });
    const saving = go();
    if (saving) { setGoing({ lead, to }); await saving; setGoing((g) => (g?.lead.id === lead.id ? null : g)); }
  };
  return (
    <DndContext sensors={sensors} collisionDetection={under} autoScroll={{ acceleration: 2, interval: 14, threshold: { x: 0.035, y: 0.15 } }} onDragStart={(e) => setActive(e.active.data.current as Card)} onDragEnd={drop} onDragCancel={() => setActive(null)}>
      <div className="relative">
      <div className="flex gap-3 overflow-x-auto p-3" role="region" aria-label="Pipeline board">
        {stages.map((k) => <Column key={k} stage={k} leads={leads.filter((l) => l.place.stage === k)} d={d} going={going} seeAll={() => seeAll(k)} />)}
      </div>
      {active && <DeadZone />}
      </div>
      {/* on the page itself: inside the frosted list card it would follow the pointer from a distance */}
      {active && createPortal(<DragOverlay dropAnimation={null}><div data-dragged className="rotate-2 cursor-grabbing rounded-xl shadow-lg ring-2 ring-primary/40"><LeadCard lead={active} inColumn /></div></DragOverlay>, document.body)}
      {dialogs}
    </DndContext>
  );
}

const whyNot = ({ place }: Card, to: string) =>
  place.stage === "closed" ? "This deal is already closed."
  : to === "not_connected" ? "Someone has already been in touch with this lead."
  : to === "follow_up" && place.visited ? "A site visit has already taken place."
  : to === "closed" && !place.deal ? "Closing needs a deal. Move the lead to Negotiation or Token paid first."
  : "You may not have access to this move.";

function Column({ stage, leads, d, going, seeAll }: { stage: string; leads: Card[]; d: Numbers; going: { lead: Card; to: string } | null; seeAll: () => void }) {
  const { setNodeRef, isOver } = useDroppable({ id: stage });
  const c = STAGE_COLOR[stage], act = stage === "follow_up", i = d.stages.findIndex((s) => s.key === stage), before = d.stages[i - 1];
  const rows = leads.filter((l) => l.id !== going?.lead.id), total = d.stages[i]?.now ?? d.segments[stage];
  return (
    <section ref={setNodeRef} data-column={stage} aria-label={FUNNEL_LABELS[stage]} className="flex w-[264px] shrink-0 flex-col rounded-2xl border bg-board-col" style={{ borderColor: `color-mix(in srgb, ${c} ${act ? 90 : 35}%, transparent)` }}>
      <header className="rounded-t-2xl px-3.5 py-2.5" style={{ background: `color-mix(in srgb, ${c} ${act ? 28 : 14}%, var(--surface-solid))` }}>
        <h2 className="flex items-center gap-2 text-[0.8125rem] font-semibold"><span className="size-2.5 shrink-0 rounded-full" style={{ background: c }} />{FUNNEL_LABELS[stage]}<span className="tabular rounded-full bg-surface px-1.5 text-xs font-medium text-fg-muted">{formatNumber(total)}</span>{act && <BellRing className="ml-auto size-4 shrink-0" aria-hidden />}</h2>
        <p className="mt-0.5 min-h-4 text-xs text-fg-muted">{act && "Act on these first"}{act && before && " · "}{before && share(d.stages[i].reached, before.reached, act ? "connected" : "moved on")}</p>
      </header>
      <div className={cn("flex min-h-[160px] flex-1 flex-col gap-2.5 overflow-y-auto rounded-b-2xl p-2.5 transition-colors", isOver && "bg-primary-soft/50")} style={{ maxHeight: "calc(100dvh - 300px)" }}>
        {going?.to === stage && <div inert className="opacity-60"><LeadCard lead={{ ...going.lead, place: { ...going.lead.place, stage } }} inColumn /></div>}
        {rows.map((r) => <Draggable key={r.id} lead={r} />)}
        {!rows.length && going?.to !== stage && <div className="flex flex-1 items-center justify-center rounded-xl border border-dashed border-border-strong py-8 text-xs text-fg-subtle">{stage === "not_connected" ? "No leads here" : "Drop leads here"}</div>}
        {total > leads.length && <Button size="sm" variant="ghost" className="shrink-0" onClick={seeAll}>{`See all ${formatNumber(total)}`}</Button>}
      </div>
    </section>
  );
}

/** Dead leads have their own tab, so the board only shows a place to drop one, at the right edge while a card is dragged. */
function DeadZone() {
  const { setNodeRef, isOver } = useDroppable({ id: "lost" });
  return <section ref={setNodeRef} data-column="lost" aria-label="Dead leads" className={cn("absolute inset-y-3 right-3 z-10 flex w-28 items-center justify-center rounded-2xl border-2 border-dashed border-danger p-3 text-center text-xs font-medium text-danger shadow-lg transition-colors", isOver ? "bg-danger-soft" : "bg-[var(--surface-solid)]")}>Drop here if the lead won't buy</section>;
}

function Draggable({ lead }: { lead: Card }) {
  const { setNodeRef, listeners, isDragging } = useDraggable({ id: lead.id, data: lead });
  // no keyboard drag: the Move button on the card does the same
  return <div ref={setNodeRef} {...listeners} className={cn("shrink-0 cursor-grab touch-manipulation select-none", isDragging && "opacity-30")}><LeadCard lead={lead} inColumn /></div>;
}
