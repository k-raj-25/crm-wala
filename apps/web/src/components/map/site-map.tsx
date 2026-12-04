"use client";
/* The map behind Properties › Map and Client mode. Leaflet is loaded in the browser only (it needs `window`), and every layer is
   redrawn from props, so the page stays the one source of truth: pins, the office, the radius ring and the route. */
import type * as Leaflet from "leaflet";
import "leaflet/dist/leaflet.css";
import * as React from "react";
import { cn, useTheme } from "@crm/ui";
import type { LatLng } from "@/lib/map";

export type MapPin = { id: string; name: string; at: LatLng; stop?: number; dim?: boolean; selected?: boolean; approx?: boolean; draggable?: boolean };
export type Tiles = "street" | "satellite";

type Props = {
  pins: MapPin[];
  office?: (LatLng & { name: string }) | null;
  ring?: { at: LatLng; km: number } | null;
  route?: LatLng[];
  tiles?: Tiles;
  placing?: boolean;
  focus?: { at: LatLng; zoom?: number; key: number } | null;
  fitKey?: string;
  onPin?: (id: string) => void;
  /** a pin was dragged to a new spot (only pins marked draggable) */
  onMove?: (id: string, at: LatLng) => void;
  onMapClick?: (at: LatLng) => void;
  className?: string;
  interactive?: boolean;
};

// Google Maps tiles (no key): roads, and satellite photos with road and place names. Dark mode shows the road map with its colours turned
// down (see .site-map.is-dark in globals.css). NEXT_PUBLIC_MAP_TILES swaps in another tile server; OpenStreetMap is the fallback.
const GOOGLE = { attribution: 'Map data &copy; <a href="https://www.google.com/maps" target="_blank" rel="noopener noreferrer">Google</a>', maxZoom: 20, subdomains: "0123" };
const TILE = {
  street: process.env.NEXT_PUBLIC_MAP_TILES ? { url: process.env.NEXT_PUBLIC_MAP_TILES, attribution: "", maxZoom: 19, subdomains: "abc" } : { url: "https://mt{s}.google.com/vt/lyrs=m&hl=en&x={x}&y={y}&z={z}", ...GOOGLE },
  satellite: { url: "https://mt{s}.google.com/vt/lyrs=y&hl=en&x={x}&y={y}&z={z}", ...GOOGLE },
  backup: { url: "https://tile.openstreetmap.org/{z}/{x}/{y}.png", attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>', maxZoom: 19, subdomains: "abc" },
};

const esc = (s: string) => s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);
const OFFICE_SVG = '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 22V4a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v18Z"/><path d="M6 12H4a2 2 0 0 0-2 2v6a2 2 0 0 0 2 2h2"/><path d="M18 9h2a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-2"/><path d="M10 6h4"/><path d="M10 10h4"/><path d="M10 14h4"/><path d="M10 18h4"/></svg>';

export function SiteMap({ pins, office, ring, route = [], tiles = "street", placing, focus, fitKey, onPin, onMove, onMapClick, className, interactive = true }: Props) {
  const el = React.useRef<HTMLDivElement>(null);
  const [L, setL] = React.useState<typeof Leaflet | null>(null);
  const map = React.useRef<Leaflet.Map | null>(null);
  const layers = React.useRef<{ tiles?: Leaflet.TileLayer; pins?: Leaflet.LayerGroup; extra?: Leaflet.LayerGroup }>({});
  const handlers = React.useRef({ onPin, onMove, onMapClick });
  handlers.current = { onPin, onMove, onMapClick };
  const { resolved } = useTheme();

  // load Leaflet and make the map once
  React.useEffect(() => {
    let dead = false;
    import("leaflet").then((mod) => {
      if (dead || !el.current || map.current) return;
      const lf = (mod as unknown as { default?: typeof Leaflet }).default ?? (mod as unknown as typeof Leaflet);
      const m = lf.map(el.current, { zoomControl: false, attributionControl: true, scrollWheelZoom: interactive, dragging: interactive, tap: true } as Leaflet.MapOptions)
        .setView([28.4595, 77.0266], 11);
      lf.control.zoom({ position: "bottomright" }).addTo(m);
      m.attributionControl.setPrefix(false);
      m.on("click", (e: Leaflet.LeafletMouseEvent) => handlers.current.onMapClick?.({ lat: Math.round(e.latlng.lat * 1e6) / 1e6, lng: Math.round(e.latlng.lng * 1e6) / 1e6 }));
      layers.current.pins = lf.layerGroup().addTo(m);
      layers.current.extra = lf.layerGroup().addTo(m);
      map.current = m;
      setL(lf);
      // the box can change size after a panel opens; keep tiles filling it
      const ro = new ResizeObserver(() => m.invalidateSize());
      ro.observe(el.current);
      (m as unknown as { _ro: ResizeObserver })._ro = ro;
    });
    return () => {
      dead = true;
      const m = map.current as (Leaflet.Map & { _ro?: ResizeObserver }) | null;
      m?._ro?.disconnect(); m?.remove(); map.current = null;
    };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // street (light or dark to match the CRM) or satellite tiles
  React.useEffect(() => {
    const m = map.current; if (!L || !m) return;
    const t = tiles === "satellite" ? TILE.satellite : TILE.street;
    layers.current.tiles?.remove();
    const make = (x: typeof t) => L.tileLayer(x.url, { attribution: x.attribution, maxZoom: x.maxZoom, maxNativeZoom: Math.min(x.maxZoom, 19), subdomains: x.subdomains, detectRetina: true });
    const layer = make(t).addTo(m);
    layers.current.tiles = layer;
    // if the tile server refuses us (blocked network, rate limit), switch to OpenStreetMap so it never looks like a blank page
    let errors = 0;
    layer.on("tileerror", () => {
      if (++errors !== 4 || layers.current.tiles !== layer) return;
      layer.remove();
      layers.current.tiles = make(TILE.backup).addTo(m);
    });
  }, [L, tiles, resolved]);

  // pins, office, ring and route
  React.useEffect(() => {
    const m = map.current; const g = layers.current.pins; const x = layers.current.extra;
    if (!L || !m || !g || !x) return;
    g.clearLayers(); x.clearLayers();
    if (ring) {
      L.circle([ring.at.lat, ring.at.lng], { radius: ring.km * 1000, className: "sm-ring", interactive: false }).addTo(x);
    }
    if (route.length > 1) {
      L.polyline(route.map((p) => [p.lat, p.lng] as [number, number]), { className: "sm-route-under", interactive: false }).addTo(x);
      L.polyline(route.map((p) => [p.lat, p.lng] as [number, number]), { className: "sm-route", interactive: false }).addTo(x);
    }
    if (office) {
      L.marker([office.lat, office.lng], { icon: L.divIcon({ className: "sm-icon", html: `<div class="sm-office">${OFFICE_SVG}</div>`, iconSize: [34, 34], iconAnchor: [17, 17] }), zIndexOffset: 900, keyboard: false })
        .bindTooltip(esc(office.name), { direction: "top", offset: [0, -16], className: "sm-tip" }).addTo(g);
    }
    // later pins draw on top: dimmed first, then plain, then route stops, then the picked one
    const rank = (p: MapPin) => (p.selected ? 3 : p.stop ? 2 : p.dim ? 0 : 1);
    [...pins].sort((a, b) => rank(a) - rank(b)).forEach((p) => {
      const size = p.stop ? 28 : p.selected ? 22 : 16;
      const html = p.stop ? `<div class="sm-pin sm-stop${p.selected ? " is-on" : ""}">${p.stop}</div>` : `<div class="sm-pin${p.selected ? " is-on" : ""}${p.dim ? " is-dim" : ""}${p.approx ? " is-approx" : ""}"></div>`;
      L.marker([p.at.lat, p.at.lng], { icon: L.divIcon({ className: "sm-icon", html, iconSize: [size, size], iconAnchor: [size / 2, size / 2] }), zIndexOffset: rank(p) * 100, title: p.name, riseOnHover: true, draggable: !!p.draggable && !!p.selected, autoPan: true })
        .bindTooltip(esc(p.name), { direction: "top", offset: [0, -size / 2 - 2], className: "sm-tip", permanent: !!p.stop || !!p.selected })
        .on("click", (e) => { L.DomEvent.stopPropagation(e); handlers.current.onPin?.(p.id); })
        .on("dragend", (e) => { const ll = (e.target as Leaflet.Marker).getLatLng(); handlers.current.onMove?.(p.id, { lat: Math.round(ll.lat * 1e6) / 1e6, lng: Math.round(ll.lng * 1e6) / 1e6 }); })
        .addTo(g);
    });
  }, [L, pins, office, ring, route]);

  // fit everything in view when the set of pins changes (not on every redraw)
  React.useEffect(() => {
    const m = map.current; if (!L || !m) return;
    m.invalidateSize();
    const pts: [number, number][] = [...pins.filter((p) => !p.dim).map((p) => [p.at.lat, p.at.lng] as [number, number]), ...(office ? [[office.lat, office.lng] as [number, number]] : [])];
    if (ring) {
      const c = L.circle([ring.at.lat, ring.at.lng], { radius: ring.km * 1000 });
      c.addTo(m); const b = c.getBounds(); c.remove();
      m.fitBounds(b, { padding: [24, 24], maxZoom: 15 });
      return;
    }
    if (pts.length === 1) m.setView(pts[0], 14);
    else if (pts.length) m.fitBounds(L.latLngBounds(pts), { padding: [40, 40], maxZoom: 15 });
  }, [L, fitKey]); // eslint-disable-line react-hooks/exhaustive-deps

  React.useEffect(() => {
    const m = map.current; if (!L || !m || !focus) return;
    m.flyTo([focus.at.lat, focus.at.lng], Math.max(m.getZoom(), focus.zoom ?? 14), { duration: 0.6 });
  }, [L, focus?.key]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className={cn("site-map relative isolate overflow-hidden bg-bg-subtle", placing && "is-placing", resolved === "dark" && tiles !== "satellite" && "is-dark", className)}>
      <div ref={el} className="absolute inset-0" />
    </div>
  );
}
