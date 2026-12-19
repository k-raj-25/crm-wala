"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { motion } from "framer-motion";
import { ArrowRight, BarChart3, Building2, Check, ChevronDown, ChevronLeft, EyeOff, ChevronRight, Download, FileText, Info, Layers, LayoutGrid, List, MapPin, MoreHorizontal, Pencil, Plus, Rows3, Scale, Search, Trash2, Wand2 } from "lucide-react";
import Link from "next/link";
import { useParams, usePathname, useRouter, useSearchParams } from "next/navigation";
import * as React from "react";
import { useFilterToast } from "@/lib/use-filter-toast";
import { ApiError, Badge, Popover, PopoverContent, PopoverTrigger, BarsChart, Button, Card, ConfirmDialog, DonutChart, DropdownContent, DropdownItem, DropdownMenu, DropdownTrigger, EmptyState, ErrorState, Input, NativeSelect, Segmented, Skeleton, Tooltip, cn, formatMoneyCompact, useTheme, useToast, ColumnsPicker, ColumnsScope, Td, Th, useColumnPrefs, formatMoney } from "@crm/ui";
import { ListingWriter } from "@/components/ai/listing-writer";
import { SocietyCompareButton } from "@/components/compare/society-compare";
import { ShareSocietyButton } from "@/components/society/share-society";
import { TeamChatButton } from "@/components/chat/share";
import { PageContainer } from "@/components/shell/page";
import { useAiFeature } from "@/lib/ai";
import { api } from "@/lib/api";
import { MAX_COMPARE, compare, useCompare } from "@/lib/compare";
import { navigate } from "@/components/shell/pending-nav";
import { useAccess } from "@/lib/queries";
import { AVAILABLE, PROJECT_KINDS, PROJECT_STAGES, STATUS, STATUS_ORDER, floorLabel, priceLine, where } from "@/lib/realestate";
import type { Building, Project, Summary, UnitMini, UnitStatus } from "@/lib/realestate";
import { AddFloorsDialog, AddTowerDialog, AddUnitDialog } from "./forms";
import { EditDetailsDialog, ProjectCover, ProjectDetailsDialog } from "./details";
import { BuildingView, NO_SPOT, REMOVABLE, Sky, StatusLegend, fitsSpot, isSpotting } from "./building";
import type { Spot } from "./building";
import { AiMarkBadge } from "@/components/ai/ai-mark";
import { TowerArt } from "./tower-art";
import { UnitDrawer } from "./unit-drawer";
import { PinSocietyButton } from "./pin-society";

type View = "building" | "list" | "analytics";

export function ProjectView() {
  const { id } = useParams<{ id: string }>();
  const sp = useSearchParams();
  const router = useRouter();
  const path = usePathname();
  const toast = useToast();
  const { can } = useAccess();
  const canEdit = can("units.update");
  const canEditProject = can("projects.update");
  const [spot, setSpot] = React.useState<Spot>(NO_SPOT);
  const [unitId, setUnitId] = React.useState<string | null>(sp.get("unit"));
  // ?edit=details (from the comparison page) opens the details form straight away
  const [dialog, setDialog] = React.useState<null | "tower" | "floors" | "unit" | "delete" | "details" | "info">(sp.get("edit") === "details" ? "details" : null);
  const [flash, setFlash] = React.useState<number | null>(null);
  const writer = useAiFeature("writer"); const [writing, setWriting] = React.useState(false);
  const floorEls = React.useRef(new Map<number, HTMLElement>());
  const strip = React.useRef<HTMLDivElement>(null);
  // the tower row scrolls sideways like the Reports tabs: hidden scrollbar, an arrow button at each end
  const [edge, setEdge] = React.useState({ start: true, end: true });
  // only store a change: a fresh object every time would re-render the page in a loop and block switching towers
  const updateEdge = React.useCallback(() => { const el = strip.current; if (!el) return; const start = el.scrollLeft <= 1, end = el.scrollLeft + el.clientWidth >= el.scrollWidth - 1; setEdge((e) => (e.start === start && e.end === end ? e : { start, end })); }, []);
  const scrollBy = (dir: 1 | -1) => strip.current?.scrollBy({ left: dir * strip.current.clientWidth * 0.7, behavior: "smooth" });
  const arrowCls = "grid size-8 shrink-0 place-items-center rounded-full border border-border bg-surface text-fg-muted shadow-xs transition-opacity hover:text-fg disabled:pointer-events-none disabled:opacity-30";
  const titleEnd = React.useRef<HTMLDivElement>(null); const [scrolledPast, setScrolledPast] = React.useState(false);
  // Hide on the sticky bar lasts until you scroll back up to the title; coming down again shows it
  const [barHidden, setBarHidden] = React.useState(false);
  const [switching, setSwitching] = React.useState(false); // the tower list is open: keep the bar up even if the page shifts under it
  React.useEffect(() => { if (!scrolledPast) setBarHidden(false); }, [scrolledPast]);
  const showBar = scrolledPast || switching;
  React.useEffect(() => {
    const el = titleEnd.current; if (!el) return;
    const io = new IntersectionObserver(([e]) => setScrolledPast(!e.isIntersecting && e.boundingClientRect.top < 120), { rootMargin: "-120px 0px 0px 0px" });
    io.observe(el); return () => io.disconnect();
  }, []);
  const [picking, setPicking] = React.useState(false);
  const cmpList = useCompare();
  const picked = React.useMemo(() => new Set(cmpList.map((f) => f.id)), [cmpList]);
  const pickRef = React.useRef<(id: string) => void>(() => {});
  const pickStable = React.useCallback((uid: string) => pickRef.current(uid), []); // stable, so the memoised flat tiles don't all re-render
  // Floor-editing mode: add one flat to a floor, or take one off (only flats nobody is holding, buying or living in)
  const qc = useQueryClient();
  const canShape = can("units.create") && can("units.delete");
  const [shaping, setShaping] = React.useState(false);
  const [adding, setAdding] = React.useState<number | null>(null);
  const [removing, setRemoving] = React.useState<UnitMini | null>(null);
  const removeRef = React.useRef<(id: string) => void>(() => {});
  const removeStable = React.useCallback((uid: string) => removeRef.current(uid), []);

  const unitProbe = useQuery({ queryKey: ["unit", sp.get("unit")], enabled: !!sp.get("unit") && !sp.get("tower"), queryFn: () => api.get<{ tower_id: string }>(`/api/v1/units/${sp.get("unit")}`) });
  const project = useQuery({ queryKey: ["project", id], queryFn: () => api.get<Project>(`/api/v1/projects/${id}`) });
  // natural order: Tower A, Tower B, … Tower D-02 before Tower D-10
  const towers = React.useMemo(() => [...(project.data?.towers ?? [])].sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: "base" })), [project.data?.towers]);
  const towerId = towers.find((t) => t.id === (sp.get("tower") ?? unitProbe.data?.tower_id))?.id ?? towers[0]?.id;
  const view = (["building", "list", "analytics"].includes(sp.get("view") ?? "") ? sp.get("view") : "building") as View;
  const building = useQuery({ queryKey: ["building", id, towerId], enabled: !!towerId, queryFn: () => api.get<Building>(`/api/v1/projects/${id}/towers/${towerId}/building`), refetchInterval: 60_000 });

  useFilterToast([...spot.statuses.map((x) => `status=${x}`), ...(spot.bhk ? [`bhk=${spot.bhk}`] : []), ...(spot.q.trim() ? ["q"] : [])], towerId ?? "");

  const nav = (patch: Record<string, string | null>) => {
    const q = new URLSearchParams(sp.toString());
    Object.entries(patch).forEach(([k, v]) => (v == null ? q.delete(k) : q.set(k, v)));
    router.replace(`${path}?${q.toString()}`, { scroll: false });
  };
  const toggleStatus = (s: UnitStatus) => setSpot((x) => ({ ...x, statuses: x.statuses.includes(s) ? x.statuses.filter((v) => v !== s) : [...x.statuses, s] }));
  const pickFloor = (f: number) => {
    floorEls.current.get(f)?.scrollIntoView({ behavior: "smooth", block: "center" });
    setFlash(f); setTimeout(() => setFlash(null), 1500);
  };
  const remove = async () => {
    try { await api.delete(`/api/v1/projects/${id}`); toast.success("Project deleted"); router.push("/app/projects"); } catch { toast.error("Couldn't delete the project"); }
  };

  if (project.isError) return <PageContainer><ErrorState kind="generic" title="We couldn't find that project" action={<Button asChild><Link href="/app/projects">Back to projects</Link></Button>} /></PageContainer>;
  const p = project.data;
  const b = building.data;
  const bhks = b ? [...new Set(b.floors.flatMap((f) => f.units.map((u) => u.bhk)).filter(Boolean) as string[])].sort() : [];
  const counts = b?.summary.counts ?? {};
  const tower = towers.find((t) => t.id === towerId);
  React.useEffect(() => { // bring the chosen tower into view in the sideways row, without moving the page
    const box = strip.current; const on = box?.querySelector<HTMLElement>("[data-on]"); if (!box || !on) return;
    if (on.offsetLeft < box.scrollLeft || on.offsetLeft + on.offsetWidth > box.scrollLeft + box.clientWidth) box.scrollTo({ left: on.offsetLeft - 8 });
  }, [towerId, project.data?.towers]);
  React.useEffect(() => { updateEdge(); const el = strip.current; if (!el) return; const ro = new ResizeObserver(updateEdge); ro.observe(el); return () => ro.disconnect(); }, [updateEdge, towers.length, !!p]);
  // Compare mode: a tap picks the flat for the comparison instead of opening it
  const pickUnit = (uid: string) => {
    const u = b?.floors.flatMap((f) => f.units).find((x) => x.id === uid);
    if (!u) return;
    if (compare.toggle({ id: u.id, number: u.number, where: [tower?.name, p?.name].filter(Boolean).join(" · ") }) === "full") toast.error(`You can compare up to ${MAX_COMPARE} flats`, "Remove one to add another.");
  };
  pickRef.current = pickUnit;
  removeRef.current = (uid: string) => {
    const u = b?.floors.flatMap((f) => f.units).find((x) => x.id === uid);
    if (!u) return;
    if (!REMOVABLE.includes(u.status)) toast.error(`Unit ${u.number} is ${STATUS[u.status].label.toLowerCase()}`, "Make it vacant or for sale first, then remove it.");
    else setRemoving(u);
  };
  const openOrPick = shaping ? removeStable : picking ? pickStable : setUnitId;
  const refreshTower = () => ["building", "project", "projects", "units"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
  const addFlat = async (floor: number) => {
    setAdding(floor);
    try {
      const r = await api.post<{ number: string }>(`/api/v1/projects/${id}/towers/${towerId}/floors/${floor}/units`);
      toast.success(`Unit ${r.number} added to ${floorName(floor)}`);
      refreshTower();
    } catch (e) { toast.error(e instanceof ApiError ? e.message : "Couldn't add the flat"); } finally { setAdding(null); }
  };
  const removeFlat = async () => {
    if (!removing) return;
    try {
      await api.delete(`/api/v1/units/${removing.id}`);
      compare.remove(removing.id); // a removed flat can't stay in the comparison
      toast.success(`Unit ${removing.number} removed from ${floorName(removing.floor)}`);
      refreshTower();
    } catch (e) { toast.error(e instanceof ApiError ? e.message : "Couldn't remove the flat"); throw e; }
  };

  return (
    <PageContainer>
      {/* breadcrumb + title */}
      <nav aria-label="Breadcrumb" className="mb-3 flex flex-wrap items-center gap-1 text-[0.8125rem] text-fg-muted">
        <Link href="/app/projects" className="hover:text-fg">Projects</Link>
        {p?.city && <><ChevronRight className="size-3.5" /><span>{p.city}</span></>}
        {p?.sector && <><ChevronRight className="size-3.5" /><span>{p.sector}</span></>}
        {p && <><ChevronRight className="size-3.5" /><span className={cn(!tower && "font-medium text-primary")}>{p.name}</span></>}
        {tower && <><ChevronRight className="size-3.5" /><span className="font-medium text-primary">{tower.name}</span></>}
      </nav>
      <div className="mb-5 flex flex-wrap items-end justify-between gap-4">
        <div className="flex min-w-0 items-center gap-3">
          {p && <ProjectCover thumb project={p} canEdit={canEditProject} onOpen={() => setDialog("info")} onEdit={() => setDialog("details")} className="lg:hidden" />}
          <div className="min-w-0">
          {p ? <h1 className="flex flex-wrap items-center gap-3 text-2xl font-semibold tracking-tight sm:text-[28px]">{p.name}<Badge tone={p.stage === "ready" ? "success" : p.stage === "under_construction" ? "warning" : "info"}>{PROJECT_STAGES.find((s) => s[0] === p.stage)?.[1]}</Badge>{(p as { ai?: never }).ai && <AiMarkBadge ai={(p as { ai?: never }).ai} />}</h1> : <Skeleton className="h-9 w-72" />}
          {p && <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-[0.9375rem] text-fg-muted"><span className="inline-flex items-center gap-1"><MapPin className="size-4" />{where(p) || "No address yet"}</span>{p.developer && <span>by {p.developer}</span>}<span>{PROJECT_KINDS.find((k) => k[0] === p.kind)?.[1]}</span></p>}
          </div>
        </div>
        {p && !canEdit && <div className="flex items-center gap-2"><Button variant="secondary" onClick={() => setDialog("info")}><Info /> Details</Button><PinSocietyButton p={p} /><ShareSocietyButton p={p} /><SocietyCompareButton p={p} /><TeamChatButton record={{ type: "project", id: p.id, name: p.name }} iconOnly />{writer && <Button variant="secondary" onClick={() => setWriting(true)}><Wand2 /> Write listing</Button>}</div>}
        {canEdit && p && (
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="secondary" onClick={() => setDialog("info")}><Info /> Details</Button>
            <PinSocietyButton p={p} />
            <ShareSocietyButton p={p} />
            <SocietyCompareButton p={p} />
            <TeamChatButton record={{ type: "project", id: p.id, name: p.name }} iconOnly />
            {writer && <Button variant="secondary" aria-label="Write listing" onClick={() => setWriting(true)}><Wand2 /> <span className="hidden sm:inline">Write listing</span></Button>}
            {towerId && <Button variant="secondary" onClick={() => setDialog("unit")}><Plus /> Add flat</Button>}
            <Button onClick={() => setDialog("tower")}><Building2 /> Add tower</Button>
            <DropdownMenu>
              <DropdownTrigger asChild><Button variant="secondary" size="icon" aria-label="More actions"><MoreHorizontal /></Button></DropdownTrigger>
              <DropdownContent>
                {canEditProject && <DropdownItem icon={<FileText />} onSelect={() => setDialog("details")}>Edit project details</DropdownItem>}
                {towerId && <DropdownItem icon={<Layers />} onSelect={() => setDialog("floors")}>Add floors to this tower</DropdownItem>}
                {towerId && <DropdownItem icon={<Download />} onSelect={() => window.open(`/api/v1/units/export?tower_id=${towerId}`)}>Download flats (CSV)</DropdownItem>}
                {can("projects.delete") && <DropdownItem danger icon={<Trash2 />} onSelect={() => setDialog("delete")}>Delete project</DropdownItem>}
              </DropdownContent>
            </DropdownMenu>
          </div>
        )}
      </div>

      {p && tower && towers.length > 1 && (
        // one tidy row: a searchable tower picker, then the towers in order (scrolls sideways when there are many)
        <div className="mb-5 flex items-center gap-2">
          {towers.length > 6 && <TowerSwitcher towers={towers} current={tower} onPick={(t) => { setSpot(NO_SPOT); nav({ tower: t }); }} label={`${towers.length} towers`} />}
          <button type="button" aria-label="Scroll towers left" className={arrowCls} disabled={edge.start} onClick={() => scrollBy(-1)}><ChevronLeft className="size-4" /></button>
          <div ref={strip} onScroll={updateEdge} className="hide-scrollbar relative -my-1 flex min-w-0 flex-1 gap-2 overflow-x-auto overscroll-x-contain px-0.5 py-1" role="tablist" aria-label="Towers">
            {towers.map((t) => (
              <button key={t.id} role="tab" aria-selected={t.id === towerId} data-on={t.id === towerId ? "1" : undefined} onClick={() => { setSpot(NO_SPOT); nav({ tower: t.id }); }}
                className={cn("relative h-10 shrink-0 whitespace-nowrap rounded-full border px-4 text-sm font-medium transition-colors", t.id === towerId ? "border-primary bg-primary-soft text-primary" : "border-border bg-surface text-fg-muted hover:border-border-strong hover:text-fg")}>
                {t.name}<span className="ml-2 text-xs opacity-70">{t.summary.available} free</span>
              </button>
            ))}
          </div>
          <button type="button" aria-label="Scroll towers right" className={arrowCls} disabled={edge.end} onClick={() => scrollBy(1)}><ChevronRight className="size-4" /></button>
        </div>
      )}

      {/* once the title has scrolled away, the sticky bar shows the society and tower on phones */}
      <div ref={titleEnd} aria-hidden />

      {project.isLoading || (towerId && building.isLoading) ? <div className="grid gap-5 lg:grid-cols-[260px_1fr_300px]"><Skeleton className="h-96" /><Skeleton className="h-[560px]" /><Skeleton className="h-96" /></div>
        : !towers.length ? <Card><EmptyState icon={<Building2 />} title="No towers yet" description="Add a tower and we'll draw the whole building, floor by floor, so you can see every flat at a glance." action={canEdit ? <Button onClick={() => setDialog("tower")}><Plus /> Add the first tower</Button> : undefined} /></Card>
        : building.isError || !b ? <ErrorState kind="unavailable" onRetry={() => building.refetch()} />
        : (
          <div className="grid items-start gap-5 lg:grid-cols-[250px_minmax(0,1fr)_290px]">
            {/* left: the tower as a picture */}
            <div className="order-2 space-y-4 lg:order-1 lg:sticky lg:top-20">
              <Card className="overflow-hidden">
                <div className="relative"><TowerArt data={b} spot={spot} onPickFloor={view === "building" ? pickFloor : undefined} />
                  <span className="absolute left-3 top-3 rounded-full bg-surface/90 px-2.5 py-1 text-xs font-semibold shadow-sm backdrop-blur">{b.tower.name}</span></div>
                <div className="grid grid-cols-3 divide-x divide-border border-t border-border text-center">
                  {[[b.summary.floors, "Floors"], [perFloor(b), "Per floor"], [b.summary.total, "Flats"]].map(([n, l]) => <div key={String(l)} className="py-3"><div className="text-lg font-semibold tabular-nums">{n}</div><div className="text-xs text-fg-muted">{l}</div></div>)}
                </div>
              </Card>
              {p && <ProjectCover project={p} canEdit={canEditProject} onOpen={() => setDialog("info")} onEdit={() => setDialog("details")} />}
              <p className="hidden px-1 text-xs text-fg-subtle lg:block">Tip: tap a floor in the picture to jump to it.</p>
            </div>

            {/* centre: the building */}
            <div className="order-1 min-w-0 space-y-4 lg:order-2">
              <Card className="p-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <Segmented value={view} onChange={(v) => { if (v === "analytics") setPicking(false); nav({ view: v === "building" ? null : v }); }} options={[{ value: "building", label: "Building", icon: <LayoutGrid /> }, { value: "list", label: "List", icon: <List /> }, { value: "analytics", label: "Analytics", icon: <BarChart3 /> }]} />
                    {view !== "analytics" && <Button variant={picking ? "primary" : "secondary"} onClick={() => { setShaping(false); setPicking((x) => !x); }} aria-pressed={picking}>{picking ? <Check /> : <Scale />} {picking ? "Done picking" : "Compare"}</Button>}
                    {view === "building" && canShape && <Button variant={shaping ? "primary" : "secondary"} onClick={() => { setPicking(false); setShaping((x) => !x); }} aria-pressed={shaping}>{shaping ? <Check /> : <Pencil />} {shaping ? "Done editing" : "Edit floors"}</Button>}
                  </div>
                  {view !== "analytics" && (
                    <div className="flex w-full items-center gap-2 sm:w-auto">
                      {bhks.length > 1 && <NativeSelect aria-label="Filter by size" value={spot.bhk ?? ""} onChange={(e) => setSpot({ ...spot, bhk: e.target.value || null })} className="!w-auto min-w-[110px]"><option value="">All sizes</option>{bhks.map((x) => <option key={x} value={x}>{x}</option>)}</NativeSelect>}
                      <div className="min-w-0 flex-1 sm:w-56 sm:flex-none"><Input icon={<Search />} value={spot.q} onChange={(e) => setSpot({ ...spot, q: e.target.value })} placeholder="Find a flat, e.g. 801" aria-label="Find a flat" /></div>
                    </div>
                  )}
                </div>
                {view !== "analytics" && (isSpotting(spot) || picking || (shaping && view === "building")) && (
                  <div className="mt-3 space-y-3">
                    {isSpotting(spot) && <SpotBar b={b} spot={spot} onClear={() => setSpot(NO_SPOT)} />}
                    {picking && <PickBar n={cmpList.length} onCompare={() => navigate(router, "/app/compare")} />}
                    {shaping && view === "building" && <ShapeBar />}
                  </div>
                )}
              </Card>

              {(view === "building" || showBar) && !(showBar && barHidden) && (
                <div className="glass-pop sticky top-[calc(4.75rem+env(safe-area-inset-top))] z-20 rounded-xl border border-border px-3 py-2.5 shadow-sm">
                  {showBar && <button type="button" onClick={() => setBarHidden(true)} aria-label="Hide this bar until you scroll back up" title="Hide (it comes back when you scroll up and down again)"
                    className="absolute right-2 top-2 z-[1] hidden size-8 place-items-center rounded-full text-fg-muted outline-none hover:bg-surface-2 hover:text-fg focus-visible:ring-2 focus-visible:ring-primary md:grid"><EyeOff className="size-4" /></button>}
                  {showBar && p && tower && (
                    <div className={cn("flex min-w-0 items-center gap-2 md:hidden", view === "building" && "mb-2 border-b border-border pb-2")}>
                      <span className="min-w-0 truncate text-[0.9375rem] font-semibold">{p.name}</span>
                      <TowerSwitcher onOpenChange={setSwitching} className="ml-auto h-9 max-w-[50%]" towers={towers} current={tower} onPick={(t) => { setSpot(NO_SPOT); nav({ tower: t }); }} />
                      <button type="button" onClick={() => setBarHidden(true)} aria-label="Hide this bar until you scroll back up" className="grid size-9 shrink-0 place-items-center rounded-full text-fg-muted outline-none hover:bg-surface-2 hover:text-fg focus-visible:ring-2 focus-visible:ring-primary"><EyeOff className="size-[18px]" /></button>
                    </div>
                  )}
                  {view === "building" && <StatusLegend className={cn("mb-0", showBar && "md:pr-8")} active={spot.statuses} onToggle={toggleStatus} />}
                </div>
              )}
              {view === "building" && (
                <Sky className="rounded-2xl border border-border px-2 pb-0 pt-5 sm:px-6">
                  <BuildingView data={b} spot={spot} onOpen={openOrPick} picked={picking ? picked : null} onAddFlat={shaping ? addFlat : undefined} adding={adding} flashFloor={flash} registerFloor={(f, el) => { if (el) floorEls.current.set(f, el); else floorEls.current.delete(f); }} />
                </Sky>
              )}
              {view === "list" && <UnitTable b={b} spot={spot} onOpen={openOrPick} picked={picking ? picked : null} />}
              {view === "analytics" && p && <Analytics project={p} b={b} />}
            </div>

            {/* right: numbers */}
            <div className="order-3 space-y-4 lg:sticky lg:top-20">
              <Card className="p-4">
                <h2 className="mb-3 text-sm font-semibold">Flats by status</h2>
                <div className="grid grid-cols-2 gap-2">
                  {STATUS_ORDER.filter((s) => (counts[s] ?? 0) > 0).map((s) => <StatusTile key={s} s={s} n={counts[s] ?? 0} active={spot.statuses.includes(s)} onClick={() => { toggleStatus(s); if (view === "analytics") nav({ view: null }); }} />)}
                </div>
              </Card>
              <SummaryCard b={b} tower={tower?.name} />
              {canEdit && (
                <Card className="p-4">
                  <h2 className="mb-3 text-sm font-semibold">Quick actions</h2>
                  <div className="grid gap-2">
                    <Button onClick={() => setDialog("unit")}><Plus /> Add a flat</Button>
                    <Button variant="secondary" onClick={() => setDialog("floors")}><Layers /> Add floors</Button>
                    <Button variant="secondary" onClick={() => router.push(`/app/leads?project_id=${id}`)}><Rows3 /> Enquiries for this project</Button>
                  </div>
                </Card>
              )}
            </div>
          </div>
        )}

      <UnitDrawer unitId={unitId} onClose={() => setUnitId(null)} canEdit={canEdit} />
      {writer && p && <ListingWriter open={writing} onOpenChange={setWriting} projectId={p.id} label={p.name} />}
      {p && <ProjectDetailsDialog open={dialog === "info"} onOpenChange={(o) => !o && setDialog(null)} project={p} canEdit={canEditProject} onEdit={() => setDialog("details")} />}
      {p && canEditProject && <EditDetailsDialog open={dialog === "details"} onOpenChange={(o) => !o && setDialog(null)} project={p} />}
      {p && <AddTowerDialog open={dialog === "tower"} onOpenChange={(o) => !o && setDialog(null)} projectId={p.id} projectKind={p.kind} onCreated={(tid) => { setSpot(NO_SPOT); nav({ tower: tid, view: null }); }} />}
      {p && tower && towerId && <AddFloorsDialog open={dialog === "floors"} onOpenChange={(o) => !o && setDialog(null)} projectId={p.id} towerId={towerId} perFloor={b?.summary.units_per_floor ?? 4} />}
      {tower && towerId && <AddUnitDialog open={dialog === "unit"} onOpenChange={(o) => !o && setDialog(null)} towerId={towerId} floors={tower.floors} hasGround={tower.has_ground} />}
      <ConfirmDialog open={!!removing} onOpenChange={(o) => !o && setRemoving(null)} title={`Remove unit ${removing?.number ?? ""}?`} confirmLabel="Remove flat" onConfirm={removeFlat}
        description={removing ? `It comes off ${floorName(removing.floor)} of ${tower?.name ?? "this tower"}. The other flats keep their numbers, and you can add a flat back to this floor any time.` : ""} />
      <ConfirmDialog open={dialog === "delete"} onOpenChange={(o) => !o && setDialog(null)} title={`Delete ${p?.name ?? "this project"}?`} description="All its towers and flats will be removed from your inventory. Clients and deals stay, but they will no longer be linked to these flats." confirmLabel="Delete project" typeToConfirm={p?.name} onConfirm={remove} />
    </PageContainer>
  );
}

function SpotBar({ b, spot, onClear }: { b: Building; spot: Spot; onClear: () => void }) {
  const n = b.floors.reduce((a, f) => a + f.units.filter((u) => fitsSpot(u, spot)).length, 0);
  return (
    <motion.div initial={{ opacity: 0, y: -4 }} animate={{ opacity: 1, y: 0 }} className="flex items-center justify-between gap-3 rounded-lg bg-primary-soft px-3 py-2 text-[0.8125rem]" role="status">
      <span><b>{n}</b> {n === 1 ? "flat matches" : "flats match"} — they're lit up on the building{n === 0 && ". Try removing a filter."}</span>
      <button type="button" onClick={onClear} className="font-medium text-primary hover:underline">Clear</button>
    </motion.div>
  );
}

const floorName = (f: number) => (f === 0 ? "the ground floor" : `floor ${f}`);

/** "6" for a regular tower, "2–6" when some floors have fewer flats. */
const perFloor = (b: Building) => {
  const ns = b.floors.map((f) => f.units.length).filter((n) => n > 0);
  const lo = Math.min(...ns), hi = Math.max(...ns);
  return !ns.length ? 0 : lo === hi ? hi : `${lo}–${hi}`;
};

function ShapeBar() {
  return (
    <motion.div initial={{ opacity: 0, y: -4 }} animate={{ opacity: 1, y: 0 }} className="rounded-lg bg-primary-soft px-3 py-2 text-[0.8125rem]" role="status">
      <Pencil className="mr-1.5 inline size-4 align-[-3px] text-primary" />Tap <b>+ Flat</b> to add a flat to that floor, or tap a flat to remove it. Other flats keep their numbers.
    </motion.div>
  );
}

function PickBar({ n, onCompare }: { n: number; onCompare: () => void }) {
  return (
    <motion.div initial={{ opacity: 0, y: -4 }} animate={{ opacity: 1, y: 0 }} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 rounded-lg bg-primary-soft px-3 py-2 text-[0.8125rem]" role="status">
      <span><Scale className="mr-1.5 inline size-4 align-[-3px] text-primary" />{n === 0 ? "Tap flats to add them to your comparison." : <><b>{n}</b> of {MAX_COMPARE} picked. Tap more flats, here or in other towers.</>}</span>
      {n > 0 && <button type="button" onClick={onCompare} className="inline-flex items-center gap-1 font-medium text-primary hover:underline">Compare now <ArrowRight className="size-3.5" /></button>}
    </motion.div>
  );
}

function StatusTile({ s, n, active, onClick }: { s: UnitStatus; n: number; active: boolean; onClick: () => void }) {
  const { resolved } = useTheme();
  const m = STATUS[s]; const Icon = m.icon; const bg = resolved === "dark" ? m.bgDark : m.bg;
  return (
    <button type="button" onClick={onClick} aria-pressed={active} title={m.hint} className={cn("rounded-xl border p-3 text-left transition-all hover:-translate-y-px hover:shadow-sm", active ? "border-transparent" : "border-border bg-surface")} style={active ? { background: bg, color: resolved === "dark" ? m.inkDark : m.ink } : undefined}>
      <div className="flex items-center justify-between"><span className="text-2xl font-semibold tabular-nums leading-none">{n}</span><span className="grid size-6 place-items-center rounded-md" style={{ background: bg, color: resolved === "dark" ? m.inkDark : m.ink }}><Icon className="size-3.5" /></span></div>
      <div className={cn("mt-1.5 text-xs", active ? "opacity-90" : "text-fg-muted")}>{m.label}</div>
    </button>
  );
}

function SummaryCard({ b, tower }: { b: Building; tower?: string }) {
  const s: Summary = b.summary;
  const rows: [string, React.ReactNode][] = [
    ["Total floors", s.floors], ["Total flats", s.total], ["Available to sell or rent", <b key="a" className="text-success">{s.available}</b>], ["Sold or rented", s.closed],
    ["Held or booked", (s.counts.on_hold ?? 0) + (s.counts.booked ?? 0)], ["Listed for sale", s.counts.for_sale ?? 0], ["Value for sale", formatMoneyCompact(s.for_sale_value ?? 0)],
  ];
  return (
    <Card className="p-4">
      <h2 className="mb-1 text-sm font-semibold">{tower ?? "Tower"} summary</h2>
      <dl className="divide-y divide-border text-sm">{rows.map(([k, v]) => <div key={k} className="flex items-center justify-between py-2"><dt className="text-fg-muted">{k}</dt><dd className="font-medium tabular-nums">{v}</dd></div>)}</dl>
      <div className="mt-3"><div className="mb-1 flex justify-between text-xs text-fg-muted"><span>Taken</span><span>{s.occupancy_pct}%</span></div><div className="h-2 overflow-hidden rounded-full bg-bg-subtle"><motion.div className="h-full rounded-full bg-primary" initial={{ width: 0 }} animate={{ width: `${s.occupancy_pct}%` }} transition={{ duration: 0.8, ease: [0.16, 1, 0.3, 1] }} /></div></div>
    </Card>
  );
}

function UnitTable({ b, spot, onOpen, picked }: { b: Building; spot: Spot; onOpen: (id: string) => void; picked?: Set<string> | null }) {
  const { resolved } = useTheme();
  const prefs = useColumnPrefs("project-flats", [{ key: "number", label: "Flat", locked: true }, { key: "floor", label: "Floor" }, { key: "size", label: "Size" }, { key: "area", label: "Area" }, { key: "facing", label: "Facing" }, { key: "price", label: "Price" }, { key: "status", label: "Status" }]);
  const [sort, setSort] = React.useState<{ k: "number" | "floor" | "price" | "area"; dir: 1 | -1 }>({ k: "floor", dir: -1 });
  const rows = b.floors.flatMap((f) => f.units).filter((u) => !isSpotting(spot) || fitsSpot(u, spot));
  const val = (u: UnitMini) => (sort.k === "number" ? u.number : sort.k === "floor" ? u.floor * 100 + (u.position ?? 0) * -0.01 : sort.k === "area" ? (u.area_sqft ?? 0) : (u.sale_price ?? u.monthly_rent ?? 0));
  rows.sort((a, c) => (val(a) < val(c) ? -1 : val(a) > val(c) ? 1 : 0) * sort.dir);
  const th = (k: typeof sort.k, label: string, right?: boolean) => <Th col={k} scope="col" className={cn("px-3 py-2 font-medium", right && "text-right")}><button type="button" onClick={() => setSort({ k, dir: sort.k === k ? (sort.dir === 1 ? -1 : 1) : 1 })} className="inline-flex items-center gap-1 hover:text-fg">{label}{sort.k === k && <span aria-hidden>{sort.dir === 1 ? "↑" : "↓"}</span>}</button></Th>;
  if (!rows.length) return <Card><EmptyState compact icon={<Search />} title="No flats match" description="Clear the filters to see every flat again." /></Card>;
  return (
    <ColumnsScope prefs={prefs}><Card className="overflow-hidden">
      <div className="flex items-center justify-between gap-2 border-b border-border px-4 py-2"><p className="text-xs text-fg-muted">{rows.length} flat{rows.length === 1 ? "" : "s"}</p><ColumnsPicker prefs={prefs} /></div>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[320px] text-left text-sm">
          <thead className="border-b border-border bg-surface-2 text-xs uppercase tracking-wide text-fg-muted"><tr>{th("number", "Flat")}{th("floor", "Floor")}<Th col="size" scope="col" className="px-3 py-2 font-medium">Size</Th>{th("area", "Area", true)}<Th col="facing" scope="col" className="px-3 py-2 font-medium">Facing</Th>{th("price", "Price", true)}<Th col="status" scope="col" className="px-3 py-2 font-medium">Status</Th></tr></thead>
          <tbody className="divide-y divide-border">
            {rows.map((u) => {
              const m = STATUS[u.status]; const Icon = m.icon;
              return (
                <tr key={u.id} onClick={() => onOpen(u.id)} className={cn("cursor-pointer transition-colors hover:bg-surface-hover", picked?.has(u.id) && "bg-primary-soft/60")}>
                  <Td col="number" className="px-3 py-2 font-semibold tabular-nums"><button className="inline-flex items-center gap-2 outline-none focus-visible:underline" aria-pressed={picked ? picked.has(u.id) : undefined} onClick={(e) => { e.stopPropagation(); onOpen(u.id); }}>
                    {picked && <span className={cn("grid size-4 place-items-center rounded-[2px] border", picked.has(u.id) ? "border-primary bg-primary text-primary-fg" : "border-border-strong")}>{picked.has(u.id) && <Check className="size-3" strokeWidth={3} />}</span>}{u.number}</button></Td>
                  <Td col="floor" className="px-3 py-2 text-fg-muted">{floorLabel(u.floor)}</Td><Td col="size" className="px-3 py-2">{u.bhk ?? "—"}</Td>
                  <Td col="area" className="px-3 py-2 text-right tabular-nums">{u.area_sqft ? `${Math.round(u.area_sqft).toLocaleString("en-IN")} sq ft` : "—"}</Td><Td col="facing" className="px-3 py-2 text-fg-muted">{u.facing ?? "—"}</Td>
                  <Td col="price" className="px-3 py-2 text-right font-medium tabular-nums">{priceLine(u)}</Td>
                  <Td col="status" className="px-3 py-2"><span className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-semibold" style={{ background: resolved === "dark" ? m.bgDark : m.bg, color: resolved === "dark" ? m.inkDark : m.ink }}><Icon className="size-3" />{m.label}</span></Td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </Card></ColumnsScope>
  );
}

function Analytics({ project, b }: { project: Project; b: Building }) {
  const { resolved } = useTheme();
  const sum = useQuery({ queryKey: ["project", project.id, "analytics"], queryFn: () => api.get<{ by_bhk: Record<string, Partial<Record<UnitStatus, number>>>; avg_price_per_sqft: number | null; sold_value: number }>(`/api/v1/projects/${project.id}/units-summary`) });
  const col = (s: UnitStatus) => (resolved === "dark" ? STATUS[s].bgDark : STATUS[s].bg);
  const series = STATUS_ORDER.map((s) => ({ key: s, label: STATUS[s].label, color: col(s) }));
  const rows = Object.entries(sum.data?.by_bhk ?? {}).map(([bhk, c]) => ({ bhk, ...c })).sort((a, c) => a.bhk.localeCompare(c.bhk));
  const donut = STATUS_ORDER.filter((s) => (project.summary.counts[s] ?? 0) > 0).map((s) => ({ name: STATUS[s].label, value: project.summary.counts[s] ?? 0, color: col(s) }));
  const tiles: [string, string, string][] = [
    ["Taken", `${project.summary.occupancy_pct}%`, "of all flats in the project"], ["Available", String(project.summary.available), "vacant or listed"],
    ["Sold value", formatMoneyCompact(sum.data?.sold_value ?? 0), "completed sales"], ["Average rate", sum.data?.avg_price_per_sqft ? formatMoney(Math.round(sum.data.avg_price_per_sqft)) : "—", "per sq ft"],
  ];
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">{tiles.map(([k, v, h]) => <Card key={k} className="p-4"><p className="text-xs text-fg-muted">{k}</p><p className="mt-1 text-2xl font-semibold tabular-nums">{v}</p><p className="text-xs text-fg-subtle">{h}</p></Card>)}</div>
      <div className="grid gap-4 xl:grid-cols-2">
        <Card className="p-5"><h3 className="mb-3 text-sm font-semibold">Whole project, by status</h3><DonutChart data={donut} center={<div className="text-center"><div className="text-2xl font-semibold">{project.summary.total}</div><div className="text-xs text-fg-muted">flats</div></div>} /></Card>
        <Card className="p-5"><h3 className="mb-1 text-sm font-semibold">By size</h3><p className="mb-3 text-xs text-fg-muted">Which sizes are moving, which are sitting.</p>
          {sum.isLoading ? <Skeleton className="h-56" /> : <><BarsChart data={rows} xKey="bhk" series={series.filter((s) => rows.some((r) => (r as Record<string, unknown>)[s.key]))} stacked height={230} /></>}</Card>
      </div>
      <Card className="p-5"><h3 className="mb-3 text-sm font-semibold">Floor by floor ({b.tower.name})</h3>
        <div className="space-y-1.5">{b.floors.map((f) => { const free = f.units.filter((u) => AVAILABLE.includes(u.status)).length; const n = f.units.length || 1; return (
          <Tooltip key={f.floor} content={`${floorLabel(f.floor)}: ${free} of ${f.units.length} available`}><div className="flex items-center gap-3"><span className="w-16 shrink-0 text-xs text-fg-muted">{floorLabel(f.floor)}</span><div className="h-3 flex-1 overflow-hidden rounded-full bg-bg-subtle"><div className="h-full rounded-full bg-primary/80" style={{ width: `${(free / n) * 100}%` }} /></div><span className="w-10 text-right text-xs tabular-nums text-fg-muted">{free}/{f.units.length}</span></div></Tooltip>); })}</div>
      </Card>
    </div>
  );
}


/** Phones: the tower name in the sticky bar opens a searchable list of the society's towers. */
function TowerSwitcher({ towers, current, onPick, label, className, onOpenChange }: { towers: Project["towers"]; current: Project["towers"][number]; onPick: (id: string) => void; label?: string; className?: string; onOpenChange?: (open: boolean) => void }) {
  const [open, setOpenState] = React.useState(false);
  const setOpen = (o: boolean) => { setOpenState(o); onOpenChange?.(o); }; const [q, setQ] = React.useState("");
  const list = towers.filter((t) => t.name.toLowerCase().includes(q.trim().toLowerCase()));
  if (towers.length < 2) return <span className="ml-auto shrink-0 rounded-full bg-primary-soft px-3 py-1 text-sm font-semibold text-primary">{current.name}</span>;
  return (
    <Popover open={open} onOpenChange={(o) => { setOpen(o); if (!o) setQ(""); }}>
      <PopoverTrigger asChild>
        <button type="button" aria-label={`Tower ${current.name}. Change tower`} className={cn("inline-flex h-10 shrink-0 items-center gap-1.5 rounded-full border border-primary bg-primary-soft px-3.5 text-sm font-semibold text-primary outline-none focus-visible:ring-2 focus-visible:ring-primary", className)}>
          {label ? <><Search className="size-4 shrink-0" /><span className="whitespace-nowrap">{label}</span></> : <><Building2 className="size-4 shrink-0" /><span className="truncate">{current.name}</span></>}<ChevronDown className="size-4 shrink-0" />
        </button>
      </PopoverTrigger>
      <PopoverContent align="end" className="w-[min(18rem,calc(100vw-2rem))] p-2">
        <Input autoFocus={typeof window !== "undefined" && window.matchMedia("(pointer: fine)").matches} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search towers" aria-label="Search towers" className="mb-2 h-10" />
        <ul role="listbox" aria-label="Towers" className="max-h-72 overflow-y-auto">
          {list.map((t) => (
            <li key={t.id}>
              <button type="button" role="option" aria-selected={t.id === current.id}
                // keep focus (and a phone's keyboard) where it is until the tap lands, so the list can't jump out from under the finger
                onPointerDown={(e) => e.preventDefault()} onMouseDown={(e) => e.preventDefault()}
                onClick={() => { onPick(t.id); setOpen(false); setQ(""); }}
                className={cn("flex w-full items-center justify-between gap-2 rounded-lg px-3 py-2.5 text-left text-[0.9375rem] hover:bg-surface-2", t.id === current.id && "bg-primary-soft font-semibold text-primary")}>
                <span className="truncate">{t.name}</span><span className="shrink-0 text-xs text-fg-muted">{t.summary.available} free</span>
              </button>
            </li>
          ))}
          {!list.length && <li className="px-3 py-3 text-sm text-fg-muted">No tower matches “{q}”</li>}
        </ul>
      </PopoverContent>
    </Popover>
  );
}
