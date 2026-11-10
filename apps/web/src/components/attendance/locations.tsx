"use client";
import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, Footprints, LogIn, LogOut, MapPin, MapPinOff, Minus, Plus, Radio, Route, Users } from "lucide-react";
import * as React from "react";
import { Avatar, Badge, Button, Card, CardBody, Drawer, EmptyState, ErrorState, Skeleton, Tooltip, cn, formatDate, timeAgo } from "@crm/ui";
import { api } from "@/lib/api";

type Ping = { id: string; at: string; lat: number | null; lng: number | null; accuracy: number | null; status: "ok" | "denied" | "unavailable" | "declined"; source: "auto" | "check_in" | "check_out"; km_from_last?: number | null };
type State = "live" | "blocked" | "no_fix" | "away" | "never";
type Person = { user_id: string; name: string; avatar_url: string | null; role: string; state: State; last: Ping | null; last_try: Ping | null; today: number };
type Team = { every_minutes: number; when: "always" | "checked_in"; timezone: string; people: Person[]; counts: Record<State, number> };
type Stop = { kind: "stop"; id: string; n: number; from: string; to: string; lat: number; lng: number; accuracy: number | null; count: number; sources: ("check_in" | "check_out")[]; km_from_last: number | null };
type Missed = { kind: "missed"; status: Exclude<Ping["status"], "ok">; from: string; to: string; count: number };
type History = { date: string; user: { id: string; name: string }; timeline: (Stop | Missed)[]; places: number; found: number; missed: number; km: number; days_with_pings: string[] };

const STATE: Record<State, { label: string; tone: "success" | "danger" | "warning" | "neutral"; dot: string }> = {
  live: { label: "Live", tone: "success", dot: "bg-success" }, blocked: { label: "Location blocked", tone: "danger", dot: "bg-danger" },
  no_fix: { label: "No signal", tone: "warning", dot: "bg-warning" }, away: { label: "CRM closed", tone: "neutral", dot: "bg-fg-subtle" },
  never: { label: "Not shared yet", tone: "neutral", dot: "bg-fg-subtle" },
};
const MISSED: Record<Exclude<Ping["status"], "ok">, string> = { denied: "Location blocked in the browser", unavailable: "Phone couldn't find a location", declined: "Said “not now”" };
const mapLink = (p: { lat: number | null; lng: number | null }) => `https://www.google.com/maps?q=${p.lat},${p.lng}`;
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const addDays = (s: string, n: number) => { const [y, m, d] = s.split("-").map(Number); return iso(new Date(y, m - 1, d + n)); };
const dayLabel = (s: string) => { const [y, m, d] = s.split("-").map(Number); return new Date(y, m - 1, d).toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" }); };

/* ---------- a small map: OpenStreetMap tiles, pins and an optional trail ---------- */
// Swap the tile server with NEXT_PUBLIC_MAP_TILES (e.g. a paid provider) once the team grows; OSM's own tiles are for light use.
const TILES = process.env.NEXT_PUBLIC_MAP_TILES || "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
const T = 256;
const project = (lat: number, lng: number, z: number) => {
  const s = T * 2 ** z; const r = (Math.max(-85, Math.min(85, lat)) * Math.PI) / 180;
  return { x: ((lng + 180) / 360) * s, y: ((1 - Math.log(Math.tan(r) + 1 / Math.cos(r)) / Math.PI) / 2) * s };
};
export type Pin = { id: string; lat: number; lng: number; label: React.ReactNode; title: string; tone?: "primary" | "success" | "muted"; ring?: number };

function TileMap({ pins, trail, height = 380, selected, onSelect }: { pins: Pin[]; trail?: boolean; height?: number; selected?: string | null; onSelect?: (id: string) => void }) {
  const ref = React.useRef<HTMLDivElement>(null);
  const [w, setW] = React.useState(0);
  const [zoomBy, setZoomBy] = React.useState(0);
  const [pan, setPan] = React.useState({ x: 0, y: 0 });
  const drag = React.useRef<{ x: number; y: number; px: number; py: number } | null>(null);
  React.useEffect(() => {
    const el = ref.current; if (!el) return;
    const ro = new ResizeObserver(([e]) => setW(e.contentRect.width)); ro.observe(el); return () => ro.disconnect();
  }, []);
  const key = pins.map((p) => p.id).join();
  React.useEffect(() => { setZoomBy(0); setPan({ x: 0, y: 0 }); }, [key]);

  // the closest zoom that fits every pin, with room for the pins themselves
  const fit = React.useMemo(() => {
    if (!pins.length || !w) return 12;
    for (let z = 17; z > 2; z--) {
      const xs = pins.map((p) => project(p.lat, p.lng, z));
      const dx = Math.max(...xs.map((p) => p.x)) - Math.min(...xs.map((p) => p.x)); const dy = Math.max(...xs.map((p) => p.y)) - Math.min(...xs.map((p) => p.y));
      if (dx <= w - 96 && dy <= height - 96) return pins.length === 1 ? 15 : z;
    }
    return 3;
  }, [key, w, height]); // eslint-disable-line react-hooks/exhaustive-deps
  const z = Math.max(3, Math.min(18, fit + zoomBy));
  const pts = pins.map((p) => ({ ...p, ...project(p.lat, p.lng, z) }));
  const cx = pts.length ? (Math.min(...pts.map((p) => p.x)) + Math.max(...pts.map((p) => p.x))) / 2 : project(22.5, 79, z).x;
  const cy = pts.length ? (Math.min(...pts.map((p) => p.y)) + Math.max(...pts.map((p) => p.y))) / 2 : project(22.5, 79, z).y;
  const left = cx - w / 2 - pan.x; const top = cy - height / 2 - pan.y;
  const tiles: { x: number; y: number; k: string }[] = [];
  const n = 2 ** z;
  if (w) for (let tx = Math.floor(left / T); tx <= Math.floor((left + w) / T); tx++) for (let ty = Math.floor(top / T); ty <= Math.floor((top + height) / T); ty++) {
    if (ty < 0 || ty >= n) continue;
    tiles.push({ x: tx, y: ty, k: `${z}/${tx}/${ty}` });
  }
  const url = (tx: number, ty: number) => TILES.replace("{z}", String(z)).replace("{x}", String(((tx % n) + n) % n)).replace("{y}", String(ty));
  const zoom = (d: number) => { setZoomBy((v) => v + d); setPan((p) => ({ x: p.x * 2 ** d, y: p.y * 2 ** d })); };

  return (
    <div ref={ref} className="relative touch-none select-none overflow-hidden rounded-xl border border-border bg-bg-subtle [background-image:linear-gradient(var(--border)_1px,transparent_1px),linear-gradient(90deg,var(--border)_1px,transparent_1px)] [background-size:32px_32px]"
      style={{ height }} onPointerDown={(e) => { if ((e.target as HTMLElement).closest("button")) return; drag.current = { x: e.clientX, y: e.clientY, px: pan.x, py: pan.y }; (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId); }}
      onPointerMove={(e) => { const d = drag.current; if (d) setPan({ x: d.px + e.clientX - d.x, y: d.py + e.clientY - d.y }); }}
      onPointerUp={() => { drag.current = null; }} onPointerCancel={() => { drag.current = null; }}
      onWheel={(e) => { if (e.ctrlKey || e.metaKey) { e.preventDefault(); zoom(e.deltaY < 0 ? 1 : -1); } }}>
      <div className="absolute inset-0 cursor-grab active:cursor-grabbing dark:[filter:invert(1)_hue-rotate(180deg)_brightness(0.95)_contrast(0.9)]">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        {tiles.map((t) => <img key={t.k} src={url(t.x, t.y)} alt="" draggable={false} loading="lazy" className="absolute size-64 max-w-none" style={{ left: t.x * T - left, top: t.y * T - top }}
          onError={(e) => { (e.currentTarget as HTMLImageElement).style.visibility = "hidden"; }} />)}
      </div>
      {trail && pts.length > 1 && <svg className="pointer-events-none absolute inset-0 size-full" aria-hidden>
        <polyline points={pts.map((p) => `${p.x - left},${p.y - top}`).join(" ")} fill="none" stroke="var(--primary)" strokeOpacity={0.75} strokeWidth={3} strokeLinejoin="round" strokeLinecap="round" strokeDasharray="1 7" />
      </svg>}
      {pts.map((p) => {
        const on = selected === p.id;
        return (
          <button key={p.id} type="button" title={p.title} aria-label={p.title} onClick={() => onSelect?.(p.id)}
            className={cn("absolute -translate-x-1/2 -translate-y-1/2 transition-transform hover:z-20 hover:scale-110", on && "z-10 scale-110")} style={{ left: p.x - left, top: p.y - top }}>
            {p.ring != null && p.ring > 0 && <span aria-hidden className="pointer-events-none absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 rounded-full bg-primary/10 ring-1 ring-primary/25"
              style={{ width: Math.min(400, (p.ring / (156543 * Math.cos((p.lat * Math.PI) / 180) / 2 ** z)) * 2), height: Math.min(400, (p.ring / (156543 * Math.cos((p.lat * Math.PI) / 180) / 2 ** z)) * 2) }} />}
            <span className={cn("relative grid min-w-7 place-items-center rounded-full border-2 border-white px-1 text-[0.6875rem] font-semibold shadow-md h-7 dark:border-[oklch(0.25_0.01_260)]",
              p.tone === "muted" ? "bg-fg-subtle text-white" : p.tone === "success" ? "bg-success text-white" : "bg-primary text-primary-fg", on && "ring-4 ring-primary/30")}>{p.label}</span>
          </button>
        );
      })}
      <div className="absolute right-2 top-2 flex flex-col overflow-hidden rounded-lg border border-border bg-surface-solid shadow-sm">
        <button type="button" aria-label="Zoom in" className="grid size-8 place-items-center hover:bg-bg-subtle" onClick={() => zoom(1)}><Plus className="size-4" /></button>
        <button type="button" aria-label="Zoom out" className="grid size-8 place-items-center border-t border-border hover:bg-bg-subtle" onClick={() => zoom(-1)}><Minus className="size-4" /></button>
      </div>
      <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer" className="absolute bottom-1 right-1.5 rounded-[2px] bg-surface-solid/80 px-1.5 py-0.5 text-[0.625rem] text-fg-muted">© OpenStreetMap</a>
    </div>
  );
}

/* ---------- the owner's tab ---------- */
const initialsOf = (name: string) => name.split(/\s+/).filter(Boolean).map((w) => w[0]).slice(0, 2).join("").toUpperCase();

function Stat({ icon, n, label, tone }: { icon: React.ReactNode; n: number | string; label: string; tone: string }) {
  return <Card className="flex items-center gap-3 px-4 py-3"><span className={cn("grid size-9 place-items-center rounded-full [&_svg]:size-4", tone)}>{icon}</span><div><p className="text-xl font-semibold tabular leading-tight">{n}</p><p className="text-xs text-fg-muted">{label}</p></div></Card>;
}

export function LocationsView() {
  const q = useQuery({ queryKey: ["locations", "team"], queryFn: () => api.get<Team>("/api/v1/locations/team"), refetchInterval: 60_000 });
  const [sel, setSel] = React.useState<string | null>(null);
  const [open, setOpen] = React.useState<Person | null>(null);
  const t = q.data; const tz = t?.timezone;
  const pins: Pin[] = (t?.people ?? []).filter((p) => p.last).map((p) => ({
    id: p.user_id, lat: p.last!.lat!, lng: p.last!.lng!, label: initialsOf(p.name), tone: p.state === "live" ? "success" : "muted",
    title: `${p.name}, ${timeAgo(p.last!.at)}`,
  }));
  if (q.isError) return <ErrorState onRetry={() => q.refetch()} />;
  return (
    <div className="space-y-4">
      {t ? <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Stat icon={<Radio />} n={t.counts.live} label="Sharing now" tone="bg-success-soft text-success" />
        <Stat icon={<MapPinOff />} n={t.counts.blocked + t.counts.no_fix} label="Blocked or no signal" tone="bg-danger-soft text-danger" />
        <Stat icon={<MapPin />} n={t.counts.away} label="CRM closed" tone="bg-bg-subtle text-fg-muted" />
        <Stat icon={<Users />} n={t.counts.never} label="Not shared yet" tone="bg-info-soft text-info" />
      </div> : <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-[66px] rounded-2xl" />)}</div>}
      {t && <p className="text-[0.8125rem] text-fg-muted">{t.every_minutes ? <>A location is noted every {t.every_minutes} minutes while each person has the CRM open{t.when === "checked_in" ? " and is checked in" : ""}. Browsers can&apos;t share it once the CRM is closed.</> : <>Location tracking is off. Turn it on in Settings → Attendance.</>}</p>}
      <div className="grid gap-4 lg:grid-cols-[1fr_440px]">
        <Card className="min-w-0 p-3">{t ? pins.length ? <TileMap pins={pins} selected={sel} onSelect={(id) => setSel(id)} height={440} />
          : <EmptyState compact icon={<MapPin />} title="No locations yet" description="They show up here once people open the CRM and allow location." /> : <Skeleton className="h-[440px] rounded-xl" />}</Card>
        <Card className="min-w-0">
          {!t ? <CardBody><Skeleton className="h-96" /></CardBody> : !t.people.length ? <EmptyState compact icon={<Users />} title="Nobody to show" description="Invite your team and their locations appear here." /> : (
            <ul className="max-h-[464px] divide-y divide-border overflow-y-auto">
              {t.people.map((p) => {
                const s = STATE[p.state]; const miss = p.last_try && p.last_try.status !== "ok" ? p.last_try : null;
                return (
                  <li key={p.user_id} className={cn("flex items-center gap-3 px-4 py-3 transition-colors", sel === p.user_id && "bg-primary-soft/60")}>
                    <button className="flex min-w-0 flex-1 items-center gap-3 text-left" onClick={() => setSel(p.user_id)}>
                      <span className="relative"><Avatar name={p.name} src={p.avatar_url} size={36} /><span className={cn("absolute -bottom-0.5 -right-0.5 size-3 rounded-full border-2 border-[var(--surface-solid)]", s.dot)} /></span>
                      <span className="min-w-0">
                        <span className="block truncate text-sm font-medium">{p.name}</span>
                        <span className="block truncate text-xs text-fg-muted">
                          {p.last ? <Tooltip content={`${formatDate(p.last.at, "datetime", tz)}${p.last.accuracy != null ? `, within ${p.last.accuracy} m` : ""}`}><span>Seen {timeAgo(p.last.at)}{p.today > 0 && <> · {p.today} today</>}</span></Tooltip> : "No location yet"}
                        </span>
                        {miss && <span className="block truncate text-xs text-warning">{MISSED[miss.status as Exclude<Ping["status"], "ok">]}, {timeAgo(miss.at)}</span>}
                      </span>
                    </button>
                    {!miss && <Badge tone={s.tone} className="hidden sm:inline-flex">{s.label}</Badge>}
                    <Button size="sm" variant="secondary" onClick={() => setOpen(p)} aria-label={`${p.name}'s location history`}><Route /> History</Button>
                  </li>
                );
              })}
            </ul>
          )}
        </Card>
      </div>
      <Drawer open={!!open} onOpenChange={(o) => !o && setOpen(null)} title={open?.name ?? ""} description="Where they were, day by day." width={720}>
        {open && <PersonHistory userId={open.user_id} tz={tz} />}
      </Drawer>
    </div>
  );
}

const span = (a: string, b: string) => { const m = Math.round((Date.parse(b) - Date.parse(a)) / 60_000); return m < 60 ? `${m} min` : `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, "0")}m`; };

function PersonHistory({ userId, tz }: { userId: string; tz?: string }) {
  const today = iso(new Date());
  const [date, setDate] = React.useState(today);
  const [sel, setSel] = React.useState<string | null>(null);
  const q = useQuery({ queryKey: ["locations", "history", userId, date], queryFn: () => api.get<History>(`/api/v1/locations/history/${userId}`, { date }) });
  const h = q.data;
  const stops = (h?.timeline ?? []).filter((x): x is Stop => x.kind === "stop");
  const time = (s: string) => formatDate(s, "time", tz);
  const pins: Pin[] = stops.map((p) => ({ id: p.id, lat: p.lat, lng: p.lng, label: p.n, ring: p.id === sel ? p.accuracy ?? 0 : 0,
    title: `${p.n}. ${time(p.from)}${p.to !== p.from ? ` – ${time(p.to)}` : ""}` }));
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1">
          <Button variant="ghost" size="icon-sm" aria-label="Previous day" onClick={() => setDate(addDays(date, -1))}><ChevronLeft /></Button>
          <span className="min-w-36 text-center text-sm font-medium">{date === today ? "Today" : dayLabel(date)}</span>
          <Button variant="ghost" size="icon-sm" aria-label="Next day" disabled={date >= today} onClick={() => setDate(addDays(date, 1))}><ChevronRight /></Button>
        </div>
        {h && h.days_with_pings.length > 0 && <div className="flex max-w-full gap-1.5 overflow-x-auto">{h.days_with_pings.slice(0, 7).map((d) => (
          <button key={d} onClick={() => setDate(d)} className={cn("h-7 shrink-0 rounded-full border px-2.5 text-xs font-medium transition-colors", d === date ? "border-transparent bg-primary text-primary-fg" : "border-border text-fg-muted hover:border-border-strong hover:text-fg")}>{d === today ? "Today" : dayLabel(d)}</button>))}</div>}
      </div>
      {q.isError ? <ErrorState compact onRetry={() => q.refetch()} /> : !h ? <Skeleton className="h-80 rounded-xl" /> : <>
        <div className="grid grid-cols-3 gap-2">
          <Stat icon={<MapPin />} n={h.places} label={`Place${h.places === 1 ? "" : "s"} · ${h.found} notes`} tone="bg-primary-soft text-primary" />
          <Stat icon={<MapPinOff />} n={h.missed} label="Missed" tone="bg-warning-soft text-warning" />
          <Stat icon={<Footprints />} n={`${h.km} km`} label="Between places" tone="bg-success-soft text-success" />
        </div>
        {pins.length ? <TileMap pins={pins} trail selected={sel} onSelect={setSel} height={320} />
          : <EmptyState compact icon={<MapPin />} title="No locations this day" description="Either the CRM wasn't open or the browser couldn't share a location." />}
        {h.timeline.length > 0 && <ol className="relative space-y-1 before:absolute before:bottom-4 before:left-[19px] before:top-4 before:w-px before:bg-border">
          {h.timeline.map((x, i) => x.kind === "missed" ? (
            <li key={`m${i}`} className="relative flex items-start gap-3 px-1 py-2">
              <span className="relative z-[1] grid size-[30px] shrink-0 place-items-center rounded-full border border-dashed border-warning bg-surface-solid text-warning"><MapPinOff className="size-3.5" /></span>
              <span className="min-w-0 flex-1 pt-0.5 text-sm"><span className="font-medium tabular">{time(x.from)}{x.to !== x.from && ` – ${time(x.to)}`}</span>
                <span className="ml-2 text-fg-muted">{MISSED[x.status]}{x.count > 1 && ` (${x.count} times)`}</span></span>
            </li>
          ) : (
            <li key={x.id}>
              <button onClick={() => setSel(x.id)} className={cn("relative flex w-full items-start gap-3 rounded-xl px-1 py-2 text-left transition-colors hover:bg-bg-subtle", sel === x.id && "bg-primary-soft/60")}>
                <span className="relative z-[1] grid size-[30px] shrink-0 place-items-center rounded-full bg-primary text-[0.6875rem] font-semibold text-primary-fg">{x.n}</span>
                <span className="min-w-0 flex-1 pt-0.5">
                  <span className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm"><span className="font-medium tabular">{time(x.from)}{x.to !== x.from && ` – ${time(x.to)}`}</span>
                    {x.sources.includes("check_in") && <Badge tone="success"><LogIn className="size-3" /> Checked in</Badge>}
                    {x.sources.includes("check_out") && <Badge tone="neutral"><LogOut className="size-3" /> Checked out</Badge>}</span>
                  <span className="mt-0.5 flex flex-wrap gap-x-3 text-xs text-fg-muted">
                    <span>{x.count > 1 ? `Here ${span(x.from, x.to)} · ${x.count} notes` : "Noted once"}</span>
                    {x.accuracy != null && <span>within {x.accuracy} m</span>}
                    {x.km_from_last != null && <span>{x.km_from_last} km from place {x.n - 1}</span>}
                    <span className="tabular">{x.lat.toFixed(5)}, {x.lng.toFixed(5)}</span>
                  </span>
                </span>
                <a href={mapLink(x)} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()} className="shrink-0 pt-0.5 text-xs font-medium text-primary hover:underline">Open map</a>
              </button>
            </li>
          ))}
        </ol>}
      </>}
    </div>
  );
}
