"use client";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Building2, CalendarPlus, CheckCircle2, ChevronLeft, ChevronRight, ClipboardCheck, Clock, ListChecks, Mail, Pencil, Phone, Zap } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { Button, Card, CardBody, CardHeader, Skeleton, cn, formatMoneyCompact, WhatsAppIcon } from "@crm/ui";
import { api } from "@/lib/api";
import { useAccess } from "@/lib/queries";
import { FoldCard } from "../records/record-bits";

export type NextAction = {
  kind: string; title: string; reason: string; urgency: "now" | "overdue" | "today" | "soon" | "later" | "none";
  cta: "call" | "whatsapp" | "visit" | "visit_log" | "task" | "edit" | "follow_up" | "open" | "none"; due_at: string | null;
  meeting_id?: string; task_id?: string; unit_id?: string; project_id?: string;
};

// How soon, in words only. No red or amber dots or fills: a screen full of those pulls the eye away from the work itself,
// so the kind of step is shown by its icon (below) and the urgency by a quiet label.
const TONE: Record<NextAction["urgency"], { label: string; chip: string }> = {
  now: { label: "Now", chip: "border-border bg-surface-2 text-fg" },
  overdue: { label: "Overdue", chip: "border-border bg-surface-2 text-fg" },
  today: { label: "Today", chip: "border-border bg-surface-2 text-fg-muted" },
  soon: { label: "Soon", chip: "border-border bg-surface-2 text-fg-muted" },
  later: { label: "Planned", chip: "border-border bg-surface-2 text-fg-muted" },
  none: { label: "On track", chip: "border-border bg-surface-2 text-fg-muted" },
};
const WaMono = ({ className }: { className?: string }) => <WhatsAppIcon mono className={className} />;
const ICON: Record<NextAction["cta"], React.ComponentType<{ className?: string }>> = {
  call: Phone, whatsapp: WaMono, visit: CalendarPlus, visit_log: ClipboardCheck, task: ListChecks, edit: Pencil, follow_up: Clock, open: ArrowRight, none: CheckCircle2,
};

/** The icon for a step: what the step is about, not just which button it carries. A to-do the rep wrote ("Call Darkstar within the hour")
    has the generic to-do button, but a phone says more. So a to-do (or any step) whose words name a call, WhatsApp, an email or a visit
    gets that icon, whichever word comes first; the button type is the fallback. */
const WORDS: [RegExp, NextAction["cta"] | "email"][] = [
  [/\b(call|calls|calling|phone|ring|dial)\b/i, "call"], [/\bwhats\s?app\b/i, "whatsapp"], [/\b(e-?mail|mail)\b/i, "email"],
  [/\b(site visit|visit|meeting|meet|viewing)\b/i, "visit"],
];
const ICONS: Record<NextAction["cta"] | "email", React.ComponentType<{ className?: string }>> = { ...ICON, email: Mail };
export function actionIcon(a: Pick<NextAction, "cta" | "title" | "kind">): { key: NextAction["cta"] | "email"; Icon: React.ComponentType<{ className?: string }> } {
  // steps the CRM wrote itself already carry the right button; only a to-do (written by a person) is read for its words
  if (a.kind === "task") {
    let best: { at: number; key: NextAction["cta"] | "email" } | null = null;
    for (const [re, key] of WORDS) { const m = re.exec(a.title ?? ""); if (m && (!best || m.index < best.at)) best = { at: m.index, key }; }
    if (best) return { key: best.key, Icon: ICONS[best.key] };
  }
  const key = a.cta in ICON ? a.cta : "open";
  return { key, Icon: ICONS[key] };
}

/** One line for the leads list: a small icon for the kind of step (phone for a call, chat bubble for WhatsApp, and so on) and the step. */
export function NextActionChip({ a }: { a?: NextAction | null }) {
  if (!a) return <span className="text-[0.8125rem] text-fg-subtle">—</span>;
  const { key, Icon } = actionIcon(a);
  return (
    <span className="flex min-w-[170px] max-w-[260px] items-center gap-2" title={a.reason}>
      <Icon aria-hidden className="size-3.5 shrink-0 text-fg-muted" data-action-icon={key} />
      <span className="truncate text-[0.8125rem]">{a.kind === "on_track" ? <span className="text-fg-muted">On track</span> : a.title}</span>
    </span>
  );
}

const inDays = (d: number, hour = 11) => { const x = new Date(); x.setDate(x.getDate() + d); x.setHours(hour, 0, 0, 0); return x.toISOString(); };

export type NextActionHandlers = {
  call: React.ReactNode; // the page's own call button (company number or log a call)
  whatsapp?: () => void; visit: () => void; tab: (t: string) => void; edit: () => void; followUp: (iso: string) => void;
};

/** On a lead: the one thing to do next, why, and a button that does it. */
export function NextActionCard({ leadId, version, h }: { leadId: string; version: string; h: NextActionHandlers }) {
  const q = useQuery({ queryKey: ["next-action", leadId, version], queryFn: () => api.get<NextAction | null>(`/api/v1/leads/${leadId}/next-action`), refetchInterval: 60_000 });
  if (q.isLoading) return <Skeleton className="h-20" />;
  const a = q.data;
  if (!a) return null;
  const t = TONE[a.urgency]; const { key: iconKey, Icon } = actionIcon(a);
  const plan = a.cta === "follow_up" || a.kind === "follow_up" || a.kind === "re_engage" || a.kind === "retry";
  // the main button is green ("go"), the rest are outlined, as on the reference lead page
  const main = a.cta === "call" ? h.call
    : a.cta === "whatsapp" && h.whatsapp ? <Button variant="go" onClick={h.whatsapp}><WhatsAppIcon mono /> Open WhatsApp</Button>
    : a.cta === "visit" ? <Button variant="go" onClick={h.visit}><CalendarPlus /> Book a site visit</Button>
    : a.cta === "visit_log" ? <Button variant="go" onClick={() => h.tab("meetings")}><ClipboardCheck /> Log the visit</Button>
    : a.cta === "task" ? <Button variant="go" onClick={() => h.tab("tasks")}><ListChecks /> Open to-dos</Button>
    : a.cta === "edit" ? <Button variant="go" onClick={h.edit}><Pencil /> Fill in details</Button>
    : null;
  return (
    <Card data-tour="lead-next" data-card="next" className="@container/next overflow-hidden border-success/30 bg-success-soft/60">
      <div className="flex flex-col gap-2.5 px-3 py-2.5 @xl/next:flex-row @xl/next:items-center">
        <div className="flex min-w-0 flex-1 gap-3">
          <span className="grid size-8 shrink-0 place-items-center rounded-full bg-go text-white" data-action-icon={iconKey}><Icon className="size-4" /></span>
          <div className="min-w-0">
            <p className="flex flex-wrap items-center gap-x-2 gap-y-1">
              <span className="inline-flex items-center gap-1.5 rounded-md bg-success-soft px-2 py-0.5 text-[0.6875rem] font-bold uppercase tracking-wider text-success"><Zap className="size-3" />{`Do this next · ${t.label}`}</span>
            </p>
            <p className="mt-1 text-[0.9375rem] font-semibold leading-snug">{a.title}</p>
            <p className="text-[0.8125rem] text-fg-muted" title="Picked by fixed rules from calls, WhatsApp, visits, to-dos and follow-ups.">{a.reason}</p>
          </div>
        </div>
        <div className="flex flex-col gap-2 @xl/next:shrink-0 @xl/next:items-end [&_button]:w-full @xl/next:[&_button]:w-auto" data-next-actions>
          {main}
          {a.unit_id && a.project_id && <Button variant="secondary" asChild><Link href={`/app/projects/${a.project_id}?unit=${a.unit_id}`}><Building2 /> See the flat</Link></Button>}
          {(plan || a.cta === "follow_up") && <div className="flex flex-wrap items-center gap-1.5 [&_button]:!w-auto">
            <span className="text-xs text-fg-subtle">{a.cta === "follow_up" ? "Follow up" : "Or plan it"}:</span>
            <Button size="xs" variant="secondary" onClick={() => h.followUp(inDays(1))}>Tomorrow</Button>
            <Button size="xs" variant="secondary" onClick={() => h.followUp(inDays(3))}>In 3 days</Button>
          </div>}
        </div>
      </div>
    </Card>
  );
}

type QueueItem = NextAction & { lead: { id: string; name: string; status: string; score: number; owner_name?: string | null; hint?: string } };

/** Home: the most urgent step on each lead, most urgent first. Follows the dashboard's Team/Me switch; three to a row, scrolling sideways. */
export function DoThisNext({ scope = "mine", memberId }: { scope?: "mine" | "team" | "member"; memberId?: string }) {
  const q = useQuery({ queryKey: ["next-actions", scope, memberId], queryFn: () => api.get<{ items: QueueItem[]; can_team: boolean }>("/api/v1/leads/next-actions", { scope, member_id: memberId, limit: "12" }), refetchInterval: 120_000 });
  const items = q.data?.items ?? [];
  const urgent = items.filter((i) => i.urgency === "now" || i.urgency === "overdue").length;
  const team = scope === "team" && !!q.data?.can_team;
  const row = React.useRef<HTMLUListElement>(null);
  const [edge, setEdge] = React.useState({ start: true, end: true });
  const measure = React.useCallback(() => { const el = row.current; if (el) setEdge({ start: el.scrollLeft <= 2, end: el.scrollLeft + el.clientWidth >= el.scrollWidth - 2 }); }, []);
  React.useEffect(() => { measure(); window.addEventListener("resize", measure); return () => window.removeEventListener("resize", measure); }, [measure, items.length]);
  const page = (dir: 1 | -1) => row.current?.scrollBy({ left: dir * row.current.clientWidth, behavior: "smooth" });
  // Sized by the card's own width (container query), so the row fits whether Home gives it the full width or a column.
  const tile = "w-[85%] shrink-0 snap-start @xl:w-[calc((100%-0.75rem)/2)] @3xl:w-[calc((100%-1.5rem)/3)]";
  return (
    <Card data-tour="do-this-next" className="@container">
      <CardHeader title={<span className="flex items-center gap-2"><Zap className="size-4 text-primary" /> Do this next</span>}
        description={q.isLoading ? "Working out the next steps…" : items.length ? `${items.length} ${team ? "team " : ""}lead${items.length === 1 ? "" : "s"} need${items.length === 1 ? "s" : ""} something${urgent ? `, ${urgent} right now` : ""}` : "One clear step for each lead, most urgent first"}
        actions={!edge.start || !edge.end ? <div className="hidden items-center gap-1 sm:flex">
          <Button size="icon-sm" variant="secondary" aria-label="Previous" disabled={edge.start} onClick={() => page(-1)}><ChevronLeft /></Button>
          <Button size="icon-sm" variant="secondary" aria-label="Next" disabled={edge.end} onClick={() => page(1)}><ChevronRight /></Button>
        </div> : undefined} />
      <CardBody className="pt-3">
        {q.isLoading ? <div className="flex gap-3 overflow-hidden">{[0, 1, 2].map((i) => <Skeleton key={i} className={cn("h-[92px]", tile)} />)}</div> : !items.length ? (
          <p className="py-6 text-center text-sm text-fg-muted">Nothing waiting. Every lead has its next step planned. 🎉</p>
        ) : (
          <ul ref={row} onScroll={measure} className="-mx-1 flex snap-x snap-mandatory gap-3 overflow-x-auto scroll-px-1 px-1 pb-2">{items.map((a) => {
            const t = TONE[a.urgency]; const { key: iconKey, Icon } = actionIcon(a);
            return (
              <li key={a.lead.id} className={cn("min-w-0", tile)}><Link href={`/app/leads/${a.lead.id}`} className="flex h-full items-start gap-3 rounded-lg border border-border p-3 transition-colors hover:border-primary/40 hover:bg-primary-soft/40">
                <span className="mt-0.5 grid size-8 shrink-0 place-items-center rounded-full bg-primary-soft text-primary" data-action-icon={iconKey}><Icon className="size-3.5" /></span>
                <span className="min-w-0 flex-1">
                  <span className="flex items-start justify-between gap-2">
                    <span className="min-w-0 truncate text-[0.84375rem] font-medium">{a.title}</span>
                    <span className={cn("shrink-0 rounded-full border px-2 py-0.5 text-[0.6875rem] font-medium", t.chip)}>{t.label}</span>
                  </span>
                  <span className="mt-0.5 line-clamp-2 block text-xs text-fg-muted">{a.reason}</span>
                  <span className="mt-1 block truncate text-[0.6875rem] text-fg-subtle">{[a.lead.name, a.lead.hint, team ? a.lead.owner_name : null].filter(Boolean).join(" · ")}</span>
                </span>
              </Link></li>
            );
          })}</ul>
        )}
      </CardBody>
    </Card>
  );
}

type SocietyMatch = { id: string; name: string; developer: string | null; where: string | null; cover_url: string | null; stage: string; reasons: string[]; fits: number; available: number;
  price_from: number | null; price_to: number | null; rent: boolean; bhks: string[]; best_unit: { id: string; tower_id: string; number: string } | null };

/** On a lead: the societies worth suggesting, from their budget, size and preferred area. */
export function MatchingSocieties({ leadId, version, currency = "INR", bare }: { leadId: string; version: string; currency?: string; bare?: boolean }) {
  const { can } = useAccess();
  const q = useQuery({ queryKey: ["lead-societies", leadId, version], enabled: can("projects.read"), queryFn: () => api.get<SocietyMatch[]>(`/api/v1/leads/${leadId}/project-matches`) });
  if (!can("projects.read") || (!q.isLoading && !q.data?.length)) return null;
  const price = (p: SocietyMatch) => p.price_from == null ? null : `${formatMoneyCompact(p.price_from, currency)}${p.price_to && p.price_to !== p.price_from ? ` – ${formatMoneyCompact(p.price_to, currency)}` : ""}${p.rent ? " /mo" : ""}`;
  return (
    <FoldCard bare={bare} fold="lead-societies" card="societies" icon={<Building2 />} title="Societies to suggest" count={q.data?.length} peek="From their budget, size and preferred area">
      <div>
        {q.isLoading ? <Skeleton className="h-24" /> : (
          <ul className="space-y-2">{q.data!.map((p) => (
            <li key={p.id}>
              <Link href={p.best_unit ? `/app/projects/${p.id}?tower=${p.best_unit.tower_id}&unit=${p.best_unit.id}` : `/app/projects/${p.id}`} className="flex gap-3 rounded-lg border border-border p-2.5 transition-colors hover:border-primary/40 hover:bg-primary-soft/40">
                {p.cover_url ? <img src={p.cover_url} alt="" className="size-12 shrink-0 rounded-md object-cover" /> : <span className="grid size-12 shrink-0 place-items-center rounded-md bg-surface-2 text-fg-subtle"><Building2 className="size-5" /></span>}
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-[0.8125rem] font-medium">{p.name}</span>
                  <span className="block truncate text-xs text-fg-muted">{[p.where, p.fits ? `${p.fits} of ${p.available} flats fit` : `${p.available} flats free`].filter(Boolean).join(" · ")}</span>
                  {price(p) && <span className="block truncate text-xs font-medium tabular">{price(p)}</span>}
                  {p.reasons.length > 0 && <span className="mt-1 flex flex-wrap gap-1">{p.reasons.filter((r) => !/flats? fits?/.test(r)).slice(0, 3).map((r) => <span key={r} className="rounded-full border border-border bg-surface-2 px-1.5 py-px text-[0.65625rem] text-fg-muted">{r}</span>)}</span>}
                </span>
              </Link>
            </li>
          ))}</ul>
        )}
      </div>
    </FoldCard>
  );
}
