/** Map helpers for Properties › Map and Client mode: reading a pasted Google Maps link, distances, the shortest visit order. */

export type LatLng = { lat: number; lng: number };
export type Office = { name: string; address: string | null; latitude: number; longitude: number };
export type MapProject = {
  id: string; name: string; developer: string | null; stage: string; kind: string; where: string; city: string | null; region: string | null;
  latitude: number | null; longitude: number | null; pin_status: PinStatus; pin_label: string | null; starting_price: number | null; available: number; flats: number; sizes: string[]; cover_url: string | null;
  /** The society's logo (Edit details › Society logo); without one the map shows `initials` on `color`. */
  logo_url?: string | null; initials?: string; color?: string;
};
/** How a pin was set: found by name, only the area found, placed by a person, not matched, or not looked up yet. */
export type PinStatus = "auto" | "approx" | "manual" | "not_found" | null;
export type MapData = { office: Office | null; projects: MapProject[] };

const ok = (lat: number, lng: number) => Number.isFinite(lat) && Number.isFinite(lng) && Math.abs(lat) <= 90 && Math.abs(lng) <= 180 && !(lat === 0 && lng === 0);

/** "28.3897, 77.0617", a Google Maps link (…/@28.38,77.06,15z, ?q=28.38,77.06, !3d28.38!4d77.06) or an Apple/OSM link → a point. */
export function parseLatLng(raw: string): LatLng | null {
  const t = (raw || "").trim();
  if (!t) return null;
  const tries = [
    /!3d(-?\d+(?:\.\d+)?)!4d(-?\d+(?:\.\d+)?)/, // the exact pin inside a Google place link
    /[?&](?:q|query|ll|destination|center|daddr)=(-?\d+(?:\.\d+)?)(?:,|%2C)\s*(-?\d+(?:\.\d+)?)/i,
    /@(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)/,
    /mlat=(-?\d+(?:\.\d+)?)&mlon=(-?\d+(?:\.\d+)?)/,
    /^\(?\s*(-?\d{1,2}(?:\.\d+)?)\s*[,\s]\s*(-?\d{1,3}(?:\.\d+)?)\s*\)?$/,
  ];
  for (const rx of tries) {
    const m = t.match(rx);
    if (m) { const lat = Number(m[1]), lng = Number(m[2]); if (ok(lat, lng)) return { lat: Math.round(lat * 1e6) / 1e6, lng: Math.round(lng * 1e6) / 1e6 }; }
  }
  return null;
}

/** Straight-line km between two points. */
export function km(a: LatLng, b: LatLng): number {
  const r = (d: number) => (d * Math.PI) / 180;
  const h = Math.sin(r(b.lat - a.lat) / 2) ** 2 + Math.cos(r(a.lat)) * Math.cos(r(b.lat)) * Math.sin(r(b.lng - a.lng) / 2) ** 2;
  return 6371 * 2 * Math.asin(Math.min(1, Math.sqrt(h)));
}
/** City roads wind: about a third longer than the straight line. Shown as "about", Google Maps gives the real figure. */
export const roadKm = (a: LatLng, b: LatLng) => km(a, b) * 1.35;
export const fmtKm = (n: number) => (n < 1 ? `${Math.round(n * 1000)} m` : `${n < 10 ? n.toFixed(1) : Math.round(n)} km`);
/** Rough drive time at Gurugram/NCR city speeds (~22 km/h door to door). */
export const driveMin = (roadKmValue: number) => Math.max(3, Math.round((roadKmValue / 22) * 60));
export const fmtMin = (m: number) => (m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60 ? `${m % 60} min` : ""}`.trim());

export const pointOf = (p: { latitude: number | null; longitude: number | null }): LatLng | null => (p.latitude != null && p.longitude != null ? { lat: p.latitude, lng: p.longitude } : null);

/** The order to visit the stops in that drives the least, starting from `start` (the office). Up to 7 stops are tried every way. */
export function shortestOrder<T>(start: LatLng | null, stops: { item: T; at: LatLng }[]): { item: T; at: LatLng }[] {
  if (stops.length < 2) return stops;
  const cost = (order: { at: LatLng }[]) => order.reduce((s, x, i) => s + (i === 0 ? (start ? km(start, x.at) : 0) : km(order[i - 1].at, x.at)), 0);
  if (stops.length <= 7) {
    let best = stops, bestCost = cost(stops);
    const permute = (rest: typeof stops, acc: typeof stops) => {
      if (!rest.length) { const c = cost(acc); if (c < bestCost) { best = acc; bestCost = c; } return; }
      rest.forEach((x, i) => permute([...rest.slice(0, i), ...rest.slice(i + 1)], [...acc, x]));
    };
    permute(stops, []);
    return best;
  }
  // many stops: nearest next stop each time
  const left = [...stops]; const out: typeof stops = []; let here = start ?? left[0].at;
  while (left.length) { let bi = 0; left.forEach((x, i) => { if (km(here, x.at) < km(here, left[bi].at)) bi = i; }); here = left[bi].at; out.push(left.splice(bi, 1)[0]); }
  return out;
}

/** Turn-by-turn directions in Google Maps (the app on a phone): from the office (or here) through every stop in order. */
export function directionsUrl(start: LatLng | null, stops: LatLng[]): string {
  const s = (p: LatLng) => `${p.lat},${p.lng}`;
  const u = new URL("https://www.google.com/maps/dir/");
  u.searchParams.set("api", "1");
  if (start) u.searchParams.set("origin", s(start));
  const last = stops[stops.length - 1];
  if (last) u.searchParams.set("destination", s(last));
  if (stops.length > 1) u.searchParams.set("waypoints", stops.slice(0, -1).map(s).join("|"));
  u.searchParams.set("travelmode", "driving");
  return u.toString();
}
/** A pin in Google Maps. */
export const placeUrl = (p: LatLng) => `https://www.google.com/maps/search/?api=1&query=${p.lat},${p.lng}`;
