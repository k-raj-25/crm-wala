import { useQuery, keepPreviousData } from "@tanstack/react-query";
import { api } from "./api";

/** Where a project is, biggest to smallest. The same `?country=…&state=…` params filter Projects, Leads and Inventory. */
export const PLACE_LEVELS = ["country", "state", "city", "region", "locality", "sector"] as const;
export type PlaceLevel = (typeof PLACE_LEVELS)[number];
export const PLACE_LABEL: Record<PlaceLevel, string> = { country: "Country", state: "State", city: "City", region: "Region", locality: "Locality", sector: "Sector" };
export const PLACE_ALL: Record<PlaceLevel, string> = { country: "All countries", state: "All states", city: "All cities", region: "All regions", locality: "All localities", sector: "All sectors" };
/** Every URL param the place filters use, so lists can count and clear them. */
export const PLACE_PARAMS = [...PLACE_LEVELS, "project_id"] as const;

export type PlaceOption = { value: string; count: number };
export type PlaceFacets = Record<PlaceLevel, PlaceOption[]> & { projects: { id: string; name: string }[]; projects_total: number; bhks?: string[] };
export type PlaceSelection = Partial<Record<PlaceLevel | "project_id", string>>;

/** Picks from a URL: only the place params, blanks dropped. */
export const placeFrom = (get: (k: string) => string | null): PlaceSelection =>
  Object.fromEntries(PLACE_PARAMS.map((k) => [k, get(k) ?? ""]).filter(([, v]) => v)) as PlaceSelection;

/** Picking a level clears the smaller ones below it (and the project), since they may not be in the new place. */
export function pickPlace(sel: PlaceSelection, level: PlaceLevel | "project_id", value: string): PlaceSelection {
  const next: PlaceSelection = { ...sel, [level]: value || undefined };
  if (level !== "project_id") {
    PLACE_LEVELS.slice(PLACE_LEVELS.indexOf(level) + 1).forEach((l) => { delete next[l]; });
    delete next.project_id;
  }
  return Object.fromEntries(Object.entries(next).filter(([, v]) => v)) as PlaceSelection;
}

/** Choices for each place box, narrowed by what's picked above it. Shared by every screen (one cache entry per selection). */
export const usePlaces = (sel: PlaceSelection = {}, opts: { enabled?: boolean; bhks?: boolean } = {}) => {
  const levels = Object.fromEntries(PLACE_LEVELS.filter((l) => sel[l]).map((l) => [l, sel[l]!]));
  return useQuery({
    queryKey: ["projects", "places", levels, !!opts.bhks], enabled: opts.enabled ?? true, staleTime: 60_000, placeholderData: keepPreviousData,
    queryFn: () => api.get<PlaceFacets>("/api/v1/projects/places", { ...levels, ...(opts.bhks ? { with: "bhks" } : {}) }),
  });
};
