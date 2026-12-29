"use client";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AnimatePresence, motion } from "framer-motion";
import { Bookmark, ChevronLeft, ChevronRight, Download, FileUp, Filter, Plus, Search, Sparkles, Tag, Trash2, UserCog, X } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import * as React from "react";
import { moneyLabel, Badge, Button, Card, Checkbox, ConfirmDialog, DropdownContent, DropdownItem, DropdownMenu, DropdownSeparator, DropdownTrigger, EmptyState, ErrorState, Input, NativeSelect, PriceInput, Popover, PopoverContent, PopoverTrigger, Select, SkeletonRows, ColumnsPicker, ColumnsScope, Col, Table, TD, TH, THead, TR, cn, useColumnPrefs, useDebounce, useMediaQuery, useToast, type Page } from "@crm/ui";
import { api } from "@/lib/api";
import { useAccess, useMe, useMembers, usePipelines, useTags } from "@/lib/queries";
import type { SavedView } from "@/lib/types";
import { AskAiSearch } from "../ai/lead-ask-search";
import { MemberSelect, TagInput } from "../forms/fields";
import { PlaceFields } from "../places/place-filters";
import { funnelDates, funnelLabel } from "@/lib/sales-funnel";
import { PLACE_PARAMS, placeFrom, usePlaces } from "@/lib/places";
import { PageContainer, PageHeader } from "../shell/page";
import { useHoldToReorder } from "./hold-to-reorder";
import { useUI } from "../shell/ui-context";
import type { EntityConfig, FilterDef, Row } from "./types";

const PER_PAGE = [25, 50, 100];
const CHECK_W = 44; // the row checkbox column, in px

function useFilterOptions(def: Extract<FilterDef, { kind: "multi" }>) {
  const members = useMembers(); const tags = useTags(); const { data: me } = useMe(); const pipelines = usePipelines();
  // Builders: the industries, sizes and locations already in use, with how many builders have each
  const facets = useQuery({ queryKey: ["companies", "facets"], enabled: !!def.from?.startsWith("builder_"), staleTime: 60_000,
    queryFn: () => api.get<Record<"industries" | "sizes" | "locations", { value: string; count: number }[]>>("/api/v1/companies/facets") });
  const facet = (k: "industries" | "sizes" | "locations") => (facets.data?.[k] ?? []).map((f) => ({ value: f.value, label: `${f.value} (${f.count})` }));
  if (def.options) return def.options;
  switch (def.from) {
    case "builder_industries": return facet("industries");
    case "builder_sizes": return facet("sizes");
    case "builder_locations": return facet("locations");
    case "members": return [{ value: "me", label: "Me" }, ...(members.data ?? []).map((m) => ({ value: m.user_id, label: m.name })), { value: "none", label: "Unassigned" }];
    case "tags": return (tags.data ?? []).map((t) => ({ value: t.name, label: t.name }));
    case "statuses": return (me?.workspace?.lead_statuses ?? []).map((s) => ({ value: s.key, label: s.label }));
    case "stages": return (pipelines.data ?? []).flatMap((p) => p.stages.map((s) => ({ value: s.id, label: `${pipelines.data!.length > 1 ? p.name + " · " : ""}${s.name}` })));
    default: return [];
  }
}

/** Filters sit side by side in a wide, short panel. The panel is as wide as the number of filters needs
 *  (columns come from the panel's own width, so phones fall back to one scrolling column). */
export function filterPanelWidth(count: number) {
  return count >= 9 ? "w-[1040px]" : count >= 5 ? "w-[820px]" : count >= 2 ? "w-[560px]" : "w-[340px]";
}

export function FilterField({ def, params, set, setMany }: { def: FilterDef; params: URLSearchParams; set: (k: string, v: string | null) => void; setMany: (p: Record<string, string | null>) => void }) {
  if (def.kind === "place") return <div className="@lg:col-span-2 @4xl:col-span-4 @4xl:[&_.grid]:grid-cols-4"><PlaceFields sel={placeFrom((k) => params.get(k))} onChange={(next) => setMany(Object.fromEntries(PLACE_PARAMS.map((k) => [k, next[k] ?? null])))} /></div>;
  if (def.kind === "multi") return <MultiFilter def={def} value={(params.get(def.param) ?? "").split(",").filter(Boolean)} onChange={(v) => set(def.param, v.length ? v.join(",") : null)} />;
  if (def.kind === "select") return <div><label className="mb-1.5 block text-xs font-medium text-fg-muted">{def.label}</label><NativeSelect value={params.get(def.param) ?? ""} onChange={(e) => set(def.param, e.target.value || null)}><option value="">Any</option>{def.options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</NativeSelect></div>;
  if (def.kind === "range") return <div><label className="mb-1.5 block text-xs font-medium text-fg-muted">{moneyLabel(def.label)}</label><div className="flex items-center gap-2 [&>div]:min-w-0">{def.money ? <PriceInput words={false} placeholder="Min" value={params.get(def.param + "_min") ?? ""} onValueChange={(x) => set(def.param + "_min", x || null)} /> : <Input type="number" placeholder="Min" value={params.get(def.param + "_min") ?? ""} onChange={(e) => set(def.param + "_min", e.target.value || null)} />}<span className="text-fg-subtle">–</span>{def.money ? <PriceInput words={false} placeholder="Max" value={params.get(def.param + "_max") ?? ""} onValueChange={(x) => set(def.param + "_max", x || null)} /> : <Input type="number" placeholder="Max" value={params.get(def.param + "_max") ?? ""} onChange={(e) => set(def.param + "_max", e.target.value || null)} />}</div></div>;
  return <div className="@lg:col-span-2"><label className="mb-1.5 block text-xs font-medium text-fg-muted">{def.label}</label><div className="flex items-center gap-2 [&>div]:min-w-0"><Input type="date" value={params.get(def.param + "_from") ?? ""} onChange={(e) => set(def.param + "_from", e.target.value || null)} /><span className="text-fg-subtle">–</span><Input type="date" value={params.get(def.param + "_to") ?? ""} onChange={(e) => set(def.param + "_to", e.target.value || null)} /></div></div>;
}

function MultiFilter({ def, value, onChange }: { def: Extract<FilterDef, { kind: "multi" }>; value: string[]; onChange: (v: string[]) => void }) {
  const opts = useFilterOptions(def);
  // A long chip list (Status, Owner, Source) takes two columns so it stays short instead of scrolling.
  return (
    <div className={cn(opts.length > 5 && "@lg:col-span-2")}><label className="mb-1.5 block text-xs font-medium text-fg-muted">{def.label}</label>
      <div className="flex max-h-28 flex-wrap gap-1.5 overflow-y-auto">{opts.length === 0 && <span className="text-xs text-fg-subtle">No options yet</span>}{opts.map((o) => { const on = value.includes(o.value); return <button key={o.value} type="button" aria-pressed={on} onClick={() => onChange(on ? value.filter((x) => x !== o.value) : [...value, o.value])} className={cn("rounded-full border px-2.5 py-1 text-xs font-medium transition-colors", on ? "border-primary bg-primary-soft text-primary" : "border-border text-fg-muted hover:bg-surface-hover")}>{o.label}</button>; })}</div></div>
  );
}

/** `embedded`: render only the table area (view tabs + toolbar + table) inside another page, using that page's own search/owner/priority filters. */
export type Embedded = { q?: string; owner_id?: string | null; priority?: string };
function Wrap({ embedded, children }: { embedded: boolean; children: React.ReactNode }) { return embedded ? <>{children}</> : <PageContainer>{children}</PageContainer>; }

/** The same list drawn as cards (Pipeline). `params` always go to the server; `top` replaces the view tabs and gets the list's numbers; `board` replaces the cards and pages. */
export type Cards = { params: Record<string, string>; sorts: { value: string; label: string }[]; top: (o: { meta?: Page<Row>["meta"]; params: URLSearchParams; setParams: (p: Record<string, string | null>) => void }) => React.ReactNode; render: (r: Row) => React.ReactNode; board?: (o: { rows: Row[]; meta?: Page<Row>["meta"]; setParams: (p: Record<string, string | null>) => void }) => React.ReactNode };

/** `actions`: extra buttons for the page header (e.g. "Capture with AI" on leads). */
export function EntityList({ cfg, heading, embedded, actions, cards }: { cfg: EntityConfig; heading?: string; embedded?: Embedded; actions?: React.ReactNode; cards?: Cards }) {
  const router = useRouter(); const pathname = usePathname(); const sp = useSearchParams(); const qc = useQueryClient(); const toast = useToast(); const ui = useUI();
  const { can, has } = useAccess(); const { data: me } = useMe(); const columns = cfg.columns.filter((c) => !c.feature || has(c.feature)); const isMobile = useMediaQuery("(max-width: 767px)");
  const params = React.useMemo(() => new URLSearchParams(sp.toString()), [sp]);
  const [search, setSearch] = React.useState(params.get("q") ?? "");
  const dsearch = useDebounce(search, 250);
  const [selected, setSelected] = React.useState<Set<string>>(new Set());
  const colPrefs = useColumnPrefs(cfg.key, columns.map((c, i) => ({ key: c.key, label: c.label, locked: i === 0, off: c.defaultVisible === false })), { legacyKey: `cols-${cfg.key}` });
  const [confirmDelete, setConfirmDelete] = React.useState(false);

  const push = React.useCallback((next: URLSearchParams) => { router.replace(`${pathname}${next.toString() ? "?" + next.toString() : ""}`, { scroll: false }); setSelected(new Set()); }, [router, pathname]);
  const setParam = (k: string, v: string | null) => { const n = new URLSearchParams(params.toString()); v ? n.set(k, v) : n.delete(k); if (k !== "page") n.delete("page"); push(n); };
  const setParams = (p: Record<string, string | null>) => { const n = new URLSearchParams(params.toString()); Object.entries(p).forEach(([k, v]) => (v ? n.set(k, v) : n.delete(k))); n.delete("page"); push(n); };
  React.useEffect(() => { if ((params.get("q") ?? "") !== dsearch) setParam("q", dsearch || null); }, [dsearch]); // eslint-disable-line react-hooks/exhaustive-deps

  const page = Number(params.get("page") ?? 1), perPage = Number(params.get("per_page") ?? 25), sort = params.get("sort") ?? cfg.defaultSort;
  const urlParams = Object.fromEntries([...params.entries()].filter(([k]) => !["page", "per_page", "sort", "view", "mode", "ai", "lead"].includes(k)));
  const apiParams = { ...cards?.params, ...urlParams, ...(embedded?.q ? { q: embedded.q } : {}), ...(embedded?.owner_id ? { owner_id: embedded.owner_id } : {}), ...(embedded?.priority ? { priority: embedded.priority } : {}) };
  const key = [cfg.key, { ...apiParams, page, perPage, sort }];
  const list = useQuery({ queryKey: key, queryFn: () => api.page<Row>(cfg.endpoint, { ...apiParams, page, per_page: perPage, sort }), placeholderData: keepPreviousData, refetchInterval: cards ? 60_000 : undefined }); // Pipeline follows what teammates change
  const views = useQuery({ queryKey: ["views", cfg.entityType], queryFn: () => api.get<SavedView[]>("/api/v1/views", { entity_type: cfg.entityType }) });
  const rows = list.data?.data ?? []; const meta = list.data?.meta;

  const defKeys = (f: FilterDef): string[] => (f.kind === "range" ? [f.param + "_min", f.param + "_max"] : f.kind === "date" ? [f.param + "_from", f.param + "_to"] : f.kind === "place" ? [...PLACE_PARAMS] : [f.param]);
  const filterKeys = new Set(cfg.filters.flatMap(defKeys));
  const specialKeys = ["funnel", "stage", "follow_up", "stale_days", "closing", "status", "owner_id"];
  const activeFilters = [...params.entries()].filter(([k, v]) => (filterKeys.has(k) || specialKeys.includes(k)) && v);
  const activeViewId = params.get("view");
  // A project filter is an id in the address bar; show its name on the chip.
  const projectFacets = usePlaces(placeFrom((k) => params.get(k)), { enabled: cfg.filters.some((f) => f.kind === "place") && params.has("project_id") });
  const projectName = (id: string) => projectFacets.data?.projects.find((p) => p.id === id)?.name ?? "…";
  const applyView = (id: string, p: Record<string, string>, sortOverride?: string | null) => { const n = new URLSearchParams(); for (const [k, v] of Object.entries(p)) n.set(k === "owner_id" && v === "me" ? k : k, v); n.set("view", id); if (sortOverride) n.set("sort", sortOverride); setSearch(p.q ?? ""); push(n); };

  const update = useMutation({
    mutationFn: ({ id, patch }: { id: string; patch: Record<string, unknown> }) => api.patch<Row>(`${cfg.endpoint}/${id}`, patch),
    onMutate: async ({ id, patch }) => { await qc.cancelQueries({ queryKey: [cfg.key] }); const prev = qc.getQueriesData<Page<Row>>({ queryKey: [cfg.key] }); qc.setQueriesData<Page<Row>>({ queryKey: [cfg.key] }, (d) => d && { ...d, data: d.data.map((r) => (r.id === id ? { ...r, ...patch } : r)) }); return { prev }; },
    onError: (e, _v, ctx) => { ctx?.prev.forEach(([k, d]) => qc.setQueryData(k, d)); toast.error("Couldn't save change", (e as Error).message); },
    onSettled: () => qc.invalidateQueries({ queryKey: [cfg.key] }),
  });
  const bulk = useMutation({
    mutationFn: (b: { action: string; value?: unknown }) => api.post<{ affected: number }>(`${cfg.endpoint}/bulk`, { ids: [...selected], ...b }),
    onSuccess: (r, b) => { toast.success(b.action === "delete" ? `${r.affected} deleted` : `${r.affected} updated`); setSelected(new Set()); qc.invalidateQueries({ queryKey: [cfg.key] }); qc.invalidateQueries({ queryKey: ["tags"] }); },
    onError: (e) => toast.error("Bulk action failed", (e as Error).message),
  });

  // WhatsApp offers consent: which selected people may get WhatsApp campaigns (only leads and clients have it)
  const consent = useMutation({
    mutationFn: (status: "allowed" | "stopped" | null) => api.post<{ changed: number }>("/api/v1/wa-campaigns/consent", { entity_type: cfg.entityType, ids: [...selected], status }),
    onSuccess: (r) => { toast.success(`WhatsApp offers updated for ${r.changed}`); setSelected(new Set()); qc.invalidateQueries({ queryKey: [cfg.key] }); },
    onError: (e) => toast.error("Couldn't update", (e as Error).message),
  });
  const canEdit = can(`${cfg.key}.update`);
  const ctx = { update: (id: string, patch: Record<string, unknown>) => update.mutate({ id, patch }), canEdit };
  const allOn = rows.length > 0 && rows.every((r) => selected.has(r.id));
  const toggleAll = () => setSelected(allOn ? new Set() : new Set(rows.map((r) => r.id)));
  const toggle = (id: string) => setSelected((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; });
  const doExport = async () => { const r = await api.raw("GET", `${cfg.endpoint}/export${api.qs({ ...apiParams, sort })}`); if (!r.ok) return toast.error("Export failed"); const u = URL.createObjectURL(await r.blob()); const a = document.createElement("a"); a.href = u; a.download = `${cfg.key}.csv`; a.click(); URL.revokeObjectURL(u); };
  const saveView = async (preset?: string) => { const name = preset ?? window.prompt("Name this view (e.g. “My hot leads”)"); if (!name?.trim()) return; const v = await api.post<SavedView>("/api/v1/views", { entity_type: cfg.entityType, name: name.trim(), filters: { ...apiParams, ...(search ? { q: search } : {}) }, sort }); qc.invalidateQueries({ queryKey: ["views", cfg.entityType] }); toast.success("View saved"); applyView(v.id, v.filters, v.sort); };
  const aiLabel = params.get("ai");
  const KEEP = ["sort", "per_page", ...Object.keys(cards?.params ?? {})]; // clearing the filters leaves these
  const clearFilters = () => { const n = new URLSearchParams(); for (const k of KEEP) { const v = params.get(k); if (v) n.set(k, v); } setSearch(""); push(n); };
  /** Ask AI: swap the list's filters for the ones the assistant read from plain words. Sort and rows-per-page stay. */
  const applyAi = (p: Record<string, string>, label: string) => { const n = new URLSearchParams(); for (const k of KEEP) { const v = params.get(k); if (v) n.set(k, v); } for (const [k, v] of Object.entries(p)) n.set(k, v); n.set("ai", label); setSearch(p.q ?? ""); push(n); };
  const hasFilters = activeFilters.length > 0 || !!params.get("q") || !!aiLabel;

  const defaultViews = cfg.defaultViews.map((v) => ({ ...v, params: Object.fromEntries(Object.entries(v.params).map(([k, val]) => [k, val.startsWith("date:") ? new Date(Date.now() - Number(val.slice(5)) * 864e5).toISOString().slice(0, 10) : val])) }));
  const saved = views.data ?? [];

  // First default view ("All …") stays put, your saved views sit right after it, and the other default views can be tucked away.
  const [showDefaults, setShowDefaultsState] = React.useState(false);
  const defaultsKey = `crm.views.defaults.${cfg.entityType}`;
  React.useEffect(() => { try { if (localStorage.getItem(defaultsKey) === "1") setShowDefaultsState(true); } catch { /* private window */ } }, [defaultsKey]);
  const setShowDefaults = (v: boolean) => { setShowDefaultsState(v); try { localStorage.setItem(defaultsKey, v ? "1" : "0"); } catch { /* private window */ } };
  const defaultTabs = defaultViews.map((v) => ({ ...v, saved: false, sort: null as string | null, canDelete: false }));
  const savedTabs = saved.map((v) => ({ id: v.id, name: v.name, params: v.filters as Record<string, string>, saved: true, sort: v.sort, canDelete: v.owner_id === me?.user.id || can("settings.manage") }));
  const [viewToDelete, setViewToDelete] = React.useState<{ id: string; name: string } | null>(null);
  const deleteView = async () => {
    if (!viewToDelete) return;
    try { await api.delete(`/api/v1/views/${viewToDelete.id}`); } catch { toast.error("Couldn't delete the view"); return; }
    qc.invalidateQueries({ queryKey: ["views", cfg.entityType] });
    toast.success("View deleted");
    if (activeViewId === viewToDelete.id) applyView("all", {});
    setViewToDelete(null);
  };
  const otherDefaults = defaultTabs.slice(1);
  // Drag a saved view to a new place (on a phone, press it for a moment first). The order is saved for this person.
  const saveOrder = async (ids: string[]) => {
    const key = ["views", cfg.entityType];
    const prev = qc.getQueryData<SavedView[]>(key);
    if (prev) qc.setQueryData<SavedView[]>(key, [...prev].sort((a, b) => ids.indexOf(a.id) - ids.indexOf(b.id)));
    try { await api.put("/api/v1/views/order", { entity_type: cfg.entityType, ids }); }
    catch { if (prev) qc.setQueryData(key, prev); toast.error("Couldn't save the new order"); }
  };
  const reorder = useHoldToReorder(savedTabs.map((v) => v.id), saveOrder);
  const savedById = new Map(savedTabs.map((v) => [v.id, v]));
  const orderedSaved = reorder.order.map((id) => savedById.get(id)).filter((v): v is (typeof savedTabs)[number] => !!v);
  const tabsEl = (
          <div ref={reorder.rowRef} className={cn("hide-scrollbar relative -mx-1 -my-2 flex items-center gap-1 overflow-x-auto px-1 py-2", reorder.lifted && "cursor-grabbing")}>
            {[...defaultTabs.slice(0, 1), ...orderedSaved, ...(showDefaults ? otherDefaults : otherDefaults.filter((v) => v.id === activeViewId))].map((v) => {
              const active = activeViewId ? activeViewId === v.id : v.id === "all" && !hasFilters;
              const pill = <button key={v.id} title={v.saved ? "Drag to move" : undefined} onClick={() => applyView(v.id, v.params, v.sort)} className={cn("flex shrink-0 items-center gap-1.5 rounded-full border px-3.5 py-1.5 text-[0.8125rem] font-medium transition-colors", v.saved ? (active ? "border-primary bg-primary text-primary-fg" : "border-primary/25 bg-primary/10 text-primary hover:bg-primary/20") : active ? "border-transparent bg-fg text-bg" : "border-transparent text-fg-muted hover:bg-surface-hover hover:text-fg", v.saved && v.canDelete && "pr-8")}>{v.saved && <Bookmark className="size-3 fill-current" />}{v.name}</button>;
              if (!v.saved) return pill;
              const lifted = reorder.lifted === v.id, holding = reorder.holding === v.id;
              return <span key={v.id} {...reorder.itemProps(v.id)} className={cn("relative flex shrink-0 cursor-grab select-none [-webkit-touch-callout:none] [will-change:transform]", lifted && "z-20 cursor-grabbing")}><span className={cn("relative flex items-center overflow-hidden rounded-full transition-[transform,box-shadow] ease-[cubic-bezier(0.2,0.8,0.2,1)]", holding ? "scale-[0.96] duration-200" : "duration-200", lifted && "bg-[var(--surface-solid)] -translate-y-px scale-[1.07] shadow-[0_10px_24px_-6px_rgb(0_0_0/0.35)] ring-2 ring-primary/50")}>{pill}
                {v.canDelete && <button type="button" data-no-drag onClick={() => setViewToDelete({ id: v.id, name: v.name })} title={`Delete view “${v.name}”`} aria-label={`Delete saved view ${v.name}`} className={cn("absolute right-1.5 grid size-5 place-items-center rounded-full transition-colors", active ? "text-primary-fg/80 hover:bg-primary-fg/20 hover:text-primary-fg" : "text-primary/70 hover:bg-primary/20 hover:text-primary")}><X className="size-3" /></button>}</span></span>;
            })}
            {otherDefaults.length > 0 && <button onClick={() => setShowDefaults(!showDefaults)} aria-expanded={showDefaults} title={showDefaults ? "Hide default views" : "Show default views"} aria-label={showDefaults ? "Hide default views" : "Show default views"} className="flex shrink-0 items-center gap-1 rounded-full px-2 py-1.5 text-[0.75rem] text-fg-muted transition-colors hover:bg-surface-hover hover:text-fg">{showDefaults ? <ChevronLeft className="size-3.5" /> : <><span>{otherDefaults.length} more</span><ChevronRight className="size-3.5" /></>}</button>}
          </div>
  );

  return (
    <Wrap embedded={!!embedded}>
      {embedded ? <div className="mb-4">{tabsEl}</div> : (
      <PageHeader title={heading ?? cfg.title}
        more={(actions || can("data.import") || can("data.export")) ? <>
          {actions}
          {can("data.import") && <Button variant="secondary" asChild><Link href={`/app/settings/data?import=${cfg.importAs}`}><FileUp /> Import</Link></Button>}
          {can("data.export") && <Button variant="secondary" onClick={doExport}><Download /> Export</Button>}
        </> : undefined}
        actions={can(`${cfg.key}.create`) ? <Button onClick={() => ui.openCreate(cfg.createKind)}><Plus /> New {cfg.singular}</Button> : undefined}
        tabs={cards ? undefined : tabsEl} />
      )}
      {cards?.top({ meta, params, setParams })}

      <Card className="overflow-hidden">
        <div className="flex flex-wrap items-center gap-2 border-b border-border p-3">
          {!embedded && <div data-tour="list-search" className="min-w-[200px] flex-1 sm:max-w-sm"><Input icon={<Search />} value={search} onChange={(e) => setSearch(e.target.value)} placeholder={cfg.searchPlaceholder} aria-label={`Search ${cfg.title}`} /></div>}
          {!embedded && cfg.key === "leads" && <AskAiSearch onApply={applyAi} />}
          <Popover>
            <PopoverTrigger asChild><Button variant="secondary" size="md"><Filter /> Filters{activeFilters.length > 0 && <Badge tone="primary">{activeFilters.length}</Badge>}</Button></PopoverTrigger>
            <PopoverContent align="start" collisionPadding={12} className={cn("flex max-h-[min(80vh,var(--radix-popover-content-available-height))] max-w-[calc(100vw-24px)] flex-col p-0", filterPanelWidth(cfg.filters.length))}>
              <div data-testid="filter-grid" className="@container min-h-0 overflow-y-auto p-4">
                <div className="grid grid-flow-row-dense grid-cols-1 gap-x-6 gap-y-3.5 @lg:grid-cols-2 @2xl:grid-cols-3 @4xl:grid-cols-4">
                  {cfg.filters.map((f) => <FilterField key={f.param} def={f} params={params} set={setParam} setMany={setParams} />)}
                </div>
              </div>
              <div className="flex shrink-0 justify-between border-t border-border px-4 py-3"><Button variant="ghost" size="sm" onClick={clearFilters}>Clear all</Button>{!cards && <Button variant="soft" size="sm" onClick={() => saveView()}><Bookmark /> Save as view</Button>}</div>
            </PopoverContent>
          </Popover>
          {cards && <NativeSelect className="w-44" value={sort} onChange={(e) => setParam("sort", e.target.value === cfg.defaultSort ? null : e.target.value)} aria-label="Sort by">{cards.sorts.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</NativeSelect>}
          {!isMobile && !cards && <ColumnsPicker prefs={colPrefs} />}
          {hasFilters && !aiLabel && !cards && <Button variant="ghost" size="sm" onClick={() => saveView()}><Bookmark /> Save view</Button>}
          {embedded && <div className="ml-auto flex items-center gap-2">
            {can("data.import") && <Button variant="ghost" size="sm" asChild><Link href={`/app/settings/data?import=${cfg.importAs}`}><FileUp /> Import</Link></Button>}
            {can("data.export") && <Button variant="ghost" size="sm" onClick={doExport}><Download /> Export</Button>}
          </div>}
        </div>
        {aiLabel && (
          <div className="flex flex-wrap items-center gap-2 border-b border-border bg-primary-soft/40 px-3 py-2">
            <span className="inline-flex max-w-full items-center gap-1.5 rounded-full border border-primary/30 bg-surface py-0.5 pl-2.5 pr-1 text-xs"><Sparkles className="size-3 shrink-0 text-primary" /><span className="truncate"><span className="text-fg-subtle">AI:</span> <span className="font-medium">{aiLabel}</span></span><button aria-label="Clear AI search" onClick={clearFilters} className="rounded-full p-0.5 hover:bg-bg-subtle"><X className="size-3" /></button></span>
            {!cards && <Button variant="ghost" size="xs" onClick={() => saveView(aiLabel)}><Bookmark /> Save as view</Button>}
          </div>
        )}
        {activeFilters.length > 0 && (
          <div className="flex flex-wrap items-center gap-2 border-b border-border bg-surface-2 px-3 py-2">
            {activeFilters.map(([k, v]) => { if (k === "project_id") v = projectName(v); if (k === "stage") v = funnelLabel(v); if (k === "status" && cfg.key === "leads") v = v.split(",").map((x) => me?.workspace?.lead_statuses?.find((l) => l.key === x)?.label ?? x).join(", "); if (k === "funnel") v = [funnelLabel(v), funnelDates(params.get("funnel_from"), params.get("funnel_to"))].filter(Boolean).join(", "); return <span key={k} className="inline-flex items-center gap-1.5 rounded-full border border-border bg-surface py-0.5 pl-2.5 pr-1 text-xs"><span className="text-fg-subtle">{k === "project_id" ? "project" : k.replace(/_/g, " ")}:</span><span className="font-medium">{v === "me" ? "me" : k !== "funnel" && v.length > 24 ? v.slice(0, 24) + "…" : v}</span><button aria-label={`Remove ${k} filter`} onClick={() => (k === "funnel" ? setParams({ funnel: null, funnel_from: null, funnel_to: null }) : setParam(k, null))} className="rounded-full p-0.5 hover:bg-bg-subtle"><X className="size-3" /></button></span>; })}
          </div>
        )}

        <div className="relative">
          {list.isLoading ? <div className="p-6"><SkeletonRows rows={8} /></div>
            : list.isError ? <ErrorState compact kind={(list.error as { status?: number }).status === 0 ? "network" : (list.error as { status?: number }).status === 403 ? "permission" : "unavailable"} onRetry={() => list.refetch()} />
            : rows.length === 0 ? (hasFilters ? <EmptyState compact title={`No ${cfg.title.toLowerCase()} match`} description="Try changing or clearing your filters." action={<Button variant="secondary" onClick={clearFilters}>Clear filters</Button>} /> : <EmptyState icon={<Plus />} title={cfg.empty.title} description={cfg.empty.description} action={can(`${cfg.key}.create`) ? <Button onClick={() => ui.openCreate(cfg.createKind)}><Plus /> Create {cfg.singular}</Button> : undefined} secondary={can("data.import") ? <Button variant="secondary" asChild><Link href={`/app/settings/data?import=${cfg.importAs}`}><FileUp /> Import CSV</Link></Button> : undefined} />)
            : cards?.board ? cards.board({ rows, meta, setParams })
            : cards ? <ul className={cn("grid gap-3 p-3 transition-opacity sm:grid-cols-[repeat(auto-fill,minmax(17.5rem,1fr))]", list.isPlaceholderData && "opacity-60")}>{rows.map((r) => <li key={r.id} className="min-w-0">{cards.render(r)}</li>)}</ul>
            : isMobile ? (
              <ul className="divide-y divide-border">{rows.map((r, i) => { const m = cfg.mobile(r); return <li key={r.id} data-tour={i === 0 ? "list-row" : undefined}><Link href={cfg.href(r)} className="flex items-center gap-3 px-4 py-3.5 active:bg-surface-hover"><div className="min-w-0 flex-1"><div className="truncate font-medium">{m.title}</div>{m.subtitle && <div className="truncate text-[0.8125rem] text-fg-muted">{m.subtitle}</div>}</div>{m.meta}<ChevronRight className="size-4 shrink-0 text-fg-subtle" /></Link></li>; })}</ul>
            ) : (
              <div className={cn("overflow-x-auto transition-opacity", list.isFetching && "opacity-60")}>
                <ColumnsScope prefs={colPrefs}><Table className="min-w-full table-fixed" style={{ width: CHECK_W + columns.reduce((t, c) => t + (colPrefs.isShown(c.key) ? c.width ?? 150 : 0), 0) }}>
                  {/* Fixed widths: columns never shift when filters change the rows. The checkbox and the first (name) column stay put while scrolling sideways. */}
                  <colgroup><Col width={CHECK_W} />{columns.map((c) => <Col key={c.key} col={c.key} width={c.width ?? 150} />)}</colgroup>
                  <THead><TR className="border-b-0"><TH className="pl-4" sticky={{ left: 0 }}><Checkbox checked={allOn ? true : selected.size ? "indeterminate" : false} onCheckedChange={toggleAll} aria-label="Select all" /></TH>
                    {columns.map((c, ci) => {
                      // Clicking the header opens that column's filters. Headings never sort; the list keeps its set order.
                      const defs = cfg.filters.filter((f) => c.filter?.includes(f.param)); const keys = defs.flatMap(defKeys);
                      return <TH key={c.key} col={c.key} sticky={ci === 0 ? { left: CHECK_W, edge: true } : undefined} className={c.align === "right" ? "text-right" : undefined}
                        filter={defs.length ? defs.map((f) => <FilterField key={f.param} def={f} params={params} set={setParam} setMany={setParams} />) : undefined}
                        filterActive={keys.some((k) => !!params.get(k))} onFilterClear={() => setParams(Object.fromEntries(keys.map((k) => [k, null])))}>{c.label}</TH>;
                    })}</TR></THead>
                  {/* a click anywhere on the row presses the row's own link, so a page that opens links its own way (LeadWindow) covers both */}
                  <tbody>{rows.map((r, i) => (
                    <TR key={r.id} data-tour={i === 0 ? "list-row" : undefined} data-selected={selected.has(r.id) || undefined} className={cn("group cursor-pointer hover:bg-surface-hover", selected.has(r.id) && "bg-primary-soft/40")} onMouseEnter={() => router.prefetch(cfg.href(r))} onClick={(e) => { if ((e.target as HTMLElement).closest("button,a,input,[role=checkbox],[role=combobox],[role=menuitem]")) return; e.currentTarget.querySelector<HTMLAnchorElement>(`a[href="${cfg.href(r)}"]`)?.click(); }}>
                      <TD className="pl-4" sticky={{ left: 0 }}><Checkbox checked={selected.has(r.id)} onCheckedChange={() => toggle(r.id)} aria-label="Select row" /></TD>
                      {columns.map((c, ci) => <TD key={c.key} col={c.key} sticky={ci === 0 ? { left: CHECK_W, edge: true } : undefined} className={cn("overflow-hidden text-ellipsis whitespace-nowrap", c.align === "right" && "text-right", c.className)}>{c.render(r, ctx)}</TD>)}
                    </TR>))}</tbody>
                </Table></ColumnsScope>
              </div>
            )}
        </div>

        {meta && meta.total > 0 && !cards?.board && (
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border px-4 py-3 text-[0.8125rem] text-fg-muted">
            <div className="flex items-center gap-2">Rows<NativeSelect className="h-8 w-[72px] text-[0.8125rem]" value={perPage} onChange={(e) => setParam("per_page", e.target.value === "25" ? null : e.target.value)} aria-label="Rows per page">{PER_PAGE.map((n) => <option key={n}>{n}</option>)}</NativeSelect></div>
            <span className="tabular">{(page - 1) * perPage + 1}–{Math.min(page * perPage, meta.total)} of {meta.total.toLocaleString("en-IN")}</span>
            <div className="flex gap-1"><Button variant="secondary" size="icon-sm" disabled={page <= 1} onClick={() => setParam("page", String(page - 1))} aria-label="Previous page"><ChevronLeft /></Button><Button variant="secondary" size="icon-sm" disabled={page >= meta.pages} onClick={() => setParam("page", String(page + 1))} aria-label="Next page"><ChevronRight /></Button></div>
          </div>
        )}
      </Card>

      <AnimatePresence>
        {selected.size > 0 && (
          <motion.div initial={{ y: 80, opacity: 0 }} animate={{ y: 0, opacity: 1 }} exit={{ y: 80, opacity: 0 }} transition={{ type: "spring", stiffness: 420, damping: 36 }} className="fixed inset-x-0 bottom-[calc(6rem+env(safe-area-inset-bottom))] z-40 flex justify-center px-4 md:bottom-6">
            <div className="flex flex-wrap items-center gap-2 rounded-xl border border-border bg-fg px-3 py-2.5 text-bg shadow-lg">
              <span className="px-2 text-sm font-medium">{selected.size} selected</span>
              {cfg.bulk.includes("assign") && can(`${cfg.key}.update`) && (
                <Popover><PopoverTrigger asChild><Button size="sm" variant="ghost" className="text-bg hover:bg-white/10 hover:text-bg"><UserCog /> Assign</Button></PopoverTrigger><PopoverContent className="w-64"><MemberSelect value={null} noneLabel="Unassign" onChange={(v) => bulk.mutate({ action: "assign", value: v })} /></PopoverContent></Popover>)}
              {cfg.bulk.includes("tags") && has("advanced_permissions") && can(`${cfg.key}.update`) && <BulkTags onAdd={(t) => bulk.mutate({ action: "add_tags", value: t })} />}
              {cfg.bulk.includes("status") && can(`${cfg.key}.update`) && (
                <DropdownMenu><DropdownTrigger asChild><Button size="sm" variant="ghost" className="text-bg hover:bg-white/10 hover:text-bg">Status</Button></DropdownTrigger><DropdownContent align="center" side="top">{(me?.workspace?.lead_statuses ?? []).filter((s) => s.key !== "converted").map((s) => <DropdownItem key={s.key} onSelect={() => bulk.mutate({ action: "set", value: { status: s.key } })}>{s.label}</DropdownItem>)}</DropdownContent></DropdownMenu>)}
              {cfg.bulk.includes("consent") && has("whatsapp_integration") && can(`${cfg.key}.update`) && (
                <DropdownMenu><DropdownTrigger asChild><Button size="sm" variant="ghost" className="text-bg hover:bg-white/10 hover:text-bg">WhatsApp offers</Button></DropdownTrigger><DropdownContent align="center" side="top">
                  {([["allowed", "Allowed: they said yes"], [null, "Not asked yet"], ["stopped", "Stopped: don't send offers"]] as const).map(([v, l]) => <DropdownItem key={l} onSelect={() => consent.mutate(v)}>{l}</DropdownItem>)}
                </DropdownContent></DropdownMenu>)}
              {can(`${cfg.key}.delete`) && <Button size="sm" variant="ghost" className="text-red-300 hover:bg-white/10 hover:text-red-200" onClick={() => setConfirmDelete(true)}><Trash2 /> Delete</Button>}
              <Button size="icon-sm" variant="ghost" className="text-bg hover:bg-white/10 hover:text-bg" onClick={() => setSelected(new Set())} aria-label="Clear selection"><X /></Button>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
      <ConfirmDialog open={!!viewToDelete} onOpenChange={(o) => { if (!o) setViewToDelete(null); }} title={`Delete the view “${viewToDelete?.name ?? ""}”?`} description="Only the saved view is removed. Your leads and their details stay exactly as they are." confirmLabel="Delete view" onConfirm={deleteView} />
      <ConfirmDialog open={confirmDelete} onOpenChange={setConfirmDelete} title={`Delete ${selected.size} ${selected.size === 1 ? cfg.singular : cfg.title.toLowerCase()}?`} description="They'll be removed from your workspace. This is recorded in the audit log." confirmLabel="Delete" onConfirm={() => bulk.mutateAsync({ action: "delete" })} />
    </Wrap>
  );
}

function BulkTags({ onAdd }: { onAdd: (t: string[]) => void }) {
  const [v, setV] = React.useState<string[]>([]);
  return <Popover><PopoverTrigger asChild><Button size="sm" variant="ghost" className="text-bg hover:bg-white/10 hover:text-bg"><Tag /> Tag</Button></PopoverTrigger><PopoverContent className="w-72 space-y-3 text-fg"><TagInput value={v} onChange={setV} placeholder="Add tags…" /><Button size="sm" className="w-full" disabled={!v.length} onClick={() => { onAdd(v); setV([]); }}>Apply tags</Button></PopoverContent></Popover>;
}
export { DropdownSeparator, Select };
