"use client";
import { Suspense } from "react";
import { CaptureButton } from "@/components/ai/capture-dialog";
import { EntityList } from "@/components/list/entity-list";
import { LeadWindow } from "@/components/records/lead-window";
import { LEADS } from "@/lib/entities";

export default function Page() { return <Suspense><LeadWindow><EntityList cfg={LEADS} heading="All Leads" actions={<CaptureButton />} /></LeadWindow></Suspense>; }
