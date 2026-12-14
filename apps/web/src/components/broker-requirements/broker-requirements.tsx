"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BellRing, Building2, CalendarClock, Check, Handshake, House, MessageCircle, Pencil, Phone, Plus, Share2, Trash2, UserRound, UserSearch, Users } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import * as React from "react";
import {
  Avatar, Badge, Button, Card, ColorChip, ConfirmDialog, Dialog, DialogContent, DialogFooter, Drawer, DropdownContent, DropdownItem, DropdownMenu, DropdownTrigger, EmptyState, ErrorState, Field, Input, NativeSelect, PriceInput,
  Segmented, Skeleton, Textarea, cn, currencySymbol, formatMoney, timeAgo, useDebounce, useMediaQuery, useToast,
} from "@crm/ui";
import { AsyncSelect, MemberSelect } from "@/components/forms/fields";
import { PageContainer, PageHeader } from "@/components/shell/page";
import { api } from "@/lib/api";
import { useAccess } from "@/lib/queries";

/* ---------- types ---------- */

type Kind = "has_property" | "needs_property";
type Deal = "sale" | "rent";
type Status = "new" | "working" | "shared" | "closed" | "dropped";
type PaymentTerms = "cheque" | "cash";
type Update = { at: string; by: string | null; by_name: string | null; text: string };
type Shared = { type: "lead" | "unit" | "broker"; id: string; label: string; at: string };
export type BrokerRequirement = {
  id: string; kind: Kind; kind_label: string; deal: Deal; title: string; broker_name: string; broker_phone: string | null; broker_firm: string | null; client_name: string | null;
  property_type: string | null; bhk: string | null; area_sqft: number | null; location: string | null; project_id: string | null; project_name: string | null;
  price_min: number | null; price_max: number | null; details: string | null; commission: string | null; status: Status; status_label: string;
  follow_up_date: string | null; follow_up_time: string | null; follow_up_due: boolean; payment_terms: PaymentTerms | null; payment_terms_label: string | null; owner_id: string | null; owner_name: string | null; created_by_name: string | null;
  updates: Update[]; shared: Shared[]; closed_at: string | null; created_at: string | null; updated_at: string | null;
};
type View = "open" | "due" | "closed" | "all";
type KindFilter = "all" | Kind;
type ListResp = { items: BrokerRequirement[]; counts: Record<View | Kind, number>; today: string; team: { id: string; name: string }[] };
type Matches = {
  leads: { id: string; name: string; phone: string | null; intent: string | null; bhk: string | null; budget_min: number | null; budget_max: number | null; status: string; reasons: string[] }[];
  units: { id: string; project_id: string; label: string | null; bhk: string | null; status: string; price: number | null; area_sqft: number | null; reasons: string[] }[];
  brokers: { id: string; broker_name: string; broker_firm: string | null; title: string; price_min: number | null; price_max: number | null; status: Status; reasons: string[] }[];
};

const URL = "/api/v1/broker-requirements";
const KEY = ["broker-requirements"];
export const STATUS: Record<Status, { label: string; color: string }> = {
  new: { label: "New", color: "#3b82f6" },
  working: { label: "Working on it", color: "#f59e0b" },
  shared: { label: "Shared", color: "#8b5cf6" },
  closed: { label: "Deal done", color: "#16a34a" },
  dropped: { label: "Dropped", color: "#94a3b8" },
};
const KIND: Record<Kind, { label: string; short: string; icon: React.ReactNode; hint: string }> = {
  has_property: { label: "Broker has a flat", short: "Has a flat", icon: <House />, hint: "They want a buyer or tenant for it." },
  needs_property: { label: "Broker has a client", short: "Has a client", icon: <UserSearch />, hint: "Their client wants a flat." },
};
const TYPES = [["apartment", "Apartment"], ["villa", "Villa / house"], ["plot", "Plot"], ["office", "Office"], ["shop", "Shop"], ["other", "Other"]] as const;
const PAYMENT: Record<PaymentTerms, string> = { cheque: "Cheque", cash: "Cash" };
const BHKS = ["1 RK", "1 BHK", "2 BHK", "2.5 BHK", "3 BHK", "3.5 BHK", "4 BHK", "5 BHK", "Penthouse"];

const day = (s: string) => new Date(`${s}T00:00:00`);
const dateLabel = (s: string | null) => s ? day(s).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : "—";
/** "16:30" -> "4:30 PM" */
const timeLabel = (t: string | null) => {
  if (!t) return "";
  const [h, m] = t.split(":").map(Number);
  return `${h % 12 || 12}:${String(m).padStart(2, "0")} ${h < 12 ? "AM" : "PM"}`;
};
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const inDays = (n: number) => { const d = new Date(); d.setDate(d.getDate() + n); return iso(d); };
const digits = (p: string | null) => (p ?? "").replace(/\D/g, "");
const waNumber = (p: string | null) => { const d = digits(p); return d.length === 10 ? `91${d}` : d; };

/** "₹1.8 Cr", "₹45,000/month", "₹1.5 Cr – ₹2 Cr", "up to ₹2 Cr". */
export function priceLabel(r: Pick<BrokerRequirement, "kind" | "deal" | "price_min" | "price_max">) {
  const per = r.deal === "rent" ? "/month" : "";
  const lo = r.price_min, hi = r.price_max;
  if (r.kind === "has_property") return hi != null ? `${formatMoney(hi)}${per}` : null;
  if (lo != null && hi != null) return `${formatMoney(lo)} – ${formatMoney(hi)}${per}`;
  if (hi != null) return `up to ${formatMoney(hi)}${per}`;
  if (lo != null) return `from ${formatMoney(lo)}${per}`;
  return null;
}

function FollowUpChip({ r, today, short }: { r: BrokerRequirement; today?: string; short?: boolean }) {
  if (!r.follow_up_date || r.status === "closed" || r.status === "dropped") return null;
  const overdue = today ? r.follow_up_date < today : false;
  const d = short ? day(r.follow_up_date).toLocaleDateString("en-IN", { day: "numeric", month: "short" }) : dateLabel(r.follow_up_date);
  const at = r.follow_up_time ? `${short ? " " : ", "}${timeLabel(r.follow_up_time)}` : "";
  const text = (r.follow_up_date === today ? (short ? "Today" : "Follow up today") : short ? d : overdue ? `Follow-up was ${d}` : `Follow up ${d}`) + at;
  return <Badge tone={r.follow_up_due ? "danger" : "outline"} className="tabular"><CalendarClock className="size-3" />{text}</Badge>;
}

/* ---------- add / edit ---------- */

type Form = {
  kind: Kind; deal: Deal; broker_name: string; broker_phone: string; broker_firm: string; client_name: string; property_type: string; bhk: string; area_sqft: string;
  location: string; project_id: string | null; project_name: string | null; price_min: string; price_max: string; details: string; commission: string; follow_up_date: string; follow_up_time: string;
  payment_terms: PaymentTerms | ""; owner_id: string | null; status: Status;
};
const blank = (kind: Kind, owner: string | null): Form => ({
  kind, deal: "sale", broker_name: "", broker_phone: "", broker_firm: "", client_name: "", property_type: "apartment", bhk: "", area_sqft: "", location: "", project_id: null, project_name: null,
  price_min: "", price_max: "", details: "", commission: "", follow_up_date: inDays(1), follow_up_time: "09:00", payment_terms: "", owner_id: owner, status: "new",
});
const fromRow = (r: BrokerRequirement): Form => ({
  kind: r.kind, deal: r.deal, broker_name: r.broker_name, broker_phone: r.broker_phone ?? "", broker_firm: r.broker_firm ?? "", client_name: r.client_name ?? "", property_type: r.property_type ?? "",
  bhk: r.bhk ?? "", area_sqft: r.area_sqft?.toString() ?? "", location: r.location ?? "", project_id: r.project_id, project_name: r.project_name, price_min: r.price_min?.toString() ?? "",
  price_max: r.price_max?.toString() ?? "", details: r.details ?? "", commission: r.commission ?? "", follow_up_date: r.follow_up_date ?? "",
  follow_up_time: r.follow_up_time ?? (r.follow_up_date ? "09:00" : ""), payment_terms: r.payment_terms ?? "", owner_id: r.owner_id, status: r.status,
});

export function RequirementDialog({ open, onOpenChange, row, kind = "needs_property", onSaved }: {
  open: boolean; onOpenChange: (o: boolean) => void; row?: BrokerRequirement | null; kind?: Kind; onSaved?: (r: BrokerRequirement) => void;
}) {
  const toast = useToast(); const qc = useQueryClient(); const { me } = useAccess();
  const [f, setF] = React.useState<Form>(() => row ? fromRow(row) : blank(kind, me?.user.id ?? null));
  const [busy, setBusy] = React.useState(false);
  const [errors, setErrors] = React.useState<Record<string, string>>({});
  React.useEffect(() => { if (open) { setF(row ? fromRow(row) : blank(kind, me?.user.id ?? null)); setErrors({}); } }, [open, row, kind, me]);
  const set = (ch: Partial<Form>) => setF((x) => ({ ...x, ...ch }));
  const num = (s: string) => s.trim() === "" ? null : Number(s.replace(/[^\d.]/g, ""));
  const has = f.kind === "has_property", rent = f.deal === "rent";
  const save = async () => {
    setBusy(true); setErrors({});
    const body = {
      kind: f.kind, deal: f.deal, broker_name: f.broker_name, broker_phone: f.broker_phone || null, broker_firm: f.broker_firm || null, client_name: f.client_name || null,
      property_type: f.property_type || null, bhk: f.bhk || null, area_sqft: num(f.area_sqft), location: f.location || null, project_id: f.project_id,
      price_min: has ? null : num(f.price_min), price_max: num(f.price_max), details: f.details || null, commission: f.commission || null,
      follow_up_date: f.follow_up_date || null, follow_up_time: f.follow_up_date && f.follow_up_time ? f.follow_up_time : null,
      payment_terms: f.payment_terms || null, owner_id: f.owner_id ?? undefined, ...(row ? { status: f.status } : {}),
    };
    try {
      const r = row ? await api.patch<BrokerRequirement>(`${URL}/${row.id}`, body) : await api.post<BrokerRequirement>(URL, body);
      toast.success(row ? "Saved" : "Requirement added", !row && r.follow_up_date ? `Follow-up on ${dateLabel(r.follow_up_date)}${r.follow_up_time ? ` at ${timeLabel(r.follow_up_time)}` : ""} is in Today's Plan.` : undefined);
      qc.invalidateQueries({ queryKey: KEY });
      onSaved?.(r); onOpenChange(false);
    } catch (e) {
      const d = (e as { details?: Record<string, string> }).details; if (d) setErrors(d);
      toast.error("Couldn't save", (e as Error).message);
    } finally { setBusy(false); }
  };
  const money = `(${currencySymbol()}${rent ? " a month" : ""})`;
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent size="lg" title={row ? "Edit broker requirement" : "Add broker requirement"} description="A query from a broker outside the CRM. Track it here until the deal is done or dropped.">
        <div className="space-y-4">
          <div className="grid gap-2 sm:grid-cols-2" role="radiogroup" aria-label="What the broker has">
            {(Object.keys(KIND) as Kind[]).map((k) => (
              <button key={k} type="button" role="radio" aria-checked={f.kind === k} onClick={() => set({ kind: k })}
                className={cn("flex items-start gap-3 rounded-xl border p-3 text-left transition-colors [&_svg]:size-5", f.kind === k ? "border-primary bg-primary-soft/60" : "border-border hover:bg-surface-hover")}>
                <span className={cn("mt-0.5", f.kind === k ? "text-primary" : "text-fg-muted")}>{KIND[k].icon}</span>
                <span><span className="block text-sm font-medium">{KIND[k].label}</span><span className="block text-xs text-fg-muted">{KIND[k].hint}</span></span>
              </button>))}
          </div>
          <div className="grid gap-4 sm:grid-cols-3">
            <Field label="Broker" required error={errors.broker_name}><Input value={f.broker_name} maxLength={160} placeholder="Name" invalid={!!errors.broker_name} onChange={(e) => set({ broker_name: e.target.value })} /></Field>
            <Field label="Phone"><Input type="tel" value={f.broker_phone} maxLength={40} placeholder="98100 00000" onChange={(e) => set({ broker_phone: e.target.value })} /></Field>
            <Field label="Firm" hint="Optional"><Input value={f.broker_firm} maxLength={160} placeholder="e.g. Mehta Realty" onChange={(e) => set({ broker_firm: e.target.value })} /></Field>
          </div>
          <div className="grid gap-4 sm:grid-cols-3">
            <Field label="Deal"><Segmented value={f.deal} onChange={(v) => set({ deal: v })} options={[{ value: "sale", label: has ? "Sell" : "Buy" }, { value: "rent", label: has ? "Rent out" : "Rent" }]} /></Field>
            <Field label="Type"><NativeSelect value={f.property_type} onChange={(e) => set({ property_type: e.target.value })} aria-label="Type">
              <option value="">Any</option>{TYPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</NativeSelect></Field>
            <Field label="BHK"><NativeSelect value={f.bhk} onChange={(e) => set({ bhk: e.target.value })} aria-label="BHK">
              <option value="">Any</option>{[...new Set([...BHKS, ...(f.bhk ? [f.bhk] : [])])].map((b) => <option key={b} value={b}>{b}</option>)}</NativeSelect></Field>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label={has ? "Where is it" : "Areas they want"} hint={has ? "Society, sector or address" : "Separate areas with ; e.g. Sector 54; Golf Course Road"}>
              <Input value={f.location} maxLength={300} placeholder={has ? "e.g. Tower B, DLF Park Place, Sector 54" : "e.g. Sector 65; Sector 67"} onChange={(e) => set({ location: e.target.value })} /></Field>
            <Field label="Society in our projects" hint="Optional, helps matching"><AsyncSelect value={f.project_id} initialLabel={f.project_name} endpoint="/api/v1/projects" placeholder="Search projects…"
              onChange={(id, item) => set({ project_id: id, project_name: item ? String(item.name ?? "") : null })} /></Field>
          </div>
          <div className="grid gap-4 sm:grid-cols-3">
            {has ? <Field label={rent ? `Rent ${money}` : `Asking price ${money}`}><PriceInput value={f.price_max} onValueChange={(x) => set({ price_max: x })} /></Field> : <>
              <Field label={`Budget from ${money}`} hint="Optional" error={errors.price_min}><PriceInput value={f.price_min} onValueChange={(x) => set({ price_min: x })} /></Field>
              <Field label={`Budget up to ${money}`}><PriceInput value={f.price_max} onValueChange={(x) => set({ price_max: x })} /></Field>
            </>}
            <Field label="Size (sq ft)" hint="Optional"><Input inputMode="numeric" value={f.area_sqft} maxLength={10} onChange={(e) => set({ area_sqft: e.target.value.replace(/[^\d.]/g, "") })} /></Field>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label={has ? "Flat owner" : "Their client"} hint="Optional"><Input value={f.client_name} maxLength={160} placeholder="Name" onChange={(e) => set({ client_name: e.target.value })} /></Field>
            <Field label="Commission split" hint="Optional"><Input value={f.commission} maxLength={120} placeholder="e.g. 50-50, 1% each side" onChange={(e) => set({ commission: e.target.value })} /></Field>
          </div>
          <Field label="Details" hint="Floor, facing, parking, possession, anything the broker said"><Textarea rows={3} maxLength={4000} value={f.details} onChange={(e) => set({ details: e.target.value })} /></Field>
          <div className="grid gap-4 sm:grid-cols-3">
            <Field label="Follow-up date" hint="A task in Today's Plan"><Input type="date" value={f.follow_up_date}
              onChange={(e) => set({ follow_up_date: e.target.value, ...(e.target.value && !f.follow_up_time ? { follow_up_time: "09:00" } : {}) })} /></Field>
            <Field label="Follow-up time" hint={f.follow_up_date ? "Reminder pops up then" : "Pick a date first"}><Input type="time" value={f.follow_up_time} disabled={!f.follow_up_date}
              onChange={(e) => set({ follow_up_time: e.target.value })} /></Field>
            <Field label="Payment terms" error={errors.payment_terms}><NativeSelect value={f.payment_terms} onChange={(e) => set({ payment_terms: e.target.value as PaymentTerms | "" })} aria-label="Payment terms">
              <option value="">Not decided</option>{(Object.keys(PAYMENT) as PaymentTerms[]).map((p) => <option key={p} value={p}>{PAYMENT[p]}</option>)}</NativeSelect></Field>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Looked after by" error={errors.owner_id}><MemberSelect value={f.owner_id} onChange={(v) => set({ owner_id: v })} allowNone={false} /></Field>
            {row && <Field label="Status"><NativeSelect value={f.status} onChange={(e) => set({ status: e.target.value as Status })} aria-label="Status">
              {(Object.keys(STATUS) as Status[]).map((s) => <option key={s} value={s}>{STATUS[s].label}</option>)}</NativeSelect></Field>}
          </div>
        </div>
        <DialogFooter><Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button><Button onClick={save} loading={busy} disabled={!f.broker_name.trim()}>{row ? "Save" : "Add requirement"}</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/* ---------- one requirement ---------- */

function Row({ r, today, onOpen, active }: { r: BrokerRequirement; today?: string; onOpen: () => void; active: boolean }) {
  const price = priceLabel(r);
  const chip = <ColorChip color={STATUS[r.status].color}>{STATUS[r.status].label}</ColorChip>;
  return (
    <li id={`broker-req-${r.id}`}>
      <button type="button" onClick={onOpen} className={cn("flex w-full flex-col gap-1 px-3.5 py-2.5 text-left hover:bg-surface-hover sm:flex-row sm:items-center sm:gap-4 sm:px-4 sm:py-3.5", active && "bg-primary-soft/40")}>
        <span className={cn("hidden size-9 shrink-0 place-items-center rounded-lg sm:grid [&_svg]:size-4", r.kind === "has_property" ? "bg-info-soft text-info" : "bg-warning-soft text-warning")} aria-hidden>{KIND[r.kind].icon}</span>
        <span className="min-w-0 flex-1">
          <span className="flex items-center gap-2"><span className="truncate font-medium sm:whitespace-normal">{r.title}</span><span className="hidden sm:inline-flex">{chip}</span></span>
          <span className="mt-0.5 block truncate text-[0.8125rem] text-fg-muted">
            <span className="sm:hidden">{KIND[r.kind].short} · </span>{r.broker_name}{r.broker_firm ? ` (${r.broker_firm})` : ""}{price ? ` · ${price}` : ""}
          </span>
        </span>
        {/* phone: status, follow-up and who on one line */}
        <span className="flex items-center gap-2 sm:hidden">{chip}<FollowUpChip r={r} today={today} short />{r.owner_name && <span className="ml-auto"><Avatar name={r.owner_name} size={18} /></span>}</span>
        <span className="hidden items-center gap-3 sm:flex sm:w-[300px] sm:justify-end">
          <FollowUpChip r={r} today={today} />
          <span className="flex items-center gap-1.5 text-xs text-fg-subtle">{r.owner_name ? <><Avatar name={r.owner_name} size={16} />{r.owner_name}</> : "Nobody yet"}</span>
        </span>
      </button>
    </li>
  );
}

function MatchRow({ title, sub, reasons, href, shared, onShare, canShare }: { title: string; sub?: string | null; reasons: string[]; href?: string; shared: boolean; onShare: () => void; canShare: boolean }) {
  return (
    <li className="flex items-center gap-3 py-2.5">
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-medium">{href ? <Link href={href} className="hover:text-primary hover:underline">{title}</Link> : title}</p>
        <p className="truncate text-xs text-fg-muted">{[sub, ...reasons].filter(Boolean).join(" · ")}</p>
      </div>
      {shared ? <Badge tone="success"><Check className="size-3" />Shared</Badge> : canShare && <Button size="sm" variant="secondary" onClick={onShare}><Share2 /> Mark shared</Button>}
    </li>
  );
}

function MatchesPanel({ r, canEdit }: { r: BrokerRequirement; canEdit: boolean }) {
  const qc = useQueryClient(); const toast = useToast();
  const q = useQuery({ queryKey: [...KEY, "matches", r.id, r.updated_at], queryFn: () => api.get<Matches>(`${URL}/${r.id}/matches`) });
  const sharedIds = new Set(r.shared.map((s) => `${s.type}:${s.id}`));
  const share = async (type: Shared["type"], id: string) => {
    try { await api.post(`${URL}/${r.id}/shared`, { type, id }); qc.invalidateQueries({ queryKey: KEY }); toast.success("Marked shared"); }
    catch (e) { toast.error("Couldn't save", (e as Error).message); }
  };
  const m = q.data;
  const ours = r.kind === "has_property" ? "Our leads looking for this" : "Our flats that fit";
  const empty = m && !m.leads.length && !m.units.length && !m.brokers.length;
  return (
    <section aria-label="Matches" className="space-y-3">
      <h3 className="flex items-center gap-2 text-sm font-semibold"><Handshake className="size-4 text-primary" />Matches</h3>
      {q.isError ? <ErrorState compact onRetry={() => q.refetch()} /> : !m ? <Skeleton className="h-24 rounded-xl" /> : empty ? (
        <p className="rounded-xl bg-bg-subtle px-3 py-2.5 text-[0.8125rem] text-fg-muted">Nothing fits yet. Adding the BHK, budget and area helps; matches update as leads, flats and other brokers' entries come in.</p>
      ) : <>
        {(m.leads.length > 0 || m.units.length > 0) && <div>
          <p className="text-xs font-medium text-fg-subtle">{ours}</p>
          <ul className="divide-y divide-border">
            {m.leads.map((l) => <MatchRow key={l.id} title={l.name} href={`/app/leads/${l.id}`} reasons={l.reasons} sub={l.budget_max != null ? `up to ${formatMoney(l.budget_max)}` : null}
              shared={sharedIds.has(`lead:${l.id}`)} canShare={canEdit} onShare={() => share("lead", l.id)} />)}
            {m.units.map((u) => <MatchRow key={u.id} title={u.label ?? "Flat"} href={`/app/projects/${u.project_id}?unit=${u.id}`} reasons={u.reasons}
              sub={u.price != null ? `${formatMoney(u.price)}${r.deal === "rent" ? "/month" : ""}` : null} shared={sharedIds.has(`unit:${u.id}`)} canShare={canEdit} onShare={() => share("unit", u.id)} />)}
          </ul>
        </div>}
        {m.brokers.length > 0 && <div>
          <p className="text-xs font-medium text-fg-subtle">{r.kind === "has_property" ? "Other brokers with a client for it" : "Other brokers with a flat that fits"}</p>
          <ul className="divide-y divide-border">
            {m.brokers.map((b) => <MatchRow key={b.id} title={b.title} href={`/app/broker-requirements?open=${b.id}`} reasons={b.reasons} sub={`${b.broker_name}${b.broker_firm ? ` (${b.broker_firm})` : ""}`}
              shared={sharedIds.has(`broker:${b.id}`)} canShare={canEdit} onShare={() => share("broker", b.id)} />)}
          </ul>
        </div>}
      </>}
    </section>
  );
}

function Detail({ label, children }: { label: string; children: React.ReactNode }) {
  if (children == null || children === "" || children === false) return null;
  return <div><dt className="text-xs text-fg-subtle">{label}</dt><dd className="text-sm">{children}</dd></div>;
}

function RequirementDrawer({ r, today, onClose, onEdit, onDelete }: { r: BrokerRequirement | null; today?: string; onClose: () => void; onEdit: () => void; onDelete: () => void }) {
  const { can } = useAccess(); const qc = useQueryClient(); const toast = useToast();
  const [text, setText] = React.useState(""); const [next, setNext] = React.useState(""); const [nextTime, setNextTime] = React.useState("09:00"); const [busy, setBusy] = React.useState(false);
  React.useEffect(() => { setText(""); setNext(""); setNextTime("09:00"); }, [r?.id]);
  const canEdit = can("leads.update");
  const patch = async (body: Record<string, unknown>, done: string) => {
    if (!r) return;
    try { await api.patch(`${URL}/${r.id}`, body); qc.invalidateQueries({ queryKey: KEY }); toast.success(done); }
    catch (e) { toast.error("Couldn't save", (e as Error).message); }
  };
  const addUpdate = async () => {
    if (!r || !text.trim()) return;
    setBusy(true);
    try { await api.post(`${URL}/${r.id}/updates`, { text: text.trim(), follow_up_date: next || undefined, follow_up_time: next && nextTime ? nextTime : undefined }); setText(""); setNext(""); qc.invalidateQueries({ queryKey: KEY }); }
    catch (e) { toast.error("Couldn't save", (e as Error).message); } finally { setBusy(false); }
  };
  const price = r ? priceLabel(r) : null;
  const phone = r?.broker_phone && !r.broker_phone.includes("•") ? r.broker_phone : null;
  return (
    <Drawer open={!!r} onOpenChange={(o) => !o && onClose()} width={600} title={r?.title ?? ""} description={r ? `${KIND[r.kind].label} · added ${timeAgo(r.created_at)}${r.created_by_name ? ` by ${r.created_by_name}` : ""}` : undefined}
      footer={r && canEdit ? <>
        {can("leads.delete") && <Button variant="ghost" className="mr-auto text-danger" onClick={onDelete}><Trash2 /> Delete</Button>}
        <Button variant="secondary" onClick={onEdit}><Pencil /> Edit</Button>
      </> : undefined}>
      {r && <div className="space-y-6">
        <section aria-label="Status" className="flex flex-wrap items-center gap-2">
          {canEdit ? <div className="w-44"><NativeSelect size="sm" value={r.status} aria-label="Status" onChange={(e) => patch({ status: e.target.value }, `Status: ${STATUS[e.target.value as Status].label}`)}>
            {(Object.keys(STATUS) as Status[]).map((s) => <option key={s} value={s}>{STATUS[s].label}</option>)}</NativeSelect></div>
            : <ColorChip color={STATUS[r.status].color}>{STATUS[r.status].label}</ColorChip>}
          <FollowUpChip r={r} today={today} />
          {r.owner_name && <span className="ml-auto flex items-center gap-1.5 text-xs text-fg-muted"><Avatar name={r.owner_name} size={18} />{r.owner_name}</span>}
        </section>

        <section aria-label="Broker" className="flex items-center gap-3 rounded-xl border border-border p-3.5">
          <Avatar name={r.broker_name} size={36} />
          <div className="min-w-0 flex-1"><p className="truncate text-sm font-medium">{r.broker_name}</p><p className="truncate text-xs text-fg-muted">{[r.broker_firm, r.broker_phone].filter(Boolean).join(" · ") || "No phone saved"}</p></div>
          {phone && <>
            <Button size="sm" variant="secondary" asChild><a href={`tel:${phone}`}><Phone /> Call</a></Button>
            <Button size="sm" variant="secondary" asChild><a href={`https://wa.me/${waNumber(phone)}`} target="_blank" rel="noreferrer"><MessageCircle /> WhatsApp</a></Button>
          </>}
        </section>

        <dl className="grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-3">
          <Detail label="Deal">{r.kind === "has_property" ? (r.deal === "rent" ? "Rent out" : "Sell") : (r.deal === "rent" ? "Rent" : "Buy")}</Detail>
          <Detail label={r.kind === "has_property" ? (r.deal === "rent" ? "Rent" : "Asking price") : "Budget"}>{price}</Detail>
          <Detail label="Type">{TYPES.find(([v]) => v === r.property_type)?.[1]}</Detail>
          <Detail label="BHK">{r.bhk}</Detail>
          <Detail label="Size">{r.area_sqft ? `${r.area_sqft.toLocaleString("en-IN")} sq ft` : null}</Detail>
          <Detail label={r.kind === "has_property" ? "Where" : "Areas"}>{r.location}</Detail>
          <Detail label="Society">{r.project_name && r.project_id ? <Link className="text-primary hover:underline" href={`/app/projects/${r.project_id}`}>{r.project_name}</Link> : null}</Detail>
          <Detail label={r.kind === "has_property" ? "Flat owner" : "Their client"}>{r.client_name}</Detail>
          <Detail label="Commission">{r.commission}</Detail>
          <Detail label="Payment terms">{r.payment_terms_label}</Detail>
          <Detail label="Follow-up">{r.follow_up_date ? `${dateLabel(r.follow_up_date)}${r.follow_up_time ? `, ${timeLabel(r.follow_up_time)}` : ""}` : null}</Detail>
        </dl>
        {r.details && <p className="whitespace-pre-wrap rounded-xl bg-bg-subtle px-3.5 py-3 text-sm">{r.details}</p>}

        <MatchesPanel r={r} canEdit={canEdit} />

        <section aria-label="Updates" className="space-y-3">
          <h3 className="flex items-center gap-2 text-sm font-semibold"><BellRing className="size-4 text-primary" />Updates</h3>
          {canEdit && <div className="space-y-2 rounded-xl border border-border p-3">
            <Textarea rows={2} maxLength={1000} value={text} placeholder="What did the broker say? e.g. Client liked Tower B, wants a higher floor" onChange={(e) => setText(e.target.value)} aria-label="Add an update" />
            <div className="flex flex-wrap items-center gap-2">
              <label className="flex items-center gap-2 text-xs text-fg-muted">Next follow-up<Input type="date" className="h-8 w-auto" value={next} min={today} onChange={(e) => setNext(e.target.value)} /></label>
              {next && <Input type="time" className="h-8 w-auto" value={nextTime} onChange={(e) => setNextTime(e.target.value)} aria-label="Next follow-up time" />}
              <Button size="sm" className="ml-auto" onClick={addUpdate} loading={busy} disabled={!text.trim()}>Add update</Button>
            </div>
          </div>}
          <ol className="space-y-2.5">
            {r.updates.map((u, i) => (
              <li key={i} className="flex gap-2.5 text-sm">
                <span className="mt-1.5 size-1.5 shrink-0 rounded-full bg-fg-subtle" aria-hidden />
                <div className="min-w-0"><p className="whitespace-pre-wrap">{u.text}</p><p className="text-xs text-fg-subtle">{u.by_name ?? "Someone"} · {timeAgo(u.at)}</p></div>
              </li>))}
          </ol>
        </section>
      </div>}
    </Drawer>
  );
}

/* ---------- the page ---------- */

export function BrokerRequirementsPage() {
  const { can } = useAccess(); const qc = useQueryClient(); const params = useSearchParams(); const router = useRouter();
  const [kind, setKind] = React.useState<KindFilter>("all");
  const [view, setView] = React.useState<View>((params.get("view") as View) || "open");
  const [search, setSearch] = React.useState(""); const q = useDebounce(search, 250);
  const [owner, setOwner] = React.useState("");
  const [adding, setAdding] = React.useState<Kind | null>(null);
  const [editing, setEditing] = React.useState<BrokerRequirement | null>(null);
  const [deleting, setDeleting] = React.useState<BrokerRequirement | null>(null);
  const openId = params.get("open");
  const res = useQuery({ queryKey: [...KEY, kind, view, q, owner], queryFn: () => api.get<ListResp>(URL, { kind: kind === "all" ? undefined : kind, view, q: q || undefined, owner_id: owner || undefined }) });
  const opened = useQuery({ queryKey: [...KEY, "one", openId], enabled: !!openId, queryFn: () => api.get<BrokerRequirement>(`${URL}/${openId}`), retry: false });
  const d = res.data;
  const items = d?.items ?? [];
  const current = openId ? items.find((x) => x.id === openId) ?? opened.data ?? null : null;
  const open = (id: string | null) => router.replace(id ? `/app/broker-requirements?open=${id}` : "/app/broker-requirements", { scroll: false });
  const c = d?.counts;
  const add = can("leads.create");
  const phone = useMediaQuery("(max-width: 639px)");
  return (
    <PageContainer>
      <PageHeader title="Broker Requirements" className="mb-3 sm:mb-6"
        actions={add ? (phone ? (
          <DropdownMenu>
            <DropdownTrigger asChild><Button size="sm"><Plus /> Add</Button></DropdownTrigger>
            <DropdownContent align="end">
              <DropdownItem icon={<House />} onSelect={() => setAdding("has_property")}>Broker has a flat</DropdownItem>
              <DropdownItem icon={<UserSearch />} onSelect={() => setAdding("needs_property")}>Broker has a client</DropdownItem>
            </DropdownContent>
          </DropdownMenu>
        ) : <div className="flex gap-2">
          <Button variant="secondary" onClick={() => setAdding("has_property")}><House /> Broker has a flat</Button>
          <Button onClick={() => setAdding("needs_property")}><Plus /> Broker has a client</Button>
        </div>) : undefined} />
      {/* phone: two short rows (kind, then search + view + person) so the list starts on the first screen */}
      <div className="mb-3 flex flex-wrap items-center gap-2 sm:mb-4">
        <Segmented size={phone ? "sm" : "md"} className="w-full sm:w-auto" value={kind} onChange={setKind} options={[
          { value: "all", label: "All", icon: phone ? undefined : <Users /> },
          { value: "has_property", label: <><span className="sm:hidden">Has a flat</span><span className="hidden sm:inline">Broker has a flat</span>{c?.has_property ? <span className="tabular text-fg-subtle">{c.has_property}</span> : null}</>, icon: phone ? undefined : <Building2 /> },
          { value: "needs_property", label: <><span className="sm:hidden">Has a client</span><span className="hidden sm:inline">Broker has a client</span>{c?.needs_property ? <span className="tabular text-fg-subtle">{c.needs_property}</span> : null}</>, icon: phone ? undefined : <UserRound /> }]} />
        {!phone && <Segmented size="sm" value={view} onChange={setView} options={[
          { value: "open", label: <>Open{c?.open ? <span className="tabular text-fg-subtle">{c.open}</span> : null}</> },
          { value: "due", label: <>Follow-up due{c?.due ? <span className="tabular text-danger">{c.due}</span> : null}</> },
          { value: "closed", label: "Closed" }, { value: "all", label: "All" }]} />}
        <div className="flex w-full items-center gap-2 sm:ml-auto sm:w-auto">
          <Input className="h-8 min-w-0 flex-1 sm:w-56 sm:flex-none" placeholder={phone ? "Search" : "Search broker, area, BHK"} value={search} onChange={(e) => setSearch(e.target.value)} aria-label="Search" />
          {phone && <div className="w-[7.5rem] shrink-0"><NativeSelect size="sm" value={view} onChange={(e) => setView(e.target.value as View)} aria-label="Show">
            <option value="open">Open{c?.open ? ` (${c.open})` : ""}</option><option value="due">Due{c?.due ? ` (${c.due})` : ""}</option><option value="closed">Closed</option><option value="all">All</option></NativeSelect></div>}
          {!!d?.team.length && <div className="w-[7.5rem] shrink-0 sm:w-44"><NativeSelect size="sm" value={owner} onChange={(e) => setOwner(e.target.value)} aria-label="Looked after by">
            <option value="">Everyone</option>{d.team.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</NativeSelect></div>}
        </div>
      </div>
      {res.isError ? <ErrorState onRetry={() => res.refetch()} /> : !d ? <Skeleton className="h-72 rounded-2xl" /> : !items.length ? (
        <Card><EmptyState icon={<Handshake />} title={view === "due" ? "No follow-ups due" : view === "closed" ? "Nothing closed yet" : "No broker requirements yet"}
          description={view === "due" ? "Every open requirement's follow-up is later, or has none." : "When a broker calls with a flat to sell or rent out, or a client who needs a flat, put it here so it isn't lost."}
          action={add && view !== "due" ? <Button onClick={() => setAdding("needs_property")}><Plus /> Add requirement</Button> : undefined} /></Card>
      ) : (
        <Card className="overflow-hidden"><ul className="divide-y divide-border">
          {items.map((r) => <Row key={r.id} r={r} today={d.today} active={r.id === openId} onOpen={() => open(r.id)} />)}
        </ul></Card>
      )}
      <p className="mt-3 hidden items-center gap-1.5 text-xs text-fg-subtle sm:flex"><CalendarClock className="size-3.5" />A follow-up date puts a task in Today's Plan at 9 AM that day. Deal done or Dropped closes it.</p>
      <RequirementDrawer r={current} today={d?.today} onClose={() => open(null)} onEdit={() => current && setEditing(current)} onDelete={() => current && setDeleting(current)} />
      <RequirementDialog open={!!adding} onOpenChange={(o) => !o && setAdding(null)} kind={adding ?? "needs_property"} onSaved={(r) => open(r.id)} />
      <RequirementDialog open={!!editing} onOpenChange={(o) => !o && setEditing(null)} row={editing} />
      <ConfirmDialog open={!!deleting} onOpenChange={(o) => !o && setDeleting(null)} title="Delete this requirement?" confirmLabel="Delete"
        description={deleting ? `${deleting.broker_name}'s requirement, its updates and its follow-up task go away.` : ""}
        onConfirm={async () => { await api.delete(`${URL}/${deleting!.id}`); qc.invalidateQueries({ queryKey: KEY }); setDeleting(null); open(null); }} />
    </PageContainer>
  );
}
