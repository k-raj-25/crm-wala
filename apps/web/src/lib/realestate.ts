import { BadgeCheck, BookmarkCheck, DoorOpen, Hourglass, Home, KeyRound, Tag, UserCheck } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { formatMoneyCompact } from "@crm/ui";

export type UnitStatus = "vacant" | "for_sale" | "for_rent" | "on_hold" | "booked" | "sold" | "rented" | "self_occupied";

/** One entry per colour on the building. `bg` is the lit window, `ink` the text on it. Every status also has its own icon
 *  so the meaning never depends on colour alone (red/green is a common colour-blindness pair). */
export const STATUS: Record<UnitStatus, { label: string; hint: string; bg: string; bgDark: string; ink: string; inkDark: string; icon: LucideIcon; group: "open" | "progress" | "closed" | "lived" }> = {
  vacant: { label: "Vacant", hint: "Empty, not listed yet", bg: "#d4d4d8", bgDark: "#52525b", ink: "#27272a", inkDark: "#fafafa", icon: DoorOpen, group: "open" },
  for_sale: { label: "For sale", hint: "Listed for sale", bg: "#dc2626", bgDark: "#dc2626", ink: "#ffffff", inkDark: "#ffffff", icon: Tag, group: "open" },
  for_rent: { label: "For rent", hint: "Listed for rent", bg: "#0e7490", bgDark: "#0e7490", ink: "#ffffff", inkDark: "#ffffff", icon: KeyRound, group: "open" },
  on_hold: { label: "On hold", hint: "Held for a client", bg: "#7c3aed", bgDark: "#7c3aed", ink: "#ffffff", inkDark: "#ffffff", icon: Hourglass, group: "progress" },
  booked: { label: "Booked", hint: "Token paid", bg: "#2563eb", bgDark: "#2563eb", ink: "#ffffff", inkDark: "#ffffff", icon: BookmarkCheck, group: "progress" },
  sold: { label: "Sold", hint: "Sale completed", bg: "#a21caf", bgDark: "#a21caf", ink: "#ffffff", inkDark: "#ffffff", icon: BadgeCheck, group: "closed" },
  rented: { label: "Rented", hint: "Currently on rent", bg: "#15803d", bgDark: "#15803d", ink: "#ffffff", inkDark: "#ffffff", icon: UserCheck, group: "closed" },
  self_occupied: { label: "Self occupied", hint: "Lived in by the owner", bg: "#f59e0b", bgDark: "#f59e0b", ink: "#3a2100", inkDark: "#3a2100", icon: Home, group: "lived" },
};
/** Grey belongs to Vacant alone: no other status may be grey (checked when an owner picks a colour). */
export const isGreyish = (hex: string) => {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  const mx = Math.max(r, g, b), mn = Math.min(r, g, b);
  return mx === 0 || (mx - mn) / mx < 0.2;
};
const lum = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4)).reduce((a, c, i) => a + c * [0.2126, 0.7152, 0.0722][i], 0);
export const contrast = (a: string, b: string) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
/** Text colour for a tile of this colour: white or near-black, whichever reads better. */
export const inkFor = (hex: string) => (contrast(hex, "#ffffff") >= contrast(hex, "#18181b") ? "#ffffff" : "#18181b");

type Meta = (typeof STATUS)[UnitStatus];
export const STATUS_DEFAULTS = Object.fromEntries(Object.entries(STATUS).map(([k, v]) => [k, { ...v }])) as typeof STATUS;
export type StatusStyle = Partial<Record<UnitStatus, { label?: string; color?: string }>>;
/** Owner's own names and colours for the built-in statuses (Settings → Flat statuses). Changes STATUS in place, so every screen that
 *  reads it shows them; the colour is the same in light and dark and the text colour is picked for contrast. Vacant keeps its grey. */
export function applyStatusStyle(style?: StatusStyle | null) {
  for (const k of Object.keys(STATUS_DEFAULTS) as UnitStatus[]) {
    const m: Meta = { ...STATUS_DEFAULTS[k] }; const o = style?.[k];
    if (o?.label) m.label = o.label;
    if (o?.color && k !== "vacant" && /^#[0-9a-f]{6}$/i.test(o.color)) { m.bg = m.bgDark = o.color; m.ink = m.inkDark = inkFor(o.color); }
    Object.assign(STATUS[k], m);
  }
}
export const STATUS_ORDER = Object.keys(STATUS) as UnitStatus[];
export const AVAILABLE: UnitStatus[] = ["vacant", "for_sale", "for_rent"];

export const BHK_OPTIONS = ["1 BHK", "2 BHK", "3 BHK", "4 BHK", "5 BHK", "Studio", "Penthouse"];
export const FACINGS = ["North", "North-East", "East", "South-East", "South", "South-West", "West", "North-West"];
export const PROJECT_KINDS = [["residential", "Residential"], ["commercial", "Commercial"], ["villa", "Villas"], ["plotted", "Plots"], ["mixed", "Mixed use"]] as const;
export const PROJECT_STAGES = [["ready", "Ready to move"], ["under_construction", "Under construction"], ["upcoming", "Upcoming"]] as const;
/** Does a flat of this size count as "4 BHK"? Same reading as the Inventory size filter: "4BHK" and "4 BHK + study" both match. */
export const sizeMatches = (bhk: string | null | undefined, size: string) => {
  if (!bhk) return false;
  const m = /^(\d+(?:\.\d)?) BHK$/.exec(size);
  if (m) return new RegExp(`(^|[^0-9.])${m[1].replace(".", "\\.")}\\s*bhk`, "i").test(bhk);
  if (size === "Studio" || size === "Penthouse") return bhk.toLowerCase().includes(size.toLowerCase());
  return bhk.trim().toLowerCase() === size.trim().toLowerCase();
};
/** Which of the owner's flat fields belong to a flat of this type and size. A field with no sizes or types picked belongs to every flat. */
export const unitFieldsFor = <T extends { applies_sizes?: string[]; applies_kinds?: string[] }>(defs: T[], kind: string, bhk: string | null | undefined) =>
  defs.filter((d) => (!d.applies_kinds?.length || d.applies_kinds.includes(kind)) && (!d.applies_sizes?.length || d.applies_sizes.some((s) => sizeMatches(bhk, s))));
export const UNIT_KINDS = [["apartment", "Flat"], ["villa", "Villa"], ["shop", "Shop"], ["office", "Office"], ["plot", "Plot"]] as const;

export type CountMap = Partial<Record<UnitStatus, number>>;
export type Summary = { counts: CountMap; total: number; available: number; closed: number; occupancy_pct: number; for_sale_value?: number; units_per_floor?: number; floors?: number };
export type TowerLite = { id: string; name: string; floors: number; has_ground: boolean; status: string; summary: Summary };
export type Project = {
  id: string; name: string; developer: string | null; kind: string; stage: string; country: string | null; state: string | null; city: string | null; region: string | null;
  locality: string | null; sector: string | null; address: string | null; custom: Record<string, unknown>; facts?: ProjectFacts;
  rera_id: string | null; amenities: string[]; description: string | null; owner_id: string | null; tags: string[]; possession_date: string | null;
  summary: Summary; towers: TowerLite[]; starting_price: number | null; available_bhks?: string[]; cover_url?: string | null; created_at: string; sizes: ProjectSize[]; video_url: string | null;
  latitude?: number | null; longitude?: number | null;
  /** This person's own pin on the society (Projects › Pin); pinned_until is null for Forever. */
  pinned?: boolean; pinned_until?: string | null;
};
export type ProjectSize = { label: string; area_sqft: number | null; carpet_sqft?: number | null; builtup_sqft?: number | null; floor_plan_file_id: string | null; defaults?: Record<string, unknown> };
export type NearbyPlace = { kind: "landmark" | "healthcare" | "business" | "education" | "lifestyle" | "connectivity"; name: string; km: number };
/** What the society comparison lines up beyond the basics; every key is optional. */
export type ProjectFacts = {
  target_market?: "affordable" | "mid" | "premium" | "luxury" | "ultra_luxury"; land_acres?: number; total_units?: number; flats_per_floor?: string; ceiling_ft?: number;
  lifts?: string; club_sqft?: number; nearby?: NearbyPlace[]; score_builder?: number; score_investment?: number; score_location?: number; score_product?: number;
  best_for?: string; strengths?: string; watch_outs?: string;
};
export const TARGET_MARKETS: [string, string][] = [["affordable", "Affordable"], ["mid", "Mid-segment"], ["premium", "Premium"], ["luxury", "Luxury"], ["ultra_luxury", "Ultra luxury"]];
export const PLACE_KINDS: [NearbyPlace["kind"], string][] = [["landmark", "City landmark"], ["healthcare", "Healthcare"], ["business", "Business district"], ["education", "Education"], ["lifestyle", "Lifestyle & leisure"], ["connectivity", "Connectivity"]];
export type StoredFile = { id: string; filename: string; mime_type: string; size_bytes: number; doc_kind: string | null; url: string };
export type ProjectMedia = { brochures: StoredFile[]; photos: StoredFile[]; floor_plans: StoredFile[]; logo?: StoredFile | null; max_photos: number };
export type UnitMini = { id: string; number: string; floor: number; position: number; status: UnitStatus; kind: string; bhk: string | null; area_sqft: number | null; facing: string | null; sale_price: number | null; monthly_rent: number | null; hold_until: string | null };
export type Building = {
  project: { id: string; name: string; city: string | null; locality: string | null; sector: string | null; developer: string | null; stage: string };
  tower: { id: string; name: string; floors: number; has_ground: boolean };
  floors: { floor: number; units: UnitMini[] }[];
  summary: Summary;
};
export type Person = { id: string; name: string; phone: string | null };
export type Unit = UnitMini & {
  name: string; project_id: string; tower_id: string; tower_name: string | null; project_name: string | null; project_city: string | null; project_where?: string | null; floor_label: string; notes: string | null;
  owner_contact: Person | null; occupant_contact: Person | null; hold_lead: { id: string; name: string } | null; held_by_name: string | null; days_in_status: number | null;
  owner_contact_id: string | null; tags: string[]; status_label?: string | null; status_color?: string | null; custom_status?: string | null; custom?: Record<string, unknown>; assigned_to_id: string | null; assigned_to_name?: string | null; follow_up_at: string | null; read_only?: boolean; match?: { score: number; reasons: string[] };
};
export type UnitEvent = {
  id: string; type: string; from_status: UnitStatus | null; to_status: UnitStatus | null; note: string | null; user_name: string | null; created_at: string;
  /** The owner's own status name/colour (Settings > Flat statuses) when the flat used one. */
  from_label: string | null; from_color: string | null; to_label: string | null; to_color: string | null;
  /** "edited" rows: every field one save of Edit details changed. money/area values are numbers, the rest are ready to show. */
  changes?: UnitChange[];
};
export type UnitChange = { field: string; label: string; kind: "text" | "money" | "area"; from: string | number | null; to: string | number | null };
export type UnitRemark = { id: string; body: string; created_at: string; author_id: string | null; author_name: string | null };
export type MatchLead = { id: string; name: string; phone: string | null; intent: string | null; bhk: string | null; budget_min: number | null; budget_max: number | null; status: string; score: number; reasons: string[] };

export const floorLabel = (f: number) => (f === 0 ? "Ground" : `Floor ${String(f).padStart(2, "0")}`);
export const money = (v: number | null | undefined) => (v == null ? "—" : formatMoneyCompact(v, undefined, { exact: true }));
/** What a flat costs, in the way a broker says it: the sale price, or rent per month. */
export const priceLine = (u: Pick<UnitMini, "status" | "sale_price" | "monthly_rent">) =>
  u.status === "for_rent" || u.status === "rented" ? (u.monthly_rent ? `${money(u.monthly_rent)}/mo` : "—") : u.sale_price ? money(u.sale_price) : u.monthly_rent ? `${money(u.monthly_rent)}/mo` : "—";
export const where = (p: { sector?: string | null; locality?: string | null; city?: string | null }) =>
  [p.sector, p.locality, p.city].filter((x, i, all): x is string => !!x && all.findIndex((y) => y?.toLowerCase() === x.toLowerCase()) === i).join(", ");
export const holdLeft = (iso: string | null) => {
  if (!iso) return null;
  const ms = new Date(iso).getTime() - Date.now();
  if (ms <= 0) return "expired";
  const h = Math.floor(ms / 3.6e6);
  return h >= 48 ? `${Math.floor(h / 24)}d left` : h >= 1 ? `${h}h left` : `${Math.max(1, Math.floor(ms / 6e4))}m left`;
};
