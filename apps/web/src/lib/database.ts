import { formatMoney, formatMoneyCompact } from "@crm/ui";
import { api } from "@/lib/api";
import type { NearbyPlace, Project } from "@/lib/realestate";

/** A real project on the Database page, shared by every workspace (backend services/project_database.py). Lists carry only these basics. */
export type DatabaseRow = {
  id: string; name: string; developer: string | null; sector: string | null; market: string | null; property_type: string | null;
  status: string | null; possession: string | null; bhks: string[]; price_min: number | null; price_max: number | null;
};
type Range = [number, number];
export type DatabaseProject = DatabaseRow & {
  city: string; building_type: string | null; rera_possession: string | null; rera_approved: boolean; launch_year: number | null;
  prices: Partial<Record<"resale" | "builder" | "launch" | "rate" | "launch_rate", Range>>; acres: number | null; towers: number | null; units: number | null;
  plots: number | null; plot_size: string | null; ceiling_height: string | null; lift_ratio: string | null; open_area_pct: number | null; carpet_pct: number | null; builtup_pct: number | null;
  club_sqft: number | null; sizes: { label: string; area_sqft: number; units: number | null }[]; amenities: string[]; nearby: NearbyPlace[]; updated_at: string;
  /** The same project as the New project form takes it. */
  prefill: Project;
};
export type DatabaseMeta = { page: number; per_page: number; pages: number; total: number; markets: string[] };

/** Opening a project counts towards the person's and the company's limit, so keep the answer for a while. */
export const databaseProjectQuery = (id: string) => ({ queryKey: ["database", "project", id], staleTime: 30 * 60_000, queryFn: () => api.get<DatabaseProject>(`/api/v1/database/projects/${id}`) });

/** These prices are always in rupees, whatever currency the workspace uses. */
export const inr = (n: number) => formatMoneyCompact(n, "INR", { exact: true });
const range = (say: (n: number) => string) => (from?: number | null, to?: number | null) => (from == null ? null : to == null || to === from ? say(from) : `${say(from)} – ${say(to)}`);
export const inrRange = range(inr);
/** A rate is said in full: ₹19,500 per sq ft, not ₹19.5K. */
export const rateRange = range((n) => formatMoney(n, "INR", { decimals: 0 }));
export const statusDot = (status: string | null) => (status === "Ready to Move In" ? "bg-success" : status === "New Launch" ? "bg-info" : "bg-warning");
