"use client";
import { motion, useInView } from "framer-motion";
import { Bell, Bot, CheckSquare, ChevronRight, Clock, Gauge, ListChecks, Mail, Send, UserPlus, Zap, TrendingDown, AlertTriangle, Copy } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { AreaTrend, BarsChart, Card, FunnelBars, Avatar, cn, formatMoneyCompact } from "@crm/ui";
import { Container, Reveal, Section, Window } from "./primitives";

const CHAT = [
  { q: "Which 3 BHK flats under ₹2.5 Cr are free in Victory Valley?", a: "**4 flats** match:\n• Tower D-13 · 804 · 3 BHK · ₹2.41Cr · for sale\n• Tower D-13 · 403 · 3 BHK · ₹2.38Cr · vacant\n• Tower D-12 · 1102 · 3 BHK · ₹2.45Cr · for sale\nWant me to find clients who would like them?" },
  { q: "Which leads haven't been contacted in 7 days?", a: "**9 open leads** are going cold. Highest scoring: Rohan Bose (84, buying a 4 BHK), Lakshmi Pillai (79), Gautam Bhatt (76). Want me to draft follow-ups?" },
];
function Typed({ text, run }: { text: string; run: boolean }) {
  const [n, setN] = useState(0);
  useEffect(() => { setN(0); if (!run) return; const t = setInterval(() => setN((v) => (v >= text.length ? v : v + 3)), 16); return () => clearInterval(t); }, [text, run]);
  return <span className="whitespace-pre-line">{text.slice(0, n).split(/(\*\*[^*]+\*\*)/g).map((p, i) => p.startsWith("**") ? <strong key={i}>{p.slice(2, -2)}</strong> : p)}</span>;
}

export function AISection() {
  const ref = useRef<HTMLDivElement>(null);
  const inView = useInView(ref, { once: true, margin: "-120px" });
  const [i, setI] = useState(0);
  useEffect(() => { if (!inView) return; const t = setInterval(() => setI((v) => (v + 1) % CHAT.length), 7000); return () => clearInterval(t); }, [inView]);
  const items = [[Gauge, "Lead scores with reasons", "Each score says why a lead is hot or cold."], [Mail, "Messages in your voice", "Draft a follow-up or a brochure email for any lead."], [ListChecks, "What to do next", "A short list each morning of the calls and visits that matter."], [TrendingDown, "Cold-lead alerts", "Enquiries and clients going quiet, flagged before they go elsewhere."], [Copy, "Duplicate clean-up", "Leads entered twice are found and merged."]] as const;
  return (
    <Section id="ai" title="Ask about your flats and leads in plain words" subtitle="The assistant answers from your own inventory and pipeline. It follows each person's permissions and never sees another brokerage's data.">
      <div ref={ref} className="grid items-center gap-10 lg:grid-cols-2">
        <Reveal><ul className="divide-y divide-border">{items.map(([I, t, b]) => <li key={t} className="flex gap-3 py-4 first:pt-0"><I className="mt-0.5 size-4 shrink-0 text-fg-subtle" strokeWidth={1.5} /><div><p className="text-[15px] font-medium">{t}</p><p className="mt-1 text-sm text-fg-muted">{b}</p></div></li>)}</ul></Reveal>
        <Reveal delay={0.1}>
          <Window title="Assistant">
            <div className="min-h-[300px] space-y-4 bg-bg p-5" aria-live="polite">
              <div key={i} className="space-y-4">
                <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="ml-auto max-w-[85%] rounded-[12px] rounded-br-[4px] bg-primary px-4 py-3 text-sm text-primary-fg">{CHAT[i].q}</motion.div>
                <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 0.4 }} className="flex gap-3">
                  <span className="flex size-8 shrink-0 items-center justify-center rounded-full border border-border text-fg-subtle"><Bot className="size-4" strokeWidth={1.5} /></span>
                  <div className="max-w-[88%] rounded-[12px] rounded-tl-[4px] border border-border bg-surface px-4 py-3 text-sm leading-relaxed"><Typed text={CHAT[i].a} run={inView} /></div>
                </motion.div>
              </div>
              <div className="flex h-10 items-center gap-2 rounded-[10px] border border-border bg-surface px-3 text-sm text-fg-subtle"><span className="flex-1">Ask about flats, leads or visits</span><Send className="size-4" strokeWidth={1.5} /></div>
            </div>
          </Window>
        </Reveal>
      </div>
    </Section>
  );
}

const FLOW = [
  { icon: Zap, label: "When", title: "New enquiry arrives" },
  { icon: UserPlus, label: "Then", title: "Assign to an agent" },
  { icon: Mail, label: "Then", title: "Send the brochure" },
  { icon: CheckSquare, label: "Then", title: "Create a call task" },
  { icon: Clock, label: "Then", title: "Wait 2 days" },
  { icon: Bell, label: "Then", title: "Remind the agent" },
];
export function FlowDiagram() {
  return (
    <ol className="flex flex-col items-stretch md:flex-row md:items-center" aria-label="Example automation">
      {FLOW.map((n, i) => (
        <li key={n.title} className="flex flex-col items-stretch md:flex-1 md:flex-row md:items-center">
          <div className={cn("rounded-[10px] border bg-surface p-3 md:min-w-[120px]", i === 0 ? "border-border-strong" : "border-border")}>
            <n.icon className="mb-3 size-4 text-fg-subtle" strokeWidth={1.5} />
            <p className="text-[12px] text-fg-subtle">{n.label}</p><p className="mt-0.5 text-[13px] leading-tight">{n.title}</p>
          </div>
          {i < FLOW.length - 1 && <div className="mx-auto h-4 w-px bg-border-strong md:mx-0 md:h-px md:w-auto md:min-w-3 md:flex-1" aria-hidden />}
        </li>
      ))}
    </ol>
  );
}

export function AutomationSection() {
  return (
    <Section id="automation" title="Follow-ups that happen without anyone remembering" subtitle="Build a workflow once: when an enquiry arrives, assign it, send the brochure, create a call task and remind the agent two days later.">
      <Reveal><Card className="overflow-hidden rounded-[16px] p-5 shadow-none sm:p-8"><FlowDiagram />
        <div className="mt-8 grid gap-6 border-t border-border pt-6 text-sm sm:grid-cols-3">
          {[["Triggers", "Enquiry created · Deal stage changed · Task completed · Form submitted"], ["Actions", "Send email · Create task · Assign user · Add tag · Change status · Webhook"], ["Safe by design", "Dry-run test mode, run history and loop protection built in"]].map(([t, b]) => <div key={t}><p className="font-medium">{t}</p><p className="mt-1 leading-relaxed text-fg-muted">{b}</p></div>)}
        </div>
      </Card></Reveal>
    </Section>
  );
}

const REV = Array.from({ length: 12 }, (_, i) => ({ m: ["Nov", "Dec", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct"][i], revenue: [4, 6, 5.2, 8, 7.4, 10, 9.6, 12.5, 12, 15, 14.2, 18.5][i] * 100000 }));
export function AnalyticsSection() {
  return (
    <Section id="analytics" title="See which sales are coming, and which are stuck" subtitle="Live sales, a stage-by-stage funnel and a forecast. Hover any chart for exact values.">
      <div className="grid gap-4 lg:grid-cols-3">
        <Reveal className="lg:col-span-2"><Card className="rounded-[16px] p-6 shadow-none"><p className="text-[15px] font-medium">Sales over time</p><p className="mb-4 mt-1 text-[13px] text-fg-muted">Deals closed, last 12 months</p><AreaTrend data={REV} xKey="m" series={[{ key: "revenue", label: "Sales" }]} format={(v) => formatMoneyCompact(v)} height={300} /></Card></Reveal>
        <Reveal><Card className="h-full rounded-[16px] p-6 shadow-none"><p className="text-[15px] font-medium">Deal funnel</p><p className="mb-5 mt-1 text-[13px] text-fg-muted">Deals reaching each stage</p><FunnelBars steps={[{ label: "Enquiry", value: 64 }, { label: "Site visit", value: 41 }, { label: "Shortlisted", value: 27 }, { label: "Negotiation", value: 15 }, { label: "Closed", value: 9 }]} /></Card></Reveal>
        <Reveal className="lg:col-span-3"><Card className="rounded-[16px] p-6 shadow-none"><p className="text-[15px] font-medium">Sales forecast</p><p className="mb-4 mt-1 text-[13px] text-fg-muted">Commit, weighted and best case, next 4 months</p>
          <BarsChart data={[{ m: "Nov", commit: 52, weighted: 60, best: 88 }, { m: "Dec", commit: 0, weighted: 37, best: 84 }, { m: "Jan", commit: 0, weighted: 22, best: 61 }, { m: "Feb", commit: 0, weighted: 12, best: 40 }].map((r) => ({ m: r.m, commit: r.commit * 1e5, weighted: r.weighted * 1e5, best: r.best * 1e5 }))} xKey="m" series={[{ key: "commit", label: "Commit" }, { key: "weighted", label: "Weighted" }, { key: "best", label: "Best case" }]} format={(v) => formatMoneyCompact(v)} height={180} /></Card></Reveal>
      </div>
    </Section>
  );
}
export { AlertTriangle, ChevronRight, Avatar, Container };
