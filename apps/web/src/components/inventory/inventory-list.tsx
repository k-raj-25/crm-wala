"use client";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, DoorOpen, Filter, Lock, Search, X } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import * as React from "react";
import { Badge, Button, Card, ColumnsPicker, ColumnsScope, EmptyState, ErrorState, Input, Popover, PopoverContent, PopoverTrigger, SkeletonRows, Table, TD, TH, THead, TR, cn, formatDate, useColumnPrefs, useDebounce, useMediaQuery, useTheme } from "@crm/ui";
import { navigate } from "@/components/shell/pending-nav";
import { useFilterToast } from "@/lib/use-filter-toast";
import { FilterField, filterPanelWidth } from "@/components/list/entity-list";
import type { FilterDef } from "@/components/list/types";
import { FilterPill, LocationPill } from "@/components/places/place-filters";
import { PageContainer, PageHeader } from "@/components/shell/page";
import { api } from "@/lib/api";
import { PLACE_PARAMS, placeFrom, usePlaces } from "@/lib/places";
import type { PlaceSelection } from "@/lib/places";
import { useAccess, useCustomFields } from "@/lib/queries";
import { AVAILABLE, FACINGS, PROJECT_KINDS, PROJECT_STAGES, STATUS, STATUS_ORDER, UNIT_KINDS, money } from "@/lib/realestate";
import type { Project, Unit, UnitStatus } from "@/lib/realestate";
import { UnitDrawer } from "@/components/projects/unit-drawer";

const PER_PAGE = 50;
const BUDGETS = [5e6, 1e7, 1.5e7, 2e7, 3e7, 5e7];
/** "available" is every status a client could still take. */
const STATUSES = [{ value: "available", label: "Available now" }, ...STATUS_ORDER.map((s) => ({ value: s, label: STATUS[s].label }))];
const SORTS = [{ value: "project", label: "By project" }, { value: "price", label: "Lowest price" }, { value: "-price", label: "Highest price" }, { value: "-area", label: "Biggest first" }];
const SORT_PARAM: Record<string, string> = { project: "project,tower,-floor,number", price: "sale_price,project", "-price": "-sale_price,project", "-area": "-area_sqft,project" };
/** Quick filters in the pill row. The rest sit in the Filters panel, built from the same pieces as the Leads Filters panel. */
const PILL_KEYS = ["status", "bhk", "sale_price_max", "sort", ...PLACE_PARAMS] as const;
const SINCE = [7, 30, 90, 180].map((d) => ({ value: String(d), label: `${d}+ days` }));
const opts = (xs: readonly (readonly [string, string])[]) => xs.map(([value, label]) => ({ value, label }));
/** The panel's fixed filters. Towers join once one project is picked; custom project fields are added at the end. */
const PANEL: FilterDef[] = [
  { kind: "multi", param: "project_stage", label: "Project stage", options: opts(PROJECT_STAGES) },
  { kind: "multi", param: "project_kind", label: "Project type", options: opts(PROJECT_KINDS) },
  { kind: "multi", param: "kind", label: "Unit type", options: opts(UNIT_KINDS) },
  { kind: "multi", param: "facing", label: "Facing", options: FACINGS.map((v) => ({ value: v, label: v })) },
  { kind: "range", param: "sale_price", label: "Price (₹)", money: true },
  { kind: "range", param: "monthly_rent", label: "Rent a month (₹)", money: true },
  { kind: "range", param: "area_sqft", label: "Area (sq ft)" },
  { kind: "range", param: "floor", label: "Floor (ground is 0)" },
  { kind: "select", param: "status_days_min", label: "In this status for", options: SINCE },
];
/** The URL params a filter uses: a range is two (min, max). */
const paramsOf = (d: FilterDef) => (d.kind === "range" ? [d.param + "_min", d.param + "_max"] : [d.param]);
const short = (n: string, money_: boolean) => (money_ ? money(Number(n)) : Number(n).toLocaleString("en-IN"));

/** "Facing: East, North", "Price (₹): ₹50 L – ₹1 Cr", "Floor: 10 and up": what a panel filter is set to, for its chip. */
function chipText(d: FilterDef, f: Record<string, string>): string | null {
  if (d.kind === "range") {
    const lo = f[d.param + "_min"], hi = f[d.param + "_max"], m = d.param !== "area_sqft" && d.param !== "floor";
    if (!lo && !hi) return null;
    return lo && hi ? `${short(lo, m)} – ${short(hi, m)}` : lo ? `${short(lo, m)} and up` : `up to ${short(hi, m)}`;
  }
  const v = f[d.param];
  if (!v) return null;
  if (d.kind === "multi" || d.kind === "select") return v.split(",").map((x) => d.options?.find((o) => o.value === x)?.label ?? x).join(", ");
  return v;
}

function StatusChip({ s }: { s: UnitStatus }) {
  const { resolved } = useTheme();
  const st = STATUS[s];
  if (!st) return null;
  const Icon = st.icon;
  return <span className="inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-[0.6875rem] font-semibold" style={{ background: resolved === "dark" ? st.bgDark : st.bg, color: resolved === "dark" ? st.inkDark : st.ink }}><Icon className="size-3" />{st.label}</span>;
}

/** Columns of the Inventory table, for the Columns button. Flat is always shown; the rest can be switched on or off. */
const COLUMNS = [
  { key: "flat", label: "Flat", locked: true }, { key: "floor", label: "Floor" }, { key: "project", label: "Project" }, { key: "tower", label: "Tower" },
  { key: "where", label: "Location" }, { key: "bhk", label: "Size" }, { key: "area", label: "Area" }, { key: "facing", label: "Facing", off: true },
  { key: "kind", label: "Unit type", off: true }, { key: "price", label: "Price" }, { key: "rent", label: "Rent a month", off: true },
  { key: "status", label: "Status" }, { key: "days", label: "Days in status" }, { key: "followup", label: "Next follow-up" }, { key: "held", label: "Held for", off: true },
];
const sqft = (n: number | null | undefined) => (n ? `${Math.round(n).toLocaleString("en-IN")} sq ft` : "—");

/** Where a flat opens: on its project's building, or (a project not assigned to you) read-only right here on the Inventory. */
const flatHref = (u: Unit) => (u.read_only ? `/app/inventory?unit=${u.id}` : `/app/projects/${u.project_id}?tower=${u.tower_id}&unit=${u.id}`);
/** A small lock after the flat number: its project isn't assigned to you, so it opens read-only. */
const ReadOnlyMark = () => <Lock className="ml-1 inline size-3 align-[-1px] text-fg-subtle" aria-label="View only: this project isn't assigned to you" />;

/** One flat per row on a computer: any of the columns above. Clicking a row opens the flat on its project's building. */
function FlatTableRow({ u, onPeek }: { u: Unit; onPeek: (id: string) => void }) {
  const router = useRouter();
  const href = flatHref(u);
  const open = (e: React.MouseEvent) => { if (u.read_only) { e.preventDefault(); onPeek(u.id); } };
  return (
    <TR data-row className="group cursor-pointer hover:bg-surface-hover" onMouseEnter={() => { if (!u.read_only) router.prefetch(href); }} onClick={(e) => { if ((e.target as HTMLElement).closest("a,button")) return; if (u.read_only) onPeek(u.id); else navigate(router, href); }}>
      <TD col="flat" className="whitespace-nowrap"><Link href={href} onClick={open} className="font-semibold group-hover:text-primary focus-visible:outline-none focus-visible:underline">{u.number}</Link>{u.read_only && <ReadOnlyMark />}</TD>
      <TD col="floor" className="whitespace-nowrap text-fg-muted">{u.floor_label}</TD>
      <TD col="project" className="max-w-[16rem] truncate font-medium">{u.project_name}</TD>
      <TD col="tower" className="whitespace-nowrap text-fg-muted">{u.tower_name}</TD>
      <TD col="where" className="max-w-[16rem] truncate text-xs text-fg-muted" title={u.project_where ?? undefined}>{u.project_where || "—"}</TD>
      <TD col="bhk" className="whitespace-nowrap">{u.bhk || "—"}</TD>
      <TD col="area" className="whitespace-nowrap text-right tabular-nums text-fg-muted">{sqft(u.area_sqft)}</TD>
      <TD col="facing" className="whitespace-nowrap text-fg-muted">{u.facing || "—"}</TD>
      <TD col="kind" className="whitespace-nowrap text-fg-muted">{UNIT_KINDS.find((k) => k[0] === u.kind)?.[1] ?? u.kind}</TD>
      <TD col="price" className="whitespace-nowrap text-right font-semibold tabular-nums">{u.sale_price ? money(u.sale_price) : "—"}</TD>
      <TD col="rent" className="whitespace-nowrap text-right tabular-nums">{u.monthly_rent ? `${money(u.monthly_rent)}/mo` : "—"}</TD>
      <TD col="status"><StatusChip s={u.status} /></TD>
      <TD col="days" className="whitespace-nowrap text-right text-xs text-fg-subtle">{u.days_in_status != null ? `${u.days_in_status}d` : "—"}</TD>
      <TD col="followup" className={cn("whitespace-nowrap text-xs", u.follow_up_at && new Date(u.follow_up_at).getTime() < Date.now() - 864e5 ? "font-medium text-danger" : "text-fg-subtle")}>{u.follow_up_at ? formatDate(u.follow_up_at) : "—"}</TD>
      <TD col="held" className="max-w-[12rem] truncate text-xs" translate="no">{u.hold_lead?.name ?? "—"}</TD>
    </TR>
  );
}

/** A flat as a card on a phone: what it is, where it is, its price and its status. */
function FlatRow({ u, onPeek }: { u: Unit; onPeek: (id: string) => void }) {
  return (
    <Link data-row href={flatHref(u)} onClick={(e) => { if (u.read_only) { e.preventDefault(); onPeek(u.id); } }}
      className="group grid grid-cols-[1fr_auto] items-center gap-x-4 gap-y-1 px-4 py-2.5 transition-colors md:py-2 hover:bg-surface-hover focus-visible:bg-surface-hover focus-visible:outline-none md:grid-cols-[minmax(0,0.9fr)_minmax(0,1.8fr)_minmax(0,1fr)_7rem_7rem_8.5rem]">
      <div className="min-w-0">
        <p className="truncate text-sm font-semibold group-hover:text-primary">{u.number}{u.read_only && <ReadOnlyMark />}<span className="font-normal text-fg-muted"> · {u.floor_label}</span></p>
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
  const { has, can } = useAccess();
  const isMobile = useMediaQuery("(max-width: 767px)");
  const colPrefs = useColumnPrefs("inventory", COLUMNS);
  const FILTER_TYPES = ["dropdown", "radio", "multi_select", "checkbox"];
  const customDefs = (useCustomFields("project").data ?? []).filter((d) => has("custom_fields") && FILTER_TYPES.includes(d.field_type));
  const flatDefs = (useCustomFields("unit").data ?? []).filter((d) => has("custom_fields") && FILTER_TYPES.includes(d.field_type)); // the owner's own flat fields, sent as ucf_<key>
  // Every filter lives in the address bar. An old link's ?budget= is the same as the Price max.
  const [f, setF] = React.useState<Record<string, string>>(() => {
    const known = new Set<string>([...PILL_KEYS, ...PANEL.flatMap(paramsOf), "tower_id"]);
    const out = Object.fromEntries([...sp.entries()].filter(([k, v]) => v && (known.has(k) || k.startsWith("cf_") || k.startsWith("ucf_"))));
    if (sp.get("budget") && !out.sale_price_max) out.sale_price_max = sp.get("budget")!;
    return out;
  });
  const [page, setPage] = React.useState(Number(sp.get("page")) || 1);
  // A flat of a project that isn't yours opens here, read-only (?unit= keeps it in the address bar).
  const [peek, setPeek] = React.useState<string | null>(sp.get("unit"));
  const set = (k: string) => (v: string) => { setF((x) => ({ ...x, [k]: v })); setPage(1); };
  const place = placeFrom((k) => f[k] || null);
  // A new place or project can drop the picked towers, which belong to the old project.
  const setPlace = (next: PlaceSelection) => { setF((x) => ({ ...Object.fromEntries(Object.entries(x).filter(([k]) => !(PLACE_PARAMS as readonly string[]).includes(k) && (k !== "tower_id" || next.project_id === x.project_id))), ...next })); setPage(1); };
  const setMany = (p: Record<string, string | null>) => { setF((x) => { const n = { ...x }; Object.entries(p).forEach(([k, v]) => { if (v) n[k] = v; else delete n[k]; }); return n; }); setPage(1); };
  const setOne = (k: string, v: string | null) => setMany({ [k]: v });

  // Towers can be picked once one project is: they're that project's own.
  const oneProject = f.project_id && !f.project_id.includes(",") ? f.project_id : null;
  const towers = useQuery({ queryKey: ["project", oneProject], enabled: !!oneProject, queryFn: () => api.get<Project>(`/api/v1/projects/${oneProject}`) }).data?.towers ?? [];
  const panel: FilterDef[] = [
    ...(towers.length > 1 || f.tower_id ? [{ kind: "multi", param: "tower_id", label: "Tower", options: towers.map((t) => ({ value: t.id, label: t.name })) } as FilterDef] : []),
    ...PANEL,
    ...customDefs.map((d): FilterDef => d.field_type === "checkbox"
      ? { kind: "select", param: `cf_${d.key}`, label: d.label, options: [{ value: "true", label: "Yes" }, { value: "false", label: "No" }] }
      : { kind: "multi", param: `cf_${d.key}`, label: d.label, options: d.options.map((o) => ({ value: o, label: o })) }),
    ...flatDefs.map((d): FilterDef => d.field_type === "checkbox"
      ? { kind: "select", param: `ucf_${d.key}`, label: d.label, options: [{ value: "true", label: "Yes" }, { value: "false", label: "No" }] }
      : { kind: "multi", param: `ucf_${d.key}`, label: d.label, options: d.options.map((o) => ({ value: o, label: o })) }),
  ];
  const panelOn = panel.filter((d) => paramsOf(d).some((k) => f[k]));

  React.useEffect(() => {
    const next = new URLSearchParams();
    if (dq) next.set("q", dq);
    Object.entries(f).forEach(([k, v]) => v && next.set(k, v));
    if (page > 1) next.set("page", String(page));
    if (peek) next.set("unit", peek);
    const qs = next.toString();
    if (qs !== sp.toString()) router.replace(qs ? `/app/inventory?${qs}` : "/app/inventory", { scroll: false });
  }, [dq, f, page, peek]); // eslint-disable-line react-hooks/exhaustive-deps
  React.useEffect(() => { setPage(1); }, [dq]);

  // Typing a price or floor waits a moment before the list reloads.
  const df = useDebounce(f, 300);
  const params: Record<string, string | number> = {
    ...Object.fromEntries(Object.entries(df).filter(([k, v]) => v && !["status", "bhk", "sort"].includes(k))),
    ...(dq ? { q: dq } : {}),
    ...(df.status ? { status: df.status === "available" ? AVAILABLE.join(",") : df.status } : {}),
    ...(df.bhk ? { bhk_type: df.bhk } : {}),
    sort: SORT_PARAM[df.sort || "project"] ?? SORT_PARAM.project,
  };
  const list = useQuery({ queryKey: ["units", "inventory", params, page], placeholderData: keepPreviousData, queryFn: () => api.page<Unit>("/api/v1/units", { ...params, page, per_page: PER_PAGE }) });
  const facets = usePlaces(place, { bhks: true }).data;
  // ?filters=1 (Advanced Search on a lead) opens the Filters panel. On a phone its button sits off to the right of the pill row, and the
  // panel hangs off it: bring it in, and again when the flat types arrive and push it along.
  const [openFilters] = React.useState(sp.get("filters") === "1"); const filtersBtn = React.useRef<HTMLButtonElement>(null); const pills = facets?.bhks?.length;
  React.useEffect(() => {
    const b = filtersBtn.current; if (!openFilters || !b) return;
    const ro = new ResizeObserver(() => b.scrollIntoView({ inline: "center", block: "nearest" })); // runs now, or once the page stops being hidden behind its skeleton
    ro.observe(b); return () => ro.disconnect();
  }, [openFilters, pills]);
  const rows = list.data?.data ?? []; const meta = list.data?.meta;
  useFilterToast([...Object.entries(f).filter(([k, v]) => v && k !== "sort").map(([k, v]) => `${k}=${v}`), ...(dq ? ["q"] : [])]);
  const narrowed = Object.entries(f).some(([k, v]) => v && k !== "sort") || !!dq;
  // The Budget pill and the panel's Price max are one setting; a typed amount shows on the pill too.
  const budgets = BUDGETS.map(String).concat(f.sale_price_max && !BUDGETS.map(String).includes(f.sale_price_max) ? [f.sale_price_max] : []);
  const clear = () => { setF((x): Record<string, string> => (x.sort ? { sort: x.sort } : {})); setQ(""); setPage(1); };

  return (
    <PageContainer>
      <PageHeader title="Inventory" />
      <div className="mb-5 space-y-3">
        <div className="min-w-0 sm:max-w-80"><Input icon={<Search />} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search by flat number or size" aria-label="Search flats" /></div>
        <div className="hide-scrollbar -mx-4 flex items-center gap-2 overflow-x-auto px-4 sm:mx-0 sm:flex-wrap sm:overflow-visible sm:px-0">
          <LocationPill sel={place} onChange={setPlace} bhks />
          <FilterPill label="Status" value={f.status ?? ""} onChange={set("status")} all="Any status" options={STATUSES} />
          {(facets?.bhks?.length ?? 0) > 0 && <FilterPill label="Flat type" value={f.bhk ?? ""} onChange={set("bhk")} all="Any BHK" options={facets!.bhks!.map((b) => ({ value: b, label: b }))} />}
          <FilterPill label="Budget" value={f.sale_price_max ?? ""} onChange={set("sale_price_max")} all="Any budget" options={budgets.map((b) => ({ value: b, label: `Up to ${money(Number(b))}` }))} />
          <Popover defaultOpen={openFilters}>
            <PopoverTrigger asChild>
              <button ref={filtersBtn} type="button" aria-label="More filters"
                className={cn("inline-flex h-8 shrink-0 items-center gap-1.5 rounded-full border px-3 text-[0.8125rem] shadow-xs transition-colors",
                  panelOn.length ? "border-primary/40 bg-primary-soft text-primary" : "border-border bg-surface text-fg hover:border-border-strong")}>
                <Filter className="size-3.5" />Filters{panelOn.length > 0 && <Badge tone="primary">{panelOn.length}</Badge>}
              </button>
            </PopoverTrigger>
            <PopoverContent align="start" collisionPadding={12} className={cn("flex max-h-[min(80vh,var(--radix-popover-content-available-height))] max-w-[calc(100vw-24px)] flex-col p-0", filterPanelWidth(panel.length))}>
              <div data-testid="filter-grid" className="@container min-h-0 overflow-y-auto p-4">
                <div className="grid grid-flow-row-dense grid-cols-1 gap-x-6 gap-y-3.5 @lg:grid-cols-2 @2xl:grid-cols-3 @4xl:grid-cols-4">
                  {panel.map((d) => <FilterField key={d.param} def={d} params={new URLSearchParams(f)} set={setOne} setMany={setMany} />)}
                </div>
              </div>
              <div className="flex shrink-0 justify-end border-t border-border px-4 py-3"><Button variant="ghost" size="sm" disabled={!panelOn.length} onClick={() => setMany(Object.fromEntries(panel.flatMap(paramsOf).map((k) => [k, null])))}>Clear these filters</Button></div>
            </PopoverContent>
          </Popover>
          <FilterPill label="Sort flats" value={f.sort && f.sort !== "project" ? f.sort : ""} onChange={set("sort")} all="By project" options={SORTS.slice(1)} />
          {narrowed && <Button size="sm" variant="ghost" className="shrink-0" onClick={clear}><X /> Clear</Button>}
          <div className="ml-auto flex shrink-0 items-center gap-3">
            {meta && <p className="hidden text-[0.8125rem] text-fg-muted lg:block"><b className="text-fg">{meta.total.toLocaleString("en-IN")}</b> flat{meta.total === 1 ? "" : "s"}</p>}
            {!isMobile && <ColumnsPicker prefs={colPrefs} />}
          </div>
        </div>
        {panelOn.length > 0 && (
          <div className="flex flex-wrap items-center gap-2">
            {panelOn.map((d) => (
              <span key={d.param} className="inline-flex max-w-full items-center gap-1.5 rounded-full border border-border bg-surface py-0.5 pl-2.5 pr-1 text-xs">
                <span className="shrink-0 text-fg-subtle">{d.label.replace(/\s*\(.*\)$/, "")}:</span><span className="truncate font-medium">{chipText(d, f)}</span>
                <button type="button" aria-label={`Remove ${d.label} filter`} onClick={() => setMany(Object.fromEntries(paramsOf(d).map((k) => [k, null])))} className="rounded-full p-0.5 hover:bg-bg-subtle"><X className="size-3" /></button>
              </span>
            ))}
          </div>
        )}
      </div>
      {list.isLoading ? <Card className="p-0"><SkeletonRows rows={8} /></Card>
        : list.isError ? <ErrorState kind="unavailable" onRetry={() => list.refetch()} />
        : !rows.length ? <Card><EmptyState icon={<DoorOpen />} title={narrowed ? "No flats match" : "No flats yet"}
            description={narrowed ? "Try a different search, or loosen a filter." : "Add a project and build its towers. Every flat shows up here."}
            action={narrowed ? <Button variant="secondary" onClick={clear}><X /> Clear filters</Button> : <Button asChild variant="secondary"><Link href="/app/projects">Open projects</Link></Button>} /></Card>
        : (
          <Card data-table="inventory" className={cn("overflow-hidden p-0 transition-opacity", list.isPlaceholderData && "opacity-60")}>
            {isMobile ? <div className="divide-y divide-border">{rows.map((u) => <FlatRow key={u.id} u={u} onPeek={setPeek} />)}</div> : (
              <div className="overflow-x-auto">
                <ColumnsScope prefs={colPrefs}><Table>
                  <THead><TR className="border-b-0">{COLUMNS.map((c) => <TH key={c.key} col={c.key} className={["area", "price", "rent", "days"].includes(c.key) ? "text-right" : undefined}>{c.label}</TH>)}</TR></THead>
                  <tbody>{rows.map((u) => <FlatTableRow key={u.id} u={u} onPeek={setPeek} />)}</tbody>
                </Table></ColumnsScope>
              </div>
            )}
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
      <UnitDrawer unitId={peek} onClose={() => setPeek(null)} canEdit={can("units.update")} />
    </PageContainer>
  );
}
