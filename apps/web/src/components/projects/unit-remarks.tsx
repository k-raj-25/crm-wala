"use client";
import { useInfiniteQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, Check, MessageSquareText, X } from "lucide-react";
import * as React from "react";
import { ApiError, Button, Field, Input, Skeleton, Textarea, cn, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { useAccess } from "@/lib/queries";
import type { Unit, UnitRemark } from "@/lib/realestate";

const SHOWN = 2, STEP = 3; // 2 newest at first, then 3 more on each Show more
const drafts = new Map<string, string>(); // unsaved text per flat, kept while the app is open so switching flats loses nothing
type Save = "idle" | "saving" | "saved" | "error";

/** "Tue, 25 Nov 2025 · 6:52 PM" in the workspace's time zone. The time itself is stamped by the server. */
export const remarkStamp = (iso: string, timeZone?: string) => {
  const d = new Date(iso);
  const day = d.toLocaleDateString("en-IN", { timeZone, weekday: "short", day: "numeric", month: "short", year: "numeric" });
  return `${day} · ${d.toLocaleTimeString("en-IN", { timeZone, hour: "numeric", minute: "2-digit" })}`;
};

/** The date part of a follow-up in the workspace's time zone, as the YYYY-MM-DD a date input wants. */
const dayOf = (iso: string | null, timeZone?: string) => (iso ? new Date(iso).toLocaleDateString("en-CA", { timeZone }) : "");

/** Conversation remarks and the next follow-up date for one flat. A remark is saved only when Save is pressed (or Ctrl/⌘+Enter);
    the date saves the moment it is picked. */
export function UnitRemarks({ u, canEdit, onChanged }: { u: Unit; canEdit: boolean; onChanged: () => void }) {
  const qc = useQueryClient(); const toast = useToast(); const { me } = useAccess();
  const tz = me?.workspace?.timezone;
  const [text, setText] = React.useState(() => drafts.get(u.id) ?? "");
  const [save, setSave] = React.useState<Save>("idle");
  const unitRef = React.useRef(u.id); unitRef.current = u.id;
  const key = ["unit-remarks", u.id];

  const list = useInfiniteQuery({
    queryKey: key, initialPageParam: 1,
    queryFn: async ({ pageParam }) => {
      const r = await api.page<UnitRemark>(`/api/v1/units/${u.id}/remarks`, { page: pageParam });
      const m = r.meta as { has_more?: boolean; total?: number };
      return { rows: r.data, more: !!m.has_more, total: m.total };
    },
    getNextPageParam: (last, all) => (last.more ? all.length + 1 : undefined),
  });
  const all = list.data?.pages.flatMap((p) => p.rows) ?? [];
  const total = list.data?.pages[0]?.total ?? all.length;
  const [shown, setShown] = React.useState(SHOWN);
  React.useEffect(() => setShown(SHOWN), [u.id]);
  const rows = all.slice(0, shown);
  const hidden = Math.max(0, total - rows.length);
  const more = async () => { const want = shown + STEP; setShown(want); if (all.length < want && list.hasNextPage) await list.fetchNextPage(); };

  // Another flat opened: show that flat's own unsaved text, if any.
  React.useEffect(() => { setText(drafts.get(u.id) ?? ""); setSave("idle"); }, [u.id]);

  const type = (v: string) => {
    setText(v); if (v) drafts.set(u.id, v); else drafts.delete(u.id);
    if (save === "saved" || save === "error") setSave("idle");
  };

  const submit = async () => {
    const unitId = u.id; const body = text.trim();
    if (!body || save === "saving") return;
    setSave("saving");
    try {
      await api.post(`/api/v1/units/${unitId}/remarks`, { body });
      if (drafts.get(unitId)?.trim() === body) drafts.delete(unitId);
      if (unitRef.current === unitId) { setText(""); setSave("saved"); } // another flat may be open by now
      qc.invalidateQueries({ queryKey: ["unit-remarks", unitId] }); qc.invalidateQueries({ queryKey: ["unit-history", unitId] });
    } catch (e) {
      if (unitRef.current === unitId) setSave("error"); // the text stays in the box
      toast.error(e instanceof ApiError ? e.message : "Couldn't save the remark. Please try again.");
    }
  };

  const setDate = async (v: string) => {
    try { await api.patch(`/api/v1/units/${u.id}`, { follow_up_at: v || null }); toast.success(v ? "Next follow-up saved" : "Next follow-up cleared"); onChanged(); qc.invalidateQueries({ queryKey: ["unit-history", u.id] }); qc.invalidateQueries({ queryKey: ["tasks"] }); }
    catch (e) { toast.error(e instanceof ApiError ? e.message : "Couldn't save the date. Please try again."); }
  };
  const day = dayOf(u.follow_up_at, tz);
  const today = dayOf(new Date().toISOString(), tz);

  return (
    <section aria-label="Remarks and follow-up" className="space-y-3">
      <h3 className="flex items-center gap-1.5 text-sm font-semibold"><MessageSquareText className="size-4 text-fg-muted" /> Conversation remarks</h3>
      {canEdit && (
        <div className="space-y-3 rounded-xl border border-border p-4">
          <Field label="What did the owner or tenant say?" hint="Press Save to keep it. Don't type full phone numbers.">
            <Textarea rows={3} value={text} maxLength={2000} onChange={(e) => type(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); submit(); } }}
              placeholder="e.g. Owner will think about 2.1 cr, call back after Diwali" />
          </Field>
          <div className="flex items-center gap-3">
            <Button size="sm" onClick={submit} loading={save === "saving"} disabled={!text.trim()}>Save</Button>
            <p aria-live="polite" className={cn("flex items-center gap-1 text-xs", save === "error" ? "text-danger" : "text-fg-subtle")}>
              {save === "saved" && <><Check className="size-3.5 text-success" /> Saved</>}{save === "error" && "Couldn't save. Your text is kept."}
            </p>
          </div>
          <Field label="Next follow-up date (optional)">
            <div className="flex items-center gap-2">
              <Input type="date" value={day} min={today} onChange={(e) => setDate(e.target.value)} className="max-w-[12rem]" aria-label="Next follow-up date" />
              {day && <Button variant="ghost" size="sm" onClick={() => setDate("")} aria-label="Clear follow-up date"><X /> Clear</Button>}
            </div>
          </Field>
          {day && <p className="flex items-center gap-1.5 text-xs text-fg-muted"><CalendarClock className="size-3.5" /> A reminder pops up that morning at 9 AM.</p>}
        </div>
      )}
      {!canEdit && day && <p className="flex items-center gap-1.5 text-sm text-fg-muted"><CalendarClock className="size-4" /> Next follow-up {new Date(u.follow_up_at!).toLocaleDateString("en-IN", { timeZone: tz, weekday: "short", day: "numeric", month: "short" })}</p>}
      {list.isLoading ? <Skeleton className="h-16 w-full" /> : rows.length === 0 ? <p className="text-sm text-fg-muted">No remarks yet.</p> : (
        <ul className="divide-y divide-border rounded-xl border border-border">
          {rows.map((r) => (
            <li key={r.id} className="px-3 py-2.5">
              <p className="whitespace-pre-line text-sm">{r.body}</p>
              <p className="mt-1 text-xs text-fg-subtle">{remarkStamp(r.created_at, tz)}{r.author_name ? ` · ${r.author_name}` : ""}</p>
            </li>
          ))}
        </ul>
      )}
      {(all.length > shown || list.hasNextPage) && <Button variant="ghost" size="sm" loading={list.isFetchingNextPage} onClick={more}>{hidden > 0 ? `Show more (${hidden} hidden)` : "Show more"}</Button>}
      {shown > SHOWN && <Button variant="ghost" size="sm" onClick={() => setShown(SHOWN)}>Show less</Button>}
    </section>
  );
}
