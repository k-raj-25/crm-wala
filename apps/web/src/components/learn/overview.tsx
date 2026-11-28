"use client";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, BookOpen, CheckCircle2, Clock, FileText, GraduationCap, Landmark, Link2, MonitorPlay, Play, Plus, School, Sparkles, Trophy, Users, Video } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { Badge, Button, ErrorState, Skeleton, cn } from "@crm/ui";
import { PageContainer, PageHeader } from "@/components/shell/page";
import { api } from "@/lib/api";
import { minutesText, useLearnOverview, type LearnItem, type LearnOverview, type TeamRow } from "@/lib/learn";
import { useAccess } from "@/lib/queries";
import { ItemEditor, VideoThumb, Viewer } from "./learn";
import { LIBRARY_CATEGORIES, categoryIcon } from "./library";

const KIND_ICON: Record<string, LucideIcon> = { video: Video, link: Link2, article: FileText, file: FileText };
const SECTION_NAME: Record<string, string> = { training: "Employee Training", library: "Real Estate Learning", society: "Society Knowledge" };
const ago = (iso: string) => {
  const d = Math.floor((Date.now() - new Date(iso).getTime()) / 86_400_000);
  return d <= 0 ? "Today" : d === 1 ? "Yesterday" : d < 7 ? `${d} days ago` : new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
};

/** /app/learn: the front page of Learn & Grow. What to watch next, how far you've got, every part of the section, what's new,
 *  and for the owner, how far each person in the team has got. */
export function LearnHome() {
  const { can } = useAccess();
  const ov = useLearnOverview();
  const builders = useQuery({ queryKey: ["learn", "builders-count"], enabled: can("companies.read"), queryFn: () => api.page("/api/v1/companies", { per_page: 1 }), staleTime: 60_000 });
  const societies = useQuery({ queryKey: ["learn", "societies-count"], enabled: can("projects.read"), queryFn: () => api.page("/api/v1/projects", { per_page: 1 }), staleTime: 60_000 });
  const [open, setOpen] = React.useState<LearnItem | null>(null);
  const [adding, setAdding] = React.useState<"training" | "library" | null>(null);
  const d = ov.data;
  return (
    <PageContainer>
      <PageHeader title="Learn & Grow" description="Training videos, real estate know-how, society knowledge and builders: everything the team needs to learn and grow, in one place."
        actions={d?.can_manage ? <Button onClick={() => setAdding("training")}><Plus /> Add training video</Button> : undefined}
        more={d?.can_manage ? <Button variant="secondary" onClick={() => setAdding("library")}><Plus /> Add learning resource</Button> : undefined} />
      {ov.error ? <ErrorState onRetry={() => ov.refetch()} /> : !d ? <OverviewSkeleton /> : (
        <div className="space-y-5">
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
            <UpNext d={d} onOpen={setOpen} onAdd={() => setAdding("training")} />
            <MyProgress d={d} />
          </div>
          <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
            <SectionTile href="/app/learn/training" icon={GraduationCap} title="Employee Training" value={d.sections.training.total} unit={d.sections.training.total === 1 ? "video" : "videos"}
              note={d.sections.training.minutes ? `${minutesText(d.sections.training.minutes)} in all` : "JJ's training videos"} />
            <SectionTile href="/app/learn/library" icon={BookOpen} title="Real Estate Learning" value={d.sections.library.total} unit={d.sections.library.total === 1 ? "guide" : "guides"}
              note={`${d.library_categories.length} categories`} />
            <SectionTile href="/app/learn/societies" icon={School} title="Society Knowledge" value={societies.data?.meta.total ?? null} unit="societies" show={can("projects.read")}
              note={d.society_notes ? `${d.society_notes} team note${d.society_notes === 1 ? "" : "s"}` : "Details and team notes"} />
            <SectionTile href="/app/companies" icon={Landmark} title="Builders" value={builders.data?.meta.total ?? null} unit="builders" show={can("companies.read")} note="Developers and their projects" />
          </div>
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
            <Explore d={d} />
            <Recent d={d} onOpen={setOpen} />
          </div>
          {d.team && <Team rows={d.team} />}
          <div className="flex flex-wrap items-center gap-3 rounded-2xl border border-dashed border-border px-4 py-3">
            <MonitorPlay className="size-5 shrink-0 text-primary" />
            <span className="min-w-0 flex-1 text-[0.8125rem] text-fg-muted">New to the CRM itself? The step-by-step CRM tutorials and the guided tour are in Training.</span>
            <Button size="sm" variant="secondary" asChild><Link href="/app/training">CRM tutorials <ArrowRight /></Link></Button>
          </div>
        </div>
      )}
      {open && <Viewer it={open} list={open.section === "training" ? d?.up_next : undefined} onOpen={setOpen} onClose={() => setOpen(null)} />}
      {adding && <ItemEditor section={adding} categories={adding === "library" ? d?.library_categories.map((c) => c.name) ?? [] : []} onClose={() => setAdding(null)} />}
    </PageContainer>
  );
}

function OverviewSkeleton() {
  return (
    <div className="space-y-5">
      <div className="grid gap-4 lg:grid-cols-3"><Skeleton className="h-72 rounded-2xl lg:col-span-2" /><Skeleton className="h-72 rounded-2xl" /></div>
      <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-32 rounded-2xl" />)}</div>
      <div className="grid gap-4 lg:grid-cols-3"><Skeleton className="h-64 rounded-2xl lg:col-span-2" /><Skeleton className="h-64 rounded-2xl" /></div>
    </div>
  );
}

const card = "rounded-2xl border border-border bg-surface";

function UpNext({ d, onOpen, onAdd }: { d: LearnOverview; onOpen: (it: LearnItem) => void; onAdd: () => void }) {
  const t = d.sections.training;
  const [first, ...more] = d.up_next;
  return (
    <section aria-label="Up next" className={cn(card, "p-3 sm:p-4 lg:col-span-2")}>
      <div className="mb-3 flex items-center justify-between gap-2 px-1">
        <h2 className="flex items-center gap-2 text-sm font-semibold"><Play className="size-4 fill-current text-primary" />Up next for you</h2>
        <Link href="/app/learn/training" className="text-[0.8125rem] font-medium text-primary hover:underline">All videos</Link>
      </div>
      {!t.total ? (
        <div className="flex flex-col items-center justify-center rounded-xl bg-bg-subtle px-6 py-10 text-center">
          <span className="flex size-12 items-center justify-center rounded-2xl bg-primary-soft text-primary"><Video className="size-6" /></span>
          <p className="mt-3 font-semibold">No training videos yet</p>
          <p className="mt-1 max-w-sm text-[0.8125rem] text-fg-muted">{d.can_manage ? "Add JJ's first video: paste a YouTube link or upload the file. Your team can watch it here." : "When your owner adds training videos, the next one to watch shows here."}</p>
          {d.can_manage && <Button className="mt-4" onClick={onAdd}><Plus /> Add training video</Button>}
        </div>
      ) : !first ? (
        <div className="flex items-center gap-3 rounded-xl bg-success-soft/60 p-5">
          <Trophy className="size-8 shrink-0 text-success" />
          <div><p className="font-semibold">You've watched all {t.total} training videos</p><p className="text-[0.8125rem] text-fg-muted">Nice work. New videos will show up here.</p></div>
        </div>
      ) : (
        <div className="grid gap-4 md:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
          <button type="button" onClick={() => onOpen(first)} className="group min-w-0 text-left">
            <span className="block overflow-hidden rounded-xl"><VideoThumb it={first} big /></span>
            <span className="mt-2.5 block px-1 text-[0.9375rem] font-semibold leading-snug" translate="no">{first.title}</span>
            <span className="mt-0.5 block px-1 text-xs text-fg-subtle">{[first.category, first.minutes ? `${first.minutes} min` : null].filter(Boolean).join(" · ")}</span>
          </button>
          <div className="flex min-w-0 flex-col">
            {more.length > 0 ? (
              <>
                <p className="mb-1.5 px-1 text-xs font-medium uppercase tracking-wider text-fg-subtle">Then</p>
                <ul className="space-y-1">
                  {more.map((it) => (
                    <li key={it.id}>
                      <button type="button" onClick={() => onOpen(it)} className="group flex w-full items-center gap-3 rounded-xl p-1.5 text-left hover:bg-surface-hover">
                        <span className="w-24 shrink-0 overflow-hidden rounded-lg"><VideoThumb it={it} small /></span>
                        <span className="min-w-0"><span className="line-clamp-2 text-[0.8125rem] font-medium leading-snug" translate="no">{it.title}</span>{it.minutes ? <span className="text-xs text-fg-subtle">{it.minutes} min</span> : null}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              </>
            ) : first.description ? <p className="px-1 text-sm text-fg-muted" translate="no">{first.description}</p> : null}
            <div className="mt-auto px-1 pt-3"><Button className="w-full sm:w-auto" onClick={() => onOpen(first)}><Play className="fill-current" /> {t.done ? "Continue watching" : "Start watching"}</Button></div>
          </div>
        </div>
      )}
    </section>
  );
}

function Ring({ pct }: { pct: number }) {
  const r = 42, c = 2 * Math.PI * r;
  return (
    <svg viewBox="0 0 100 100" className="size-28 shrink-0 -rotate-90" aria-hidden>
      <circle cx="50" cy="50" r={r} fill="none" strokeWidth="9" className="stroke-border" />
      <circle cx="50" cy="50" r={r} fill="none" strokeWidth="9" strokeLinecap="round" className="stroke-primary transition-[stroke-dashoffset] duration-700" strokeDasharray={c} strokeDashoffset={c * (1 - pct / 100)} />
    </svg>
  );
}

function MyProgress({ d }: { d: LearnOverview }) {
  const t = d.sections.training, l = d.sections.library;
  const total = t.total + l.total, done = t.done + l.done;
  const pct = total ? Math.round((done / total) * 100) : 0;
  const bar = (label: string, s: { done: number; total: number }, href: string, extra?: string) => (
    <Link href={href} className="block rounded-xl p-2 hover:bg-surface-hover">
      <span className="flex items-baseline justify-between gap-2 text-[0.8125rem]"><span className="font-medium">{label}</span><span className="tabular-nums text-fg-subtle">{s.done}/{s.total}</span></span>
      <span className="mt-1.5 block h-1.5 overflow-hidden rounded-full bg-border"><span className="block h-full rounded-full bg-primary" style={{ width: `${s.total ? (s.done / s.total) * 100 : 0}%` }} /></span>
      {extra && <span className="mt-1 block text-xs text-fg-subtle">{extra}</span>}
    </Link>
  );
  return (
    <section aria-label="Your progress" className={cn(card, "flex flex-col p-4")}>
      <h2 className="flex items-center gap-2 text-sm font-semibold"><Sparkles className="size-4 text-primary" />Your progress</h2>
      <div className="my-3 flex items-center gap-4">
        <div className="relative"><Ring pct={pct} /><span className="absolute inset-0 flex flex-col items-center justify-center"><span className="text-2xl font-semibold tabular-nums">{pct}%</span><span className="text-[0.6875rem] text-fg-subtle">done</span></span></div>
        <div className="min-w-0 text-[0.8125rem] text-fg-muted">
          <p><span className="font-semibold text-fg">{done}</span> of {total} finished</p>
          {t.minutes_left > 0 && <p className="mt-1 flex items-center gap-1"><Clock className="size-3.5" />{minutesText(t.minutes_left)} of video left</p>}
          {total > 0 && done === total && <p className="mt-1 flex items-center gap-1 font-medium text-success"><CheckCircle2 className="size-3.5" />All caught up</p>}
        </div>
      </div>
      <div className="mt-auto space-y-1">
        {bar("Training videos", t, "/app/learn/training")}
        {bar("Real Estate Learning", l, "/app/learn/library", l.minutes_left ? `${minutesText(l.minutes_left)} of reading left` : undefined)}
      </div>
    </section>
  );
}

function SectionTile({ href, icon: I, title, value, unit, note, show = true }: { href: string; icon: LucideIcon; title: string; value: number | null; unit: string; note: string; show?: boolean }) {
  if (!show) return null;
  return (
    <Link href={href} data-tour={`learn-${href.split("/").pop()}`} className={cn(card, "group flex flex-col p-3.5 transition-colors hover:border-border-strong hover:bg-surface-hover sm:p-4")}>
      <span className="flex items-center justify-between"><span className="flex size-9 items-center justify-center rounded-xl bg-primary-soft text-primary"><I className="size-[18px]" /></span><ArrowRight className="size-4 text-fg-subtle transition-transform group-hover:translate-x-0.5" /></span>
      <span className="mt-3 text-sm font-semibold">{title}</span>
      <span className="mt-1 flex items-baseline gap-1.5">{value === null ? <Skeleton className="h-6 w-10" /> : <span className="text-2xl font-semibold tabular-nums">{value}</span>}<span className="text-xs text-fg-subtle">{unit}</span></span>
      <span className="mt-0.5 truncate text-xs text-fg-muted">{note}</span>
    </Link>
  );
}

function Explore({ d }: { d: LearnOverview }) {
  return (
    <section aria-label="Explore Real Estate Learning" className={cn(card, "p-4 lg:col-span-2")}>
      <div className="mb-3 flex items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-sm font-semibold"><BookOpen className="size-4 text-primary" />Explore Real Estate Learning</h2>
        <Link href="/app/learn/library" className="text-[0.8125rem] font-medium text-primary hover:underline">Open library</Link>
      </div>
      {!d.library_categories.length ? <p className="rounded-xl bg-bg-subtle p-4 text-[0.8125rem] text-fg-muted">Nothing here yet.</p> : (
        <ul className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 sm:gap-3">
          {d.library_categories.map((c) => {
            const I = categoryIcon(c.name);
            return (
              <li key={c.name}>
                <Link href={`/app/learn/library?cat=${encodeURIComponent(c.name)}`} className="flex items-center gap-3 rounded-xl border border-border p-3 transition-colors sm:p-4 hover:border-border-strong hover:bg-surface-hover">
                  <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-primary-soft text-primary"><I className="size-5" /></span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-medium">{c.name}</span>
                    {LIBRARY_CATEGORIES.find((x) => x.name === c.name)?.blurb && <span className="mt-0.5 block truncate text-xs text-fg-muted">{LIBRARY_CATEGORIES.find((x) => x.name === c.name)!.blurb}</span>}
                    <span className="mt-1 flex items-center gap-2"><span className="h-1 flex-1 overflow-hidden rounded-full bg-border"><span className="block h-full rounded-full bg-success" style={{ width: `${c.total ? (c.done / c.total) * 100 : 0}%` }} /></span><span className="shrink-0 text-xs tabular-nums text-fg-subtle">{c.done}/{c.total}</span></span>
                  </span>
                </Link>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

function Recent({ d, onOpen }: { d: LearnOverview; onOpen: (it: LearnItem) => void }) {
  return (
    <section aria-label="Recently added" className={cn(card, "p-4")}>
      <h2 className="mb-2 flex items-center gap-2 text-sm font-semibold"><Sparkles className="size-4 text-primary" />Recently added</h2>
      {!d.recent.length ? <p className="rounded-xl bg-bg-subtle p-4 text-[0.8125rem] text-fg-muted">{d.can_manage ? "What you add to Learn & Grow shows up here for the team." : "New videos and guides from your owner show up here."}</p> : (
        <ul className="-mx-1.5 space-y-0.5">
          {d.recent.map((it) => {
            const I = KIND_ICON[it.kind] ?? FileText;
            return (
              <li key={it.id}>
                <button type="button" onClick={() => onOpen(it)} className="flex w-full items-center gap-3 rounded-xl p-1.5 text-left hover:bg-surface-hover">
                  <span className={cn("flex size-9 shrink-0 items-center justify-center rounded-lg", it.done ? "bg-success-soft text-success" : "bg-bg-subtle text-fg-muted")}>{it.done ? <CheckCircle2 className="size-4" /> : <I className="size-4" />}</span>
                  <span className="min-w-0 flex-1"><span className="block truncate text-[0.8125rem] font-medium" translate="no">{it.title}</span><span className="block truncate text-xs text-fg-subtle">{SECTION_NAME[it.section]} · {ago(it.created_at)}</span></span>
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

function Team({ rows }: { rows: TeamRow[] }) {
  const [all, setAll] = React.useState(false);
  const shown = all ? rows : rows.slice(0, 8);
  const pct = (a: number, b: number) => (b ? Math.round((a / b) * 100) : 0);
  const cell = (a: number, b: number) => (
    <span className="flex items-center gap-2"><span className="h-1.5 w-full max-w-28 overflow-hidden rounded-full bg-border"><span className={cn("block h-full rounded-full", b && a === b ? "bg-success" : "bg-primary")} style={{ width: `${pct(a, b)}%` }} /></span><span className="shrink-0 text-xs tabular-nums text-fg-muted">{a}/{b}</span></span>
  );
  return (
    <section aria-label="Team progress" className={cn(card, "p-4")}>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-sm font-semibold"><Users className="size-4 text-primary" />Team progress</h2>
        <Badge tone="neutral">Only you see this</Badge>
      </div>
      <div className="hidden grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)_minmax(0,1fr)_7rem] gap-4 border-b border-border px-2 pb-2 text-xs font-medium text-fg-subtle md:grid">
        <span>Person</span><span>Training videos</span><span>Real Estate Learning</span><span>Last finished</span>
      </div>
      <ul className="divide-y divide-border">
        {shown.map((r) => (
          <li key={r.user_id} className="grid gap-2 px-2 py-2.5 md:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)_minmax(0,1fr)_7rem] md:items-center md:gap-4">
            <span className="min-w-0"><span className="block truncate text-sm font-medium" translate="no">{r.name}</span><span className="block truncate text-xs text-fg-subtle">{r.role}</span></span>
            <span className="grid grid-cols-[6.5rem_1fr] items-center gap-2 md:block"><span className="text-xs text-fg-subtle md:hidden">Training</span>{cell(r.training_done, r.training_total)}</span>
            <span className="grid grid-cols-[6.5rem_1fr] items-center gap-2 md:block"><span className="text-xs text-fg-subtle md:hidden">Learning</span>{cell(r.library_done, r.library_total)}</span>
            <span className="text-xs text-fg-muted">{r.last_at ? ago(r.last_at) : "Not started"}</span>
          </li>
        ))}
      </ul>
      {rows.length > 8 && <Button variant="ghost" size="sm" className="mt-2" onClick={() => setAll(!all)}>{all ? "Show less" : `Show all ${rows.length}`}</Button>}
    </section>
  );
}
