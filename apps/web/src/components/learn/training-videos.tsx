"use client";
import { ArrowRight, CheckCircle2, MonitorPlay, Play } from "lucide-react";
import Link from "next/link";
import { Button, Progress } from "@crm/ui";
import { minutesText, type LearnItem, type useLearnItems } from "@/lib/learn";
import { LearnSectionPage, VideoThumb } from "./learn";

/** /app/learn/training: JJ's training videos only (links or uploads), shown like a playlist, with the next one to watch on top. */
export function TrainingVideosPage() {
  return <LearnSectionPage section="training" intro={(q, open) => <Hero q={q} open={open} />} />;
}

function Hero({ q, open }: { q: ReturnType<typeof useLearnItems>; open: (it: LearnItem) => void }) {
  const items = q.data?.items ?? [];
  const done = items.filter((i) => i.done).length;
  const left = items.filter((i) => !i.done).reduce((m, i) => m + (i.minutes ?? 0), 0);
  const next = items.find((i) => !i.done);
  return (
    <div className="mb-6 space-y-3">
      {items.length > 0 && (
        <div className="grid gap-4 overflow-hidden rounded-2xl border border-border bg-surface p-3 sm:p-4 md:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)] md:items-center">
          {next ? (
            <>
              <button type="button" onClick={() => open(next)} className="group block overflow-hidden rounded-xl text-left" aria-label={`Play ${next.title}`}>
                <VideoThumb it={next} big />
              </button>
              <div className="min-w-0 px-1 pb-1 md:px-2">
                <p className="text-xs font-semibold uppercase tracking-wider text-primary">{done ? "Continue watching" : "Start here"}</p>
                <h2 className="mt-1 text-lg font-semibold leading-snug sm:text-xl" translate="no">{next.title}</h2>
                <p className="mt-1 text-[0.8125rem] text-fg-subtle">{[next.category, next.minutes ? `${next.minutes} min` : null].filter(Boolean).join(" · ")}</p>
                {next.description && <p className="mt-2 line-clamp-3 text-sm text-fg-muted" translate="no">{next.description}</p>}
                <Button className="mt-4" onClick={() => open(next)}><Play className="fill-current" /> {done ? "Continue" : "Play first video"}</Button>
                <Progress value={(done / items.length) * 100} className="mt-5 h-1.5" />
                <p className="mt-1.5 text-xs text-fg-subtle">{done} of {items.length} videos watched{left ? ` · ${minutesText(left)} left` : ""}</p>
              </div>
            </>
          ) : (
            <div className="flex items-center gap-3 p-2 md:col-span-2">
              <CheckCircle2 className="size-8 shrink-0 text-success" />
              <div><p className="font-semibold">You've watched every training video</p><p className="text-[0.8125rem] text-fg-muted">New videos from your owner show up here. Re-watch any of them below.</p></div>
            </div>
          )}
        </div>
      )}
      <div className="flex flex-wrap items-center gap-3 rounded-2xl border border-dashed border-border px-4 py-3">
        <MonitorPlay className="size-5 shrink-0 text-primary" />
        <span className="min-w-0 flex-1 text-[0.8125rem] text-fg-muted">Learning the CRM itself? Short tutorials, the guided tour and the practice workspace are in CRM tutorials.</span>
        <Button variant="secondary" size="sm" asChild><Link href="/app/training">CRM tutorials <ArrowRight /></Link></Button>
      </div>
    </div>
  );
}
