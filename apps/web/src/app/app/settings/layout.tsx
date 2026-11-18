"use client";
import { Bell, BellRing, Building2, GraduationCap, UserCheck, Clock, ClipboardList, CreditCard, Database, Eye, FileClock, GitBranch, KeyRound, ListChecks, Mail, Palette, Send, Shield, Smartphone, Sparkles, Tags, Timer, Trophy, User, Users, Wand2 } from "lucide-react";
import * as React from "react";
import Link from "next/link";
import { motion, useReducedMotion } from "framer-motion";
import { usePathname } from "next/navigation";
import { cn } from "@crm/ui";
import { PageContainer, PageHeader } from "@/components/shell/page";
import { useAccess } from "@/lib/queries";
import { usePendingPath } from "@/components/shell/pending-nav";

const GROUPS = [
  { title: "Personal", items: [["profile", "Profile & preferences", User], ["appearance", "Appearance & language", Palette], ["notifications", "Notifications", Bell], ["security", "Security", Shield], ["install", "Install the app", Smartphone]] },
  { title: "Workspace", items: [["workspace", "Workspace & branding", Building2, "settings.manage"], ["ai", "AI assistant", Sparkles, "ai.use"], ["lead-assignment", "Lead assignment", UserCheck, "settings.manage"], ["lead-visibility", "Lead visibility", Eye, "owner"], ["reminders", "Reminders", BellRing], ["motivation", "Motivation & targets", Trophy], ["welcome", "Welcome messages", Send, "settings.manage"], ["first-call", "First-call speed", Timer], ["training", "Training", GraduationCap, "owner"], ["attendance", "Attendance", Clock], ["rentals", "Rentals", FileClock, "units.read"], ["team", "Team", Users, "team.read"], ["roles", "Roles & permissions", KeyRound, "team.read"], ["pipelines", "Pipelines & stages", GitBranch, "pipelines.read"], ["lead-statuses", "Lead statuses", ListChecks, "settings.manage"], ["custom-fields", "Custom fields", Wand2, "settings.manage"], ["tags", "Tags", Tags, "settings.manage"], ["email", "Email & templates", Mail, "emails.read"], ["data", "Import & export", Database, "data.export"], ["audit", "Audit log", ClipboardList, "audit.read"]] },
] as const;
/** Sections that also need a plan feature. */
const FEATURE: Record<string, string> = { ai: "ai_assistant" };
/** Sections built around a table use the whole screen width; the rest keep a comfortable reading width. The page itself is always full width so the menu never jumps between sections. */
const TABLE_SECTIONS = new Set(["team", "roles", "training", "data", "audit"]);

export default function SettingsLayout({ children }: { children: React.ReactNode }) {
  const current = usePathname(); const path = usePendingPath() ?? current; const { can, has, me } = useAccess();
  const allowed = (perm?: string) => !perm || (perm === "owner" ? me?.role?.key === "owner" : can(perm));
  const nav = React.useRef<HTMLElement>(null);
  /* The active highlight glides between sections like the sidebar's; it just snaps when the device or the Less motion setting asks for less movement. */
  const osReduced = useReducedMotion(); const [lessMotion, setLessMotion] = React.useState(false);
  React.useEffect(() => { const r = document.documentElement; const f = () => setLessMotion(r.dataset.motion === "reduced"); f(); const o = new MutationObserver(f); o.observe(r, { attributes: true, attributeFilter: ["data-motion"] }); return () => o.disconnect(); }, []);
  const glide = osReduced || lessMotion ? { duration: 0 } : { type: "spring" as const, stiffness: 500, damping: 40 };
  /* Keep the current section's tab in view when the menu is a sideways strip on a phone. */
  React.useEffect(() => {
    const el = nav.current; const on = el?.querySelector<HTMLElement>('[aria-current="page"]');
    if (!el || !on || el.scrollWidth <= el.clientWidth) return;
    el.scrollTo({ left: on.offsetLeft - (el.clientWidth - on.offsetWidth) / 2, behavior: "smooth" });
  }, [path, me]);
  const full = TABLE_SECTIONS.has(path.split("/")[3] ?? "");
  return (
    <PageContainer>
      <PageHeader title="Settings" />
      <div className="grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-[230px_minmax(0,1fr)] lg:gap-8">
        <nav ref={nav} aria-label="Settings" className="hide-scrollbar -mx-4 flex min-w-0 snap-x gap-1 overflow-x-auto px-4 pb-1 [mask-image:linear-gradient(to_right,transparent,#000_1rem,#000_calc(100%-1.5rem),transparent)] lg:mx-0 lg:snap-none lg:flex-col lg:px-0 lg:pb-0 lg:[mask-image:none]">
          {GROUPS.map((g) => <div key={g.title} className="flex gap-1 lg:block lg:space-y-0.5"><p className="mb-1 mt-2 hidden px-3 text-xs font-semibold uppercase tracking-wider text-fg-subtle first:mt-0 lg:block">{g.title}</p>
            {g.items.filter((i) => allowed(i[3]) && (!FEATURE[i[0]] || has(FEATURE[i[0]]))).map(([k, l, I]) => <Link key={k} href={`/app/settings/${k}`} aria-current={path === `/app/settings/${k}` ? "page" : undefined} className={cn("relative flex shrink-0 snap-center items-center gap-2.5 whitespace-nowrap rounded-lg px-3 py-2 text-[0.84375rem] font-medium transition-colors", path === `/app/settings/${k}` ? "text-primary" : "text-fg-muted hover:bg-surface-hover hover:text-fg")}>{path === `/app/settings/${k}` && <motion.span layoutId="settings-active" className="absolute inset-0 rounded-lg bg-primary-soft" transition={glide} />}<I className="relative size-4" /><span className="relative">{l}</span></Link>)}</div>)}
          {can("billing.manage") && <Link href="/app/billing" className="flex shrink-0 snap-center items-center gap-2.5 whitespace-nowrap rounded-lg px-3 py-2 text-[0.84375rem] font-medium text-fg-muted hover:bg-surface-hover hover:text-fg lg:mt-2"><CreditCard className="size-4" />Billing & plan</Link>}
        </nav>
        <div className={cn("min-w-0", !full && "max-w-[960px]")}>{children}</div>
      </div>
    </PageContainer>
  );
}
