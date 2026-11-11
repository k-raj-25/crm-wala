"use client";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, DoorOpen, Search, X } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import * as React from "react";
import { Button, Card, EmptyState, ErrorState, Input, SkeletonRows, cn, useDebounce, useTheme } from "@crm/ui";
import { FilterPill, LocationPill } from "@/components/places/place-filters";
import { PageContainer, PageHeader } from "@/components/shell/page";
import { api } from "@/lib/api";
import { PLACE_PARAMS, placeFrom, usePlaces } from "@/lib/places";
import type { PlaceSelection } from "@/lib/places";
import { AVAILABLE, STATUS, STATUS_ORDER, money } from "@/lib/realestate";
import type { Unit, UnitStatus } from "@/lib/realestate";

const PER_PAGE = 50;
const BUDGETS = [5e6, 1e7, 1.5e7, 2e7, 3e7, 5e7];
/** "available" is every status a client could still take. */
const STATUSES = [{ value: "available", label: "Available now" }, ...STATUS_ORDER.map((s) => ({ value: s, label: STATUS[s].label }))];
const SORTS = [{ value: "project", label: "By project" }, { value: "price", label: "Lowest price" }, { value: "-price", label: "Highest price" }, { value: "-area", label: "Biggest first" }];
const SORT_PARAM: Record<string, string> = { project: "project,tower,-floor,number", price: "sale_price,project", "-price": "-sale_price,project", "-area": "-area_sqft,project" };
const KEYS = ["status", "bhk", "budget", "sort", ...PLACE_PARAMS] as const;

function StatusChip({ s }: { s: UnitStatus }) {
  const { resolved } = useTheme();
  const st = STATUS[s];
  if (!st) return null;
  const Icon = st.icon;
  return <span className="inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-[0.6875rem] font-semibold" style={{ background: resolved === "dark" ? st.bgDark : st.bg, color: resolved === "dark" ? st.inkDark : st.ink }}><Icon className="size-3" />{st.label}</span>;
}

/** One flat per line: what it is, where it is, its price and its status. Opens the flat on its project's building. */
function FlatRow({ u }: { u: Unit }) {
  return (
    <Link data-row href={`/app/projects/${u.project_id}?tower=${u.tower_id}&unit=${u.id}`}
      className="group grid grid-cols-[1fr_auto] items-center gap-x-4 gap-y-1 px-4 py-2.5 transition-colors md:py-2 hover:bg-surface-hover focus-visible:bg-surface-hover focus-visible:outline-none md:grid-cols-[minmax(0,0.9fr)_minmax(0,1.8fr)_minmax(0,1fr)_7rem_7rem_8.5rem]">
      <div className="min-w-0">
        <p className="truncate text-sm font-semibold group-hover:text-primary">{u.number}<span className="font-normal text-fg-muted"> · {u.floor_label}</span></p>
        <p className="truncate text-xs text-fg-muted md:hidden">{u.project_name} · {u.tower_name}</p>
      </div>
      <p className="hidden min-w-0 truncate text-[0.8125rem] font-medium md:block" title={[u.project_name, u.tower_name, u.project_where].filter(Boolean).join(" · ")}>{u.project_name} <span className="font-normal text-fg-muted">· {u.tower_name}</span>{u.project_where && <span className="text-xs font-normal text-fg-subtle"> · {u.project_where}</span>}</p>
      <div className="col-start-1 row-start-2 flex min-w-0 items-center gap-2 text-xs text-fg-muted md:col-start-auto md:row-start-auto">
        <span className="truncate">{[u.bhk, u.area_sqft ? `${Math.round(u.area_sqft).toLocaleString("en-IN")} sq ft` : null].filter(Boolean).join(" · ") || "—"}</span>
        <span className="truncate md:hidden">{u.project_where ? `· ${u.project_where}` : ""}</span>
      </div>
      <div className="col-start-2 row-start-1 text-right text-[0.8125rem] font-semibold tabular-nums md:col-start-auto md:row-start-auto">{u.sale_price ? money(u.sale_price) : u.monthly_rent ? `${money(u.monthly_rent)}/mo` : "—"}</div>
      <div className="col-start-2 row-start-2 justify-self-end md:col-start-auto md:row-start-auto md:justify-self-start"><StatusChip s={u.status} /></div>
      <div className="hidden text-right text-xs text-fg-subtle md:block">{u.days_in_status != null ? `${u.days_in_status}d in status` : ""}</div>
    </Link>
  );
}

/** Every flat in every project, filtered by place, project, status, size and budget. Filters live in the address bar. */
export function InventoryList() {
  const sp = useSearchParams(); const router = useRouter();
  const [q, setQ] = React.useState(sp.get("q") ?? ""); const dq = useDebounce(q);
  const [f, setF] = React.useState<Record<string, string>>(() => Object.fromEntries(KEYS.map((k) => [k, sp.get(k) ?? ""]).filter(([, v]) => v)));
  const [page, setPage] = React.useState(Number(sp.get("page")) || 1);
  const set = (k: string) => (v: string) => { setF((x) => ({ ...x, [k]: v })); setPage(1); };
  const place = placeFrom((k) => f[k] || null);
  const setPlace = (next: PlaceSelection) => { setF((x) => ({ ...Object.fromEntries(Object.entries(x).filter(([k]) => !(PLACE_PARAMS as readonly string[]).includes(k))), ...next })); setPage(1); };

  React.useEffect(() => {
    const next = new URLSearchParams();
    if (dq) next.set("q", dq);
    Object.entries(f).forEach(([k, v]) => v && next.set(k, v));
    if (page > 1) next.set("page", String(page));
    const qs = next.toString();
    if (qs !== sp.toString()) router.replace(qs ? `/app/inventory?${qs}` : "/app/inventory", { scroll: false });
  }, [dq, f, page]); // eslint-disable-line react-hooks/exhaustive-deps
  React.useEffect(() => { setPage(1); }, [dq]);

  const params: Record<string, string | number> = {
    ...Object.fromEntries(PLACE_PARAMS.filter((k) => f[k]).map((k) => [k, f[k]])),
    ...(dq ? { q: dq } : {}),
    ...(f.status ? { status: f.status === "available" ? AVAILABLE.join(",") : f.status } : {}),
    ...(f.bhk ? { bhk_type: f.bhk } : {}),
    ...(f.budget ? { sale_price_max: f.budget } : {}),
    sort: SORT_PARAM[f.sort || "project"] ?? SORT_PARAM.project,
  };
  const list = useQuery({ queryKey: ["units", "inventory", params, page], placeholderData: keepPreviousData, queryFn: () => api.page<Unit>("/api/v1/units", { ...params, page, per_page: PER_PAGE }) });
  const facets = usePlaces(place, { bhks: true }).data;
  const rows = list.data?.data ?? []; const meta = list.data?.meta;
  const narrowed = Object.values(f).some(Boolean) || !!dq;
  const clear = () => { setF({}); setQ(""); setPage(1); };

  return (
    <PageContainer full>
      <PageHeader title="Inventory" description="Every flat in every project. Narrow it down by place, project, status, size or budget, then open a flat to act on it." />
      <div className="mb-5 space-y-3">
        <div className="min-w-0 sm:max-w-80"><Input icon={<Search />} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search by flat number or size" aria-label="Search flats" /></div>
        <div className="hide-scrollbar -mx-4 flex items-center gap-2 overflow-x-auto px-4 sm:mx-0 sm:flex-wrap sm:overflow-visible sm:px-0">
          <LocationPill sel={place} onChange={setPlace} bhks />
          <FilterPill label="Status" value={f.status ?? ""} onChange={set("status")} all="Any status" options={STATUSES} />
          {(facets?.bhks?.length ?? 0) > 0 && <FilterPill label="Flat type" value={f.bhk ?? ""} onChange={set("bhk")} all="Any BHK" options={facets!.bhks!.map((b) => ({ value: b, label: b }))} />}
          <FilterPill label="Budget" value={f.budget ?? ""} onChange={set("budget")} all="Any budget" options={BUDGETS.map((b) => ({ value: String(b), label: `Up to ${money(b)}` }))} />
          <FilterPill label="Sort flats" value={f.sort && f.sort !== "project" ? f.sort : ""} onChange={set("sort")} all="By project" options={SORTS.slice(1)} />
          {narrowed && <Button size="sm" variant="ghost" className="shrink-0" onClick={clear}><X /> Clear</Button>}
          {meta && <p className="ml-auto hidden shrink-0 text-[0.8125rem] text-fg-muted lg:block"><b className="text-fg">{meta.total.toLocaleString("en-IN")}</b> flat{meta.total === 1 ? "" : "s"}</p>}
        </div>
      </div>
      {list.isLoading ? <Card className="p-0"><SkeletonRows rows={8} /></Card>
        : list.isError ? <ErrorState kind="unavailable" onRetry={() => list.refetch()} />
        : !rows.length ? <Card><EmptyState icon={<DoorOpen />} title={narrowed ? "No flats match" : "No flats yet"}
            description={narrowed ? "Try a different search, or loosen a filter." : "Add a project and build its towers. Every flat shows up here."}
            action={narrowed ? <Button variant="secondary" onClick={clear}><X /> Clear filters</Button> : <Button asChild variant="secondary"><Link href="/app/projects">Open projects</Link></Button>} /></Card>
        : (
          <Card data-table="inventory" className={cn("overflow-hidden p-0 transition-opacity", list.isPlaceholderData && "opacity-60")}>
            <div className="hidden grid-cols-[minmax(0,0.9fr)_minmax(0,1.8fr)_minmax(0,1fr)_7rem_7rem_8.5rem] gap-x-4 border-b border-border px-4 py-2 text-[0.6875rem] font-medium uppercase tracking-wide text-fg-subtle md:grid">
              <span>Flat</span><span>Project</span><span>Size</span><span className="text-right">Price</span><span>Status</span><span />
            </div>
            <div className="divide-y divide-border">{rows.map((u) => <FlatRow key={u.id} u={u} />)}</div>
            {meta && meta.pages > 1 && (
              <div className="flex items-center justify-between gap-3 border-t border-border px-4 py-2.5 text-[0.8125rem] text-fg-muted">
                <span>{((page - 1) * PER_PAGE + 1).toLocaleString("en-IN")}–{Math.min(page * PER_PAGE, meta.total).toLocaleString("en-IN")} of {meta.total.toLocaleString("en-IN")}</span>
                <div className="flex gap-1">
                  <Button size="icon-sm" variant="ghost" aria-label="Previous page" disabled={page <= 1} onClick={() => setPage(page - 1)}><ChevronLeft /></Button>
                  <Button size="icon-sm" variant="ghost" aria-label="Next page" disabled={page >= meta.pages} onClick={() => setPage(page + 1)}><ChevronRight /></Button>
                </div>
              </div>
            )}
          </Card>
        )}
    </PageContainer>
  );
}
