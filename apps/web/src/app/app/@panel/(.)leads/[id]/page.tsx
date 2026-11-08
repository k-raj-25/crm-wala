"use client";
import { LeadPanel } from "@/components/records/lead-panel";

/** A lead opened from the list or anywhere else in the app: slides in over the page you were on. A direct link or refresh
    shows the full page instead (app/leads/[id]). */
export default function Page() { return <LeadPanel />; }
