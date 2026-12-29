"use client";
import { keepPreviousData, useInfiniteQuery } from "@tanstack/react-query";
import { ChevronRight, Database, Lock, Search, X } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import * as React from "react";
import { ApiError, Button, Card, EmptyState, ErrorState, Input, Skeleton, cn, useDebounce } from "@crm/ui";
import { FilterPill } from "@/components/places/place-filters";
import { PageContainer, PageHeader } from "@/components/shell/page";
import { api } from "@/lib/api";
import { inr, inrRange, statusDot } from "@/lib/database";
import type { DatabaseMeta, DatabaseRow } from "@/lib/database";
import { BHK_OPTIONS } from "@/lib/realestate";

const NONE = { market: "", status: "", bhk: "", budget: "", sort: "" };
const STATUSES = ["Ready to Move In", "Under Construction", "New Launch", "Partially Delivered"];
const BUDGETS = [1e7, 2e7, 3e7, 5e7, 1e8, 2e8];
const COLS = "md:grid-cols-[minmax(0,2fr)_minmax(0,1.2fr)_11rem_minmax(0,1fr)_11rem_1rem]";

/** The person or the company has looked at as many projects as allowed. */
export const limitMessage = (e: unknown) => (e instanceof ApiError && e.code === "database_limit" ? e.message : null);
export const LimitReached = ({ message }: { message: string }) => <Card><EmptyState icon={<Lock />} title="That's the limit for now" description={message} /></Card>;

function Row({ p }: { p: DatabaseRow }) {
  return (
    <Link data-row href={`/app/database/${p.id}`} className={cn("group grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-1 px-4 py-2.5 transition-colors hover:bg-surface-hover focus-visible:bg-surface-hover focus-visible:outline-none", COLS)}>
      <div className="min-w-0" translate="no">
        <h2 className="truncate text-sm font-semibold group-hover:text-primary">{p.name}</h2>
        <p className="mt-0.5 truncate text-xs text-fg-muted">{[p.sector, p.market].filter(Boolean).join(", ") || "—"}<span className="md:hidden">{p.developer && ` · ${p.developer}`}</span></p>
      </div>
      <div className="hidden truncate text-[0.8125rem] text-fg-muted md:block" translate="no">{p.developer ?? "—"}</div>
      <div className="col-start-1 flex min-w-0 items-center gap-1.5 text-xs md:col-start-auto"><span className={cn("size-1.5 shrink-0 rounded-full", statusDot(p.status))} /><span className="truncate">{p.status ?? "—"}</span></div>
      <div className="truncate text-right text-xs text-fg-muted md:text-left">{p.bhks.length ? `${p.bhks.map((b) => b.split(" ")[0]).join(", ")} BHK` : p.property_type ?? "—"}</div>
      <div className="col-start-2 row-start-1 text-right text-[0.8125rem] font-semibold tabular-nums md:col-start-auto md:row-start-auto" translate="no">{inrRange(p.price_min, p.price_max) ?? "—"}</div>
      <ChevronRight className="hidden size-4 text-fg-subtle transition-transform group-hover:translate-x-0.5 md:block" />
    </Link>
  );
}

export function DatabaseList() {
  const sp = useSearchParams(); const router = useRouter();
  const [q, setQ] = React.useState(sp.get("q") ?? ""); const dq = useDebounce(q.trim(), 400);
  // The filters live in the address bar, so opening a project and coming back keeps them.
  const [f, setF] = React.useState<typeof NONE>(() => ({ ...NONE, ...Object.fromEntries([...sp.entries()].filter(([k]) => k in NONE)) }));
  const set = (k: keyof typeof NONE) => (v: string) => setF((x) => ({ ...x, [k]: v }));
  const params: Record<string, string> = Object.fromEntries(Object.entries({ q: dq, ...f }).filter(([, v]) => v));
  const qs = new URLSearchParams(params).toString();
  React.useEffect(() => { if (qs !== sp.toString()) router.replace(qs ? `/app/database?${qs}` : "/app/database", { scroll: false }); }, [qs]); // eslint-disable-line react-hooks/exhaustive-deps

  const list = useInfiniteQuery({
    queryKey: ["database", "list", params], initialPageParam: 1, placeholderData: keepPreviousData, staleTime: 5 * 60_000,
    queryFn: ({ pageParam }) => api.page<DatabaseRow>("/api/v1/database/projects", { ...params, page: pageParam }),
    getNextPageParam: (last) => (last.meta.page < last.meta.pages ? last.meta.page + 1 : undefined),
  });
  const items = list.data?.pages.flatMap((pg) => pg.data) ?? [];
  const meta = list.data?.pages[0]?.meta as DatabaseMeta | undefined;
  const narrowed = !!dq || Object.entries(f).some(([k, v]) => v && k !== "sort");
  const clear = () => { setF((x) => ({ ...NONE, sort: x.sort })); setQ(""); };
  const limit = limitMessage(list.error);

  return (
    <PageContainer className="select-none print:hidden">
      <PageHeader title="Database" description="Look up a project, see its details and add it to your own projects." />
      <div className="mb-5 space-y-3">
        <div className="sm:max-w-96"><Input icon={<Search />} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search by project, builder or sector" aria-label="Search the Database" maxLength={80} /></div>
        <div className="hide-scrollbar -mx-4 flex items-center gap-2 overflow-x-auto px-4 sm:mx-0 sm:flex-wrap sm:overflow-visible sm:px-0">
          <FilterPill label="Area" value={f.market} onChange={set("market")} all="Any area" options={(meta?.markets ?? [f.market]).filter(Boolean).map((m) => ({ value: m, label: m }))} />
          <FilterPill label="Status" value={f.status} onChange={set("status")} all="Any status" options={STATUSES.map((s) => ({ value: s, label: s }))} />
          <FilterPill label="Flat type" value={f.bhk} onChange={set("bhk")} all="Any BHK" options={BHK_OPTIONS.filter((b) => b.endsWith("BHK")).map((b) => ({ value: b, label: b }))} />
          <FilterPill label="Budget" value={f.budget} onChange={set("budget")} all="Any budget" options={BUDGETS.map((b) => ({ value: String(b), label: `Up to ${inr(b)}` }))} />
          <FilterPill label="Sort projects" value={f.sort} onChange={set("sort")} all="Name A–Z" options={[{ value: "price", label: "Lowest price" }, { value: "-price", label: "Highest price" }]} />
          {narrowed && <Button size="sm" variant="ghost" className="shrink-0" onClick={clear}><X /> Clear</Button>}
        </div>
      </div>
      {list.isLoading ? <Card className="space-y-3 p-4">{Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="h-10" />)}</Card>
        : limit && !items.length ? <LimitReached message={limit} />
        : list.isError && !items.length ? <ErrorState kind="unavailable" onRetry={() => list.refetch()} />
        : !items.length ? <Card><EmptyState icon={<Database />} title={narrowed ? "No projects match" : "Projects are on their way"}
            description={narrowed ? "Try a different search, or loosen a filter. You can still add the project yourself from Projects." : "We're adding projects to the Database. Please check back soon."}
            action={narrowed ? <Button variant="secondary" onClick={clear}><X /> Clear filters</Button> : undefined} /></Card>
        : <Card className="overflow-hidden p-0" data-table="database">
            <div className={cn("hidden gap-x-4 border-b border-border px-4 py-2 text-[0.6875rem] font-medium uppercase tracking-wide text-fg-subtle md:grid", COLS)}>
              <span>Project</span><span>Builder</span><span>Status</span><span>Sizes</span><span className="text-right">Price</span><span />
            </div>
            <div className="divide-y divide-border">{items.map((p) => <Row key={p.id} p={p} />)}</div>
          </Card>}
      {items.length > 0 && meta && (
        <div className="mt-5 flex flex-col items-center gap-1.5 text-center">
          {list.hasNextPage && !limit && <Button variant="secondary" loading={list.isFetchingNextPage} onClick={() => list.fetchNextPage()}>Show more projects</Button>}
          <p className="text-xs text-fg-muted">Showing {items.length} of {meta.total}{!list.hasNextPage && items.length < meta.total && ". Search or use a filter to find the rest."}</p>
          {limit && <p role="alert" className="text-xs text-danger">{limit}</p>}
        </div>
      )}
    </PageContainer>
  );
}
