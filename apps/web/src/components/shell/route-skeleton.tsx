"use client";
import { Skeleton, SkeletonRows } from "@crm/ui";
import { PageContainer } from "./page";

/**
 * Instant placeholders, shown by the shell the moment a link is clicked (see pending-nav.tsx) and by the route
 * `loading.tsx` files while the page streams in. Shapes mirror each page's own data-loading state so nothing jumps
 * when the real page takes over.
 */
function Header({ actions = 2 }: { actions?: number }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
      <div className="space-y-2"><Skeleton className="h-8 w-56" /><Skeleton className="h-4 w-80 max-w-full" /></div>
      {actions > 0 && <div className="flex gap-2">{Array.from({ length: actions }).map((_, i) => <Skeleton key={i} className="h-9 w-28 rounded-lg" />)}</div>}
    </div>
  );
}

const Status = ({ children }: { children: React.ReactNode }) => <div role="status" aria-label="Loading" aria-busy>{children}</div>;

export function DashboardSkeleton() {
  return (
    <Status><PageContainer wide>
      <Header actions={3} />
      <Skeleton className="h-40 rounded-2xl" />
      <div className="mt-5 grid grid-cols-2 gap-3 sm:gap-4 xl:grid-cols-4">{Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="h-28 rounded-2xl" />)}</div>
      <div className="mt-5 grid gap-4 xl:grid-cols-3"><Skeleton className="h-80 rounded-2xl xl:col-span-2" /><Skeleton className="h-80 rounded-2xl" /></div>
    </PageContainer></Status>
  );
}

/** Leads, clients, companies and inventory: full-width tables (see EntityList), with the toolbar inside the card. */
export function ListSkeleton() {
  return (
    <Status><PageContainer full>
      <Header actions={3} />
      <div className="-mt-1 mb-6 flex gap-1 overflow-hidden">{[64, 80, 96, 72].map((w, i) => <Skeleton key={i} className="h-8 shrink-0 rounded-lg" style={{ width: w }} />)}</div>
      <div className="overflow-hidden rounded-lg border border-border bg-surface shadow-xs">
        <div className="flex flex-wrap gap-2 border-b border-border p-3"><Skeleton className="h-9 min-w-[200px] flex-1 rounded-lg sm:max-w-sm" /><Skeleton className="h-9 w-24 rounded-lg" /><Skeleton className="h-9 w-24 rounded-lg" /></div>
        <div className="p-6"><SkeletonRows rows={8} /></div>
      </div>
    </PageContainer></Status>
  );
}

/** Contacts, companies and deals: the classic record layout from RecordPage. */
export function RecordSkeleton() {
  return (
    <Status><PageContainer wide>
      <Skeleton className="h-5 w-24" />
      <div className="mt-4 flex gap-4"><Skeleton className="size-14 rounded-full" /><div className="flex-1 space-y-2"><Skeleton className="h-8 w-72 max-w-full" /><Skeleton className="h-4 w-48" /></div></div>
      <div className="mt-6 grid grid-cols-[minmax(0,1fr)] items-start gap-6 lg:grid-cols-[minmax(0,1fr)_380px]"><Skeleton className="h-96" /><Skeleton className="h-96" /></div>
    </PageContainer></Status>
  );
}

/** The lead page (LeadView): breadcrumb bar with two buttons, the tinted band, then tabs on the left and the profile on
 *  the right. Same container queries as the real view, so it also fits the slide-in panel. `bare` drops the page
 *  container, for use inside the panel. */
export function LeadSkeleton({ bare }: { bare?: boolean }) {
  const body = (
    <div className="@container min-w-0">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 pb-3">
        <Skeleton className="h-5 min-w-0 flex-1 basis-[calc(100%-3rem)] @2xl:max-w-xs @2xl:basis-auto" />
        <div className="flex w-full gap-2 @2xl:ml-auto @2xl:w-auto"><Skeleton className="h-9 flex-1 rounded-lg @2xl:w-40 @2xl:flex-none" /><Skeleton className="h-9 flex-1 rounded-lg @2xl:w-44 @2xl:flex-none" /></div>
      </div>
      <div className="space-y-4">
        <div className="flex flex-col gap-4 rounded-xl border border-primary/15 bg-primary-soft/40 px-4 py-4 sm:px-5 @4xl:flex-row @4xl:items-start @4xl:justify-between">
          <div className="flex min-w-0 flex-1 gap-3.5"><Skeleton className="hidden size-[52px] shrink-0 rounded-full @[20rem]:block" /><div className="min-w-0 flex-1 space-y-2.5"><Skeleton className="h-8 w-64 max-w-full" /><Skeleton className="h-6 w-40 rounded-full" /><Skeleton className="h-4 w-[32rem] max-w-full" /></div></div>
          <div className="grid grid-cols-1 gap-2 @lg:flex @4xl:justify-end"><Skeleton className="h-11 rounded-lg @lg:w-36" /><Skeleton className="h-11 rounded-lg @lg:w-48" /></div>
        </div>
        <div className="grid grid-cols-1 items-start gap-4 @4xl:grid-cols-[minmax(0,1fr)_minmax(300px,380px)]">
          <div className="min-w-0 space-y-4"><div className="flex gap-1 overflow-hidden">{[72, 64, 60, 64, 56, 80, 64].map((w, i) => <Skeleton key={i} className="h-9 shrink-0 rounded-lg" style={{ width: w }} />)}</div><Skeleton className="h-96 rounded-xl" /></div>
          <div className="min-w-0 space-y-4"><Skeleton className="h-72 rounded-xl" /><Skeleton className="h-40 rounded-xl" /><Skeleton className="h-28 rounded-xl" /></div>
        </div>
      </div>
    </div>
  );
  return <Status>{bare ? <div className="px-2 pt-2 sm:px-3">{body}</div> : <PageContainer wide>{body}</PageContainer>}</Status>;
}

export function BoardSkeleton() {
  return (
    <Status><PageContainer wide>
      <Header actions={3} />
      <div className="flex gap-4 overflow-hidden">{[0, 1, 2, 3].map((i) => <div key={i} className="w-[256px] shrink-0 space-y-3 rounded-2xl bg-bg-subtle/70 p-3"><Skeleton className="h-6 w-28" />{[0, 1].map((j) => <Skeleton key={j} className="h-28" />)}</div>)}</div>
    </PageContainer></Status>
  );
}

/** Matches ProjectList's own loading grid: full width, cards 340-380px wide. */
export function CardsSkeleton() {
  return (
    <Status><PageContainer full>
      <Header actions={2} />
      <div className="mb-5 flex gap-2"><Skeleton className="h-9 min-w-0 flex-1 rounded-lg sm:max-w-80" /><Skeleton className="ml-auto hidden h-9 w-32 rounded-full sm:block" /><Skeleton className="h-9 w-24 rounded-lg" /></div>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:[grid-template-columns:repeat(auto-fill,minmax(340px,380px))]">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-[300px] rounded-[11px]" />)}</div>
    </PageContainer></Status>
  );
}

export function ProjectSkeleton() {
  return (
    <Status><PageContainer wide>
      <Skeleton className="h-6 w-24" /><Skeleton className="mt-4 h-9 w-72" />
      <div className="mt-6 grid gap-5 lg:grid-cols-[260px_1fr_300px]"><Skeleton className="h-96" /><Skeleton className="h-[560px]" /><Skeleton className="h-96" /></div>
    </PageContainer></Status>
  );
}

export function PageSkeleton({ wide, full }: { wide?: boolean; full?: boolean }) {
  return (
    <Status><PageContainer wide={wide} full={full}>
      <Header actions={1} />
      <Skeleton className="h-40 rounded-2xl" />
      <Skeleton className="mt-4 h-72 rounded-2xl" />
    </PageContainer></Status>
  );
}

/** Settings sections render inside the settings layout, which stays on screen. */
export function SectionSkeleton() {
  return <Status><div className="space-y-4"><Skeleton className="h-7 w-48" /><Skeleton className="h-96 rounded-2xl" /></div></Status>;
}

/** Keep in step with each page's PageContainer: `full` pages are tables with no width cap, `wide` ones stop at 1600px. */
const FULL = ["reports", "attendance", "settings"];
const WIDE = ["tasks", "calendar", "inbox", "ai", "compare"];

/** The skeleton for any /app path, matching the route's own loading.tsx — used while a click is still in flight. */
export function RouteSkeleton({ path }: { path: string }) {
  const [, , section, id] = path.split("/");
  if (!section) return <DashboardSkeleton />;
  if (id && section === "leads") return <LeadSkeleton />;
  if (id && ["contacts", "companies", "deals"].includes(section)) return <RecordSkeleton />;
  if (["leads", "contacts", "companies", "inventory"].includes(section)) return <ListSkeleton />;
  if (section === "pipeline" || section === "deals") return <BoardSkeleton />;
  if (section === "projects") return id ? <ProjectSkeleton /> : <CardsSkeleton />;
  return <PageSkeleton full={FULL.includes(section)} wide={WIDE.includes(section)} />;
}
