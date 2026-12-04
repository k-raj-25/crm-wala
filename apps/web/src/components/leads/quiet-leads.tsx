"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Hourglass } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { Button, Checkbox, Dialog, DialogContent, DialogFooter, NativeSelect, Skeleton, Switch, cn, timeAgo, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { useAccess } from "@/lib/queries";
import { Divided, FieldRow, SettingsSection } from "../settings/ui";

type Settings = { enabled: boolean; days: number; weekday: number };
type QuietLead = { id: string; name: string; status: string; source: string | null; created_at: string; last_touch_at: string | null };
type Due = { show: boolean; days: number; today: string; items: QuietLead[] };

/* ---------- the weekly pop-up: "these leads of yours have gone quiet" ---------- */

/** On the check day the owner picked, each rep gets their quiet leads once, ticks the dead ones and marks them in one go. */
export function QuietLeadsPopup() {
  const { me, restricted, can } = useAccess(); const qc = useQueryClient(); const toast = useToast();
  const q = useQuery({ queryKey: ["quiet-leads-due"], enabled: !!me?.workspace && !restricted && can("leads.read"), staleTime: 30 * 60_000, refetchOnWindowFocus: false,
    queryFn: () => api.get<Due>("/api/v1/quiet-leads/due") });
  const d = q.data;
  const [open, setOpen] = React.useState(false);
  const [picked, setPicked] = React.useState<Set<string>>(new Set());
  const [busy, setBusy] = React.useState(false);
  React.useEffect(() => { if (d?.show) { setOpen(true); setPicked(new Set()); } }, [d]);
  if (!d?.show) return null;
  const items = d.items; const all = picked.size === items.length;
  const close = async () => {
    setOpen(false);
    try { await api.post("/api/v1/quiet-leads/seen", {}); } catch { /* it simply shows again later today */ }
    qc.setQueryData<Due>(["quiet-leads-due"], (p) => p && { ...p, show: false, items: [] });
  };
  const markDead = async () => {
    setBusy(true);
    try {
      const r = await api.post<{ affected: number }>("/api/v1/quiet-leads/mark-dead", { ids: [...picked] });
      toast.success(`Marked ${r.affected} lead${r.affected === 1 ? "" : "s"} as dead`);
      qc.invalidateQueries({ queryKey: ["leads"] });
      setOpen(false);
      qc.setQueryData<Due>(["quiet-leads-due"], (p) => p && { ...p, show: false, items: [] });
    } catch (e) { toast.error("Couldn't mark them", (e as Error).message); }
    finally { setBusy(false); }
  };
  const toggle = (id: string, on: boolean) => setPicked((p) => { const n = new Set(p); if (on) n.add(id); else n.delete(id); return n; });
  return (
    <Dialog open={open} onOpenChange={(o) => { if (!o) close(); }}>
      <DialogContent size="md" title="Leads that have gone quiet"
        description={`No answered call, site visit or interest in the notes for ${d.days}+ days. Tick the ones that are dead and mark them in one go.`}>
        <label className="flex items-center gap-2.5 border-b border-border pb-2 text-[0.8125rem] font-medium">
          <Checkbox checked={all ? true : picked.size ? "indeterminate" : false} onCheckedChange={(on) => setPicked(on ? new Set(items.map((i) => i.id)) : new Set())} aria-label="Select all" />
          Select all ({items.length})
        </label>
        <ul className="divide-y divide-border">{items.map((i) => (
          <li key={i.id} className="flex items-center gap-2.5 py-2 text-[0.8125rem]">
            <Checkbox checked={picked.has(i.id)} onCheckedChange={(on) => toggle(i.id, on)} aria-label={`Select ${i.name}`} />
            <Link href={`/app/leads/${i.id}`} onClick={() => setOpen(false)} className="min-w-0 flex-1 truncate font-medium hover:text-primary hover:underline">{i.name}</Link>
            {i.source && <span className="hidden shrink-0 text-xs text-fg-muted sm:inline">{i.source}</span>}
            <span className="shrink-0 text-xs text-fg-subtle">{i.last_touch_at ? `quiet since ${timeAgo(i.last_touch_at)}` : `added ${timeAgo(i.created_at)}`}</span>
          </li>))}</ul>
        <DialogFooter>
          <Button variant="secondary" onClick={close}>Not now</Button>
          <Button variant="danger" onClick={markDead} loading={busy} disabled={!picked.size}>Mark {picked.size || ""} as dead lead{picked.size === 1 ? "" : "s"}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/* ---------- Settings → Quiet leads ---------- */

type View = { settings: Settings; min_days: number; max_days: number; weekdays: string[]; can_edit: boolean };
const KEY = ["quiet-leads-settings"];

export function QuietLeadsSettings() {
  const qc = useQueryClient(); const toast = useToast();
  const q = useQuery({ queryKey: KEY, queryFn: () => api.get<View>("/api/v1/quiet-leads/settings") });
  const v = q.data; const s = v?.settings; const off = !v?.can_edit;
  const save = async (ch: Partial<Settings>) => {
    const prev = qc.getQueryData<View>(KEY);
    if (prev) qc.setQueryData<View>(KEY, { ...prev, settings: { ...prev.settings, ...ch } });
    try { qc.setQueryData(KEY, await api.put<View>("/api/v1/quiet-leads/settings", ch)); qc.invalidateQueries({ queryKey: ["quiet-leads-due"] }); }
    catch (e) { if (prev) qc.setQueryData(KEY, prev); toast.error("Couldn't save", (e as Error).message); }
  };
  return (
    <SettingsSection title="Quiet leads" description="Once a week, each sales rep gets a pop-up with their leads that have gone quiet, and can mark the dead ones in one go. These settings apply to the whole team."
      actions={s && <Switch checked={s.enabled} disabled={off} onCheckedChange={(x) => save({ enabled: x })} aria-label="Quiet-lead check on" />}>
      {!s || !v ? <Skeleton className="h-40" /> : <>
        {off && <p className="mb-2 rounded-xl bg-bg-subtle px-3 py-2 text-[0.8125rem] text-fg-muted">Only the owner or an admin can change these.</p>}
        <Divided>
          <FieldRow label="Quiet for" hint="How long a lead goes without an answered call, a site visit or a note saying the client is interested.">
            <NativeSelect value={String(s.days)} disabled={off || !s.enabled} onChange={(e) => save({ days: Number(e.target.value) })} aria-label="Quiet for">
              {Array.from({ length: v.max_days - v.min_days + 1 }, (_, i) => v.min_days + i).map((n) => <option key={n} value={n}>{n} days</option>)}</NativeSelect>
          </FieldRow>
          <FieldRow label="Ask on" hint="The pop-up shows on this day of the week, the first time each rep opens the CRM.">
            <NativeSelect value={String(s.weekday)} disabled={off || !s.enabled} onChange={(e) => save({ weekday: Number(e.target.value) })} aria-label="Ask on">
              {v.weekdays.map((w, i) => <option key={w} value={i}>{w}</option>)}</NativeSelect>
          </FieldRow>
        </Divided>
        <p className={cn("mt-3 flex gap-2 text-xs text-fg-subtle")}><Hourglass className="size-3.5 shrink-0" /> Each rep sees only leads assigned to them. New enquiries nobody has contacted or called yet are never listed. Leads marked dead move to “Lost” with the reason “Dead lead”.</p>
      </>}
    </SettingsSection>
  );
}
