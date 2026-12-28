"use client";
import { Suspense } from "react";
import { PipelineBoard } from "@/components/pipeline/board";
import { LeadPipeline } from "@/components/pipeline/lead-pipeline";
import { useAccess } from "@/lib/queries";

export default function Page() {
  const { me, can } = useAccess();
  return <Suspense>{!me ? null : can("leads.read") ? <LeadPipeline /> : <PipelineBoard />}</Suspense>;
}
