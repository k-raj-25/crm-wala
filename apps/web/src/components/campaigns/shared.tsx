"use client";
import { useQuery } from "@tanstack/react-query";
import { Check, ChevronDown, ExternalLink, FileText, ImageIcon, Info, Phone, Reply, Search } from "lucide-react";
import * as React from "react";
import { Badge, Checkbox, Input, Popover, PopoverContent, PopoverTrigger, Tooltip, cn, formatDate } from "@crm/ui";
import { api } from "@/lib/api";

export type Health = { quality: "GREEN" | "YELLOW" | "RED" | null; limit_tier: string | null };
export type CampaignSettings = { daily_limit: number; quiet_start: number; quiet_end: number; gap_days: number; exclude_tags: string[]; price_marketing: number; price_utility: number; gst: number };
export type Overview = {
  connected: boolean; account_label: string | null; health: Health | null; settings: CampaignSettings; sent_today: number; quiet_now: boolean; timezone: string;
  campaigns: Record<string, number>; placeholders: Record<string, string>; languages: Record<string, string>;
};
export type Button_ = { type: "QUICK_REPLY" | "URL" | "PHONE_NUMBER"; text: string; url?: string; phone?: string };
export type FileRef = { id: string; filename: string; mime_type: string } | null;
export type CrmTemplate = {
  id: string; name: string; language: string; language_label: string; category: "MARKETING" | "UTILITY"; status: string; header_type: "TEXT" | "IMAGE" | "DOCUMENT" | null;
  header_text: string | null; header_file_id: string | null; header_file: FileRef; body: string; footer: string | null; buttons: Button_[]; examples: string[];
  meta_id: string | null; rejected_reason: string | null; editable: boolean; submitted_at: string | null; created_at: string;
};
export type ApprovedTemplate = {
  name: string; language: string; category: string | null; body: string; body_params: number; param_names: string[]; header: "TEXT" | "IMAGE" | "DOCUMENT" | "VIDEO" | null;
  header_text: string | null; footer: string | null; buttons: { type: string; text: string }[]; supported: boolean; crm_template_id: string | null; header_file: FileRef;
};
export type Templates = { crm: CrmTemplate[]; approved: ApprovedTemplate[]; error: string | null };
export type Audience = {
  entity: "leads" | "contacts" | "both"; statuses: string[]; sources: string[]; project_ids: string[]; areas: string[]; tags: string[]; owner_ids: string[]; intents: string[]; bhks: string[];
  budget_min: number | null; budget_max: number | null; created_days: number | null; consent: "allowed" | "allowed_or_recent"; recent_days: number; exclude_tags: string[]; skip_us: boolean;
  /** Off: only people ticked by hand or uploaded get it. */
  use_filters: boolean; picked_lead_ids: string[]; picked_contact_ids: string[];
  /** Uploaded numbers stay on the server; the page sees a count. Send `people: []` to remove the list. */
  upload: { files: string[]; agreed: boolean; count: number; people?: [] };
};
export type Counts = { total: number; sent: number; delivered: number; read: number; replied: number; failed?: number; opted_out?: number; skipped?: number; not_sent?: number; waiting: number };
/** Why people didn't get it, grouped, with what the owner can do about it. */
export type Reason = { status: "failed" | "skipped" | "opted_out"; code: number | null;  from_meta?: boolean; reason: string; count: number; tip: string };
export type FlowReport = {
  flow: { id: string | null; name: string | null }; sent: number; answered: number; handed_over: number; finished: number; waiting: number; followups_sent: number;
  steps: { id: string; name: string; opening: boolean; reached: number; followups_sent: number; options: { id: string; label: string; next: string | null; taps: number }[] }[];
};
export type Insights = { timeline: { unit: "hour" | "day"; points: { at: string; sent: number; delivered: number; read: number; replied: number }[] }; reasons: Reason[]; flow: FlowReport | null };
export type CampaignStatus = "draft" | "scheduled" | "sending" | "paused" | "done" | "cancelled";
export type Campaign = {
  ai?: { created: boolean; updated: boolean; at?: string; by?: string } | null; id: string; name: string; status: CampaignStatus; template: (Omit<ApprovedTemplate, "supported" | "crm_template_id" | "header_file">) | null; params: string[];
  flow_id?: string | null; flow_name?: string | null; flow?: boolean;
  header_file_id: string | null; header_file?: FileRef; audience: Audience; scheduled_at: string | null; started_at: string | null; finished_at: string | null; paused_reason: string | null;
  total: number; counts: Counts | null; spent?: number; estimate?: number; price_each?: number; note: string | null; receipts_note?: string | null; created_at: string; launched_by_name?: string | null;
};
export type Preview = {
  count: number; matched: number; count_allowed: number; count_allowed_or_recent: number; excluded: Record<string, number>; sample: string[]; cost: number; price_each: number; days: number;
  count_new: number; picked: number; picked_state: Record<string, number>; uploaded: number;
};

export const OVERVIEW_KEY = ["wa-campaigns", "overview"];
export const useOverview = () => useQuery({ queryKey: OVERVIEW_KEY, queryFn: () => api.get<Overview>("/api/v1/wa-campaigns/overview"), retry: false });
export const useCampaignTemplates = () => useQuery({ queryKey: ["wa-campaigns", "templates"], queryFn: () => api.get<Templates>("/api/v1/wa-campaigns/templates"), retry: false });

export const STATUS: Record<CampaignStatus, { label: string; tone: "neutral" | "success" | "warning" | "danger" | "info" | "primary" }> = {
  draft: { label: "Draft", tone: "neutral" }, scheduled: { label: "Scheduled", tone: "info" }, sending: { label: "Running", tone: "primary" },
  paused: { label: "Paused", tone: "warning" }, done: { label: "Finished", tone: "success" }, cancelled: { label: "Cancelled", tone: "neutral" },
};
/** One plain line under each status, for the list and the report. */
export const STATUS_HINT: Record<CampaignStatus, string> = {
  draft: "Not sent yet", scheduled: "Waiting for its start time", sending: "Messages are going out", paused: "Stopped for now, nothing is going out",
  done: "Everyone has had their turn", cancelled: "Stopped for good",
};
export const TEMPLATE_STATUS: Record<string, { label: string; tone: "neutral" | "success" | "warning" | "danger" | "info" }> = {
  draft: { label: "Draft", tone: "neutral" }, pending: { label: "In review at Meta", tone: "info" }, in_appeal: { label: "Appealed", tone: "info" },
  approved: { label: "Approved", tone: "success" }, rejected: { label: "Rejected", tone: "danger" }, paused: { label: "Paused by Meta", tone: "warning" },
  disabled: { label: "Disabled by Meta", tone: "danger" },
};
export const EXCLUDED: Record<string, string> = {
  no_consent: "Haven't allowed WhatsApp offers", stopped: "Asked to stop offers", tagged: "Tagged do-not-contact", no_phone: "No usable mobile number",
  us_number: "+1 numbers (Meta blocks offers to the US)", recent_campaign: "Got a campaign in the last few days", same_number: "Same number as someone already in",
};
export const QUALITY: Record<string, { label: string; tone: "success" | "warning" | "danger" }> = {
  GREEN: { label: "High", tone: "success" }, YELLOW: { label: "Medium", tone: "warning" }, RED: { label: "Low", tone: "danger" },
};
export const tierLabel = (t: string | null) => !t ? null : t === "TIER_UNLIMITED" || t === "UNLIMITED" ? "No limit" : `${t.replace(/^TIER_/, "").replace(/K$/, ",000")} people a day`;
export const nf = (n: number) => n.toLocaleString("en-IN");
export const rupees = (n: number) => `₹${n.toLocaleString("en-IN", { maximumFractionDigits: n < 10 ? 2 : 0 })}`;
export const hourLabel = (h: number) => (h === 0 || h === 24 ? "12 AM" : h === 12 ? "12 PM" : h < 12 ? `${h} AM` : `${h - 12} PM`);
export const pct = (a: number, b: number) => (b ? Math.round((a / b) * 100) : 0);
export const tplLabel = (name: string) => name.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

/** {{1}}-style blanks filled with what each person will see (placeholders swapped for sample values). */
export function fillBody(body: string, names: string[], values: string[]) {
  return body.replace(/\{\{\s*(\w+)\s*\}\}/g, (m, n) => { const i = names.indexOf(n); return i >= 0 && values[i]?.trim() ? values[i] : m; });
}
export const SAMPLE: Record<string, string> = { first_name: "Priya", name: "Priya Mehta", project: "Ireo Victory Valley", area: "Sector 67", rep_name: "Ravi", company: "your company" };
export const withSamples = (text: string, sample = SAMPLE) => text.replace(/\{\{\s*(\w+)\s*\}\}/g, (m, k) => sample[k] ?? m);

/** A WhatsApp-style bubble: header (photo, PDF or a bold line), the message, a grey footer and the buttons under it. */
export function PhonePreview({ header, headerText, headerFile, body, footer, buttons, className, fill }: {
  header: string | null; headerText?: string | null; headerFile?: string | null; body: string; footer?: string | null; buttons?: { type: string; text: string }[]; className?: string;
  /** Let the bubble use the whole preview width (template cards), instead of a phone-like 320px. */
  fill?: boolean;
}) {
  return (
    <div className={cn("rounded-2xl bg-[#efeae2] p-3 dark:bg-[#0b141a]", className)} aria-label="Message preview">
      <div className={fill ? "w-full" : "max-w-[320px]"}>
        <div className="overflow-hidden rounded-xl rounded-tl-sm bg-white text-[#111b21] shadow-xs dark:bg-[#202c33] dark:text-[#e9edef]">
          {header === "IMAGE" && <div className="flex aspect-[1.9] items-center justify-center bg-[#d1d7db] text-[#54656f] dark:bg-[#2a3942] dark:text-[#8696a0]"><ImageIcon className="size-8" /><span className="sr-only">Photo</span></div>}
          {header === "VIDEO" && <div className="flex aspect-[1.9] items-center justify-center bg-[#d1d7db] text-xs text-[#54656f] dark:bg-[#2a3942]">Video</div>}
          {header === "DOCUMENT" && <div className="m-1.5 flex items-center gap-2 rounded-lg bg-[#f0f2f5] px-3 py-2.5 text-[0.8125rem] dark:bg-[#111b21]"><FileText className="size-5 shrink-0 text-[#e53935]" /><span className="truncate">{headerFile || "Brochure.pdf"}</span></div>}
          <div className="px-3 pb-1.5 pt-2">
            {header === "TEXT" && headerText && <p className="mb-1 font-semibold">{headerText}</p>}
            <p translate="no" className="whitespace-pre-wrap break-words text-[0.875rem] leading-snug">{body || <span className="opacity-50">Your message shows here.</span>}</p>
            {footer && <p className="mt-1 text-[0.75rem] text-[#667781] dark:text-[#8696a0]">{footer}</p>}
            <p className="mt-0.5 text-right text-[0.6875rem] text-[#667781] dark:text-[#8696a0]">10:30 AM</p>
          </div>
          {!!buttons?.length && <div className="divide-y divide-[#e9edef] border-t border-[#e9edef] dark:divide-[#2a3942] dark:border-[#2a3942]">
            {buttons.map((b, i) => (
              <p key={i} className="flex items-center justify-center gap-1.5 py-2 text-[0.8125rem] font-medium text-[#027eb5] dark:text-[#53bdeb]">
                {b.type === "URL" ? <ExternalLink className="size-3.5" /> : b.type === "PHONE_NUMBER" ? <Phone className="size-3.5" /> : <Reply className="size-3.5" />}{b.text}
              </p>))}
          </div>}
        </div>
      </div>
    </div>
  );
}

/** A compact "pick any of these" filter: the trigger says how many are picked; the popover has search and ticks. */
export function MultiPick({ label, options, value, onChange, empty = "Any" }: {
  label: string; options: { value: string; label: string }[]; value: string[]; onChange: (v: string[]) => void; empty?: string;
}) {
  const [q, setQ] = React.useState("");
  const shown = options.filter((o) => o.label.toLowerCase().includes(q.trim().toLowerCase())).slice(0, 200);
  const names = value.map((v) => options.find((o) => o.value === v)?.label ?? v);
  const flip = (v: string) => onChange(value.includes(v) ? value.filter((x) => x !== v) : [...value, v]);
  return (
    <Popover>
      <PopoverTrigger asChild>
        <button type="button" aria-label={`${label}: ${names.length ? names.join(", ") : empty}`}
          className={cn("flex h-9 w-full min-w-0 items-center gap-2 rounded-md border bg-surface px-3 text-left text-sm shadow-xs hover:border-border-strong", value.length ? "border-primary/60" : "border-border")}>
          <span className="shrink-0 text-fg-muted">{label}</span>
          <span className={cn("min-w-0 flex-1 truncate text-right", value.length ? "font-medium text-fg" : "text-fg-subtle")}>{names.length === 0 ? empty : names.length <= 2 ? names.join(", ") : `${names.length} picked`}</span>
          <ChevronDown className="size-4 shrink-0 text-fg-subtle" />
        </button>
      </PopoverTrigger>
      <PopoverContent className="w-72 p-2" align="start">
        {options.length > 8 && <div className="mb-2"><Input className="h-8" icon={<Search />} placeholder="Search…" value={q} onChange={(e) => setQ(e.target.value)} aria-label={`Search ${label}`} /></div>}
        <div className="max-h-64 overflow-y-auto">
          {!shown.length ? <p className="px-2 py-3 text-center text-xs text-fg-muted">Nothing to pick yet.</p> : shown.map((o) => (
            <label key={o.value} className="flex cursor-pointer items-center gap-2.5 rounded-md px-2 py-1.5 text-sm hover:bg-surface-hover">
              <Checkbox checked={value.includes(o.value)} onCheckedChange={() => flip(o.value)} aria-label={o.label} /><span className="min-w-0 flex-1 truncate">{o.label}</span>
            </label>))}
        </div>
        {value.length > 0 && <button type="button" onClick={() => onChange([])} className="mt-1 w-full rounded-md px-2 py-1.5 text-left text-xs text-primary hover:bg-surface-hover">Clear</button>}
      </PopoverContent>
    </Popover>
  );
}

export function StatusBadge({ status }: { status: CampaignStatus }) {
  const s = STATUS[status];
  return <Badge tone={s.tone} dot={status === "sending"} title={STATUS_HINT[status]}>{s.label}</Badge>;
}

/** "When" in words for a campaign: goes out / started / finished / created. */
export function whenLine(c: Pick<Campaign, "status" | "scheduled_at" | "finished_at" | "started_at" | "created_at">) {
  return c.status === "scheduled" && c.scheduled_at ? `Goes out ${formatDate(c.scheduled_at, "datetime")}` : c.finished_at ? `Finished ${formatDate(c.finished_at, "datetime")}`
    : c.started_at ? `Started ${formatDate(c.started_at, "datetime")}` : `Created ${formatDate(c.created_at)}`;
}

/** The colours of each step, same everywhere: one blue ramp for how far the message got, green for replies. */
export const STEP_COLOR = { sent: "var(--seq-5)", delivered: "var(--seq-4)", read: "var(--seq-3)", replied: "var(--success)", failed: "var(--danger)", opted_out: "var(--warning)" } as const;

/** A thin bar of how far a campaign's messages got: replied, read, delivered, sent, stopped offers, couldn't be delivered, skipped; the empty rest is waiting.
 *  People who replied STOP count as stopped, not replied, so each person sits in one piece (close enough for a glance; the numbers say the exact counts). */
export function JourneyBar({ n, className }: { n: Counts; className?: string }) {
  const total = n.total || 1;
  const failed = n.failed ?? n.not_sent ?? 0, stopped = n.opted_out ?? 0, skipped = n.skipped ?? 0;
  const parts = [
    { k: "replied", v: Math.max(n.replied - stopped, 0), c: STEP_COLOR.replied, l: "Replied" },
    { k: "read", v: Math.max(n.read - n.replied, 0), c: STEP_COLOR.read, l: "Read" },
    { k: "delivered", v: Math.max(n.delivered - n.read - stopped, 0), c: STEP_COLOR.delivered, l: "Delivered" },
    { k: "sent", v: Math.max(n.sent - n.delivered - failed, 0), c: STEP_COLOR.sent, l: "Sent, not yet delivered" },
    { k: "opted_out", v: stopped, c: STEP_COLOR.opted_out, l: "Stopped offers" },
    { k: "failed", v: failed, c: STEP_COLOR.failed, l: "Couldn't be delivered" },
    { k: "skipped", v: skipped, c: "var(--border-strong)", l: "Skipped" },
  ];
  return (
    <div className={cn("flex h-2 w-full gap-px overflow-hidden rounded-full bg-bg-subtle", className)} role="img"
      aria-label={parts.filter((p) => p.v > 0).map((p) => `${p.l} ${p.v}`).join(", ") || "Nothing sent yet"}>
      {parts.map((p) => p.v > 0 && <span key={p.k} className="h-full" style={{ width: `${(p.v / total) * 100}%`, background: p.c }} />)}
    </div>
  );
}

export function Stat({ label, value, sub, tone, hint }: { label: string; value: React.ReactNode; sub?: React.ReactNode; tone?: "success" | "danger" | "warning"; hint?: string }) {
  return (
    <div className="min-w-0 rounded-xl border border-border px-4 py-3">
      <p className="flex items-center gap-1 truncate text-xs text-fg-muted">{label}
        {hint && <Tooltip content={hint}><button type="button" aria-label={hint} className="text-fg-subtle hover:text-fg-muted"><Info className="size-3.5" /></button></Tooltip>}</p>
      <p className={cn("mt-0.5 text-xl font-semibold tabular", tone === "success" && "text-success", tone === "danger" && "text-danger", tone === "warning" && "text-warning")}>{value}</p>
      {sub && <p className="text-xs text-fg-subtle">{sub}</p>}
    </div>
  );
}

export const Tick = () => <Check className="size-3.5" />;
