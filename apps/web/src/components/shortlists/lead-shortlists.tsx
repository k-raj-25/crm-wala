"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarCheck, Copy, Eye, EyeOff, Heart, HelpCircle, ListChecks, Plus, Power, ThumbsDown } from "lucide-react";
import * as React from "react";
import { Badge, Button, EmptyState, SkeletonRows, cn, timeAgo, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { useAccess } from "@/lib/queries";
import { FoldCard } from "../records/record-bits";
import { SendShortlistDialog } from "./send-shortlist";

type Item = { id: string; kind: string; label: string; note: string | null; reaction: "like" | "maybe" | "no" | null; reaction_label: string | null; reason: string | null; comment: string | null; viewed: boolean };
export type ShortlistRow = {
  id: string; url: string; state: "live" | "off" | "expired"; created_at: string; created_by_name: string | null; expires_at: string | null;
  first_opened_at: string | null; last_opened_at: string | null; open_count: number; answered_at: string | null; visit_requested_at: string | null;
  counts: { like: number; maybe: number; no: number; viewed: number }; items: Item[];
};

const MARK = {
  like: { icon: Heart, cls: "text-success", tone: "success" as const },
  maybe: { icon: HelpCircle, cls: "text-warning", tone: "warning" as const },
  no: { icon: ThumbsDown, cls: "text-danger", tone: "danger" as const },
};

/** The lead's (or client's) Shortlists card: send one, and see which flats they opened, liked or turned down. */
export function ShortlistsCard({ leadId, contactId, name, email, openSignal }: { leadId?: string; contactId?: string; name: string; email?: string | null; openSignal?: number }) {
  const { can } = useAccess(); const toast = useToast(); const qc = useQueryClient();
  const [open, setOpen] = React.useState(false);
  React.useEffect(() => { if (openSignal) setOpen(true); }, [openSignal]);
  const rel = leadId ? { lead_id: leadId } : { contact_id: contactId };
  const q = useQuery({ queryKey: ["shortlists", rel], enabled: can("units.read"), queryFn: () => api.get<ShortlistRow[]>("/api/v1/shortlists", rel) });
  if (!can("units.read")) return null;
  const rows = q.data ?? [];
  const latest = rows[0];
  const peek = q.isLoading ? "Loading…" : !latest ? "None sent yet"
    : latest.answered_at ? <span className="font-medium text-success">{`Answered: ${latest.counts.like} liked, ${latest.counts.no} no`}</span>
    : latest.first_opened_at ? <span className="font-medium text-primary">{`Opened ${timeAgo(latest.last_opened_at!)}`}</span>
    : `Sent ${timeAgo(latest.created_at)}, not opened yet`;
  const toggle = async (r: ShortlistRow) => {
    await api.post(`/api/v1/shortlists/${r.id}/off`, r.state === "live" ? {} : { on: true });
    toast.success(r.state === "live" ? "Link turned off" : "Link is on again for 30 days");
    qc.invalidateQueries({ queryKey: ["shortlists"] });
  };

  return (
    <>
    <FoldCard fold="lead-shortlists" card="shortlists" icon={<ListChecks />} title="Shortlists" count={rows.length} peek={peek}
      actions={<Button size="xs" variant="secondary" onClick={() => setOpen(true)} data-action="send-shortlist"><Plus /> Send shortlist</Button>}>
      {q.isLoading ? <SkeletonRows rows={2} /> : !rows.length ? (
        <EmptyState compact icon={<ListChecks />} title="No shortlist sent yet" description="Pick flats for them and send one link. They tap Like or Not for me on each." />
      ) : (
        <ul className="space-y-4">
          {rows.slice(0, 3).map((r) => (
            <li key={r.id} className="space-y-2" data-shortlist={r.state}>
              <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-fg-muted">
                <span className="font-medium text-fg">{`${r.items.length} ${r.items.length === 1 ? "flat" : "flats"}`}</span>
                <span>{`sent ${timeAgo(r.created_at)}${r.created_by_name ? ` by ${r.created_by_name}` : ""}`}</span>
                {r.state !== "live" && <Badge tone="neutral">{r.state === "off" ? "Turned off" : "Expired"}</Badge>}
                {r.first_opened_at ? <Badge tone="primary"><Eye className="size-3" />{r.open_count > 1 ? `Opened ${r.open_count}×` : "Opened"}</Badge> : <Badge tone="outline"><EyeOff className="size-3" />Not opened</Badge>}
                {r.visit_requested_at && <Badge tone="success"><CalendarCheck className="size-3" />Wants a visit</Badge>}
              </div>
              <ul className="space-y-1">
                {r.items.map((i) => {
                  const m = i.reaction ? MARK[i.reaction] : null; const Icon = m?.icon;
                  return (
                    <li key={i.id} className="flex items-start gap-2 text-sm">
                      <span className={cn("mt-0.5 grid size-4 shrink-0 place-items-center", m?.cls ?? "text-fg-subtle")}>{Icon ? <Icon className="size-4" /> : i.viewed ? <Eye className="size-3.5" /> : <span className="size-1.5 rounded-full bg-current" />}</span>
                      <span className="min-w-0 flex-1">
                        <span className={cn("block truncate", i.reaction === "no" && "text-fg-muted line-through decoration-fg-subtle/60")} title={i.label}>{i.label}</span>
                        {(i.reason || i.comment) && <span className="block text-xs text-fg-muted">{[i.reason, i.comment && `“${i.comment}”`].filter(Boolean).join(" · ")}</span>}
                      </span>
                      <span className="shrink-0 text-xs text-fg-subtle">{i.reaction_label ?? (i.viewed ? "Seen" : "")}</span>
                    </li>
                  );
                })}
              </ul>
              <div className="flex gap-1.5">
                <Button size="xs" variant="ghost" onClick={() => { navigator.clipboard?.writeText(r.url); toast.success("Link copied"); }}><Copy /> Copy link</Button>
                <Button size="xs" variant="ghost" onClick={() => void toggle(r)}><Power /> {r.state === "live" ? "Turn off" : "Turn on"}</Button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </FoldCard>
    {/* outside the card: a folded card doesn't render its body */}
    <SendShortlistDialog open={open} onOpenChange={setOpen} leadId={leadId} contactId={contactId} name={name} email={email} />
    </>
  );
}
