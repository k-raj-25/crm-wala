"use client";
import { keepPreviousData, useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { ArrowUpRight, Building2, ChevronRight, FileUp, LayoutGrid, List, MapPin, Plus, Search, X } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import * as React from "react";
import { Button, Card, EmptyState, ErrorState, Input, Segmented, Skeleton, cn, useDebounce } from "@crm/ui";
import { FilterPill, LocationPill } from "@/components/places/place-filters";
import { PageContainer, PageHeader } from "@/components/shell/page";
import { api } from "@/lib/api";
import { PLACE_PARAMS, placeFrom, usePlaces } from "@/lib/places";
import type { PlaceSelection } from "@/lib/places";
import { useAccess, useCustomFields } from "@/lib/queries";
import { PROJECT_KINDS, PROJECT_STAGES, STATUS, money, where } from "@/lib/realestate";
import type { Project } from "@/lib/realestate";
import { NewProjectDialog } from "./forms";
import { PinIconButton, PinnedStrip } from "./pin-society";
import { ProjectSkyline, StatusBar } from "./tower-art";

type View = "grid" | "list";
type Sort = "name" | "free" | "price" | "newest";
type Filters = { stage: string; kind: string; bhk: string; budget: string; free: string; sort: Sort };
const NONE: Filters = { stage: "", kind: "", bhk: "", budget: "", free: "", sort: "name" };
const SORT_PARAM: Record<Sort, string> = { name: "name", free: "-free", price: "price", newest: "-created_at" };
const PAGE = 48;
const BUDGETS = [5e6, 1e7, 1.5e7, 2e7, 3e7, 5e7];
const SORTS: { value: Sort; label: string }[] = [{ value: "name", label: "Name A–Z" }, { value: "free", label: "Most flats free" }, { value: "price", label: "Lowest price" }, { value: "newest", label: "Newest" }];
const VIEW_KEY = "projects-view";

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
  return <span className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border border-border bg-surface px-2 py-0.5 text-[0.6875rem] font-semibold text-fg shadow-xs"><span className={`size-1.5 rounded-full ${stageDot(stage)}`} />{label}</span>;
}

/** Card colours, picked by stage. They stay the same in light and dark, like printed cards. */
const CARD = {
  indigo: { art: "linear-gradient(160deg,#b4a3fb 0%,#7463f2 45%,#3a2fbf 100%)", body: "linear-gradient(180deg,#27227d 0%,#18164c 55%,#0f0e2e 100%)", ink: "text-white", muted: "text-white/60", chip: "bg-white/10 text-white/85" },
  rose: { art: "linear-gradient(160deg,#f7ab93 0%,#e2637a 55%,#a6346b 100%)", body: "linear-gradient(180deg,#f3f3f6 0%,#dedee4 55%,#a8a8b2 100%)", ink: "text-slate-900", muted: "text-slate-600", chip: "bg-slate-900/[.06] text-slate-700" },
  steel: { art: "linear-gradient(160deg,#eef2f7 0%,#aebdd0 50%,#5c6e88 100%)", body: "linear-gradient(180deg,#1e232c 0%,#151920 60%,#0d1015 100%)", ink: "text-white", muted: "text-white/55", chip: "bg-white/10 text-white/80" },
};
const CARD_BY_STAGE: Record<string, keyof typeof CARD> = { ready: "indigo", under_construction: "rose", upcoming: "steel" };
/** The panel's top edge steps down on the right, like a folder tab. Drawn as a mask so the panel keeps its gradient. */
const TAB = `url("data:image/svg+xml,${encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="150" height="40"><path d="M0 0H10C22 0 24 4 27 11C30 18 33 22 46 22H136Q150 22 150 36V40H0Z"/></svg>')}")`;
const TAB_MASK: React.CSSProperties = {
  maskImage: `${TAB},linear-gradient(#000,#000),linear-gradient(#000,#000)`, WebkitMaskImage: `${TAB},linear-gradient(#000,#000),linear-gradient(#000,#000)`,
  maskPosition: "right top,left bottom,left top", WebkitMaskPosition: "right top,left bottom,left top",
  maskSize: "150px 40px,100% calc(100% - 40px),calc(100% - 150px) 40px", WebkitMaskSize: "150px 40px,100% calc(100% - 40px),calc(100% - 150px) 40px",
  maskRepeat: "no-repeat", WebkitMaskRepeat: "no-repeat",
};

/** A card topped by the society's photo (or its towers when there's no photo yet). It stays still: no entrance or hover motion. */
function ProjectCard({ p, i }: { p: Project; i: number }) {
  const s = p.summary;
  const held = s.counts.on_hold ?? 0;
  const c = CARD[CARD_BY_STAGE[p.stage] ?? (["indigo", "rose", "steel"] as const)[i % 3]];
  const types = bhksOf(p).sort(byBhk).slice(0, 3);
  // Every card is as tall as the tallest one (the grid uses equal rows); the panel grows to fill, so a card without a
  // BHK row keeps the same height. Photo first, then the panel tucked 30px up under it. The panel's text starts below
  // the folder-tab step (22px down on the right) so a long name is never clipped by it.
  return (
    <div className="relative flex flex-col">
    <Link href={`/app/projects/${p.id}`} style={{ background: c.art }} title={`${s.available} of ${s.total} flats free`}
      className="group relative flex flex-1 flex-col overflow-hidden rounded-[11px] shadow-md ring-1 ring-black/5 hover:shadow-xl focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-[var(--ring)] dark:ring-white/10">
      <div aria-hidden className="h-[170px] shrink-0 overflow-hidden">
        {p.cover_url ? <img src={p.cover_url} alt="" loading="lazy" className="size-full object-cover" /> : <ProjectSkyline wide towers={p.towers} counts={s.counts} className="h-full" />}
      </div>
      <div className="absolute left-3 top-3 z-10"><StagePill stage={p.stage} /></div>
      <div style={{ ...TAB_MASK, background: c.body }} className={`relative -mt-[30px] flex flex-1 flex-col gap-3 px-4 pb-4 pt-7 ${c.ink}`}>
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h2 className="line-clamp-2 text-[1.375rem] font-semibold leading-tight tracking-tight">{p.name}</h2>
            <p className={`mt-1 flex items-center gap-1 truncate text-xs ${c.muted}`}><MapPin className="size-3 shrink-0" /><span className="truncate">{where(p) || "No address yet"}{p.developer ? ` · ${p.developer}` : ""}</span></p>
          </div>
          <ArrowUpRight className={`mt-1.5 size-4 shrink-0 ${c.muted}`} />
        </div>
        <div className="space-y-2.5">
          <StatusBar still counts={s.counts} height={5} />
          <span className="sr-only">{s.available} of {s.total} flats free</span>
          <div className="flex items-baseline justify-between gap-3 text-[0.8125rem]">
            <span className="font-semibold tabular-nums">{p.starting_price ? `from ${money(p.starting_price)}` : "No price yet"}</span>
            <span className={`text-xs ${c.muted}`}>{p.towers.length} tower{p.towers.length === 1 ? "" : "s"}</span>
          </div>
          {(types.length > 0 || held > 0) && <div className="flex h-5 gap-1 overflow-hidden">
            {types.map((b) => <span key={b} className={`shrink-0 whitespace-nowrap rounded-full px-2 py-0.5 text-[0.6875rem] font-medium ${c.chip}`}>{b}</span>)}
            {held > 0 && <span className="ml-auto shrink-0 whitespace-nowrap rounded-full px-2 py-0.5 text-[0.6875rem] font-semibold" style={{ background: STATUS.on_hold.bg, color: STATUS.on_hold.ink }}>{held} on hold</span>}
          </div>}
        </div>
      </div>
    </Link>
    <PinIconButton p={p} onDark className="absolute right-3 top-3 z-20" />
    </div>
  );
}

/** One line per project, for scanning dozens at once. On a phone it folds into two lines. */
function ProjectRow({ p }: { p: Project }) {
  const s = p.summary;
  const bhks = bhksOf(p).sort(byBhk);
  return (
    <div className="relative">
    <Link data-row href={`/app/projects/${p.id}`} className="group grid pr-12 md:pr-12 grid-cols-[1fr_auto] items-center gap-x-4 gap-y-1.5 px-4 py-2.5 transition-colors md:py-2 hover:bg-surface-hover focus-visible:bg-surface-hover focus-visible:outline-none md:grid-cols-[minmax(0,2.2fr)_9.5rem_minmax(0,1.4fr)_minmax(0,1.1fr)_6.5rem_1rem]">
      <div className="min-w-0">
        <div className="flex items-center gap-2"><span className={`size-2 shrink-0 rounded-full md:hidden ${stageDot(p.stage)}`} /><h2 className="truncate text-sm font-semibold group-hover:text-primary">{p.name}</h2></div>
        <p className="mt-0.5 truncate text-xs text-fg-muted">{where(p) || "No address yet"}{p.developer ? ` · ${p.developer}` : ""}</p>
      </div>
      <div className="hidden md:block"><StagePill stage={p.stage} /></div>
      <div className="col-span-2 flex items-center gap-3 md:col-span-1">
        <StatusBar still counts={s.counts} height={6} className="min-w-0 flex-1" />
        <span className="shrink-0 text-xs tabular-nums text-fg-muted"><b className="text-[0.8125rem] text-success">{s.available}</b> / {s.total} free</span>
      </div>
      <div className="hidden min-w-0 truncate text-xs text-fg-muted md:block">{bhks.length ? bhks.join(", ") : "—"}</div>
      <div className="col-start-2 row-start-1 text-right md:col-start-auto md:row-start-auto">
        <div className="text-[0.8125rem] font-semibold tabular-nums">{p.starting_price ? money(p.starting_price) : "—"}</div>
        <div className="text-[0.6875rem] text-fg-muted">{p.towers.length} tower{p.towers.length === 1 ? "" : "s"}</div>
      </div>
      <ChevronRight className="hidden size-4 text-fg-subtle transition-transform group-hover:translate-x-0.5 md:block" />
    </Link>
    <PinIconButton p={p} className="absolute right-2 top-1/2 -translate-y-1/2" />
    </div>
  );
}

export function ProjectList() {
  const { can, has } = useAccess();
  // Managers and sales reps see only the projects the owner assigned them (Settings > Project access).
  const limited = useQuery({ queryKey: ["project-access"], staleTime: 5 * 60_000, enabled: has("advanced_permissions"), queryFn: () => api.get<{ limited: boolean }>("/api/v1/project-access/settings") }).data?.limited;
  const sp = useSearchParams(); const router = useRouter();
  const [q, setQ] = React.useState(sp.get("q") ?? ""); const dq = useDebounce(q);
  // Every filter lives in the address bar, so opening a project and coming back keeps them. Place filters (country…sector,
  // project) and custom-field filters (cf_<key>) sit next to the fixed ones.
  const [f, setF] = React.useState<Record<string, string>>(() => ({ ...NONE, ...Object.fromEntries([...sp.entries()].filter(([k]) => k in NONE || (PLACE_PARAMS as readonly string[]).includes(k) || k.startsWith("cf_"))) }));
  const [view, setViewState] = React.useState<View>("grid");
  React.useEffect(() => {
    // Phones start on the list, which fits several projects on one screen; after that the last choice sticks.
    let saved: string | null = null;
    try { saved = localStorage.getItem(VIEW_KEY); } catch {}
    if (saved === "list" || (!saved && window.matchMedia("(max-width: 639px)").matches)) setViewState("list");
  }, []);
  const setView = (v: View) => { setViewState(v); try { localStorage.setItem(VIEW_KEY, v); } catch {} };
  const set = (k: string) => (v: string) => setF((x) => ({ ...x, [k]: v }));
  const place = placeFrom((k) => f[k] || null);
  const setPlace = (next: PlaceSelection) => setF((x) => ({ ...Object.fromEntries(Object.entries(x).filter(([k]) => !(PLACE_PARAMS as readonly string[]).includes(k))), ...next }));
  const [open, setOpen] = React.useState(sp.get("new") === "1" && can("projects.create"));

  React.useEffect(() => {
    if (sp.get("new") === "1") return;
    const next = new URLSearchParams();
    if (dq) next.set("q", dq);
    Object.entries(f).forEach(([k, v]) => { if (v && v !== NONE[k as keyof Filters]) next.set(k, v); });
    const qs = next.toString();
    if (qs !== sp.toString()) router.replace(qs ? `/app/projects?${qs}` : "/app/projects", { scroll: false });
  }, [dq, f]); // eslint-disable-line react-hooks/exhaustive-deps
  React.useEffect(() => { if (sp.get("new") === "1") router.replace("/app/projects"); }, [sp, router]);

  // Filtering, sorting and paging happen on the server, so a workspace with hundreds of projects stays quick.
  const params: Record<string, string> = Object.fromEntries(Object.entries({ ...f, q: dq, sort: SORT_PARAM[f.sort as Sort] ?? "name" }).filter(([, v]) => v));
  const list = useInfiniteQuery({
    queryKey: ["projects", "list", params], initialPageParam: 1, placeholderData: keepPreviousData,
    queryFn: ({ pageParam }) => api.page<Project>("/api/v1/projects", { ...params, page: pageParam, per_page: PAGE }),
    getNextPageParam: (last) => (last.meta.page < last.meta.pages ? last.meta.page + 1 : undefined),
  });
  const totals = useQuery({ queryKey: ["projects", "totals", params], placeholderData: keepPreviousData, queryFn: () => api.get<{ projects: number; units: number; available: number }>("/api/v1/projects/totals", params) });
  const anyProjects = useQuery({ queryKey: ["projects", "any"], queryFn: () => api.page<Project>("/api/v1/projects", { per_page: 1 }), staleTime: 60_000 });
  const items = list.data?.pages.flatMap((pg) => pg.data) ?? [];
  const total = list.data?.pages[0]?.meta.total ?? 0;
  const facets = usePlaces(place, { bhks: true }).data;
  const bhks = facets?.bhks ?? [];
  const customDefs = (useCustomFields("project").data ?? []).filter((d) => has("custom_fields") && ["dropdown", "radio", "multi_select", "checkbox"].includes(d.field_type));

  const active = Object.entries(f).filter(([k, v]) => v && k !== "sort").length;
  const narrowed = active > 0 || !!dq;
  const clear = () => { setF((x) => ({ ...NONE, sort: x.sort })); setQ(""); };
  const hasAny = (anyProjects.data?.meta.total ?? 0) > 0;

  return (
    <PageContainer>
      <PageHeader title="Projects"
        more={can("projects.create") && can("data.import") ? <Button variant="secondary" asChild><Link href="/app/settings/data?import=projects"><FileUp /> Import</Link></Button> : undefined} actions={can("projects.create") ? <Button onClick={() => setOpen(true)}><Plus /> New project</Button> : undefined} />
      {(hasAny || narrowed) && (
        <div className="mb-5 space-y-3">
          <div className="flex items-center gap-2">
            <div className="min-w-0 flex-1 sm:max-w-80"><Input icon={<Search />} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search by project, builder or area" aria-label="Search projects" /></div>
            <div className="ml-auto flex shrink-0 items-center gap-2">
              <FilterPill label="Sort projects" value={f.sort === "name" ? "" : f.sort} onChange={(v) => set("sort")(v || "name")} all="Name A–Z" options={SORTS.slice(1)} className="hidden sm:flex" />
              <Segmented size="sm" value={view} onChange={setView} options={[{ value: "grid", label: <span className="sr-only sm:not-sr-only">Cards</span>, icon: <LayoutGrid /> }, { value: "list", label: <span className="sr-only sm:not-sr-only">List</span>, icon: <List /> }]} />
            </div>
          </div>
          <div className="hide-scrollbar -mx-4 flex items-center gap-2 overflow-x-auto px-4 sm:mx-0 sm:flex-wrap sm:overflow-visible sm:px-0">
            <LocationPill sel={place} onChange={setPlace} bhks />
            <FilterPill label="Stage" value={f.stage} onChange={set("stage")} all="Any stage" options={PROJECT_STAGES.map(([v, l]) => ({ value: v, label: l }))} />
            <FilterPill label="Type" value={f.kind} onChange={set("kind")} all="Any type" options={PROJECT_KINDS.map(([v, l]) => ({ value: v, label: l }))} />
            {bhks.length > 0 && <FilterPill label="Flat type" value={f.bhk} onChange={set("bhk")} all="Any BHK" options={bhks.map((b) => ({ value: b, label: b }))} />}
            <FilterPill label="Budget" value={f.budget} onChange={set("budget")} all="Any budget" options={BUDGETS.map((b) => ({ value: String(b), label: `Up to ${money(b)}` }))} />
            <button type="button" aria-pressed={!!f.free} onClick={() => set("free")(f.free ? "" : "1")}
              className={cn("h-8 shrink-0 whitespace-nowrap rounded-full border px-3 text-[0.8125rem] shadow-xs transition-colors", f.free ? "border-primary/40 bg-primary-soft font-medium text-primary" : "border-border bg-surface text-fg-muted hover:border-border-strong hover:text-fg")}>
              Has flats free
            </button>
            {customDefs.map((d) => (
              <FilterPill key={d.id} label={d.label} value={f[`cf_${d.key}`] ?? ""} onChange={set(`cf_${d.key}`)} all={`${d.label}: any`}
                options={d.field_type === "checkbox" ? [{ value: "true", label: `${d.label}: yes` }, { value: "false", label: `${d.label}: no` }] : d.options.map((o) => ({ value: o, label: o }))} />
            ))}
            <FilterPill label="Sort projects" value={f.sort === "name" ? "" : f.sort} onChange={(v) => set("sort")(v || "name")} all="Name A–Z" options={SORTS.slice(1)} className="sm:hidden" />
            {narrowed && <Button size="sm" variant="ghost" className="shrink-0" onClick={clear}><X /> Clear</Button>}
            {totals.data && totals.data.projects > 0 && <p className="ml-auto hidden shrink-0 text-[0.8125rem] text-fg-muted lg:block"><b className="text-fg">{totals.data.projects}</b>{narrowed && anyProjects.data ? ` of ${anyProjects.data.meta.total}` : ""} projects · <b className="text-fg">{totals.data.units}</b> flats · <b className="text-success">{totals.data.available}</b> free</p>}
          </div>
        </div>
      )}
      <PinnedStrip />
      {list.isLoading ? <div className="grid gap-4 grid-cols-[repeat(auto-fill,minmax(min(100%,21rem),23.75rem))]">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-[300px] rounded-[11px]" />)}</div>
        : list.isError ? <ErrorState kind="unavailable" onRetry={() => list.refetch()} />
        : !items.length ? <Card><EmptyState icon={<Building2 />} title={narrowed ? "No projects match" : limited ? "No projects assigned to you yet" : "Add your first project"}
            description={narrowed ? "Try a different search, or loosen a filter." : limited ? "The owner chooses which projects you work on. Ask them to assign you some. Meanwhile, every flat is on the Inventory page to look at." : "Create a project, tell us how many floors and flats it has, and we'll draw the building for you."}
            action={narrowed ? <Button variant="secondary" onClick={clear}><X /> Clear filters</Button> : limited ? <Button variant="secondary" asChild><Link href="/app/inventory">Open inventory</Link></Button> : can("projects.create") ? <Button onClick={() => setOpen(true)}><Plus /> New project</Button> : undefined}
            secondary={!narrowed && !limited && can("projects.create") && can("data.import") ? <Button variant="secondary" asChild><Link href="/app/settings/data?import=projects"><FileUp /> Import from a spreadsheet</Link></Button> : undefined} /></Card>
        : view === "list"
          ? <Card className="overflow-hidden p-0" data-table="projects">
              <div className="hidden grid-cols-[minmax(0,2.2fr)_9.5rem_minmax(0,1.4fr)_minmax(0,1.1fr)_6.5rem_1rem] gap-x-4 border-b border-border px-4 py-2 text-[0.6875rem] font-medium uppercase tracking-wide text-fg-subtle md:grid">
                <span>Project</span><span>Stage</span><span>Flats</span><span>Types free</span><span className="text-right">From</span><span />
              </div>
              <div className="divide-y divide-border">{items.map((p) => <ProjectRow key={p.id} p={p} />)}</div>
            </Card>
          : <div className="grid auto-rows-fr gap-4 grid-cols-[repeat(auto-fill,minmax(min(100%,21rem),23.75rem))]">{items.map((p, i) => <ProjectCard key={p.id} p={p} i={i} />)}</div>}
      {list.hasNextPage && (
        <div className="mt-5 flex flex-col items-center gap-1.5">
          <Button variant="secondary" loading={list.isFetchingNextPage} onClick={() => list.fetchNextPage()}>Show more projects</Button>
          <p className="text-xs text-fg-muted">Showing {items.length} of {total}</p>
        </div>
      )}
      <NewProjectDialog open={open} onOpenChange={setOpen} />
    </PageContainer>
  );
}
