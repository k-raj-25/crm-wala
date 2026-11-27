"use client";
import { ArrowRight, MonitorPlay } from "lucide-react";
import Link from "next/link";
import { Button } from "@crm/ui";
import { LearnSectionPage } from "@/components/learn/learn";

/** JJ's training videos (added by the owner), with the CRM's own tutorials one tap away. */
export default function Page() {
  return (
    <LearnSectionPage section="training" intro={
      <div className="mb-6 flex flex-wrap items-center gap-3 rounded-2xl border border-border bg-surface p-4">
        <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-primary-soft text-primary"><MonitorPlay className="size-5" /></span>
        <span className="min-w-0 flex-1"><span className="block text-sm font-semibold">Learning the CRM itself?</span><span className="block text-[0.8125rem] text-fg-muted">Short tutorials, the guided tour and the practice workspace.</span></span>
        <Button variant="secondary" size="sm" asChild><Link href="/app/training">CRM tutorials <ArrowRight /></Link></Button>
      </div>
    } />
  );
}
