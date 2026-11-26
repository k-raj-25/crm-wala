"use client";
import { useInfiniteQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, Check, MessageSquareText, X } from "lucide-react";
import * as React from "react";
import { ApiError, Button, Field, Input, Skeleton, Textarea, cn, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { useAccess } from "@/lib/queries";
import type { Unit, UnitRemark } from "@/lib/realestate";

const MAX_TRIES = 3; // a failing save is tried 3 times in all, then it waits for the Retry button
const SHOWN = 2, STEP = 3; // 2 newest at first, then 3 more on each Show more
const IDLE_MS = 3000; // a pause this long (or leaving the box) saves what was typed
type Save = "idle" | "saving" | "saved" | "error";

/** "Tue, 25 Nov 2025 · 6:52 PM" in the workspace's time zone. The time itself is stamped by the server. */
export const remarkStamp = (iso: string, timeZone?: string) => {
  const d = new Date(iso);
  const day = d.toLocaleDateString("en-IN", { timeZone, weekday: "short", day: "numeric", month: "short", year: "numeric" });
  return `${day} · ${d.toLocaleTimeString("en-IN", { timeZone, hour: "numeric", minute: "2-digit" })}`;
};

/** The date part of a follow-up in the workspace's time zone, as the YYYY-MM-DD a date input wants. */
const dayOf = (iso: string | null, timeZone?: string) => (iso ? new Date(iso).toLocaleDateString("en-CA", { timeZone }) : "");

/** Conversation remarks and the next follow-up date for one flat. No Save button: a remark saves itself after a short pause, and the date saves the moment it is picked. */
export function UnitRemarks({ u, canEdit, onChanged }: { u: Unit; canEdit: boolean; onChanged: () => void }) {
  const qc = useQueryClient(); const toast = useToast(); const { me } = useAccess();
  const tz = me?.workspace?.timezone;
  const [text, setText] = React.useState("");
  const [save, setSave] = React.useState<Save>("idle");
  const fails = React.useRef(0); const textRef = React.useRef(""); const busy = React.useRef(false); const timer = React.useRef<ReturnType<typeof setTimeout> | null>(null);
  const unitRef = React.useRef(u.id); unitRef.current = u.id;
  const key = ["unit-remarks", u.id];

  const list = useInfiniteQuery({
    queryKey: key, initialPageParam: 1,
    queryFn: async ({ pageParam }) => { const r = await api.page<UnitRemark>(`/api/v1/units/${u.id}/remarks`, { page: pageParam }); return { rows: r.data, more: !!(r.meta as { has_more?: boolean }).has_more }; },
    getNextPageParam: (last, all) => (last.more ? all.length + 1 : undefined),
  });
  const all = list.data?.pages.flatMap((p) => p.rows) ?? [];
  const [shown, setShown] = React.useState(SHOWN);
  React.useEffect(() => setShown(SHOWN), [u.id]);
  const rows = all.slice(0, shown);
  const more = async () => { const want = shown + STEP; setShown(want); if (all.length < want && list.hasNextPage) await list.fetchNextPage(); };

  const flush = React.useCallback(async (unitId: string) => {
    if (timer.current) { clearTimeout(timer.current); timer.current = null; }
    const body = textRef.current.trim();
    if (!body || busy.current || fails.current >= MAX_TRIES) return;
    busy.current = true; setSave("saving");
    try {
      await api.post(`/api/v1/units/${unitId}/remarks`, { body });
      fails.current = 0;
      if (textRef.current.trim() === body) { textRef.current = ""; setText(""); } // typed more while saving: keep that for the next save
      else if (textRef.current.startsWith(body)) { textRef.current = textRef.current.slice(body.length).trimStart(); setText(textRef.current); }
      setSave("saved"); qc.invalidateQueries({ queryKey: ["unit-remarks", unitId] }); qc.invalidateQueries({ queryKey: ["unit-history", unitId] });
      busy.current = false;
      if (textRef.current.trim()) timer.current = setTimeout(() => flush(unitRef.current), IDLE_MS);
    } catch (e) {
      busy.current = false; setSave("error"); fails.current += 1; // the text stays in the box
      if (fails.current >= MAX_TRIES || (e instanceof ApiError && e.status && e.status < 500 && e.status !== 429)) { fails.current = MAX_TRIES; return; }
      timer.current = setTimeout(() => flush(unitRef.current), 5000);
    }
  }, [qc]);

  // Another flat opened: save what was typed for the previous one first.
  React.useEffect(() => { const id = u.id; return () => { if (textRef.current.trim()) flush(id); if (timer.current) clearTimeout(timer.current); textRef.current = ""; fails.current = 0; setText(""); setSave("idle"); }; }, [u.id, flush]);

  const type = (v: string) => {
    fails.current = 0; setText(v); textRef.current = v; if (save === "saved" || save === "error") setSave("idle");
    if (timer.current) clearTimeout(timer.current);
    if (v.trim()) timer.current = setTimeout(() => flush(u.id), IDLE_MS);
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
          <Field label="What did the owner or tenant say?" hint="Saves by itself when you pause or move away. Don't type full phone numbers.">
            <Textarea rows={3} value={text} maxLength={2000} onChange={(e) => type(e.target.value)} onBlur={() => flush(u.id)} placeholder="e.g. Owner will think about 2.1 cr, call back after Diwali" />
          </Field>
          <p aria-live="polite" className={cn("flex h-4 items-center gap-1 text-xs", save === "error" ? "text-danger" : "text-fg-subtle")}>
            {save === "saving" && "Saving…"}{save === "saved" && <><Check className="size-3.5 text-success" /> Saved</>}{save === "error" && <>Couldn't save. Your text is kept. <button type="button" className="font-medium underline" onClick={() => { fails.current = 0; flush(u.id); }}>Try again</button></>}
          </p>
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
      {(all.length > shown || list.hasNextPage) && <Button variant="ghost" size="sm" loading={list.isFetchingNextPage} onClick={more}>Show more</Button>}
      {shown > SHOWN && <Button variant="ghost" size="sm" onClick={() => setShown(SHOWN)}>Show less</Button>}
    </section>
  );
}
