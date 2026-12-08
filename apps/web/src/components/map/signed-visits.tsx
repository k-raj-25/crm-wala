"use client";
import { useQuery } from "@tanstack/react-query";
import { FileText, Heart, MapPin, PenLine, Star } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { Badge, Button, Card, Drawer, EmptyState, ErrorState, Skeleton, cn, formatDate, timeAgo } from "@crm/ui";
import { api } from "@/lib/api";
import { ShareVisitReport } from "./visit-report";

export type Signoff = {
  id: string; lead_id: string | null; lead_name: string | null; meeting_id: string | null; advisor: string | null; client_name: string; client_phone: string | null;
  societies: { project_id: string; name: string; ratings: Partial<Record<Aspect, number>>; score: number | null }[];
  preferred_project_id: string | null; preferred_name: string | null; satisfaction: number | null; requests: string[]; notes: string | null; signed_at: string; signature?: string;
};
export type Aspect = "location" | "space" | "lifestyle" | "value";
export const ASPECTS: { key: Aspect; label: string; hint: string }[] = [
  { key: "location", label: "Location", hint: "Roads, office, schools, hospitals" },
  { key: "space", label: "Space & layout", hint: "Rooms, light, air, balconies" },
  { key: "lifestyle", label: "Lifestyle & amenities", hint: "Clubhouse, greens, security, neighbours" },
  { key: "value", label: "Value for money", hint: "Price against what you saw" },
];
export const FEEL = ["Not good", "Okay", "Good", "Very good", "Excellent"];

export function Stars({ value, size = "sm" }: { value: number | null | undefined; size?: "sm" | "md" }) {
  const n = Math.round(value ?? 0);
  return (
    <span className="inline-flex items-center gap-0.5" aria-label={value ? `${value} out of 5` : "Not rated"}>
      {[1, 2, 3, 4, 5].map((i) => <Star key={i} className={cn(size === "sm" ? "size-3.5" : "size-4", i <= n ? "fill-warning text-warning" : "text-border-strong")} />)}
    </span>
  );
}

/** Map › Signed visits: every sheet a client signed in Client mode, newest first. */
export function SignedVisits({ leadId }: { leadId?: string }) {
  const q = useQuery({ queryKey: ["signoffs", leadId ?? "all"], queryFn: () => api.get<Signoff[]>("/api/v1/site-visits/signoffs", leadId ? { lead_id: leadId } : undefined) });
  const [open, setOpen] = React.useState<string | null>(null);
  const [share, setShare] = React.useState<Signoff | null>(null);
  if (q.isError) return <ErrorState kind="unavailable" onRetry={() => q.refetch()} />;
  if (q.isLoading) return <div className="space-y-3">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-24" />)}</div>;
  const rows = q.data ?? [];
  if (!rows.length) {
    return (
      <Card>
        <EmptyState icon={<PenLine />} title="No signed visits yet" description="On the Map, add the societies you'll show to the visit, tap Start client mode and hand the phone to the client. What they rate and sign shows up here and on the lead."
          action={<Button asChild><Link href="/app/map"><MapPin /> Plan a visit</Link></Button>} />
      </Card>
    );
  }
  return (
    <>
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        {rows.map((r) => (
          <Card key={r.id} hover className="cursor-pointer p-4" onClick={() => setOpen(r.id)} role="button" tabIndex={0} onKeyDown={(e) => { if (e.key === "Enter") setOpen(r.id); }}>
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="truncate font-semibold tracking-tight">{r.client_name}</p>
                <p className="truncate text-xs text-fg-muted">{formatDate(r.signed_at)} · {r.advisor ? `shown by ${r.advisor}` : "Client mode"}</p>
              </div>
              {r.satisfaction ? <Stars value={r.satisfaction} /> : null}
            </div>
            {r.preferred_name && <p className="mt-3 flex items-center gap-1.5 text-sm"><Heart className="size-4 fill-danger text-danger" /> Liked <b className="font-semibold">{r.preferred_name}</b> most</p>}
            <ul className="mt-2 space-y-1">
              {r.societies.map((s) => (
                <li key={s.project_id} className="flex items-center justify-between gap-2 text-xs">
                  <span className={cn("truncate", s.project_id === r.preferred_project_id ? "font-medium text-fg" : "text-fg-muted")}>{s.name}</span>
                  <span className="shrink-0 tabular-nums text-fg-muted">{s.score ? `${s.score.toFixed(1)} / 5` : "—"}</span>
                </li>
              ))}
            </ul>
            {r.requests.length > 0 && <div className="mt-3 flex flex-wrap gap-1">{r.requests.map((x) => <Badge key={x}>{x}</Badge>)}</div>}
            <div className="mt-3 border-t border-border pt-3">
              <Button variant="secondary" size="sm" onClick={(e) => { e.stopPropagation(); setShare(r); }} onKeyDown={(e) => e.stopPropagation()}><FileText /> Share report</Button>
            </div>
          </Card>
        ))}
      </div>
      <SignoffDrawer id={open} onClose={() => setOpen(null)} />
      {share && <ShareVisitReport signoff={share} open={!!share} onOpenChange={(o) => { if (!o) setShare(null); }} />}
    </>
  );
}

export function SignoffDrawer({ id, onClose }: { id: string | null; onClose: () => void }) {
  const q = useQuery({ queryKey: ["signoff", id], enabled: !!id, queryFn: () => api.get<Signoff>(`/api/v1/site-visits/signoffs/${id}`) });
  const r = q.data;
  const [share, setShare] = React.useState(false);
  return (
    <Drawer open={!!id} onOpenChange={(o) => { if (!o) onClose(); }} title={r ? `${r.client_name}'s site visit` : "Signed visit"} description={r ? `Signed ${timeAgo(r.signed_at)}${r.advisor ? ` · shown by ${r.advisor}` : ""}` : undefined}>
      {!r ? <div className="space-y-3">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-20" />)}</div> : (
        <div className="space-y-5">
          <div className="flex flex-wrap gap-2">
            <Button size="sm" onClick={() => setShare(true)}><FileText /> Share report</Button>
            {r.lead_id && <Button variant="secondary" size="sm" asChild><Link href={`/app/leads/${r.lead_id}`}>Open lead{r.lead_name ? `: ${r.lead_name}` : ""}</Link></Button>}
          </div>
          <ShareVisitReport signoff={r} open={share} onOpenChange={setShare} />
          <section className="space-y-3">
            {r.societies.map((s) => (
              <div key={s.project_id} className={cn("rounded-xl border p-3", s.project_id === r.preferred_project_id ? "border-primary/50 bg-primary-soft/40" : "border-border")}>
                <div className="mb-2 flex items-center justify-between gap-2">
                  <Link href={`/app/projects/${s.project_id}`} className="truncate font-medium hover:text-primary">{s.name}</Link>
                  {s.project_id === r.preferred_project_id && <Badge tone="primary"><Heart className="size-3 fill-current" /> Favourite</Badge>}
                </div>
                <dl className="space-y-1">
                  {ASPECTS.map((a) => (
                    <div key={a.key} className="flex items-center justify-between gap-2 text-sm"><dt className="text-fg-muted">{a.label}</dt><dd><Stars value={s.ratings[a.key]} /></dd></div>
                  ))}
                </dl>
              </div>
            ))}
          </section>
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-sm">
            <dt className="text-fg-muted">Visit</dt><dd>{r.satisfaction ? <span className="inline-flex items-center gap-2"><Stars value={r.satisfaction} /> {FEEL[r.satisfaction - 1]}</span> : "—"}</dd>
            <dt className="text-fg-muted">Phone</dt><dd className="tabular-nums">{r.client_phone || "—"}</dd>
            <dt className="text-fg-muted">Asked for</dt><dd>{r.requests.length ? r.requests.join(", ") : "—"}</dd>
            {r.notes && <><dt className="text-fg-muted">Note</dt><dd className="whitespace-pre-wrap">{r.notes}</dd></>}
          </dl>
          {r.signature && (
            <figure>
              <figcaption className="mb-1.5 text-xs font-medium text-fg-muted">Signature</figcaption>
              <div className="rounded-xl border border-border bg-white p-2"><img src={r.signature} alt={`${r.client_name}'s signature`} className="mx-auto max-h-40" /></div>
            </figure>
          )}
        </div>
      )}
    </Drawer>
  );
}
