"use client";
import { AnimatePresence, motion } from "framer-motion";
import { Check, Minus, Plus } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Button, Logo, Segmented, WhatsAppIcon, cn, formatMoney } from "@crm/ui";
import { Container, Reveal, Section } from "./primitives";

const INTEGRATIONS = [["Email", ["Gmail", "Outlook"]], ["Calendar", ["Google Calendar"]], ["Chat", ["WhatsApp", "Slack", "Microsoft Teams", "Zoom"]], ["Payments", ["Razorpay", "Stripe"]], ["Data", ["Google Sheets", "Zapier", "Webhooks"]]] as const;
export function Integrations() {
  return (
    <Section id="integrations" title="Works with the tools you already use" subtitle="Connect email, calendar, chat and payments, or build your own with signed webhooks.">
      <dl className="grid max-w-4xl gap-x-12 gap-y-6 sm:grid-cols-2">
        {INTEGRATIONS.map(([group, names]) => (
          <div key={group} className="flex gap-6 border-t border-border pt-4">
            <dt className="w-24 shrink-0 text-[13px] text-fg-subtle">{group}</dt>
            <dd className="flex flex-wrap gap-x-4 gap-y-2 text-[15px]">{names.map((n) => <span key={n} className="inline-flex items-center gap-2">{n === "WhatsApp" && <WhatsAppIcon className="size-4" />}{n}</span>)}</dd>
          </div>
        ))}
      </dl>
    </Section>
  );
}

type PublicPlan = { key: string; name: string; tagline: string | null; currency: string; price_monthly: number | null; price_annual: number | null; highlights: string[]; is_custom: boolean };
const FALLBACK: PublicPlan[] = [
  { key: "starter", name: "Starter", tagline: "For solo agents and small desks", currency: "INR", price_monthly: 99900, price_annual: 999000, highlights: ["2 team members", "1,000 clients & leads", "Unlimited projects", "5 automations", "100 AI actions / month"], is_custom: false },
  { key: "growth", name: "Growth", tagline: "For growing brokerages", currency: "INR", price_monthly: 249900, price_annual: 2499000, highlights: ["10 team members", "10,000 clients & leads", "Unlimited projects", "25 automations", "Advanced reports", "500 AI actions / month"], is_custom: false },
  { key: "business", name: "Business", tagline: "For large brokerages and developer sales teams", currency: "INR", price_monthly: 599900, price_annual: 5999000, highlights: ["50 team members", "100,000 clients & leads", "Unlimited automations", "Advanced permissions", "WhatsApp", "Fair-use AI"], is_custom: false },
  { key: "enterprise", name: "Enterprise", tagline: "Custom limits, SSO and dedicated support", currency: "INR", price_monthly: null, price_annual: null, highlights: ["Unlimited everything", "Custom contract & invoicing", "Priority support"], is_custom: true },
];

export function Pricing() {
  const [annual, setAnnual] = useState(false);
  const [plans, setPlans] = useState<PublicPlan[]>(FALLBACK);
  useEffect(() => { fetch("/api/v1/public/plans").then((r) => r.json()).then((j) => j?.data?.plans?.length && setPlans(j.data.plans)).catch(() => {}); }, []);
  return (
    <Section id="pricing" title="Try it free for 3 days, then pick a plan" subtitle="No credit card to start and no long-term commitment. Your data is never deleted when a trial ends."
      aside={<div className="flex items-center gap-3"><Segmented value={annual ? "annual" : "monthly"} onChange={(v) => setAnnual(v === "annual")} options={[{ value: "monthly", label: "Monthly" }, { value: "annual", label: "Annual" }]} /><span className="text-[13px] text-fg-subtle">Annual saves about 17%</span></div>}>
      <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
        {plans.map((p) => {
          const featured = p.key === "growth";
          const price = annual ? p.price_annual : p.price_monthly;
          return (
            <Reveal key={p.key}>
              <div className={cn("flex h-full flex-col rounded-[16px] border bg-surface p-6", featured ? "border-border-strong" : "border-border")}>
                <h3 className="flex items-baseline justify-between gap-2 text-lg font-medium">{p.name}{featured && <span className="text-[12px] font-normal text-[var(--accent-ink)]">Most popular</span>}</h3><p className="mt-1 min-h-10 text-sm text-fg-muted">{p.tagline}</p>
                <div className="my-5 h-14">
                  {p.is_custom || price == null ? <p className="text-[32px] font-medium leading-tight">Custom</p> : (
                    <AnimatePresence mode="wait"><motion.div key={String(annual)} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ duration: 0.15 }}>
                      <p className="text-[32px] font-medium leading-tight tabular">{formatMoney(price / 100, p.currency)}<span className="text-sm font-normal text-fg-muted"> / {annual ? "year" : "month"}</span></p>
                      {annual && <p className="text-[12px] text-fg-subtle">{formatMoney(Math.round(price / 1200), p.currency)} per month, billed yearly</p>}
                    </motion.div></AnimatePresence>
                  )}
                </div>
                <Button asChild variant={featured ? "primary" : "secondary"} className="w-full rounded-[10px]"><Link href={p.is_custom ? "/signup?plan=enterprise" : `/signup?plan=${p.key}`}>{p.is_custom ? "Talk to sales" : "Start free trial"}</Link></Button>
                <ul className="mt-6 space-y-2 text-sm text-fg-muted">{p.highlights.map((h) => <li key={h} className="flex gap-2"><Check className="mt-0.5 size-4 shrink-0 text-fg-subtle" strokeWidth={1.5} />{h}</li>)}</ul>
              </div>
            </Reveal>
          );
        })}
      </div>
    </Section>
  );
}

const FAQS = [
  ["Is this a general CRM?", "No. It is built only for real estate: projects, towers, floors and flats, buyers, renters and investors, site visits and bookings. If you sell software, there are better tools for that."],
  ["How do I add my projects?", "Create a project, then add a tower: tell us the floors and how many flats on each floor, and we draw the building. You can then change any flat's size, price or status in one tap."],
  ["How does the 3-day free trial work?", "Create a workspace and everything is unlocked for 3 days, no credit card needed. We remind you before it ends, and you choose a plan when you're ready."],
  ["What happens to my data if the trial ends?", "Nothing is deleted. Your workspace becomes restricted: you can still sign in, view billing, upgrade and export all of your data."],
  ["Can I import my leads from 99acres, MagicBricks or Housing.com?", "Yes. Export the enquiries as a CSV, map the columns, fix any errors in the preview and import. Duplicate detection helps you keep things clean."],
  ["Is my brokerage's data isolated from other customers?", "Every workspace is isolated at the API and database level (Postgres row-level security), and the AI assistant can only ever read your own workspace."],
  ["Do you support Indian payments and GST invoices?", "Yes. Plans are priced in INR, and billing works with Razorpay as well as Stripe. Invoices include GST."],
];
export function FAQ() {
  const [open, setOpen] = useState<number | null>(0);
  return (
    <Section id="faq" title="Questions brokers ask us">
      <div className="max-w-3xl divide-y divide-border border-y border-border">
        {FAQS.map(([q, a], i) => (
          <div key={q}>
            <h3><button className="flex w-full items-center justify-between gap-4 py-4 text-left text-[15px] font-medium transition-colors hover:text-fg-muted" aria-expanded={open === i} onClick={() => setOpen(open === i ? null : i)}>{q}{open === i ? <Minus className="size-4 shrink-0 text-fg-subtle" /> : <Plus className="size-4 shrink-0 text-fg-subtle" />}</button></h3>
            <AnimatePresence initial={false}>{open === i && <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} transition={{ duration: 0.2, ease: [0.22, 1, 0.36, 1] }} className="overflow-hidden"><p className="max-w-2xl pb-5 text-[15px] leading-relaxed text-fg-muted">{a}</p></motion.div>}</AnimatePresence>
          </div>
        ))}
      </div>
    </Section>
  );
}

/** A small tower drawn in the flats' own colours: the building the heading promises. Static. */
function SmallTower() {
  const rows = ["vsvv", "vvrv", "svvh", "vvvv", "rvsv"];
  const C: Record<string, string> = { v: "var(--border-strong)", s: "#dc2626", r: "#15803d", h: "#7c3aed" };
  return (
    <div className="w-[120px] shrink-0 rounded-[8px] border border-border bg-bg p-1.5" aria-hidden>
      {rows.map((r, i) => <div key={i} className="grid grid-cols-4 gap-1 py-0.5">{r.split("").map((c, k) => <span key={k} className="h-4 rounded-[3px]" style={{ background: C[c] }} />)}</div>)}
    </div>
  );
}

export function FinalCTA() {
  return (
    <section className="border-t border-border py-20 sm:py-28">
      <Container>
        <div className="flex flex-col gap-10 rounded-[20px] border border-border bg-surface p-8 sm:flex-row sm:items-center sm:justify-between sm:p-12">
          <div className="max-w-xl">
            <h2 className="text-balance text-[28px] font-medium leading-[1.15] tracking-[-0.01em] sm:text-[40px] sm:tracking-[-0.02em]">See your first tower in two minutes</h2>
            <p className="mt-4 text-base leading-relaxed text-fg-muted">Add a project, tell us its floors and flats, and watch the building appear.</p>
            <div className="mt-8 flex flex-col gap-3 sm:flex-row sm:items-center sm:gap-4">
              <Button asChild size="lg" className="h-12 rounded-[10px] px-5"><Link href="/signup">Start free trial</Link></Button>
              <span className="text-[13px] text-fg-subtle">3 days free, no credit card</span>
            </div>
          </div>
          <SmallTower />
        </div>
      </Container>
    </section>
  );
}

export function Footer() {
  // "/#..." so the links also work from other public pages such as /privacy
  const cols: [string, [string, string][]][] = [["Product", [["Building view", "/#product"], ["Features", "/#features"], ["AI assistant", "/#ai"], ["Automation", "/#automation"], ["Pricing", "/#pricing"]]], ["Company", [["Sign in", "/login"], ["Start free trial", "/signup"], ["FAQ", "/#faq"], ["Privacy Policy", "/privacy"]]]];
  return (
    <footer className="border-t border-border py-12">
      <Container className="grid gap-10 md:grid-cols-[1.5fr_1fr_1fr]">
        <div><Logo /><p className="mt-3 max-w-xs text-sm text-fg-muted">The CRM for property brokers. See every flat at a glance.</p></div>
        {cols.map(([t, ls]) => <div key={t}><p className="mb-3 text-[13px] text-fg-subtle">{t}</p><ul className="space-y-2">{ls.map(([l, h]) => <li key={l}><a href={h} className="text-sm text-fg-muted transition-colors hover:text-fg">{l}</a></li>)}</ul></div>)}
      </Container>
      <Container className="mt-10 flex flex-col gap-2 text-xs text-fg-subtle sm:flex-row sm:items-center sm:justify-between">
        <span className="flex flex-wrap items-center gap-x-3 gap-y-1"><span>© {new Date().getFullYear()} CRM Wala. All rights reserved.</span><a href="/privacy" className="text-fg-muted hover:text-fg underline-offset-2 hover:underline">Privacy Policy</a></span>
        <span>Developed by <a href="https://www.linkedin.com/in/kr25" target="_blank" rel="noopener noreferrer" className="text-fg-muted hover:text-fg underline-offset-2 hover:underline">Kamal Rajput</a></span>
      </Container>
    </footer>
  );
}
