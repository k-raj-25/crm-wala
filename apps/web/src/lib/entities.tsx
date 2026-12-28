import { Mail } from "lucide-react";
import { AiMarkBadge } from "@/components/ai/ai-mark";
import Link from "next/link";
import { Badge, formatMoney, formatMoneyCompact } from "@crm/ui";
import { Ago, DueCell, InlineOwner, LeadStatus, Muted, NameCell, ScorePill, StageSelect, TagList } from "@/components/list/cells";
import type { EntityConfig } from "@/components/list/types";
import { PhoneText } from "@/components/records/phone-field";
import { NextActionChip } from "@/components/leads/next-action";
import { FirstCallChip } from "@/components/leads/first-call";
import { INTENTS, SOURCES, label } from "./constants";
import { money } from "./realestate";

const owner = { key: "owner", width: 160, label: "Owner", filter: ["owner_id"], render: (r: any, c: any) => <InlineOwner value={r.owner_id} owner={r.owner} disabled={!c.canEdit} onChange={(id) => c.update(r.id, { owner_id: id })} /> }; // eslint-disable-line @typescript-eslint/no-explicit-any
const created = { key: "created_at", width: 130, label: "Created", sort: "created_at", filter: ["created_at"], render: (r: any) => <Ago iso={r.created_at} />, defaultVisible: false }; // eslint-disable-line @typescript-eslint/no-explicit-any

export const LEADS: EntityConfig = {
  key: "leads", title: "Leads", singular: "lead", entityType: "lead", endpoint: "/api/v1/leads", perm: "leads.read", createKind: "lead", importAs: "leads", defaultSort: "-created_at", bulk: ["assign", "tags", "status", "consent", "delete"],
  searchPlaceholder: "Search leads by name, phone or email…", href: (r) => `/app/leads/${r.id}`,
  empty: { title: "No leads yet", description: "Add your first enquiry — who they are, what they want and their budget — and we'll show you the flats that fit." },
  columns: [
    { key: "name", width: 220, label: "Name", sort: "name", render: (r) => <span className="flex items-center gap-1.5"><NameCell name={r.name} sub={r.email} href={`/app/leads/${r.id}`} /><AiMarkBadge ai={r.ai} compact /></span> },
    { key: "next_action", width: 230, label: "Do next", render: (r) => <NextActionChip a={r.next_action} /> },
    { key: "first_call", width: 140, label: "First call", feature: "reminders", filter: ["first_call"], render: (r) => <FirstCallChip fc={r.first_call} /> },
    { key: "wants", width: 200, label: "Looking for", filter: ["intent", "bhk"], render: (r) => <div className="min-w-[130px] max-w-[220px]"><div className="truncate text-[0.8125rem]">{[INTENTS.find((i) => i[0] === r.intent)?.[1]?.replace("Wants to ", "").replace(/^./, (c: string) => c.toUpperCase()), r.bhk].filter(Boolean).join(" · ") || "—"}</div>{(r.project_name || r.location) && <div className="truncate text-xs text-fg-subtle">{r.project_name ?? r.location}</div>}</div> },
    { key: "budget", width: 170, label: "Budget", filter: ["budget_max"], sort: "budget_max", render: (r) => <span className="tabular text-[0.8125rem]">{r.budget_min || r.budget_max ? `${r.budget_min ? money(r.budget_min) + " – " : "up to "}${money(r.budget_max)}`.replace("up to —", "") : "—"}</span> },
    { key: "status", width: 150, label: "Status", filter: ["status"], sort: "status", render: (r, c) => <LeadStatus value={r.status} disabled={!c.canEdit} onChange={(s) => c.update(r.id, { status: s })} /> },
    { key: "score", width: 90, label: "Score", filter: ["score"], sort: "score", render: (r) => <ScorePill score={r.score} />, defaultVisible: false },
    { key: "source", width: 130, label: "Source", filter: ["source"], sort: "source", render: (r) => <Muted>{label(r.source)}</Muted> },
    owner,
    { key: "tags", width: 180, label: "Tags", feature: "advanced_permissions", filter: ["tags"], render: (r) => <TagList tags={r.tags} />, defaultVisible: false },
    { key: "next_follow_up_at", width: 150, label: "Next follow-up", filter: ["follow_up"], sort: "next_follow_up_at", render: (r) => <DueCell iso={r.next_follow_up_at} done={["converted", "lost", "unqualified"].includes(r.status)} /> },
    { key: "age", width: 150, label: "Lead age", render: (r) => <span className="block leading-tight tabular"><span className="block">{r.age_days === 1 ? "1 day" : `${r.age_days} days`}</span><span className="block text-xs text-fg-muted">{!r.contacted_at ? "Not contacted" : r.contacted_days === 1 ? "1 working day" : `${r.contacted_days} working days`}</span></span> },
    { key: "last_contacted_at", width: 140, label: "Last contacted", filter: ["last_contacted_at"], sort: "last_contacted_at", render: (r) => <Ago iso={r.last_contacted_at} />, defaultVisible: false },
    { key: "phone", width: 150, label: "Phone", render: (r) => <Muted>{r.phone}</Muted>, defaultVisible: false },
    { key: "location", width: 170, label: "Location", filter: ["place"], render: (r) => <Muted>{r.location}</Muted>, defaultVisible: false },
    created,
  ],
  filters: [
    { kind: "multi", param: "status", label: "Status", from: "statuses" }, { kind: "multi", param: "owner_id", label: "Owner", from: "members" },
    { kind: "place", param: "place", label: "Location and project" },
    { kind: "multi", param: "intent", label: "Looking to", options: INTENTS.map(([v, l]) => ({ value: v, label: l.replace("Wants to ", "").replace(/^\w/, (c) => c.toUpperCase()) })) }, { kind: "multi", param: "bhk", label: "Size", options: ["1 BHK", "2 BHK", "3 BHK", "4 BHK", "5 BHK"].map((v) => ({ value: v, label: v })) },
    { kind: "range", param: "budget_max", label: "Budget (₹)", money: true },
    { kind: "multi", param: "source", label: "Source", options: SOURCES.map((s) => ({ value: s, label: label(s) })) }, { kind: "multi", param: "tags", label: "Tags", from: "tags" },
    { kind: "range", param: "score", label: "Lead score" }, { kind: "select", param: "follow_up", label: "Follow-up", options: [{ value: "overdue", label: "Overdue" }, { value: "today", label: "Due today" }, { value: "upcoming", label: "Upcoming" }, { value: "none", label: "None scheduled" }] },
    { kind: "select", param: "first_call", label: "First call", options: [{ value: "pending", label: "Waiting for a call" }, { value: "missed", label: "Late, not called yet" }, { value: "met", label: "Called in time" }] },
    { kind: "date", param: "created_at", label: "Created" },
  ],
  defaultViews: [
    { id: "all", name: "All leads", params: {} }, { id: "mine", name: "My leads", params: { owner_id: "me" } }, { id: "hot", name: "Hot leads", params: { score_min: "70" } },
    { id: "buyers", name: "Buyers", params: { intent: "buy" } }, { id: "renters", name: "Renters", params: { intent: "rent" } }, { id: "investors", name: "Investors", params: { intent: "invest" } },
    { id: "followup", name: "Overdue follow-ups", params: { follow_up: "overdue" } }, { id: "stale", name: "Not contacted in 7 days", params: { stale_days: "7" } }, { id: "new", name: "New this week", params: { created_at_from: "date:7" } },
    { id: "first_call_late", name: "First call late", params: { first_call: "missed" } },
  ],
  mobile: (r) => ({ title: r.name, subtitle: [INTENTS.find((i) => i[0] === r.intent)?.[1], r.bhk, r.budget_max ? `up to ${money(r.budget_max)}` : null].filter(Boolean).join(" · ") || r.email, meta: <ScorePill score={r.score} /> }),
};

export const CONTACTS: EntityConfig = {
  key: "contacts", title: "Clients", singular: "client", entityType: "contact", endpoint: "/api/v1/contacts", perm: "contacts.read", createKind: "contact", importAs: "contacts", defaultSort: "-created_at", bulk: ["assign", "tags", "consent", "delete"],
  searchPlaceholder: "Search clients by name, phone or email…", href: (r) => `/app/contacts/${r.id}`,
  empty: { title: "No clients yet", description: "Flat owners, buyers and tenants live here. Add one, or import them from a spreadsheet." },
  columns: [
    { key: "name", width: 220, label: "Name", sort: "name", render: (r) => <span className="flex items-center gap-1.5"><NameCell name={r.name} sub={r.job_title} avatar={r.avatar_url} href={`/app/contacts/${r.id}`} /><AiMarkBadge ai={r.ai} compact /></span> },
    { key: "company", label: "Company", defaultVisible: false, render: (r) => r.company ? <Link href={`/app/companies/${r.company.id}`} className="text-[0.8125rem] hover:text-primary">{r.company.name}</Link> : <Muted /> },
    { key: "email", label: "Email", sort: "email", render: (r) => r.email ? <a href={`mailto:${r.email}`} className="inline-flex items-center gap-1.5 text-[0.8125rem] text-fg-muted hover:text-primary"><Mail className="size-3.5" />{r.email}</a> : <Muted /> },
    { key: "phone", label: "Phone", render: (r) => r.phone ? <PhoneText value={r.phone} className="inline-flex items-center text-[0.8125rem] text-fg-muted hover:text-primary" /> : <Muted /> },
    owner, { key: "tags", label: "Tags", filter: ["tags"], render: (r) => <TagList tags={r.tags} /> },
    { key: "last_activity_at", label: "Last activity", sort: "last_activity_at", render: (r) => <Ago iso={r.last_activity_at} /> }, created,
  ],
  filters: [{ kind: "multi", param: "owner_id", label: "Owner", from: "members" }, { kind: "multi", param: "tags", label: "Tags", from: "tags" }, { kind: "date", param: "created_at", label: "Created" }, { kind: "date", param: "last_contacted_at", label: "Last contacted" }],
  defaultViews: [{ id: "all", name: "All clients", params: {} }, { id: "mine", name: "My clients", params: { owner_id: "me" } }, { id: "new", name: "Added this month", params: { created_at_from: "date:30" } }],
  mobile: (r) => ({ title: r.name, subtitle: [r.job_title, r.company?.name].filter(Boolean).join(" · ") || r.email }),
};

const YES_NO = (yes: string, no: string) => [{ value: "yes", label: yes }, { value: "no", label: no }];
export const COMPANIES: EntityConfig = {
  key: "companies", title: "Builders", singular: "builder", entityType: "company", endpoint: "/api/v1/companies", perm: "companies.read", createKind: "company", importAs: "companies", defaultSort: "name", bulk: ["assign", "tags", "delete"],
  searchPlaceholder: "Search builders and developers…", href: (r) => `/app/companies/${r.id}`,
  empty: { title: "No builders yet", description: "Keep track of the developers and companies whose projects you sell." },
  columns: [
    { key: "name", width: 220, label: "Builder", sort: "name", render: (r) => <span className="flex items-center gap-1.5"><NameCell name={r.name} sub={r.website?.replace(/^https?:\/\//, "")} href={`/app/companies/${r.id}`} square /><AiMarkBadge ai={r.ai} compact /></span> },
    { key: "industry", label: "Industry", sort: "industry", render: (r) => <Muted>{r.industry}</Muted> }, { key: "size", label: "Size", sort: "size", render: (r) => <Muted>{r.size}</Muted> },
    { key: "location", label: "Location", filter: ["location"], render: (r) => <Muted>{r.location}</Muted> },
    { key: "projects", label: "Projects", filter: ["has_projects"], render: (r) => r.projects_count ? <span className="tabular text-[0.8125rem]">{r.projects_count}</span> : <Muted /> },
    { key: "contacts", label: "Clients", render: (r) => <span className="tabular text-[0.8125rem]">{r.contacts_count}</span> },
    { key: "deals", label: "Open deals", render: (r) => r.open_deals_count ? <span className="text-[0.8125rem]"><span className="tabular font-medium">{formatMoneyCompact(r.open_deals_value)}</span> <span className="text-fg-subtle">· {r.open_deals_count}</span></span> : <Muted /> },
    owner, { key: "tags", label: "Tags", filter: ["tags"], render: (r) => <TagList tags={r.tags} />, defaultVisible: false }, { key: "last_activity_at", label: "Last activity", sort: "last_activity_at", render: (r) => <Ago iso={r.last_activity_at} /> },
  ],
  filters: [
    { kind: "multi", param: "industry", label: "Industry", from: "builder_industries" }, { kind: "multi", param: "size", label: "Size", from: "builder_sizes" },
    { kind: "multi", param: "location", label: "Location", from: "builder_locations" }, { kind: "select", param: "has_projects", label: "Projects in the CRM", options: YES_NO("Has projects", "No projects yet") },
    { kind: "select", param: "has_deals", label: "Open deals", options: YES_NO("Has open deals", "No open deals") }, { kind: "select", param: "has_clients", label: "Clients", options: YES_NO("Has clients", "No clients") },
    { kind: "select", param: "has_website", label: "Website", options: YES_NO("Has a website", "No website") },
    { kind: "multi", param: "owner_id", label: "Owner", from: "members" }, { kind: "multi", param: "tags", label: "Tags", from: "tags" },
    { kind: "range", param: "annual_revenue", label: "Annual revenue (₹)", money: true }, { kind: "date", param: "last_activity_at", label: "Last activity" }, { kind: "date", param: "created_at", label: "Added" },
  ],
  defaultViews: [{ id: "all", name: "All builders", params: {} }, { id: "mine", name: "My builders", params: { owner_id: "me" } }, { id: "projects", name: "With projects", params: { has_projects: "yes" } }, { id: "deals", name: "With open deals", params: { has_deals: "yes" } }],
  mobile: (r) => ({ title: r.name, subtitle: [r.industry, r.location, r.projects_count ? `${r.projects_count} project${r.projects_count === 1 ? "" : "s"}` : null].filter(Boolean).join(" · "), meta: r.open_deals_count ? <Badge tone="primary">{formatMoneyCompact(r.open_deals_value)}</Badge> : null }),
};

const PRIO: Record<string, "neutral" | "info" | "warning" | "danger"> = { low: "neutral", medium: "info", high: "warning", urgent: "danger" };
export const DEALS: EntityConfig = {
  key: "deals", title: "Deals", singular: "deal", entityType: "deal", endpoint: "/api/v1/deals", perm: "deals.read", createKind: "deal", importAs: "deals", defaultSort: "-created_at", bulk: ["assign", "tags", "delete"],
  searchPlaceholder: "Search deals…", href: (r) => `/app/deals/${r.id}`,
  empty: { title: "No deals yet", description: "Start a deal when a client is serious about a flat, then move it from enquiry to closed." },
  columns: [
    { key: "name", width: 220, label: "Deal", sort: "name", render: (r) => <span className="flex items-center gap-1.5"><NameCell name={r.name} sub={r.unit?.label ?? r.company?.name} href={`/app/deals/${r.id}`} square /><AiMarkBadge ai={r.ai} compact /></span> },
    { key: "value", label: "Value", filter: ["value"], sort: "value", align: "right", render: (r) => <span className="tabular text-[0.8125rem] font-semibold">{formatMoney(r.value, r.currency)}</span> },
    { key: "stage", label: "Stage", filter: ["stage_id", "status"], render: (r, c) => <StageSelect deal={r as never} disabled={!c.canEdit || r.status !== "open"} onChange={(s) => c.update(r.id, { stage_id: s })} /> },
    { key: "probability", label: "Prob.", sort: "probability", render: (r) => <span className="tabular text-[0.8125rem] text-fg-muted">{r.probability}%</span> },
    { key: "expected_close_date", label: "Expected close", filter: ["expected_close_date"], sort: "expected_close_date", render: (r) => <DueCell iso={r.expected_close_date ? r.expected_close_date + "T00:00:00" : null} done={r.status !== "open"} /> },
    { key: "contact", label: "Client", render: (r) => r.contact ? <Link href={`/app/contacts/${r.contact.id}`} className="text-[0.8125rem] hover:text-primary">{r.contact.name}</Link> : <Muted />, defaultVisible: false },
    owner, { key: "priority", label: "Priority", filter: ["priority"], render: (r) => <Badge tone={PRIO[r.priority]}>{label(r.priority)}</Badge> },
    { key: "tags", label: "Tags", filter: ["tags"], render: (r) => <TagList tags={r.tags} />, defaultVisible: false }, created,
  ],
  filters: [
    { kind: "select", param: "status", label: "Status", options: [{ value: "open", label: "Open" }, { value: "won", label: "Won" }, { value: "lost", label: "Lost" }] }, { kind: "multi", param: "stage_id", label: "Stage", from: "stages" },
    { kind: "multi", param: "owner_id", label: "Owner", from: "members" }, { kind: "multi", param: "priority", label: "Priority", options: ["low", "medium", "high", "urgent"].map((p) => ({ value: p, label: label(p) })) },
    { kind: "multi", param: "tags", label: "Tags", from: "tags" }, { kind: "range", param: "value", label: "Deal value" }, { kind: "date", param: "expected_close_date", label: "Expected close" },
  ],
  defaultViews: [
    { id: "all", name: "All deals", params: {} }, { id: "open", name: "Open", params: { status: "open" } }, { id: "mine", name: "My deals", params: { owner_id: "me", status: "open" } },
    { id: "closing", name: "Closing this month", params: { closing: "this_month" } }, { id: "stalled", name: "Stalled 14+ days", params: { stale_days: "14" } }, { id: "won", name: "Won", params: { status: "won" } }, { id: "lost", name: "Lost", params: { status: "lost" } },
  ],
  mobile: (r) => ({ title: r.name, subtitle: `${r.unit?.label?.split(" · ")[0] ? "Unit " + r.unit.label.split(" · ")[0] : r.company?.name ?? "—"} · ${r.stage.name}`, meta: <span className="tabular text-sm font-semibold">{formatMoneyCompact(r.value, r.currency)}</span> }),
};
