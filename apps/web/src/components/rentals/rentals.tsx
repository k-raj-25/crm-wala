"use client";
import { AiMarkBadge } from "@/components/ai/ai-mark";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BellRing, CalendarClock, FileClock, MoreHorizontal, Pencil, Plus, RefreshCcw, Settings2, Trash2, Undo2, XCircle } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import * as React from "react";
import {
  Avatar, Badge, Button, Card, ConfirmDialog, Dialog, DialogContent, DialogFooter, DropdownContent, DropdownItem, DropdownMenu, DropdownSeparator, DropdownTrigger,
  EmptyState, ErrorState, Field, Input, NativeSelect, Segmented, Skeleton, Switch, Textarea, cn, formatMoney, useDebounce, useToast,
} from "@crm/ui";
import { AsyncSelect, MemberSelect } from "@/components/forms/fields";
import { PageContainer, PageHeader } from "@/components/shell/page";
import { api } from "@/lib/api";
import { useAccess } from "@/lib/queries";
import { Divided, FieldRow, SettingsSection } from "../settings/ui";

type Ref = { id: string; name: string | null } | null;
export type Rental = {
  id: string; unit_id: string | null; project_id: string | null; property_label: string | null; tenant_name: string; tenant_contact: Ref; tenant_lead: Ref;
  landlord_name: string | null; landlord_contact: Ref; monthly_rent: number | null; deposit: number | null; start_date: string | null; end_date: string;
  days_left: number; owner_id: string | null; owner_name: string | null; renewal_status: "pending" | "renewed" | "not_renewing"; renewal_note: string | null;
  decided_at: string | null; decided_by_name: string | null; renewed_from_id: string | null; renewed_to_id: string | null; escalated: boolean;
  reminders_sent: string[]; notes: string | null;
};
type View = "expiring" | "all" | "renewed" | "not_renewing";
type ListResp = { items: Rental[]; counts: Record<View | "overdue", number>; window_days: number; team: { id: string; name: string }[]; can_edit_settings: boolean };
type Settings = { enabled: boolean; days: number[]; on_expiry: boolean; overdue: boolean; create_task: boolean; tell_manager: boolean; escalate_days: number };

/** "2030-01-31" as a local date, so it never slips a day in time zones behind UTC. */
const day = (s: string) => new Date(`${s}T00:00:00`);
const dateLabel = (s: string | null) => s ? day(s).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : "—";
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const addMonths = (s: string, n: number) => { const d = day(s); d.setMonth(d.getMonth() + n); return iso(d); };
const addDays = (s: string, n: number) => { const d = day(s); d.setDate(d.getDate() + n); return iso(d); };

export function leftLabel(n: number) {
  if (n > 1) return `${n} days left`;
  if (n === 1) return "Ends tomorrow";
  if (n === 0) return "Ends today";
  return n === -1 ? "Ended yesterday" : `Ended ${-n} days ago`;
}

/** The days-left chip: red once it's a week out or past, amber within a month, quiet beyond. */
export function EndsChip({ r }: { r: Pick<Rental, "days_left" | "renewal_status"> }) {
  if (r.renewal_status === "renewed") return <Badge tone="success">Renewed</Badge>;
  if (r.renewal_status === "not_renewing") return <Badge tone="neutral">Not renewing</Badge>;
  const tone = r.days_left <= 7 ? "danger" : r.days_left <= 30 ? "warning" : "outline";
  return <Badge tone={tone} className="tabular">{leftLabel(r.days_left)}</Badge>;
}

/* ---------- add / edit ---------- */

type Form = { unit_id: string | null; unit_label: string | null; property_label: string; tenant_name: string; tenant_contact_id: string | null; landlord_name: string;
  landlord_contact_id: string | null; monthly_rent: string; deposit: string; start_date: string; end_date: string; owner_id: string | null; notes: string };

const blank = (prefill?: Partial<Form>): Form => {
  const start = iso(new Date());
  return { unit_id: null, unit_label: null, property_label: "", tenant_name: "", tenant_contact_id: null, landlord_name: "", landlord_contact_id: null, monthly_rent: "", deposit: "",
    start_date: start, end_date: addDays(addMonths(start, 11), -1), owner_id: null, notes: "", ...prefill };
};
const fromRental = (r: Rental): Form => ({
  unit_id: r.unit_id, unit_label: r.property_label, property_label: r.unit_id ? "" : r.property_label ?? "", tenant_name: r.tenant_name, tenant_contact_id: r.tenant_contact?.id ?? null,
  landlord_name: r.landlord_name ?? "", landlord_contact_id: r.landlord_contact?.id ?? null, monthly_rent: r.monthly_rent?.toString() ?? "", deposit: r.deposit?.toString() ?? "",
  start_date: r.start_date ?? "", end_date: r.end_date, owner_id: r.owner_id, notes: r.notes ?? "",
});

export function RentalDialog({ open, onOpenChange, rental, prefill, onSaved }: {
  open: boolean; onOpenChange: (o: boolean) => void; rental?: Rental | null; prefill?: Partial<Form>; onSaved?: (r: Rental) => void;
}) {
  const toast = useToast(); const qc = useQueryClient(); const { me } = useAccess();
  const mine = React.useMemo(() => ({ owner_id: me?.user.id ?? null, ...prefill }), [me, prefill]);
  const [f, setF] = React.useState<Form>(() => rental ? fromRental(rental) : blank(mine));
  const [busy, setBusy] = React.useState(false);
  const [errors, setErrors] = React.useState<Record<string, string>>({});
  React.useEffect(() => { if (open) { setF(rental ? fromRental(rental) : blank(mine)); setErrors({}); } }, [open, rental, mine]);
  const set = (ch: Partial<Form>) => setF((x) => ({ ...x, ...ch }));
  const num = (s: string) => s.trim() === "" ? null : Number(s.replace(/[,\s₹]/g, ""));
  const save = async () => {
    setBusy(true); setErrors({});
    const body = {
      unit_id: f.unit_id, property_label: f.unit_id ? undefined : f.property_label || null, tenant_name: f.tenant_name || null, tenant_contact_id: f.tenant_contact_id,
      landlord_name: f.landlord_name || null, landlord_contact_id: f.landlord_contact_id, monthly_rent: num(f.monthly_rent), deposit: num(f.deposit),
      start_date: f.start_date || null, end_date: f.end_date || null, owner_id: f.owner_id ?? undefined, notes: f.notes || null,
    };
    try {
      const r = rental ? await api.patch<Rental>(`/api/v1/rentals/${rental.id}`, body) : await api.post<Rental>("/api/v1/rentals", body);
      toast.success(rental ? "Agreement saved" : "Agreement added", rental ? undefined : `You'll be reminded before it ends on ${dateLabel(r.end_date)}.`);
      qc.invalidateQueries({ queryKey: ["rentals"] });
      onSaved?.(r); onOpenChange(false);
    } catch (e) {
      const d = (e as { details?: Record<string, string> }).details; if (d) setErrors(d);
      toast.error("Couldn't save", (e as Error).message);
    } finally { setBusy(false); }
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title={rental ? "Edit rent agreement" : "Add rent agreement"} description="Who rents what, and when it ends. Reminders start on their own before the end date.">
        <div className="space-y-4">
          <Field label="Flat" hint={f.unit_id ? undefined : "Pick a flat from your projects, or type the address below."}>
            <AsyncSelect value={f.unit_id} initialLabel={f.unit_label} endpoint="/api/v1/units" labelKey="label" placeholder="Search flats…"
              onChange={(id, item) => set({ unit_id: id, unit_label: item ? String(item.label ?? "") : null, monthly_rent: f.monthly_rent || (item?.monthly_rent != null ? String(item.monthly_rent) : "") })} />
          </Field>
          {!f.unit_id && <Field label="Or the address"><Input value={f.property_label} maxLength={200} placeholder="e.g. B-402, Palm Residency, Sector 54" onChange={(e) => set({ property_label: e.target.value })} /></Field>}
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Tenant" required error={errors.tenant_name}><Input value={f.tenant_name} maxLength={160} placeholder="Name" onChange={(e) => set({ tenant_name: e.target.value })} invalid={!!errors.tenant_name} /></Field>
            <Field label="Tenant's client record" hint="Optional"><AsyncSelect value={f.tenant_contact_id} endpoint="/api/v1/contacts" placeholder="Search clients…" initialLabel={rental?.tenant_contact?.name}
              onChange={(id, item) => set({ tenant_contact_id: id, tenant_name: f.tenant_name || (item ? String(item.name ?? "") : "") })} /></Field>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Starts"><Input type="date" value={f.start_date} onChange={(e) => set({ start_date: e.target.value, end_date: e.target.value && !rental ? addDays(addMonths(e.target.value, 11), -1) : f.end_date })} /></Field>
            <Field label="Ends" required error={errors.end_date} hint={!rental ? "11 months from the start; change it if yours is different." : undefined}>
              <Input type="date" value={f.end_date} min={f.start_date || undefined} onChange={(e) => set({ end_date: e.target.value })} invalid={!!errors.end_date} /></Field>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Monthly rent (₹)"><Input inputMode="numeric" value={f.monthly_rent} placeholder="45,000" onChange={(e) => set({ monthly_rent: e.target.value.replace(/[^\d.,]/g, "") })} /></Field>
            <Field label="Deposit (₹)" hint="Optional"><Input inputMode="numeric" value={f.deposit} onChange={(e) => set({ deposit: e.target.value.replace(/[^\d.,]/g, "") })} /></Field>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Landlord" hint="Optional"><Input value={f.landlord_name} maxLength={160} placeholder="Name" onChange={(e) => set({ landlord_name: e.target.value })} /></Field>
            <Field label="Looked after by" hint="Gets the reminders and the renewal task." error={errors.owner_id}><MemberSelect value={f.owner_id} onChange={(v) => set({ owner_id: v })} allowNone={false} /></Field>
          </div>
          <Field label="Notes" hint="Optional"><Textarea rows={2} maxLength={4000} value={f.notes} onChange={(e) => set({ notes: e.target.value })} /></Field>
        </div>
        <DialogFooter><Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button><Button onClick={save} loading={busy} disabled={!f.end_date || (!f.tenant_name && !f.tenant_contact_id)}>{rental ? "Save" : "Add agreement"}</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/* ---------- renew / not renewing ---------- */

function RenewDialog({ rental, onClose }: { rental: Rental | null; onClose: () => void }) {
  const toast = useToast(); const qc = useQueryClient();
  const [f, setF] = React.useState({ end_date: "", monthly_rent: "", note: "" }); const [busy, setBusy] = React.useState(false);
  React.useEffect(() => { if (rental) setF({ end_date: addMonths(rental.end_date, 11), monthly_rent: rental.monthly_rent?.toString() ?? "", note: "" }); }, [rental]);
  if (!rental) return null;
  const start = addDays(rental.end_date, 1);
  const go = async () => {
    setBusy(true);
    try {
      await api.post(`/api/v1/rentals/${rental.id}/renew`, { end_date: f.end_date, monthly_rent: f.monthly_rent ? Number(f.monthly_rent.replace(/[,\s]/g, "")) : undefined, note: f.note || undefined });
      toast.success("Renewed", `New agreement until ${dateLabel(f.end_date)}. Its reminders start on their own.`);
      qc.invalidateQueries({ queryKey: ["rentals"] }); onClose();
    } catch (e) { toast.error("Couldn't renew", (e as Error).message); } finally { setBusy(false); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent size="sm" title={`Renew for ${rental.tenant_name}`} description={`The new agreement starts ${dateLabel(start)}, the day after this one ends.`}>
        <div className="space-y-4">
          <Field label="New end date" required><Input type="date" value={f.end_date} min={addDays(start, 1)} onChange={(e) => setF({ ...f, end_date: e.target.value })} /></Field>
          <Field label="New monthly rent (₹)" hint={rental.monthly_rent ? `Now ${formatMoney(rental.monthly_rent)}` : undefined}><Input inputMode="numeric" value={f.monthly_rent} onChange={(e) => setF({ ...f, monthly_rent: e.target.value.replace(/[^\d.,]/g, "") })} /></Field>
          <Field label="Note" hint="Optional"><Input value={f.note} maxLength={300} placeholder="e.g. 5% increase agreed" onChange={(e) => setF({ ...f, note: e.target.value })} /></Field>
        </div>
        <DialogFooter><Button variant="secondary" onClick={onClose}>Cancel</Button><Button onClick={go} loading={busy} disabled={!f.end_date}><RefreshCcw /> Renew</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function NotRenewingDialog({ rental, onClose }: { rental: Rental | null; onClose: () => void }) {
  const toast = useToast(); const qc = useQueryClient();
  const [note, setNote] = React.useState(""); const [busy, setBusy] = React.useState(false);
  React.useEffect(() => setNote(""), [rental]);
  if (!rental) return null;
  const go = async () => {
    setBusy(true);
    try {
      await api.post(`/api/v1/rentals/${rental.id}/decide`, { renewal_status: "not_renewing", note: note || undefined });
      toast.success("Marked not renewing", rental.unit_id ? "Reminders stopped. Mark the flat For rent when it's free." : "Reminders stopped.");
      qc.invalidateQueries({ queryKey: ["rentals"] }); onClose();
    } catch (e) { toast.error("Couldn't save", (e as Error).message); } finally { setBusy(false); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent size="sm" title="Not renewing?" description={`${rental.tenant_name} won't continue after ${dateLabel(rental.end_date)}. Reminders stop and the renewal task closes.`}>
        <Field label="Why" hint="Optional"><Input value={note} maxLength={300} placeholder="e.g. Tenant moving to Pune" onChange={(e) => setNote(e.target.value)} /></Field>
        <DialogFooter><Button variant="secondary" onClick={onClose}>Cancel</Button><Button onClick={go} loading={busy}><XCircle /> Not renewing</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/* ---------- the list ---------- */

function Row({ r, onEdit, onRenew, onNot, onDelete, onReopen, canEdit, canDelete, highlight }: {
  r: Rental; onEdit: () => void; onRenew: () => void; onNot: () => void; onDelete: () => void; onReopen: () => void; canEdit: boolean; canDelete: boolean; highlight?: boolean;
}) {
  const pending = r.renewal_status === "pending";
  return (
    <li id={`rental-${r.id}`} className={cn("flex flex-col gap-3 px-4 py-3.5 sm:flex-row sm:items-center sm:gap-4", highlight && "bg-primary-soft/40")}>
      <div className="min-w-0 flex-1">
        <p className="flex flex-wrap items-center gap-x-2 gap-y-1"><span className="font-medium">{r.tenant_name}</span>{(r as { ai?: never }).ai && <AiMarkBadge ai={(r as { ai?: never }).ai} compact />}<EndsChip r={r} /></p>
        <p className="mt-0.5 truncate text-[0.8125rem] text-fg-muted">{r.property_label ?? "No address"}{r.monthly_rent ? ` · ${formatMoney(r.monthly_rent)}/month` : ""}</p>
        {!pending && r.renewal_note && <p className="mt-0.5 text-xs text-fg-subtle">“{r.renewal_note}”{r.decided_by_name ? `, ${r.decided_by_name}` : ""}</p>}
      </div>
      <div className="flex items-center gap-4 sm:w-[340px] sm:justify-end">
        <div className="min-w-0 flex-1 sm:flex-none sm:text-right">
          <p className="text-[0.8125rem] tabular">Ends {dateLabel(r.end_date)}</p>
          <p className="flex items-center gap-1.5 text-xs text-fg-subtle sm:justify-end">{r.owner_name ? <><Avatar name={r.owner_name} size={16} />{r.owner_name}</> : "Nobody yet"}</p>
        </div>
        {canEdit && <div className="flex shrink-0 items-center gap-1">
          {pending && <Button size="sm" variant="secondary" onClick={onRenew}><RefreshCcw /> Renew</Button>}
          <DropdownMenu>
            <DropdownTrigger asChild><Button size="icon-sm" variant="ghost" aria-label="More"><MoreHorizontal /></Button></DropdownTrigger>
            <DropdownContent align="end">
              {pending && <DropdownItem icon={<XCircle />} onSelect={onNot}>Not renewing</DropdownItem>}
              {r.renewal_status === "not_renewing" && <DropdownItem icon={<Undo2 />} onSelect={onReopen}>Back to not decided</DropdownItem>}
              <DropdownItem icon={<Pencil />} onSelect={onEdit}>Edit</DropdownItem>
              {canDelete && <><DropdownSeparator /><DropdownItem icon={<Trash2 />} onSelect={onDelete} danger>Delete</DropdownItem></>}
            </DropdownContent>
          </DropdownMenu>
        </div>}
      </div>
    </li>
  );
}

export function RentalsPage() {
  const { can } = useAccess(); const toast = useToast(); const qc = useQueryClient(); const params = useSearchParams(); const router = useRouter();
  const [view, setView] = React.useState<View>((params.get("view") as View) || "expiring");
  const [search, setSearch] = React.useState(""); const q = useDebounce(search, 250);
  const [owner, setOwner] = React.useState("");
  const [adding, setAdding] = React.useState(false); const [editing, setEditing] = React.useState<Rental | null>(null);
  const [renewing, setRenewing] = React.useState<Rental | null>(null); const [notRenewing, setNotRenewing] = React.useState<Rental | null>(null);
  const [deleting, setDeleting] = React.useState<Rental | null>(null);
  const openId = params.get("open");
  const res = useQuery({ queryKey: ["rentals", view, q, owner], queryFn: () => api.get<ListResp>("/api/v1/rentals", { view, q: q || undefined, owner_id: owner || undefined }) });
  const opened = useQuery({ queryKey: ["rentals", "one", openId], enabled: !!openId, queryFn: () => api.get<Rental>(`/api/v1/rentals/${openId}`), retry: false });
  const d = res.data;
  // a reminder links here with ?open=: show that agreement even if it isn't in the current view
  const items = React.useMemo(() => {
    const list = d?.items ?? [];
    return opened.data && !list.some((x) => x.id === opened.data.id) ? [opened.data, ...list] : list;
  }, [d, opened.data]);
  React.useEffect(() => { if (openId && items.some((x) => x.id === openId)) document.getElementById(`rental-${openId}`)?.scrollIntoView({ block: "center" }); }, [openId, items]);
  const reopen = async (r: Rental) => {
    try { await api.post(`/api/v1/rentals/${r.id}/decide`, { renewal_status: "pending" }); qc.invalidateQueries({ queryKey: ["rentals"] }); toast.success("Back to not decided", "Reminders start again."); }
    catch (e) { toast.error("Couldn't save", (e as Error).message); }
  };
  const c = d?.counts;
  return (
    <PageContainer>
      <PageHeader title="Rentals" description="Rent agreements and when they end. The person looking after each one is reminded before it runs out."
        more={d?.can_edit_settings ? <Button variant="ghost" asChild><Link href="/app/settings/rentals"><Settings2 /> Reminders</Link></Button> : undefined}
        actions={can("units.create") ? <Button onClick={() => setAdding(true)}><Plus /> Add agreement</Button> : undefined} />
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <Segmented value={view} onChange={(v) => { setView(v); if (openId) router.replace("/app/rentals", { scroll: false }); }} options={[
          { value: "expiring", label: <>Ending soon{c?.expiring ? <span className="tabular text-fg-subtle">{c.expiring}</span> : null}</> },
          { value: "all", label: "All" }, { value: "renewed", label: "Renewed" }, { value: "not_renewing", label: "Not renewing" }]} />
        <div className="w-full sm:ml-auto sm:w-56"><Input className="h-8" placeholder="Search tenant or address" value={search} onChange={(e) => setSearch(e.target.value)} aria-label="Search" /></div>
        {!!d?.team.length && <div className="w-full sm:w-44"><NativeSelect size="sm" value={owner} onChange={(e) => setOwner(e.target.value)} aria-label="Looked after by">
          <option value="">Everyone</option>{d.team.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</NativeSelect></div>}
      </div>
      {view === "expiring" && c && c.overdue > 0 && <p className="mb-3 rounded-xl bg-danger-soft/50 px-4 py-2.5 text-[0.8125rem] text-danger">{c.overdue} agreement{c.overdue === 1 ? " has" : "s have"} ended with no decision. Renew it or mark it not renewing.</p>}
      {res.isError ? <ErrorState onRetry={() => res.refetch()} /> : !d ? <Skeleton className="h-72 rounded-2xl" /> : !items.length ? (
        <Card><EmptyState icon={view === "expiring" ? <CalendarClock /> : <FileClock />} title={view === "expiring" ? "Nothing ending soon" : "No agreements here"}
          description={view === "expiring" ? `No undecided agreement ends in the next ${d.window_days} days.` : "Add the rent agreements you look after, and the CRM reminds you before each one ends."}
          action={can("units.create") ? <Button onClick={() => setAdding(true)}><Plus /> Add agreement</Button> : undefined} /></Card>
      ) : (
        <Card className="overflow-hidden"><ul className="divide-y divide-border">
          {items.map((r) => <Row key={r.id} r={r} highlight={r.id === openId} canEdit={can("units.update")} canDelete={can("units.delete")} onEdit={() => setEditing(r)}
            onRenew={() => setRenewing(r)} onNot={() => setNotRenewing(r)} onDelete={() => setDeleting(r)} onReopen={() => reopen(r)} />)}
        </ul></Card>
      )}
      <p className="mt-3 flex items-center gap-1.5 text-xs text-fg-subtle"><BellRing className="size-3.5" />Reminders come as a notification and a renewal task in the Daily Plan. Their manager hears if it's still undecided close to the end.</p>
      <RentalDialog open={adding} onOpenChange={setAdding} />
      <RentalDialog open={!!editing} onOpenChange={(o) => !o && setEditing(null)} rental={editing} />
      <RenewDialog rental={renewing} onClose={() => setRenewing(null)} />
      <NotRenewingDialog rental={notRenewing} onClose={() => setNotRenewing(null)} />
      <ConfirmDialog open={!!deleting} onOpenChange={(o) => !o && setDeleting(null)} title="Delete this agreement?" confirmLabel="Delete"
        description={deleting ? `${deleting.tenant_name}'s agreement and its reminders go away. The renewal task stays in the Daily Plan.` : ""}
        onConfirm={async () => { await api.delete(`/api/v1/rentals/${deleting!.id}`); qc.invalidateQueries({ queryKey: ["rentals"] }); setDeleting(null); }} />
    </PageContainer>
  );
}

/* ---------- on a rented flat ---------- */

/** In the flat drawer: the flat's current agreement and when it ends, or a button to add one once the flat is rented. */
export function UnitRental({ unitId, label, tenant, rent, canEdit }: { unitId: string; label: string; tenant: Ref; rent: number | null; canEdit: boolean }) {
  const [open, setOpen] = React.useState(false);
  const q = useQuery({ queryKey: ["rentals", "unit", unitId], queryFn: () => api.get<ListResp>("/api/v1/rentals", { unit_id: unitId, view: "all" }) });
  const cur = q.data?.items.find((r) => r.renewal_status !== "renewed") ?? q.data?.items[0];
  const prefill = React.useMemo(() => ({ unit_id: unitId, unit_label: label, tenant_name: tenant?.name ?? "", tenant_contact_id: tenant?.id ?? null, monthly_rent: rent?.toString() ?? "" }), [unitId, label, tenant, rent]);
  if (!q.data) return null;
  return (
    <section aria-label="Rent agreement" className="flex items-center gap-3 rounded-xl border border-border p-3.5">
      <FileClock className="size-4 shrink-0 text-primary" />
      {cur ? <>
        <div className="min-w-0 flex-1"><p className="text-sm font-medium">Rent agreement · {cur.tenant_name}</p><p className="text-xs text-fg-muted">Ends {dateLabel(cur.end_date)}</p></div>
        <EndsChip r={cur} /><Button size="sm" variant="ghost" asChild><Link href={`/app/rentals?open=${cur.id}`}>Open</Link></Button>
      </> : <>
        <div className="min-w-0 flex-1"><p className="text-sm font-medium">No rent agreement yet</p><p className="text-xs text-fg-muted">Add its end date to get renewal reminders.</p></div>
        {canEdit && <Button size="sm" variant="secondary" onClick={() => setOpen(true)}><Plus /> Add</Button>}
      </>}
      <RentalDialog open={open} onOpenChange={setOpen} prefill={prefill} />
    </section>
  );
}

/* ---------- Settings → Rentals ---------- */

const KEY = ["rentals-settings"];
type SettingsView = { settings: Settings; day_options: number[]; escalate_options: number[]; can_edit: boolean };

export function RentalSettings() {
  const qc = useQueryClient(); const toast = useToast();
  const q = useQuery({ queryKey: KEY, queryFn: () => api.get<SettingsView>("/api/v1/rentals/settings") });
  const v = q.data; const s = v?.settings; const off = !v?.can_edit;
  const save = async (ch: Partial<Settings>) => {
    const prev = qc.getQueryData<SettingsView>(KEY);
    if (prev) qc.setQueryData<SettingsView>(KEY, { ...prev, settings: { ...prev.settings, ...ch } });
    try { qc.setQueryData(KEY, await api.put<SettingsView>("/api/v1/rentals/settings", ch)); }
    catch (e) { if (prev) qc.setQueryData(KEY, prev); toast.error("Couldn't save", (e as Error).message); }
  };
  const toggle = (k: keyof Settings, label: string) => s && <div className="flex items-center gap-3"><Switch checked={!!s[k]} disabled={off || !s.enabled} onCheckedChange={(x) => save({ [k]: x })} aria-label={label} /><span className="text-sm">{s[k] ? "On" : "Off"}</span></div>;
  const flip = (n: number) => s && save({ days: s.days.includes(n) ? s.days.filter((x) => x !== n) : [...s.days, n].sort((a, b) => b - a) });
  return (
    <SettingsSection title="Rent agreement reminders" description="Before a rent agreement ends, the person looking after it is reminded with a notification and a renewal task in their Daily Plan. Reminders go once the office opens, on working days. These settings apply to the whole team."
      actions={s && <Switch checked={s.enabled} disabled={off} onCheckedChange={(x) => save({ enabled: x })} aria-label="Rent agreement reminders on" />}>
      {!s ? <Skeleton className="h-64" /> : <>
        {off && <p className="mb-2 rounded-xl bg-bg-subtle px-3 py-2 text-[0.8125rem] text-fg-muted">Only the owner or an admin can change these.</p>}
        <Divided>
          <FieldRow label="Remind before it ends" hint="Days before the end date. An agreement added late gets only the most urgent one it has reached.">
            <div className="flex flex-wrap gap-1.5">{[...new Set([...v.day_options, ...s.days])].sort((a, b) => b - a).map((n) => (
              <button key={n} type="button" disabled={off || !s.enabled} onClick={() => flip(n)} aria-pressed={s.days.includes(n)}
                className={cn("h-8 rounded-full border px-3 text-[0.8125rem] font-medium tabular disabled:opacity-60", s.days.includes(n) ? "border-primary bg-primary-soft text-primary" : "border-border text-fg-muted hover:bg-surface-hover")}>{n} {n === 1 ? "day" : "days"}</button>))}</div>
          </FieldRow>
          <FieldRow label="On the day it ends">{toggle("on_expiry", "On the day it ends")}</FieldRow>
          <FieldRow label="Once more after it ends" hint="The day after, if nobody marked it renewed or not renewing.">{toggle("overdue", "Once more after it ends")}</FieldRow>
          <FieldRow label="Make a renewal task" hint="A follow-up in their Daily Plan, due that morning, so it also pops up as a reminder. It closes when the agreement is renewed or not.">{toggle("create_task", "Make a renewal task")}</FieldRow>
          <FieldRow label="Tell their manager" hint="Goes to the person they report to, else the owner and admins, when it is still undecided this close to the end, and again if it ends undecided.">
            <div className="flex flex-wrap items-center gap-3">{toggle("tell_manager", "Tell their manager")}
              <NativeSelect className="w-auto" value={String(s.escalate_days)} disabled={off || !s.enabled || !s.tell_manager} onChange={(e) => save({ escalate_days: Number(e.target.value) })} aria-label="When to tell the manager">
                {[...new Set([...v.escalate_options, s.escalate_days])].sort((a, b) => b - a).map((n) => <option key={n} value={n}>{n === 0 ? "on the day it ends" : `${n} days before`}</option>)}</NativeSelect></div>
          </FieldRow>
        </Divided>
      </>}
    </SettingsSection>
  );
}
