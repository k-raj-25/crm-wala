"use client";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Building2, GitCompare, MapPin, Plus, School, Search } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { Badge, Button, Dialog, DialogContent, EmptyState, ErrorState, Input, Skeleton } from "@crm/ui";
import { PageContainer, PageHeader } from "@/components/shell/page";
import { api } from "@/lib/api";
import { SECTION_INFO, useLearnItems } from "@/lib/learn";
import { useAccess } from "@/lib/queries";
import { PROJECT_KINDS, PROJECT_STAGES, money, type Project } from "@/lib/realestate";
import { ItemEditor, LearnList } from "./learn";

const stageLabel = (s: string) => PROJECT_STAGES.find(([k]) => k === s)?.[1] ?? s;
const kindLabel = (s: string) => PROJECT_KINDS.find(([k]) => k === s)?.[1] ?? s;
const place = (p: Project) => [p.sector, p.locality, p.region, p.city].filter(Boolean).join(", ");

/** /app/learn/societies: the societies and projects already in the CRM (nothing copied), each with the team's notes about it,
 *  plus general guides on judging a society. Details are edited on the project page, as before. */
export function SocietyKnowledgePage() {
  const { can } = useAccess();
  const [term, setTerm] = React.useState("");
  const [deb, setDeb] = React.useState("");
  React.useEffect(() => { const t = window.setTimeout(() => setDeb(term.trim()), 250); return () => window.clearTimeout(t); }, [term]);
  const projects = useQuery({ queryKey: ["learn", "societies", deb], enabled: can("projects.read"), queryFn: () => api.page<Project>("/api/v1/projects", { q: deb, per_page: 60, sort: "name" }), staleTime: 60_000 });
  const notes = useLearnItems("society");
  const [open, setOpen] = React.useState<Project | null>(null);
  const [adding, setAdding] = React.useState(false);
  const manage = !!notes.data?.meta.can_manage;
  const noteCount = (id: string) => notes.data?.items.filter((i) => i.project_id === id).length ?? 0;
  const all = useQuery({ queryKey: ["learn", "societies", "names"], enabled: manage && can("projects.read"), queryFn: () => api.page<Project>("/api/v1/projects", { per_page: 200, sort: "name" }), staleTime: 60_000 });
  const names = (all.data?.data ?? []).map((p) => ({ id: p.id, name: p.name }));
  return (
    <PageContainer>
      <PageHeader title="Society Knowledge" description={SECTION_INFO.society.blurb}
        back={<Link href="/app/learn" className="mb-3 inline-flex items-center gap-1 text-[0.8125rem] font-medium text-fg-muted hover:text-fg">← Learn & Grow</Link>}
        actions={manage ? <Button onClick={() => setAdding(true)}><Plus /> Add society note</Button> : undefined}
        more={<Button variant="secondary" asChild><Link href="/app/compare?tab=societies"><GitCompare /> Compare societies</Link></Button>} />

      {can("projects.read") && (
        <section aria-label="Societies and projects" className="mb-8">
          <div className="mb-3 flex flex-col gap-2 sm:flex-row sm:items-center">
            <h2 className="whitespace-nowrap text-sm font-semibold sm:mr-auto">Societies and projects{projects.data ? <span className="font-normal text-fg-subtle"> · {projects.data.meta.total}</span> : null}</h2>
            <div className="w-full sm:w-80 sm:shrink-0"><Input icon={<Search />} value={term} onChange={(e) => setTerm(e.target.value)} placeholder="Search by name, builder or area" aria-label="Search societies" /></div>
          </div>
          {projects.error ? <ErrorState compact onRetry={() => projects.refetch()} />
            : !projects.data ? <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-28 rounded-2xl" />)}</div>
            : !projects.data.data.length ? (deb ? <p className="py-6 text-center text-sm text-fg-muted">No society matches “{deb}”.</p>
              : <EmptyState icon={<Building2 />} title="No societies yet" description="Societies come from your Projects. Add a project and it shows here with its details." action={can("projects.create") ? <Button asChild><Link href="/app/projects?new=1"><Plus /> Add a project</Link></Button> : undefined} />)
            : (
              <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {projects.data.data.map((p) => (
                  <li key={p.id}>
                    <button type="button" onClick={() => setOpen(p)} className="flex h-full w-full gap-3 rounded-2xl border border-border bg-surface p-3.5 text-left transition-colors hover:border-border-strong hover:bg-surface-hover">
                      {p.cover_url ? <img src={p.cover_url} alt="" loading="lazy" className="size-14 shrink-0 rounded-xl object-cover" /> : <span className="flex size-14 shrink-0 items-center justify-center rounded-xl bg-primary-soft text-primary"><School className="size-6" /></span>}
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-sm font-semibold" translate="no">{p.name}</span>
                        {p.developer && <span className="block truncate text-[0.8125rem] text-fg-muted" translate="no">by {p.developer}</span>}
                        {place(p) && <span className="mt-0.5 flex items-center gap-1 truncate text-xs text-fg-subtle"><MapPin className="size-3 shrink-0" /><span className="truncate" translate="no">{place(p)}</span></span>}
                        <span className="mt-1.5 flex flex-wrap gap-1"><Badge tone="neutral">{stageLabel(p.stage)}</Badge>{noteCount(p.id) > 0 && <Badge tone="primary">{noteCount(p.id)} note{noteCount(p.id) === 1 ? "" : "s"}</Badge>}</span>
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          {projects.data && projects.data.meta.total > projects.data.data.length && <p className="mt-2 text-xs text-fg-subtle">Showing {projects.data.data.length} of {projects.data.meta.total}. Search to find the rest.</p>}
        </section>
      )}

      <section aria-label="Guides and notes">
        <h2 className="mb-1 text-sm font-semibold">Guides and notes</h2>
        <p className="mb-3 text-[0.8125rem] text-fg-muted">How to judge a society, area guides, and what the team knows about each society.</p>
        <LearnList section="society" q={notes} onAdd={() => setAdding(true)} />
      </section>

      {open && <SocietyDetails p={open} manage={manage} names={names} onClose={() => setOpen(null)} />}
      {adding && notes.data && <ItemEditor section="society" categories={notes.data.meta.categories} projects={names} onClose={() => setAdding(false)} />}
    </PageContainer>
  );
}

function SocietyDetails({ p, manage, names, onClose }: { p: Project; manage: boolean; names: { id: string; name: string }[]; onClose: () => void }) {
  const notes = useLearnItems("society", p.id);
  const [adding, setAdding] = React.useState(false);
  const facts: [string, React.ReactNode][] = ([
    ["Builder", p.developer], ["Type", kindLabel(p.kind)], ["Stage", stageLabel(p.stage)], ["Where", place(p) || p.address], ["RERA", p.rera_id],
    ["Possession", p.possession_date ? new Date(p.possession_date).toLocaleDateString("en-IN", { month: "short", year: "numeric" }) : null],
    ["Starting price", p.starting_price ? money(p.starting_price) : null], ["Flats", p.summary ? `${p.summary.available} available of ${p.summary.total}` : null],
    ["Sizes", p.sizes?.length ? p.sizes.map((s) => s.label).join(", ") : p.available_bhks?.join(", ")],
  ] as [string, React.ReactNode][]).filter(([, v]) => v);
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent size="xl" title={<span translate="no">{p.name}</span>} description="Details come from the project page. Notes below are the team's own.">
        <div className="space-y-5">
          <dl className="grid grid-cols-2 gap-x-4 gap-y-3 rounded-xl bg-bg-subtle p-4 sm:grid-cols-3">
            {facts.map(([k, v]) => <div key={k} className="min-w-0"><dt className="text-xs text-fg-subtle">{k}</dt><dd className="truncate text-sm font-medium" translate="no">{v}</dd></div>)}
          </dl>
          {p.amenities?.length > 0 && <div><p className="mb-1.5 text-xs font-semibold uppercase tracking-wider text-fg-subtle">Amenities</p><div className="flex flex-wrap gap-1.5">{p.amenities.map((a) => <Badge key={a} tone="outline">{a}</Badge>)}</div></div>}
          {p.description && <p className="whitespace-pre-wrap text-sm text-fg-muted" translate="no">{p.description}</p>}
          <div>
            <div className="mb-2 flex items-center justify-between gap-2"><p className="text-sm font-semibold">Team notes</p>{manage && <Button size="sm" variant="secondary" onClick={() => setAdding(true)}><Plus /> Add note</Button>}</div>
            <LearnList section="society" q={notes} projectId={p.id} compact />
          </div>
          <div className="flex flex-wrap gap-2 border-t border-border pt-4">
            <Button asChild><Link href={`/app/projects/${p.id}`}>Open project <ArrowRight /></Link></Button>
            <Button variant="secondary" asChild><Link href="/app/compare?tab=societies"><GitCompare /> Compare with others</Link></Button>
          </div>
        </div>
        {adding && notes.data && <ItemEditor section="society" categories={notes.data.meta.categories} projectId={p.id} projects={names} onClose={() => setAdding(false)} />}
      </DialogContent>
    </Dialog>
  );
}
