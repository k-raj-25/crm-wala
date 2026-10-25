"use client";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Building2, CalendarPlus, CheckCircle2, ClipboardCheck, Clock, ListChecks, MessageCircle, Pencil, Phone, Zap } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { Button, Card, CardBody, CardHeader, Segmented, Skeleton, cn, formatMoneyCompact } from "@crm/ui";
import { api } from "@/lib/api";
import { useAccess } from "@/lib/queries";

export type NextAction = {
  kind: string; title: string; reason: string; urgency: "now" | "overdue" | "today" | "soon" | "later" | "none";
  cta: "call" | "whatsapp" | "visit" | "visit_log" | "task" | "edit" | "follow_up" | "open" | "none"; due_at: string | null;
  meeting_id?: string; task_id?: string; unit_id?: string; project_id?: string;
};

const TONE: Record<NextAction["urgency"], { label: string; dot: string; chip: string }> = {
  now: { label: "Now", dot: "bg-danger", chip: "border-danger/30 bg-danger-soft/60 text-danger" },
  overdue: { label: "Overdue", dot: "bg-danger", chip: "border-danger/30 bg-danger-soft/60 text-danger" },
  today: { label: "Today", dot: "bg-warning", chip: "border-warning/30 bg-warning-soft/60 text-warning" },
  soon: { label: "Soon", dot: "bg-primary", chip: "border-primary/25 bg-primary-soft/60 text-primary" },
  later: { label: "Planned", dot: "bg-fg-subtle", chip: "border-border bg-surface-2 text-fg-muted" },
  none: { label: "On track", dot: "bg-success", chip: "border-success/30 bg-success-soft/60 text-success" },
};
const ICON: Record<NextAction["cta"], React.ComponentType<{ className?: string }>> = {
  call: Phone, whatsapp: MessageCircle, visit: CalendarPlus, visit_log: ClipboardCheck, task: ListChecks, edit: Pencil, follow_up: Clock, open: ArrowRight, none: CheckCircle2,
};

/** Small coloured chip for the leads list. */
export function NextActionChip({ a }: { a?: NextAction | null }) {
  if (!a) return <span className="text-[13px] text-fg-subtle">—</span>;
  const t = TONE[a.urgency];
  return (
    <span className="flex min-w-[170px] max-w-[260px] items-center gap-2" title={a.reason}>
      <span className={cn("size-2 shrink-0 rounded-full", t.dot)} />
      <span className="truncate text-[13px]">{a.kind === "on_track" ? <span className="text-fg-muted">On track</span> : a.title}</span>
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
  if (q.isLoading) return <Skeleton className="h-28" />;
  const a = q.data;
  if (!a) return null;
  const t = TONE[a.urgency]; const Icon = ICON[a.cta];
  const plan = a.cta === "follow_up" || a.kind === "follow_up" || a.kind === "re_engage" || a.kind === "retry";
  return (
    <Card className={cn("overflow-hidden", a.urgency === "now" || a.urgency === "overdue" ? "border-danger/25" : a.urgency === "today" ? "border-warning/25" : "border-primary/20")}>
      <div className="p-4">
        <div className="flex items-center justify-between gap-2">
          <p className="flex items-center gap-2 text-sm font-semibold"><Zap className="size-4 text-primary" /> Do this next</p>
          <span className={cn("inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[11px] font-medium", t.chip)}><span className={cn("size-1.5 rounded-full", t.dot)} />{t.label}</span>
        </div>
        <div className="mt-3 flex gap-3">
          <span className="grid size-9 shrink-0 place-items-center rounded-full bg-primary-soft text-primary"><Icon className="size-4" /></span>
          <div className="min-w-0">
            <p className="text-[15px] font-semibold leading-snug">{a.title}</p>
            <p className="mt-1 text-[13px] text-fg-muted">{a.reason}</p>
          </div>
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          {a.cta === "call" && h.call}
          {a.cta === "whatsapp" && h.whatsapp && <Button size="sm" onClick={h.whatsapp}><MessageCircle /> Open WhatsApp</Button>}
          {a.cta === "visit" && <Button size="sm" onClick={h.visit}><CalendarPlus /> Book a site visit</Button>}
          {a.cta === "visit_log" && <Button size="sm" onClick={() => h.tab("meetings")}><ClipboardCheck /> Log the visit</Button>}
          {a.cta === "task" && <Button size="sm" onClick={() => h.tab("tasks")}><ListChecks /> Open to-dos</Button>}
          {a.cta === "edit" && <Button size="sm" onClick={h.edit}><Pencil /> Fill in details</Button>}
          {a.unit_id && a.project_id && <Button size="sm" variant="secondary" asChild><Link href={`/app/projects/${a.project_id}?unit=${a.unit_id}`}><Building2 /> See the flat</Link></Button>}
          {(plan || a.cta === "follow_up") && <>
            <span className="text-xs text-fg-subtle">{a.cta === "follow_up" ? "Follow up" : "Or plan it"}:</span>
            <Button size="xs" variant="secondary" onClick={() => h.followUp(inDays(1))}>Tomorrow</Button>
            <Button size="xs" variant="secondary" onClick={() => h.followUp(inDays(3))}>In 3 days</Button>
          </>}
        </div>
        <p className="mt-3 text-[11px] text-fg-subtle">Picked by fixed rules from calls, WhatsApp, visits, to-dos and follow-ups.</p>
      </div>
    </Card>
  );
}

type QueueItem = NextAction & { lead: { id: string; name: string; status: string; score: number; owner_name?: string | null; hint?: string } };

/** Home: the most urgent step on each lead, most urgent first. */
export function DoThisNext() {
  const [scope, setScope] = React.useState<"mine" | "team">("mine");
  const q = useQuery({ queryKey: ["next-actions", scope], queryFn: () => api.get<{ items: QueueItem[]; can_team: boolean }>("/api/v1/leads/next-actions", { scope, limit: "12" }), refetchInterval: 120_000 });
  const items = q.data?.items ?? [];
  const urgent = items.filter((i) => i.urgency === "now" || i.urgency === "overdue").length;
  return (
    <Card>
      <CardHeader title={<span className="flex items-center gap-2"><Zap className="size-4 text-primary" /> Do this next</span>}
        description={q.isLoading ? "Working out your next steps…" : items.length ? `${items.length} lead${items.length === 1 ? "" : "s"} need${items.length === 1 ? "s" : ""} something${urgent ? `, ${urgent} right now` : ""}` : "One clear step for each lead, most urgent first"}
        actions={q.data?.can_team ? <Segmented size="sm" value={scope} onChange={setScope} options={[{ value: "mine", label: "Mine" }, { value: "team", label: "Team" }]} /> : undefined} />
      <CardBody className="pt-3">
        {q.isLoading ? <div className="grid gap-2 md:grid-cols-2">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-[68px]" />)}</div> : !items.length ? (
          <p className="py-6 text-center text-sm text-fg-muted">Nothing waiting. Every lead has its next step planned. 🎉</p>
        ) : (
          <ul className="grid grid-cols-[minmax(0,1fr)] gap-2 md:grid-cols-2">{items.map((a) => {
            const t = TONE[a.urgency]; const Icon = ICON[a.cta];
            return (
              <li key={a.lead.id} className="min-w-0"><Link href={`/app/leads/${a.lead.id}`} className="flex h-full items-start gap-3 rounded-lg border border-border p-3 transition-colors hover:border-primary/40 hover:bg-primary-soft/40">
                <span className="relative mt-0.5 grid size-8 shrink-0 place-items-center rounded-full bg-primary-soft text-primary"><Icon className="size-3.5" /><span className={cn("absolute -right-0.5 -top-0.5 size-2.5 rounded-full ring-2 ring-surface", t.dot)} /></span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-[13.5px] font-medium">{a.title}</span>
                  <span className="mt-0.5 line-clamp-2 block text-xs text-fg-muted">{a.reason}</span>
                  <span className="mt-1 block truncate text-[11px] text-fg-subtle">{[a.lead.name, a.lead.hint, scope === "team" ? a.lead.owner_name : null].filter(Boolean).join(" · ")}</span>
                </span>
                <span className={cn("shrink-0 rounded-full border px-2 py-0.5 text-[11px] font-medium", t.chip)}>{t.label}</span>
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
export function MatchingSocieties({ leadId, version, currency = "INR" }: { leadId: string; version: string; currency?: string }) {
  const { can } = useAccess();
  const q = useQuery({ queryKey: ["lead-societies", leadId, version], enabled: can("projects.read"), queryFn: () => api.get<SocietyMatch[]>(`/api/v1/leads/${leadId}/project-matches`) });
  if (!can("projects.read") || (!q.isLoading && !q.data?.length)) return null;
  const price = (p: SocietyMatch) => p.price_from == null ? null : `${formatMoneyCompact(p.price_from, currency)}${p.price_to && p.price_to !== p.price_from ? ` – ${formatMoneyCompact(p.price_to, currency)}` : ""}${p.rent ? " /mo" : ""}`;
  return (
    <Card>
      <CardHeader title={<span className="flex items-center gap-2"><Building2 className="size-4 text-primary" /> Societies to suggest</span>} description="From their budget, size and preferred area" className="!pt-4" />
      <CardBody className="pt-2">
        {q.isLoading ? <Skeleton className="h-24" /> : (
          <ul className="space-y-2">{q.data!.map((p) => (
            <li key={p.id}>
              <Link href={p.best_unit ? `/app/projects/${p.id}?tower=${p.best_unit.tower_id}&unit=${p.best_unit.id}` : `/app/projects/${p.id}`} className="flex gap-3 rounded-lg border border-border p-2.5 transition-colors hover:border-primary/40 hover:bg-primary-soft/40">
                {p.cover_url ? <img src={p.cover_url} alt="" className="size-12 shrink-0 rounded-md object-cover" /> : <span className="grid size-12 shrink-0 place-items-center rounded-md bg-surface-2 text-fg-subtle"><Building2 className="size-5" /></span>}
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-[13px] font-medium">{p.name}</span>
                  <span className="block truncate text-xs text-fg-muted">{[p.where, p.fits ? `${p.fits} of ${p.available} flats fit` : `${p.available} flats free`].filter(Boolean).join(" · ")}</span>
                  {price(p) && <span className="block truncate text-xs font-medium tabular">{price(p)}</span>}
                  {p.reasons.length > 0 && <span className="mt-1 flex flex-wrap gap-1">{p.reasons.filter((r) => !/flats? fits?/.test(r)).slice(0, 3).map((r) => <span key={r} className="rounded-full border border-border bg-surface-2 px-1.5 py-px text-[10.5px] text-fg-muted">{r}</span>)}</span>}
                </span>
              </Link>
            </li>
          ))}</ul>
        )}
      </CardBody>
    </Card>
  );
}
