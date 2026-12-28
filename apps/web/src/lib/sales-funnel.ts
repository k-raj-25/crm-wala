import { formatDate } from "@crm/ui";

/** Home's sales funnel. A number's `funnel` key is also a filter on the Leads list, so a number and the list it opens always agree. */
export type FunnelPipeline = { key: "potential" | "hot"; total: number; lost: number; stages: { key: string; count: number; now: number }[] };
export type SalesFunnel = { from: string | null; to: string | null; total: number; connected: number; not_connected: number; pipelines: FunnelPipeline[] };

export const FUNNEL_LABELS: Record<string, string> = {
  all: "All leads", connected: "Connected", not_connected: "Not connected", potential: "Potential leads", hot: "Hot leads",
  follow_up: "Follow-up", site_visit: "Site visit", negotiation: "Negotiation", token_paid: "Token paid", closed: "Closed deal", lost: "Lost deal", now: "here now",
};

/** "hot.site_visit.now" -> "Hot leads · Site visit · here now" */
export const funnelLabel = (key: string) => key.split(".").map((k) => FUNNEL_LABELS[k] ?? k).join(" · ");
const day = (d: string) => formatDate(`${d}T00:00:00`);
export const funnelDates = (from?: string | null, to?: string | null) => (from && to ? (from === to ? day(from) : `${day(from)} – ${day(to)}`) : from ? `since ${day(from)}` : to ? `until ${day(to)}` : "");
