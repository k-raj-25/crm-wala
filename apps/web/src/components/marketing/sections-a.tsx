"use client";
import { AnimatePresence, motion } from "framer-motion";
import { BarChart3, CalendarDays, Kanban, Mail, Phone, ShieldCheck, Target, Users, Workflow, Zap, Building2, Handshake, CheckCircle2, Clock } from "lucide-react";
import { useState } from "react";
import { Avatar, Badge, Segmented, cn } from "@crm/ui";
import { TowerArt, MatchArt, HoldArt, VisitArt, CloseArt } from "./panel-art";
import { Container, Reveal, Section, UnitTile, Window } from "./primitives";

export function TrustedBy() {
  return (
    <section className="border-t border-border py-8" aria-label="Who it's for">
      <Container>
        <p className="text-pretty text-[15px] leading-relaxed text-fg-muted">Made for people who sell and rent property: <span className="text-fg">independent agents, brokerage teams, channel partners, developer sales desks, rental specialists and property consultants.</span></p>
      </Container>
    </section>
  );
}

const BENEFITS = [
  { icon: Building2, title: "See the whole building", body: "Every tower, floor and flat drawn the way you see it. Vacant, listed, held, sold or rented, each in its own colour.", art: TowerArt },
  { icon: Target, title: "Match clients to flats", body: "Note a client's budget and size once. CRM Wala shows the flats that fit, and the clients who fit a flat.", art: MatchArt },
  { icon: Clock, title: "Hold with a countdown", body: "Hold a flat for a client for 24 hours or a week. It returns to stock by itself when time runs out.", art: HoldArt },
  { icon: CalendarDays, title: "Never miss a site visit", body: "Schedule visits against the exact flat. Today's visits and follow-ups sit on your home screen.", art: VisitArt },
  { icon: Handshake, title: "Close with one drag", body: "Move a deal to Closed and the flat turns sold on the building. No double entry, ever.", art: CloseArt },
];
/** Five dark panels side by side; the one you point at (or tap) opens wide, the rest fold into slim numbered strips. Stacks as rows on phones. */
export function Benefits() {
  const [active, setActive] = useState(2);
  return (
    <Section id="why" title="Built around flats, not tickets" subtitle="Most CRMs are made for software sales and have to be learned. CRM Wala speaks real estate, so the next step is obvious.">
      <Reveal>
        <div className="flex h-[680px] flex-col gap-2 md:h-[500px] md:flex-row">
          {BENEFITS.map((b, i) => {
            const on = i === active;
            return (
              <button key={b.title} type="button" aria-expanded={on} aria-label={`${b.title}. ${b.body}`}
                onMouseEnter={() => setActive(i)} onFocus={() => setActive(i)} onClick={() => setActive(i)}
                className="group relative min-h-0 min-w-0 basis-0 overflow-hidden rounded-[16px] border border-border bg-surface text-left transition-[flex-grow,border-color] duration-500 ease-[cubic-bezier(0.22,1,0.36,1)] hover:border-border-strong focus-visible:outline-offset-4"
                style={{ flexGrow: on ? 6 : 1 }}>
                <div className={cn("absolute inset-x-0 top-0 bottom-32 transition-opacity duration-500", on ? "opacity-100" : "opacity-0")}><b.art /></div>
                <span className={cn("absolute left-4 top-[18px] font-mono text-[12px] tabular transition-colors duration-300 md:top-4", on ? "text-fg" : "text-fg-subtle")}>{String(i + 1).padStart(2, "0")}</span>
                {/* folded: a slim strip shows just the number and the icon (rows on phones also show the title) */}
                <span className={cn("absolute left-12 top-4 text-sm text-fg-muted transition-opacity duration-300 md:hidden", on && "opacity-0")}>{b.title}</span>
                <b.icon className={cn("absolute right-4 top-4 size-4 text-fg-subtle transition-opacity duration-300 md:bottom-5 md:left-1/2 md:right-auto md:top-auto md:-translate-x-1/2", on && "opacity-0")} strokeWidth={1.5} />
                {/* opened: caption and label fade in once the panel has room */}
                <div className={cn("absolute inset-x-0 bottom-0 h-32 border-t border-border bg-surface p-5 transition-opacity", on ? "opacity-100 delay-200 duration-300" : "pointer-events-none opacity-0 duration-150")}>
                  <p className="flex items-center gap-2 whitespace-nowrap text-[15px] font-medium text-fg"><b.icon className="size-4 text-fg-subtle" strokeWidth={1.5} />{b.title}</p>
                  <p className="mt-2 max-w-md text-pretty text-sm leading-relaxed text-fg-muted md:min-w-[320px]">{b.body}</p>
                </div>
              </button>
            );
          })}
        </div>
      </Reveal>
    </Section>
  );
}

function PreviewBuilding() {
  const rows = ["vrvs", "ovrv", "vsvr", "vvhv", "rvvs", "bvdv"];
  const C: Record<string, string> = { v: "#dfe5ee", s: "#dc2626", r: "#15803d", o: "#f59e0b", h: "#7c3aed", b: "#2563eb", d: "#334155" };
  const ink: Record<string, string> = { v: "#3b4558", o: "#3a2100" };
  return (
    <div className="grid gap-4 p-4 sm:grid-cols-[1.2fr_1fr]">
      <div className="rounded-[12px] border border-border bg-[var(--frame)] p-2">
        {rows.map((r, ri) => (
          <div key={ri} className="grid grid-cols-[28px_1fr] items-center gap-2 border-b-4 border-[var(--slab)] py-[3px] last:border-0"><span className="text-right font-mono text-[11px] text-fg-muted">{String(rows.length - ri).padStart(2, "0")}</span>
            <div className="grid grid-cols-4 gap-1.5">{r.split("").map((c, i) => <span key={i} className="flex h-8 items-center rounded-[6px] px-1.5 font-mono text-[11px] font-medium tabular" style={{ background: C[c], color: ink[c] ?? "#fff", boxShadow: "inset 0 -3px 0 rgba(0,0,0,.14)" }}>{rows.length - ri}0{i + 1}</span>)}</div></div>
        ))}
      </div>
      <div className="space-y-2">
        {[["Available", "12", "#dfe5ee"], ["On hold", "2", "#7c3aed"], ["Sold or rented", "9", "#15803d"]].map(([a, b, c]) => <div key={a} className="rounded-[12px] border border-border bg-surface p-4"><p className="flex items-center gap-2 text-[13px] text-fg-muted"><span className="size-2 rounded-full" style={{ background: c }} />{a}</p><p className="mt-2 text-[28px] font-medium leading-none tabular">{b}</p></div>)}
        <div className="rounded-[12px] border border-border bg-surface p-4 text-sm"><p className="flex items-center gap-2"><UnitTile n="304" bg="#dfe5ee" ink="#3b4558" /><span>3 BHK · ₹2.4 Cr</span></p><p className="mt-2 text-[13px] text-fg-muted">3 clients may want this</p></div>
      </div>
    </div>
  );
}
function PreviewToday() {
  return (
    <div className="grid gap-3 p-4 sm:grid-cols-3">
      {[["Site visits today", "3", "next at 4:00 PM"], ["Follow-ups due", "7", "2 overdue"], ["Holds ending", "2", "within 24 hours"]].map(([a, b, c]) => <div key={a} className="rounded-[12px] border border-border bg-surface p-4"><p className="text-[13px] text-fg-muted">{a}</p><p className="mt-2 text-[28px] font-medium leading-none tabular">{b}</p><p className="mt-2 text-[12px] text-fg-subtle">{c}</p></div>)}
      <div className="rounded-[12px] border border-border bg-surface p-4 sm:col-span-3">
        <p className="mb-3 text-sm font-medium">Needs your attention</p>
        {[["Call back Mohit Agarwal about the 4 BHK", "Today · High", "warning"], ["Hold on Unit 603 ends in 5 hours", "Mehta family", "danger"], ["Send brochure to Lakshmi Pillai", "Overdue by 1 day", "danger"]].map(([t, s, tone]) => (
          <div key={t} className="flex items-center justify-between gap-3 border-t border-border py-2.5 first:border-0 first:pt-0"><span className="flex items-center gap-2.5 text-sm"><span className="size-4 rounded-full border border-border-strong" />{t}</span><Badge tone={tone as "warning" | "danger"}>{s}</Badge></div>
        ))}
      </div>
    </div>
  );
}
function PreviewPipeline() {
  const cols = [["Site visit", [["Gautam Bhatt — Unit 802", "₹1.73Cr"], ["Aarti Desai — Unit 1004", "₹3.42Cr"]]], ["Negotiation", [["Lakshmi Pillai — Unit 603", "₹2.41Cr"], ["Rohan Bose — Unit 404", "₹2.53Cr"]]], ["Token paid", [["Siddharth Rao — Unit 401", "₹2.53Cr"]]]] as const;
  return (
    <div className="grid gap-3 p-4 sm:grid-cols-3">
      {cols.map(([n, deals]) => (
        <div key={n} className="rounded-[12px] bg-bg-subtle p-2">
          <p className="mb-2 flex justify-between px-1 text-[13px] text-fg-muted"><span>{n}</span><span className="font-mono text-[12px] tabular text-fg-subtle">{deals.length}</span></p>
          <div className="space-y-2">{deals.map(([d, v]) => <div key={d} className="rounded-[8px] border border-border bg-surface p-3 transition-colors hover:border-border-strong"><p className="text-sm">{d}</p><div className="mt-2 flex items-center justify-between"><span className="tabular text-sm text-fg">{v}</span><Avatar name={d} size={20} /></div></div>)}</div>
        </div>
      ))}
    </div>
  );
}
function PreviewContact() {
  return (
    <div className="grid gap-4 p-4 sm:grid-cols-[220px_1fr]">
      <div className="rounded-[12px] border border-border bg-surface p-4 text-center"><Avatar name="Lakshmi Pillai" size={56} className="mx-auto" /><p className="mt-3 font-medium">Lakshmi Pillai</p><p className="text-xs text-fg-muted">Buying · 3 BHK · up to ₹3 Cr</p><div className="mt-3 flex justify-center gap-2"><Badge>First-time buyer</Badge><Badge tone="warning">Hot</Badge></div></div>
      <div className="rounded-[12px] border border-border bg-surface p-4">
        {[[Mail, "Brochure sent: Ireo Victory Valley", "10:30 AM"], [CalendarDays, "Site visit scheduled: Unit 603", "9:15 AM"], [Phone, "Call connected, 8 min", "Yesterday"], [Handshake, "Deal moved to Negotiation", "Monday"]].map(([I, t, w], i) => {
          const Icon = I as typeof Mail;
          return <div key={t as string} className="flex gap-3 pb-4 last:pb-0"><div className="flex flex-col items-center"><span className="flex size-7 items-center justify-center rounded-full border border-border text-fg-subtle"><Icon className="size-3.5" strokeWidth={1.5} /></span>{i < 3 && <span className="mt-1 w-px flex-1 bg-border" />}</div><div><p className="text-sm">{t as string}</p><p className="text-[12px] text-fg-subtle">{w as string}</p></div></div>;
        })}
      </div>
    </div>
  );
}

export function ProductPreview() {
  const [tab, setTab] = useState<"building" | "today" | "pipeline" | "customer">("building");
  return (
    <Section id="product" title="The building first, the detail one tap away" subtitle="Click through four screens your team will use every day.">
      <Reveal className="max-w-4xl">
        <div className="mb-4 flex"><Segmented value={tab} onChange={setTab} options={[{ value: "building", label: "Building" }, { value: "today", label: "Today" }, { value: "pipeline", label: "Pipeline" }, { value: "customer", label: "Client" }]} /></div>
        <Window>
          <AnimatePresence mode="wait"><motion.div key={tab} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.16 }} className="bg-bg">
            {tab === "building" ? <PreviewBuilding /> : tab === "today" ? <PreviewToday /> : tab === "pipeline" ? <PreviewPipeline /> : <PreviewContact />}
          </motion.div></AnimatePresence>
        </Window>
      </Reveal>
    </Section>
  );
}

const FEATURES = [
  [Building2, "Projects, towers & flats", "Add a tower with its floors and flats per floor and we draw the whole building for you."],
  [Target, "Smart matching", "Budget, size and purpose on every lead. See the flats that fit, and the clients who fit a flat."],
  [Clock, "Holds that expire", "Hold a flat for a client for a set time. It goes back on the market on its own."],
  [Users, "Leads & clients", "Enquiries from portals, walk-ins and referrals in one list, with owners and follow-ups."],
  [Kanban, "Deal pipeline", "Enquiry, site visit, negotiation, token, closed. Drag a deal and its flat updates itself."],
  [CalendarDays, "Calendar", "Schedule site visits against a flat. Day, week and month views, plus reminders."],
  [CheckCircle2, "Today's plan", "Today's calls, follow-ups and visits at the top, overdue in red. Nothing hides."],
  [Mail, "Email & calls", "Send brochures, log calls and keep every conversation on the right client."],
  [Workflow, "Automations", "New enquiry? Assign it, send the brochure, create a call task and remind in 2 days."],
  [BarChart3, "Reports", "Sales, pipeline, team performance and forecast, exported or emailed on a schedule."],
  [ShieldCheck, "Teams & security", "Roles, audit log, 2FA and strict separation between brokerages."],
  [Zap, "Instant search", "Press Ctrl K (⌘K on Mac) and type a flat number, a client or a project."],
] as const;
export function Features() {
  return (
    <Section id="features" title="Everything else a property desk runs on" subtitle="Leads, deals, calendar, reports and the rest, each one tied to the right flat.">
      <div className="grid gap-x-12 gap-y-10 sm:grid-cols-2 lg:grid-cols-3">
        {FEATURES.map(([I, t, b]) => (
          <div key={t} className="border-t border-border pt-5">
            <h3 className="flex items-center gap-2 text-[15px] font-medium"><I className="size-4 text-fg-subtle" strokeWidth={1.5} />{t}</h3>
            <p className="mt-2 text-sm leading-relaxed text-fg-muted">{b}</p>
          </div>
        ))}
      </div>
    </Section>
  );
}
export { Clock };
