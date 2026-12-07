"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Building2, Check, ChevronDown, Crosshair, ExternalLink, Layers, LocateFixed, MapPin, MapPinOff, Navigation, Plus, Presentation, Route, Scale, Search, X } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import * as React from "react";
import { ApiError, Badge, Button, Card, EmptyState, ErrorState, Input, Segmented, Skeleton, Spinner, cn, formatMoneyCompact, useToast } from "@crm/ui";
import { PageContainer, PageHeader } from "@/components/shell/page";
import { api } from "@/lib/api";
import { MAX_SOCIETIES, societyCompare, useSocietyCompare } from "@/lib/compare";
import { directionsUrl, driveMin, fmtKm, fmtMin, km, placeUrl, pointOf, roadKm, shortestOrder } from "@/lib/map";
import type { LatLng, MapData, MapProject } from "@/lib/map";
import { useAccess } from "@/lib/queries";
import { SignedVisits } from "./signed-visits";
import { SiteMap } from "./site-map";
import type { MapPin as Pin, Tiles } from "./site-map";
import { StartClientMode } from "./start-client-mode";

const RADII = [null, 2, 5, 10, 15, 20] as const;
const STAGES = [{ value: "all", label: "All" }, { value: "ready", label: "Ready" }, { value: "under_construction", label: "Building" }, { value: "upcoming", label: "Upcoming" }] as const;
const BUDGETS: { key: string; label: () => string; min?: number; max?: number }[] = [
  { key: "any", label: () => "Any budget" },
  { key: "u1", label: () => `Under ${formatMoneyCompact(1e7)}`, max: 1e7 },
  { key: "1-3", label: () => `${formatMoneyCompact(1e7)} – ${formatMoneyCompact(3e7)}`, min: 1e7, max: 3e7 },
  { key: "3-6", label: () => `${formatMoneyCompact(3e7)} – ${formatMoneyCompact(6e7)}`, min: 3e7, max: 6e7 },
  { key: "6+", label: () => `${formatMoneyCompact(6e7)}+`, min: 6e7 },
];
const STAGE_LABEL: Record<string, string> = { ready: "Ready to move", under_construction: "Under construction", upcoming: "Upcoming" };

type Placing = { kind: "office" } | { kind: "project"; id: string; name: string } | null;

export function MapPage() {
  const sp = useSearchParams();
  const router = useRouter();
  const tab = sp.get("tab") === "signed" ? "signed" : "map";
  return (
    <PageContainer>
      <PageHeader title="Map" description="Your societies on the map, how far they are from the office, and the shortest way to show them."
        tabs={<Segmented value={tab} onChange={(v) => router.replace(v === "signed" ? "/app/map?tab=signed" : "/app/map")}
          options={[{ value: "map", label: "Map", icon: <MapPin /> }, { value: "signed", label: "Signed visits", icon: <Presentation /> }]} />} />
      {tab === "signed" ? <SignedVisits /> : <MapView />}
    </PageContainer>
  );
}

function MapView() {
  const { can } = useAccess();
  const qc = useQueryClient();
  const toast = useToast();
  const q = useQuery({ queryKey: ["site-map"], queryFn: () => api.get<MapData>("/api/v1/site-visits/map"), staleTime: 60_000 });
  const shortlist = useSocietyCompare();
  const [search, setSearch] = React.useState("");
  const [stage, setStage] = React.useState<string>("all");
  const [budget, setBudget] = React.useState("any");
  const [radius, setRadius] = React.useState<number | null>(null);
  const [centerId, setCenterId] = React.useState<string>("office");
  const [selected, setSelected] = React.useState<string | null>(null);
  const [placing, setPlacing] = React.useState<Placing>(null);
  const [tiles, setTiles] = React.useState<Tiles>("street");
  const [focus, setFocus] = React.useState<{ at: LatLng; key: number; zoom?: number } | null>(null);
  const [showUnplaced, setShowUnplaced] = React.useState(false);
  const [clientMode, setClientMode] = React.useState(false);

  const d = q.data;
  const office = d?.office ? { lat: d.office.latitude, lng: d.office.longitude, name: d.office.name } : null;
  const pinned = React.useMemo(() => (d?.projects ?? []).filter((p) => pointOf(p)), [d]);
  const unplaced = React.useMemo(() => (d?.projects ?? []).filter((p) => !pointOf(p)), [d]);
  const byId = React.useMemo(() => new Map((d?.projects ?? []).map((p) => [p.id, p])), [d]);

  // the radius is measured from the office or from a society the broker picked ("Search around here")
  const centerProject = centerId !== "office" ? byId.get(centerId) : undefined;
  const center: (LatLng & { name: string }) | null = centerProject && pointOf(centerProject) ? { ...pointOf(centerProject)!, name: centerProject.name } : office;
  const dist = (p: MapProject) => (center && pointOf(p) ? km(center, pointOf(p)!) : null);

  const b = BUDGETS.find((x) => x.key === budget)!;
  const term = search.trim().toLowerCase();
  const matches = (p: MapProject) => {
    if (term && !`${p.name} ${p.developer ?? ""} ${p.where}`.toLowerCase().includes(term)) return false;
    if (stage !== "all" && p.stage !== stage) return false;
    if (b.min != null && (p.starting_price == null || p.starting_price < b.min)) return false;
    if (b.max != null && (p.starting_price == null || p.starting_price >= b.max)) return false;
    if (radius != null) { const x = dist(p); if (x == null || x > radius) return false; }
    return true;
  };
  const shown = pinned.filter(matches).sort((a, z) => (dist(a) ?? 0) - (dist(z) ?? 0) || a.name.localeCompare(z.name));

  // the site-visit route: the shortlisted societies, in the order that drives the least from the office
  const stops = shortestOrder(office, shortlist.map((s) => byId.get(s.id)).filter((p): p is MapProject => !!p && !!pointOf(p)).map((p) => ({ item: p, at: pointOf(p)! })));
  const stopNo = new Map(stops.map((s, i) => [s.item.id, i + 1]));
  const routePts = [...(office ? [office] : []), ...stops.map((s) => s.at)];
  const notPinned = shortlist.filter((s) => byId.has(s.id) && !pointOf(byId.get(s.id)!));

  const ids = new Set(shown.map((p) => p.id));
  const pins: Pin[] = pinned.map((p) => ({ id: p.id, name: p.name, at: pointOf(p)!, stop: stopNo.get(p.id), dim: !ids.has(p.id) && !stopNo.has(p.id), selected: p.id === selected,
    approx: p.pin_status === "approx", draggable: can("projects.update"), logo: p.logo_url, initials: p.initials, color: p.color }));
  const notFound = unplaced.filter((p) => p.pin_status === "not_found");
  const lookingUp = unplaced.filter((p) => p.pin_status == null);

  // Projects not looked up yet are placed from their name and address, a few at a time (the free map search allows one lookup a second).
  const [finding, setFinding] = React.useState(false);
  React.useEffect(() => {
    if (!lookingUp.length || finding) return;
    let stop = false;
    setFinding(true);
    (async () => {
      for (let i = 0; i < 60 && !stop; i++) {
        const r = await api.post<{ left: number }>("/api/v1/site-visits/auto-pin", {}).catch(() => null);
        await qc.invalidateQueries({ queryKey: ["site-map"] });
        if (!r || !r.left) break;
      }
      setFinding(false);
    })();
    return () => { stop = true; };
  }, [lookingUp.length > 0]); // eslint-disable-line react-hooks/exhaustive-deps
  const findAgain = async (p: MapProject) => {
    try {
      const r = await api.post<{ found: Record<string, number> }>("/api/v1/site-visits/auto-pin", { project_id: p.id });
      await qc.invalidateQueries({ queryKey: ["site-map"] });
      if (r.found.auto) { toast.success(`${p.name} found on the map`); setSelected(p.id); }
      else if (r.found.approx) { toast.toast({ tone: "info", title: `Only the area of ${p.name} was found`, description: "Check the pin and drag it to the gate if needed." }); setSelected(p.id); }
      else toast.error(`${p.name}: location not found`, "Check the society name and sector in Edit details, or pin it by hand.");
    } catch (e) { toast.error(e instanceof ApiError ? e.message : "Couldn't look it up"); }
  };
  const movePin = (id: string, at: LatLng) => { const p = byId.get(id); if (p) void savePin({ kind: "project", id, name: p.name }, at); };
  const fitKey = `${pinned.length}:${office ? 1 : 0}:${radius ?? "any"}:${center?.lat ?? ""}`;

  const toggle = (p: MapProject) => {
    const r = societyCompare.toggle({ id: p.id, name: p.name, where: p.where });
    if (r === "full") toast.error(`A visit can have up to ${MAX_SOCIETIES} societies`, "Remove one to add another.");
  };
  const pick = (id: string) => { setSelected(id); const p = byId.get(id); if (p && pointOf(p)) setFocus({ at: pointOf(p)!, key: Date.now() }); };

  const savePin = async (was: NonNullable<Placing>, at: LatLng) => {
    try {
      if (was.kind === "office") {
        await api.put("/api/v1/site-visits/office", { name: d?.office?.name ?? null, address: d?.office?.address ?? null, latitude: at.lat, longitude: at.lng });
        toast.success("Office pinned", "Distances and routes now start from here.");
      } else {
        await api.patch(`/api/v1/projects/${was.id}`, { latitude: at.lat, longitude: at.lng });
        toast.success(`${was.name} is on the map`);
        setSelected(was.id);
      }
      qc.invalidateQueries({ queryKey: ["site-map"] });
    } catch (e) { toast.error(e instanceof ApiError ? e.message : "Couldn't save the pin"); }
  };
  const onMapClick = (at: LatLng) => {
    if (!placing) { setSelected(null); return; }
    const was = placing; setPlacing(null); void savePin(was, at);
  };
  const officeHere = () => {
    if (!navigator.geolocation) { toast.error("This browser can't share its location", "Click your office on the map instead."); return; }
    navigator.geolocation.getCurrentPosition((pos) => void savePin({ kind: "office" }, { lat: Math.round(pos.coords.latitude * 1e6) / 1e6, lng: Math.round(pos.coords.longitude * 1e6) / 1e6 }),
      () => toast.error("Location is blocked", "Click your office on the map instead."), { enableHighAccuracy: true, timeout: 10_000 });
  };

  if (q.isError) return <ErrorState kind="unavailable" onRetry={() => q.refetch()} />;
  const sel = selected ? byId.get(selected) : undefined;
  const canPin = can("projects.update");
  const canOffice = can("settings.manage");

  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(320px,380px)_1fr]">
      {/* ---- the panel: filters, the route, the list ---- */}
      <div className="order-2 flex min-w-0 flex-col gap-4 lg:order-1">
        <Card className="space-y-3 p-4">
          <Input icon={<Search />} value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Society, builder or sector" aria-label="Search societies" />
          <div>
            <div className="mb-1.5 flex items-baseline justify-between gap-2">
              <span className="text-xs font-medium text-fg-muted">Within</span>
              <span className="truncate text-xs text-fg-subtle">{center ? <>of {centerId === "office" ? "the office" : <b className="font-medium text-fg">{center.name}</b>}{centerId !== "office" && office && <button type="button" onClick={() => setCenterId("office")} className="ml-1.5 font-medium text-primary hover:underline">use office</button>}</> : "Pin the office to search by distance"}</span>
            </div>
            <div className="flex flex-wrap gap-1.5" role="group" aria-label="Distance">
              {RADII.map((r) => (
                <Chip key={String(r)} on={radius === r} disabled={r != null && !center} onClick={() => setRadius(r)}>{r == null ? "Any" : `${r} km`}</Chip>
              ))}
            </div>
          </div>
          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Stage">
            {STAGES.map((s) => <Chip key={s.value} on={stage === s.value} onClick={() => setStage(s.value)}>{s.label}</Chip>)}
          </div>
          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Budget">
            {BUDGETS.map((x) => <Chip key={x.key} on={budget === x.key} onClick={() => setBudget(x.key)}>{x.label()}</Chip>)}
          </div>
        </Card>

        {!q.isLoading && !office && (canOffice ? (
          <Card className="flex items-start gap-3 border-dashed p-4">
            <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-bg-subtle text-fg-muted"><Building2 className="size-5" /></span>
            <div className="min-w-0 flex-1">
              <p className="text-sm font-medium">Pin your office</p>
              <p className="mt-0.5 text-xs text-fg-muted">Routes and distances start from there.</p>
              <div className="mt-2.5 flex flex-wrap gap-2">
                <Button size="sm" onClick={() => setPlacing({ kind: "office" })}><Crosshair /> Click on the map</Button>
                <Button size="sm" variant="secondary" onClick={officeHere}><LocateFixed /> I'm at the office</Button>
              </div>
            </div>
          </Card>
        ) : null)}

        <RoutePanel stops={stops} office={office} notPinned={notPinned.map((s) => s.name)} onPick={pick} onStart={() => setClientMode(true)} />

        <Card className="overflow-hidden">
          <div className="flex items-center justify-between gap-2 border-b border-border px-4 py-2.5">
            <p className="text-sm font-medium">{q.isLoading ? "Societies" : `${shown.length} of ${pinned.length} on the map`}</p>
            {radius != null && <span className="text-xs text-fg-subtle">nearest first</span>}
          </div>
          {q.isLoading ? <div className="space-y-2 p-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-14" />)}</div>
            : !pinned.length && !unplaced.length ? (
              <EmptyState compact icon={<Building2 />} title="No projects yet" description="Add a project and pin it to see it here." action={<Button asChild size="sm"><Link href="/app/projects">Go to Projects</Link></Button>} />
            ) : !shown.length ? <p className="px-4 py-8 text-center text-sm text-fg-muted">{pinned.length ? "Nothing matches. Widen the distance or clear a filter." : "None of your projects are pinned yet."}</p>
            : (
              <ul className="divide-y divide-border">
                {shown.map((p) => {
                  const x = dist(p); const inVisit = stopNo.has(p.id) || shortlist.some((s) => s.id === p.id);
                  return (
                    <li key={p.id} className={cn("flex items-center gap-3 px-4 py-2.5 transition-colors hover:bg-surface-hover", p.id === selected && "bg-primary-soft/50")}>
                      <button type="button" onClick={() => pick(p.id)} className="flex min-w-0 flex-1 items-center gap-3 text-left">
                        <span className={cn("grid size-7 shrink-0 place-items-center rounded-full text-xs font-bold tabular-nums", stopNo.has(p.id) ? "bg-primary text-primary-fg" : "bg-bg-subtle text-fg-muted")}>{stopNo.get(p.id) ?? <MapPin className="size-3.5" />}</span>
                        <span className="min-w-0 flex-1">
                          <span className="block truncate text-sm font-medium">{p.name}</span>
                          <span className="block truncate text-xs text-fg-subtle">{[p.where, p.starting_price != null && `from ${formatMoneyCompact(p.starting_price)}`].filter(Boolean).join(" · ")}</span>
                        </span>
                        {x != null && <span className="shrink-0 text-right text-xs tabular-nums text-fg-muted">{fmtKm(x)}</span>}
                      </button>
                      <Button size="icon" variant={inVisit ? "soft" : "ghost"} className="size-8 shrink-0" onClick={() => toggle(p)} aria-pressed={inVisit} aria-label={inVisit ? `Remove ${p.name} from the visit` : `Add ${p.name} to the visit`}>{inVisit ? <Check /> : <Plus />}</Button>
                    </li>
                  );
                })}
              </ul>
            )}
          {finding && lookingUp.length > 0 && (
            <p className="flex items-center gap-2 border-t border-border px-4 py-2.5 text-sm text-fg-muted"><Spinner className="size-4" />Finding {lookingUp.length} {lookingUp.length === 1 ? "society" : "societies"} on the map from their address…</p>
          )}
          {notFound.length > 0 && (
            <div className="border-t border-border">
              <button type="button" onClick={() => setShowUnplaced((s) => !s)} aria-expanded={showUnplaced} className="flex w-full items-center gap-2 px-4 py-2.5 text-left text-sm text-warning hover:bg-surface-hover">
                <MapPinOff className="size-4" /><span className="flex-1">Location not found for {notFound.length}</span><ChevronDown className={cn("size-4 transition-transform", showUnplaced && "rotate-180")} />
              </button>
              {showUnplaced && (
                <ul className="divide-y divide-border border-t border-border bg-bg-subtle/40">
                  <li className="px-4 py-2 text-xs text-fg-subtle">The map search couldn't match these addresses. Pin them by hand, or fix the name or sector and press Find again.</li>
                  {notFound.map((p) => (
                    <li key={p.id} className="flex items-center gap-2 px-4 py-2">
                      <span className="min-w-0 flex-1"><span className="block truncate text-sm">{p.name}</span><span className="block truncate text-xs text-fg-subtle">{p.where || "No area added"}</span></span>
                      {canPin && <Button size="sm" variant="ghost" onClick={() => findAgain(p)}><Search /> Find again</Button>}
                      {canPin && <Button size="sm" variant={placing?.kind === "project" && placing.id === p.id ? "soft" : "secondary"} onClick={() => setPlacing({ kind: "project", id: p.id, name: p.name })}><Crosshair /> Pin</Button>}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </Card>
      </div>

      {/* ---- the map ---- */}
      <div className="relative order-1 h-[58dvh] min-h-[360px] overflow-hidden rounded-2xl border border-border lg:sticky lg:top-28 lg:order-2 lg:h-[min(calc(100dvh-8rem),860px)] lg:min-h-[520px] lg:self-start">
        <SiteMap className="absolute inset-0" pins={pins} office={office} ring={radius != null && center ? { at: center, km: radius } : null} route={routePts}
          tiles={tiles} placing={!!placing} focus={focus} fitKey={fitKey} onPin={pick} onMove={movePin} onMapClick={onMapClick} />

        <div className="pointer-events-none absolute inset-x-3 top-3 z-[500] flex items-start justify-between gap-2">
          {placing ? (
            <div className="pointer-events-auto flex items-center gap-3 rounded-xl border border-primary/40 bg-surface-solid px-3 py-2 text-sm shadow-md">
              <Crosshair className="size-4 text-primary" />
              <span>{placing.kind === "office" ? "Click your office on the map" : <>Click the gate of <b>{placing.name}</b></>}</span>
              <Button size="sm" variant="ghost" onClick={() => setPlacing(null)}>Cancel</Button>
            </div>
          ) : <span />}
          <div className="pointer-events-auto flex gap-2">
            {office && canOffice && !placing && <Button size="sm" variant="secondary" className="shadow-sm" onClick={() => setPlacing({ kind: "office" })} title="Move the office pin"><Building2 /> <span className="hidden sm:inline">Move office</span></Button>}
            <Segmented size="sm" value={tiles} onChange={setTiles} className="shadow-sm" options={[{ value: "street", label: "Map", icon: <MapPin /> }, { value: "satellite", label: "Satellite", icon: <Layers /> }]} />
          </div>
        </div>

        {sel && <SelectedCard p={sel} dist={dist(sel)} fromOffice={!!office && centerId === "office"} stop={stopNo.get(sel.id)} inVisit={shortlist.some((s) => s.id === sel.id)}
          canPin={canPin} onFindAgain={() => findAgain(sel)} onToggle={() => toggle(sel)} onClose={() => setSelected(null)} onAround={() => { setCenterId(sel.id); if (radius == null) setRadius(5); }} />}
        {q.isLoading && <div className="absolute inset-0 z-[400] grid place-items-center bg-bg-subtle/60"><Skeleton className="h-10 w-40" /></div>}
      </div>

      <StartClientMode open={clientMode} onOpenChange={setClientMode} ids={[...stops.map((s) => s.item.id), ...notPinned.map((s) => s.id)]} />
    </div>
  );
}

function Chip({ on, children, ...p }: React.ButtonHTMLAttributes<HTMLButtonElement> & { on: boolean }) {
  return (
    <button type="button" aria-pressed={on} {...p}
      className={cn("rounded-full border px-2.5 py-1 text-xs font-medium tabular-nums transition-colors disabled:cursor-not-allowed disabled:opacity-40",
        on ? "border-primary bg-primary-soft text-primary" : "border-border text-fg-muted hover:border-border-strong hover:text-fg")}>{children}</button>
  );
}

function SelectedCard({ p, dist, fromOffice, stop, inVisit, canPin, onFindAgain, onToggle, onClose, onAround }: {
  p: MapProject; dist: number | null; fromOffice: boolean; stop?: number; inVisit: boolean; canPin: boolean; onFindAgain: () => void; onToggle: () => void; onClose: () => void; onAround: () => void;
}) {
  const at = pointOf(p)!;
  return (
    <div className="absolute inset-x-3 bottom-3 z-[500] sm:inset-x-auto sm:left-3 sm:w-[340px]">
      <Card className="overflow-hidden shadow-lg">
        <div className="flex gap-3 p-3">
          <div className="size-20 shrink-0 overflow-hidden rounded-lg bg-bg-subtle">
            {p.cover_url ? <img src={p.cover_url} alt="" className="size-full object-cover" /> : <span className="grid size-full place-items-center text-fg-subtle"><Building2 className="size-6" /></span>}
          </div>
          <div className="min-w-0 flex-1">
            <div className="flex items-start gap-2">
              <Link href={`/app/projects/${p.id}`} className="min-w-0 flex-1 truncate font-semibold tracking-tight hover:text-primary">{p.name}</Link>
              <button type="button" onClick={onClose} aria-label="Close" className="-mr-1 -mt-0.5 grid size-6 shrink-0 place-items-center rounded-md text-fg-subtle hover:bg-surface-hover hover:text-fg"><X className="size-4" /></button>
            </div>
            <p className="truncate text-xs text-fg-muted">{[p.developer && `by ${p.developer}`, p.where].filter(Boolean).join(" · ")}</p>
            <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-xs">
              {p.starting_price != null && <span className="font-semibold tabular-nums">from {formatMoneyCompact(p.starting_price)}</span>}
              <Badge tone={p.available ? "success" : "neutral"}>{p.available} available</Badge>
              {STAGE_LABEL[p.stage] && <span className="text-fg-subtle">{STAGE_LABEL[p.stage]}</span>}
            </div>
            {dist != null && <p className="mt-1 text-xs text-fg-subtle">{fmtKm(dist)} {fromOffice ? "from the office" : "away"} · about {fmtMin(driveMin(dist * 1.35))} by car</p>}
          </div>
        </div>
        {p.sizes.length > 0 && <p className="truncate border-t border-border px-3 py-1.5 text-xs text-fg-muted">{p.sizes.join(" · ")}</p>}
        <PinNote p={p} canPin={canPin} onFindAgain={onFindAgain} />
        <div className="flex flex-wrap gap-2 border-t border-border p-2.5">
          <Button size="sm" variant={inVisit ? "soft" : "primary"} onClick={onToggle}>{inVisit ? <><Check /> Stop {stop ?? ""} on the visit</> : <><Plus /> Add to visit</>}</Button>
          <Button size="sm" variant="secondary" onClick={onAround}><Crosshair /> Around here</Button>
          <Button size="sm" variant="ghost" asChild><a href={placeUrl(at)} target="_blank" rel="noopener noreferrer"><ExternalLink /> Google Maps</a></Button>
        </div>
      </Card>
    </div>
  );
}

/** Where the pin came from, so a wrong one gets fixed: found by name, only the area, or placed by a person. */
function PinNote({ p, canPin, onFindAgain }: { p: MapProject; canPin: boolean; onFindAgain: () => void }) {
  const drag = canPin ? " Wrong spot? Drag the pin to the gate." : "";
  const text = p.pin_status === "approx" ? `Only the area was found${p.pin_label ? ` (${p.pin_label.split(",").slice(0, 2).join(",")})` : ""}, not the society itself.${drag}`
    : p.pin_status === "auto" ? `Placed from its address.${drag}`
    : p.pin_status === "manual" ? "Pinned by your team." : null;
  if (!text) return null;
  return (
    <div className={cn("flex items-start gap-2 border-t border-border px-3 py-2 text-xs", p.pin_status === "approx" ? "bg-warning-soft/60 text-warning" : "text-fg-subtle")}>
      <MapPin className="mt-0.5 size-3.5 shrink-0" />
      <span className="min-w-0 flex-1">{text}</span>
      {canPin && p.pin_status !== "manual" && <button type="button" onClick={onFindAgain} className="shrink-0 font-medium text-primary hover:underline">Find again</button>}
    </div>
  );
}

function RoutePanel({ stops, office, notPinned, onPick, onStart }: {
  stops: { item: MapProject; at: LatLng }[]; office: (LatLng & { name: string }) | null; notPinned: string[]; onPick: (id: string) => void; onStart: () => void;
}) {
  if (!stops.length && !notPinned.length) {
    return (
      <Card className="flex items-start gap-3 p-4">
        <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-primary-soft text-primary"><Route className="size-5" /></span>
        <div><p className="text-sm font-medium">Plan a site visit</p><p className="mt-0.5 text-xs text-fg-muted">Tap <Plus className="inline size-3.5 align-[-2px]" /> on up to {MAX_SOCIETIES} societies. We'll put them in the shortest order{office ? " from the office" : ""}.</p></div>
      </Card>
    );
  }
  const legs = stops.map((s, i) => { const from = i === 0 ? office : stops[i - 1].at; return from ? roadKm(from, s.at) : null; });
  const total = legs.reduce<number>((a, x) => a + (x ?? 0), 0);
  return (
    <Card className="overflow-hidden">
      <div className="flex items-center justify-between gap-2 px-4 pb-1 pt-3">
        <p className="text-sm font-semibold">Site-visit route</p>
        {stops.length > 0 && <span className="text-xs tabular-nums text-fg-muted">about {fmtKm(total)} · {fmtMin(driveMin(total))}</span>}
      </div>
      <ol className="px-4 py-2">
        {office && stops.length > 0 && <li className="flex items-center gap-3 pb-1 text-xs text-fg-muted"><span className="grid size-6 place-items-center rounded-md bg-fg text-bg"><Building2 className="size-3.5" /></span>Start at {office.name}</li>}
        {stops.map((s, i) => (
          <li key={s.item.id} className="relative">
            {legs[i] != null && <p className="ml-3 border-l border-dashed border-border-strong py-1 pl-6 text-[0.6875rem] tabular-nums text-fg-subtle">about {fmtKm(legs[i]!)} · {fmtMin(driveMin(legs[i]!))}</p>}
            <div className="flex items-center gap-3">
              <span className="grid size-6 shrink-0 place-items-center rounded-full bg-primary text-xs font-bold text-primary-fg">{i + 1}</span>
              <button type="button" onClick={() => onPick(s.item.id)} className="min-w-0 flex-1 truncate text-left text-sm font-medium hover:text-primary">{s.item.name}</button>
              <button type="button" onClick={() => societyCompare.remove(s.item.id)} aria-label={`Remove ${s.item.name}`} className="grid size-6 place-items-center rounded-md text-fg-subtle hover:bg-surface-hover hover:text-danger"><X className="size-3.5" /></button>
            </div>
          </li>
        ))}
      </ol>
      {notPinned.length > 0 && <p className="px-4 pb-2 text-xs text-warning">Not pinned, so not on the route: {notPinned.join(", ")}</p>}
      <div className="grid grid-cols-2 gap-2 border-t border-border p-3">
        <Button size="sm" variant="secondary" asChild disabled={!stops.length}><a href={directionsUrl(office, stops.map((s) => s.at))} target="_blank" rel="noopener noreferrer"><Navigation /> Directions</a></Button>
        <Button size="sm" variant="secondary" asChild><Link href="/app/compare?tab=societies"><Scale /> Compare</Link></Button>
        <Button size="sm" className="col-span-2" onClick={onStart}><Presentation /> Start client mode</Button>
      </div>
    </Card>
  );
}
