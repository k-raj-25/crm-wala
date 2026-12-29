"use client";
import { useQuery } from "@tanstack/react-query";
import { Database, Plus } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import * as React from "react";
import { ApiError, Badge, Button, Card, CardHeader, EmptyState, ErrorState } from "@crm/ui";
import { NewProjectDialog } from "@/components/projects/forms";
import { PageContainer, PageHeader } from "@/components/shell/page";
import { ProjectSkeleton } from "@/components/shell/route-skeleton";
import { databaseProjectQuery, inrRange, rateRange, statusDot } from "@/lib/database";
import type { DatabaseProject } from "@/lib/database";
import { useAccess } from "@/lib/queries";
import { PLACE_KINDS } from "@/lib/realestate";
import { LimitReached, limitMessage } from "./database-list";

const n = (v: number) => v.toLocaleString("en-IN");
const PRICES: [keyof DatabaseProject["prices"], string][] = [["resale", "Resale price"], ["builder", "Price from the builder"], ["launch", "Price at launch"], ["rate", "Rate today"], ["launch_rate", "Rate at launch"]];

function Facts({ rows }: { rows: [string, React.ReactNode][] }) {
  return (
    <dl className="space-y-2 p-5 pt-3 text-sm">
      {rows.filter(([, v]) => v).map(([k, v]) => <div key={k} className="flex items-baseline justify-between gap-4 border-b border-border/60 pb-2 last:border-0 last:pb-0"><dt className="shrink-0 text-fg-muted">{k}</dt><dd className="text-right font-medium tabular-nums">{v}</dd></div>)}
    </dl>
  );
}

export function DatabaseProjectView() {
  const { id } = useParams<{ id: string }>();
  const { can } = useAccess();
  const { data: p, error, isLoading, refetch } = useQuery(databaseProjectQuery(id));
  const [adding, setAdding] = React.useState(false);
  const back = <Link href="/app/database" className="mb-3 inline-flex items-center gap-1 text-[0.8125rem] font-medium text-fg-muted hover:text-fg">← Database</Link>;

  if (isLoading) return <ProjectSkeleton />;
  if (!p) {
    const limit = limitMessage(error);
    return <PageContainer>{back}{limit ? <LimitReached message={limit} /> : error instanceof ApiError && error.status === 404
      ? <Card><EmptyState icon={<Database />} title="This project isn't in the Database" description="The link may be old. Search the Database for its name." /></Card> : <ErrorState kind="unavailable" onRetry={() => refetch()} />}</PageContainer>;
  }

  const lifts = p.lift_ratio?.match(/^1:(.+)$/)?.[1];
  const prices = PRICES.map(([k, label]) => { const r = p.prices[k]; return [label, r && (k.endsWith("rate") ? `${rateRange(...r)} per sq ft` : inrRange(...r))] as [string, React.ReactNode]; }).filter(([, v]) => v);
  const nearby = PLACE_KINDS.map(([k, label]) => [label, p.nearby.filter((x) => x.kind === k).sort((a, b) => a.km - b.km)] as const).filter(([, xs]) => xs.length);
  return (
    <PageContainer className="select-none print:hidden">
      <PageHeader back={back} title={p.name} description={<span translate="no">{[p.sector, p.market, p.city].filter(Boolean).join(", ")}{p.developer && ` · ${p.developer}`}</span>}
        actions={can("projects.create") ? <Button onClick={() => setAdding(true)}><Plus /> Add to my projects</Button> : undefined} />
      <div className="-mt-3 mb-5 flex flex-wrap gap-1.5">
        {p.status && <Badge tone="outline"><span className={`size-1.5 rounded-full ${statusDot(p.status)}`} />{p.status}</Badge>}
        {p.rera_approved && <Badge tone="success">RERA approved</Badge>}
        {p.property_type && <Badge tone="neutral">{p.property_type}</Badge>}
      </div>
      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(320px,400px)]">
        <div className="min-w-0 space-y-4">
          <Card><CardHeader title="Prices" />{prices.length ? <Facts rows={prices} /> : <p className="p-5 pt-3 text-sm text-fg-muted">No price known yet.</p>}</Card>
          {p.sizes.length > 0 && (
            <Card><CardHeader title="Sizes" />
              <ul className="grid gap-2 p-5 pt-3 sm:grid-cols-2 xl:grid-cols-3">
                {p.sizes.map((z, i) => <li key={i} className="rounded-lg border border-border px-3 py-2"><p className="text-sm font-semibold">{z.label}</p><p className="text-xs tabular-nums text-fg-muted">{n(z.area_sqft)} sq ft{z.units ? ` · ${n(z.units)} homes` : ""}</p></li>)}
              </ul>
            </Card>
          )}
          {p.amenities.length > 0 && <Card><CardHeader title="Amenities" /><div className="flex flex-wrap gap-1.5 p-5 pt-3">{p.amenities.map((a) => <Badge key={a} tone="outline">{a}</Badge>)}</div></Card>}
          {nearby.length > 0 && (
            <Card><CardHeader title="Nearby" />
              <div className="grid gap-x-8 gap-y-5 p-5 pt-3 sm:grid-cols-2">
                {nearby.map(([label, xs]) => (
                  <div key={label}><h4 className="mb-1.5 text-xs font-medium text-fg-muted">{label}</h4>
                    <ul className="space-y-1 text-sm">{xs.map((x) => <li key={x.name} className="flex justify-between gap-3"><span className="min-w-0" translate="no">{x.name}</span><span className="shrink-0 tabular-nums text-fg-muted">{x.km} km</span></li>)}</ul>
                  </div>
                ))}
              </div>
            </Card>
          )}
        </div>
        <Card><CardHeader title="Key facts" />
          <Facts rows={[
            ["Possession", p.possession], ["Possession on RERA", p.rera_possession], ["Launched", p.launch_year], ["Building", p.building_type],
            ["Land", p.acres && `${p.acres} acres`], ["Towers", p.towers && n(p.towers)], ["Homes", p.units && n(p.units)], ["Homes per acre", p.units && p.acres && n(Math.round(p.units / p.acres))],
            ["Plots", p.plots && n(p.plots)], ["Plot size", p.plot_size], ["Open area", p.open_area_pct && `${p.open_area_pct}%`],
            ["Carpet area", p.carpet_pct && `${p.carpet_pct}% of super area`], ["Built-up area", p.builtup_pct && `${p.builtup_pct}% of super area`],
            ["Ceiling height", p.ceiling_height], ["Lifts", lifts && `1 for every ${lifts} homes`], ["Clubhouse", p.club_sqft && `${n(p.club_sqft)} sq ft`],
          ]} />
        </Card>
      </div>
      <p className="mt-5 text-xs text-fg-muted">Prices and details can change. Check them with the builder before you share them with a client. Last updated {new Date(p.updated_at).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}.</p>
      <NewProjectDialog open={adding} onOpenChange={setAdding} from={p} />
    </PageContainer>
  );
}
