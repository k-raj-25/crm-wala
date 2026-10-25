"use client";
import { useQuery } from "@tanstack/react-query";
import { motion } from "framer-motion";
import { Building2, ChevronRight, LayoutGrid, List, MapPin, Plus, Search, X } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import * as React from "react";
import { Button, Card, EmptyState, ErrorState, Input, Segmented, Select, Skeleton, cn, useDebounce } from "@crm/ui";
import { PageContainer, PageHeader } from "@/components/shell/page";
import { api } from "@/lib/api";
import { useAccess } from "@/lib/queries";
import { PROJECT_KINDS, PROJECT_STAGES, STATUS, money, where } from "@/lib/realestate";
import type { Project } from "@/lib/realestate";
import { NewProjectDialog } from "./forms";
import { ProjectSkyline, StatusBar } from "./tower-art";

type View = "grid" | "list";
type Sort = "name" | "free" | "price" | "newest";
type Filters = { city: string; area: string; stage: string; kind: string; bhk: string; budget: string; free: string; sort: Sort };
const NONE: Filters = { city: "", area: "", stage: "", kind: "", bhk: "", budget: "", free: "", sort: "name" };
const ALL = "all"; // a Radix Select can't hold "", so "any" is spelled out
const BUDGETS = [5e6, 1e7, 1.5e7, 2e7, 3e7, 5e7];
const SORTS: { value: Sort; label: string }[] = [{ value: "name", label: "Name A–Z" }, { value: "free", label: "Most flats free" }, { value: "price", label: "Lowest price" }, { value: "newest", label: "Newest" }];
const VIEW_KEY = "projects-view";

const area = (p: Project) => p.locality || p.sector || "";
const stageDot = (stage: string) => (stage === "ready" ? "bg-success" : stage === "under_construction" ? "bg-warning" : "bg-info");
/** "3BHK", "3 bhk + study" and "3 BHK" are all one flat type. */
const bhkKey = (label: string) => {
  const n = label.match(/(\d+(?:\.\d)?)\s*bhk/i);
  return n ? `${n[1]} BHK` : /studio/i.test(label) ? "Studio" : /penthouse/i.test(label) ? "Penthouse" : label.trim();
};
/** Flat types a client could still get. A project with no flats loaded yet falls back to the sizes it was set up with. */
const bhksOf = (p: Project) => [...new Set((p.summary.total ? p.available_bhks ?? [] : p.sizes.map((z) => z.label)).map(bhkKey))];
const byBhk = (a: string, b: string) => (parseFloat(a) || 99) - (parseFloat(b) || 99) || a.localeCompare(b);

function StagePill({ stage }: { stage: string }) {
  const label = PROJECT_STAGES.find((x) => x[0] === stage)?.[1];
  if (!label) return null;
  return <span className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border border-border bg-surface px-2 py-0.5 text-[11px] font-semibold text-fg shadow-xs"><span className={`size-1.5 rounded-full ${stageDot(stage)}`} />{label}</span>;
}

function ProjectCard({ p, i }: { p: Project; i: number }) {
  const s = p.summary;
  const held = s.counts.on_hold ?? 0;
  return (
    <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: Math.min(i * 0.03, 0.3), duration: 0.3, ease: [0.16, 1, 0.3, 1] }}>
      <Link href={`/app/projects/${p.id}`} className="group block h-full overflow-hidden rounded-2xl border border-border bg-surface shadow-xs transition-all hover:-translate-y-0.5 hover:border-border-strong hover:shadow-md focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-[var(--ring)]">
        <div className="relative"><ProjectSkyline wide towers={p.towers} counts={s.counts} />
          <div className="absolute left-2.5 top-2.5"><StagePill stage={p.stage} /></div></div>
        <div className="space-y-2.5 p-3.5">
          <div className="min-w-0">
            <h2 className="truncate text-[15px] font-semibold tracking-tight group-hover:text-primary">{p.name}</h2>
            <p className="mt-0.5 flex items-center gap-1 truncate text-xs text-fg-muted"><MapPin className="size-3 shrink-0" /><span className="truncate">{where(p) || "No address yet"}{p.developer ? ` · ${p.developer}` : ""}</span></p>
          </div>
          <StatusBar counts={s.counts} height={6} />
          <div className="flex items-end justify-between gap-3">
            <div><span className="text-xl font-semibold leading-none tabular-nums text-success">{s.available}</span><span className="ml-1 text-xs text-fg-muted">of {s.total} free</span></div>
            <div className="text-right text-[13px] font-semibold tabular-nums">{p.starting_price ? `from ${money(p.starting_price)}` : "—"}</div>
          </div>
          <div className="flex h-5 gap-1 overflow-hidden">
            {bhksOf(p).sort(byBhk).slice(0, 3).map((b) => <span key={b} className="shrink-0 rounded-full bg-bg-subtle px-2 py-0.5 text-[11px] font-medium text-fg-muted">{b}</span>)}
            {held > 0 && <span className="ml-auto shrink-0 rounded-full px-2 py-0.5 text-[11px] font-semibold" style={{ background: STATUS.on_hold.bg, color: STATUS.on_hold.ink }}>{held} on hold</span>}
          </div>
        </div>
      </Link>
    </motion.div>
  );
}

/** One line per project, for scanning dozens at once. On a phone it folds into two lines. */
function ProjectRow({ p }: { p: Project }) {
  const s = p.summary;
  const bhks = bhksOf(p).sort(byBhk);
  return (
    <Link href={`/app/projects/${p.id}`} className="group grid grid-cols-[1fr_auto] items-center gap-x-4 gap-y-1.5 px-4 py-3 transition-colors hover:bg-surface-hover focus-visible:bg-surface-hover focus-visible:outline-none md:grid-cols-[minmax(0,2.2fr)_9.5rem_minmax(0,1.4fr)_minmax(0,1.1fr)_6.5rem_1rem]">
      <div className="min-w-0">
        <div className="flex items-center gap-2"><span className={`size-2 shrink-0 rounded-full md:hidden ${stageDot(p.stage)}`} /><h2 className="truncate text-sm font-semibold group-hover:text-primary">{p.name}</h2></div>
        <p className="mt-0.5 truncate text-xs text-fg-muted">{where(p) || "No address yet"}{p.developer ? ` · ${p.developer}` : ""}</p>
      </div>
      <div className="hidden md:block"><StagePill stage={p.stage} /></div>
      <div className="col-span-2 flex items-center gap-3 md:col-span-1">
        <StatusBar counts={s.counts} height={6} className="min-w-0 flex-1" />
        <span className="shrink-0 text-xs tabular-nums text-fg-muted"><b className="text-[13px] text-success">{s.available}</b> / {s.total} free</span>
      </div>
      <div className="hidden min-w-0 truncate text-xs text-fg-muted md:block">{bhks.length ? bhks.join(", ") : "—"}</div>
      <div className="col-start-2 row-start-1 text-right md:col-start-auto md:row-start-auto">
        <div className="text-[13px] font-semibold tabular-nums">{p.starting_price ? money(p.starting_price) : "—"}</div>
        <div className="text-[11px] text-fg-muted">{p.towers.length} tower{p.towers.length === 1 ? "" : "s"}</div>
      </div>
      <ChevronRight className="hidden size-4 text-fg-subtle transition-transform group-hover:translate-x-0.5 md:block" />
    </Link>
  );
}

function FilterSelect({ label, value, onChange, options, all, className }: { label: string; value: string; onChange: (v: string) => void; options: { value: string; label: string }[]; all: string; className?: string }) {
  return (
    <Select size="sm" ariaLabel={label} value={value || ALL} onValueChange={(v) => onChange(v === ALL ? "" : v)} options={[{ value: ALL, label: all }, ...options]}
      className={cn("w-auto shrink-0 gap-1.5 rounded-full", value && "border-primary/40 bg-primary-soft text-primary", className)} />
  );
}

export function ProjectList() {
  const { can } = useAccess();
  const sp = useSearchParams(); const router = useRouter();
  const [q, setQ] = React.useState(sp.get("q") ?? ""); const dq = useDebounce(q);
  const [f, setF] = React.useState<Filters>(() => ({ ...NONE, ...Object.fromEntries(Object.keys(NONE).map((k) => [k, sp.get(k) ?? NONE[k as keyof Filters]])) }) as Filters);
  const [view, setViewState] = React.useState<View>("grid");
  React.useEffect(() => {
    // Phones start on the list, which fits several projects on one screen; after that the last choice sticks.
    let saved: string | null = null;
    try { saved = localStorage.getItem(VIEW_KEY); } catch {}
    if (saved === "list" || (!saved && window.matchMedia("(max-width: 639px)").matches)) setViewState("list");
  }, []);
  const setView = (v: View) => { setViewState(v); try { localStorage.setItem(VIEW_KEY, v); } catch {} };
  const set = (k: keyof Filters) => (v: string) => setF((x) => ({ ...x, [k]: v, ...(k === "city" ? { area: "" } : {}) }));
  const [open, setOpen] = React.useState(sp.get("new") === "1" && can("projects.create"));

  // Filters live in the address bar, so opening a project and coming back keeps them.
  React.useEffect(() => {
    if (sp.get("new") === "1") return;
    const next = new URLSearchParams();
    if (dq) next.set("q", dq);
    (Object.keys(NONE) as (keyof Filters)[]).forEach((k) => { if (f[k] && f[k] !== NONE[k]) next.set(k, f[k]); });
    const qs = next.toString();
    if (qs !== sp.toString()) router.replace(qs ? `/app/projects?${qs}` : "/app/projects", { scroll: false });
  }, [dq, f]); // eslint-disable-line react-hooks/exhaustive-deps
  React.useEffect(() => { if (sp.get("new") === "1") router.replace("/app/projects"); }, [sp, router]);

  const list = useQuery({ queryKey: ["projects", dq], queryFn: () => api.page<Project>("/api/v1/projects", { per_page: 100, q: dq }) });
  const all = list.data?.data ?? [];

  const uniq = (xs: string[]) => [...new Set(xs.filter(Boolean))].sort((a, b) => a.localeCompare(b));
  const cities = uniq(all.map((p) => p.city ?? ""));
  const areas = uniq(all.filter((p) => !f.city || p.city === f.city).map(area));
  const kinds = PROJECT_KINDS.filter(([k]) => all.some((p) => p.kind === k));
  const bhks = [...new Set(all.flatMap(bhksOf))].sort(byBhk);

  const items = all.filter((p) =>
    (!f.city || p.city === f.city) && (!f.area || area(p) === f.area) && (!f.stage || p.stage === f.stage) && (!f.kind || p.kind === f.kind)
    && (!f.bhk || bhksOf(p).includes(f.bhk)) && (!f.budget || (p.starting_price != null && p.starting_price <= Number(f.budget))) && (!f.free || p.summary.available > 0),
  ).sort((a, b) =>
    f.sort === "free" ? b.summary.available - a.summary.available
      : f.sort === "price" ? (a.starting_price ?? Infinity) - (b.starting_price ?? Infinity)
        : f.sort === "newest" ? b.created_at.localeCompare(a.created_at) : a.name.localeCompare(b.name));
  const active = (["city", "area", "stage", "kind", "bhk", "budget", "free"] as const).filter((k) => f[k]).length;
  const narrowed = active > 0 || !!dq;
  const clear = () => { setF((x) => ({ ...NONE, sort: x.sort })); setQ(""); };
  const totals = items.reduce((a, p) => ({ units: a.units + p.summary.total, avail: a.avail + p.summary.available }), { units: 0, avail: 0 });

  return (
    <PageContainer wide>
      <PageHeader title="Projects" description="Pick a project and see every tower, every floor and every flat — what's free, held, sold or rented — at a glance."
        actions={can("projects.create") ? <Button onClick={() => setOpen(true)}><Plus /> New project</Button> : undefined} />
      {(all.length > 0 || narrowed) && (
        <div className="mb-5 space-y-3">
          <div className="flex items-center gap-2">
            <div className="min-w-0 flex-1 sm:max-w-80"><Input icon={<Search />} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search by project, builder or area" aria-label="Search projects" /></div>
            <div className="ml-auto flex shrink-0 items-center gap-2">
              <FilterSelect label="Sort projects" value={f.sort === "name" ? "" : f.sort} onChange={(v) => set("sort")(v || "name")} all="Name A–Z" options={SORTS.slice(1)} className="hidden sm:flex" />
              <Segmented size="sm" value={view} onChange={setView} options={[{ value: "grid", label: <span className="sr-only sm:not-sr-only">Cards</span>, icon: <LayoutGrid /> }, { value: "list", label: <span className="sr-only sm:not-sr-only">List</span>, icon: <List /> }]} />
            </div>
          </div>
          <div className="hide-scrollbar -mx-4 flex items-center gap-2 overflow-x-auto px-4 sm:mx-0 sm:flex-wrap sm:overflow-visible sm:px-0">
            {cities.length > 1 && <FilterSelect label="City" value={f.city} onChange={set("city")} all="All cities" options={cities.map((c) => ({ value: c, label: c }))} />}
            {areas.length > 0 && <FilterSelect label="Area" value={f.area} onChange={set("area")} all="All areas" options={areas.map((a) => ({ value: a, label: a }))} />}
            <FilterSelect label="Stage" value={f.stage} onChange={set("stage")} all="Any stage" options={PROJECT_STAGES.map(([v, l]) => ({ value: v, label: l }))} />
            {kinds.length > 1 && <FilterSelect label="Type" value={f.kind} onChange={set("kind")} all="Any type" options={kinds.map(([v, l]) => ({ value: v, label: l }))} />}
            {bhks.length > 0 && <FilterSelect label="Flat type" value={f.bhk} onChange={set("bhk")} all="Any BHK" options={bhks.map((b) => ({ value: b, label: b }))} />}
            <FilterSelect label="Budget" value={f.budget} onChange={set("budget")} all="Any budget" options={BUDGETS.map((b) => ({ value: String(b), label: `Up to ${money(b)}` }))} />
            <button type="button" aria-pressed={!!f.free} onClick={() => set("free")(f.free ? "" : "1")}
              className={cn("h-8 shrink-0 whitespace-nowrap rounded-full border px-3 text-[13px] shadow-xs transition-colors", f.free ? "border-primary/40 bg-primary-soft font-medium text-primary" : "border-border bg-surface text-fg-muted hover:border-border-strong hover:text-fg")}>
              Has flats free
            </button>
            <FilterSelect label="Sort projects" value={f.sort === "name" ? "" : f.sort} onChange={(v) => set("sort")(v || "name")} all="Name A–Z" options={SORTS.slice(1)} className="sm:hidden" />
            {narrowed && <Button size="sm" variant="ghost" className="shrink-0" onClick={clear}><X /> Clear</Button>}
            {items.length > 0 && <p className="ml-auto hidden shrink-0 text-[13px] text-fg-muted lg:block"><b className="text-fg">{items.length}</b>{narrowed ? ` of ${all.length}` : ""} projects · <b className="text-fg">{totals.units}</b> flats · <b className="text-success">{totals.avail}</b> free</p>}
          </div>
        </div>
      )}
      {list.isLoading ? <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 min-[1800px]:grid-cols-5">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-[290px] rounded-2xl" />)}</div>
        : list.isError ? <ErrorState kind="unavailable" onRetry={() => list.refetch()} />
        : !items.length ? <Card><EmptyState icon={<Building2 />} title={narrowed ? "No projects match" : "Add your first project"}
            description={narrowed ? "Try a different search, or loosen a filter." : "Create a project, tell us how many floors and flats it has, and we'll draw the building for you."}
            action={narrowed ? <Button variant="secondary" onClick={clear}><X /> Clear filters</Button> : can("projects.create") ? <Button onClick={() => setOpen(true)}><Plus /> New project</Button> : undefined} /></Card>
        : view === "list"
          ? <Card className="overflow-hidden p-0">
              <div className="hidden grid-cols-[minmax(0,2.2fr)_9.5rem_minmax(0,1.4fr)_minmax(0,1.1fr)_6.5rem_1rem] gap-x-4 border-b border-border px-4 py-2 text-[11px] font-medium uppercase tracking-wide text-fg-subtle md:grid">
                <span>Project</span><span>Stage</span><span>Flats</span><span>Types free</span><span className="text-right">From</span><span />
              </div>
              <div className="divide-y divide-border">{items.map((p) => <ProjectRow key={p.id} p={p} />)}</div>
            </Card>
          : <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 min-[1800px]:grid-cols-5">{items.map((p, i) => <ProjectCard key={p.id} p={p} i={i} />)}</div>}
      <NewProjectDialog open={open} onOpenChange={setOpen} />
    </PageContainer>
  );
}
