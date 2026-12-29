"use client";
/* The AI Designed look's own shell ("Command center"): a slim icon rail with fly-out section menus, and a full-width command
   bar with where-you-are in mono. Both are always in the page but only shown while that look is on (`ai:` variant), so
   switching looks never reloads anything. Shape taken from 21st.dev's Rail Panel Sidebar, rebuilt on the CRM's own nav. */
import { useQuery } from "@tanstack/react-query";
import { BarChart3, Briefcase, Building2, Command, Search, Sprout, TrendingUp, Wrench } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import * as React from "react";
import { Kbd, LogoMark, Tooltip, cn, useModKey } from "@crm/ui";
import { api } from "@/lib/api";
import { NAV, NAV_GROUPS, type NavGroup, groupOf, isMainNav, navActive, navKey } from "@/lib/nav";
import { useChatPulse } from "@/lib/team-chat";
import { useAccess, useMe } from "@/lib/queries";
import { AttendanceChip } from "@/components/attendance/attendance";
import { MiraButton } from "../ai/ai-dock";
import { HelpMenu, UserMenu, useNavItems } from "./sidebar";
import { NotificationsPopover } from "./notifications";
import { QuickCreateMenu } from "./quick-create";
import { usePendingPath } from "./pending-nav";
import { useUI } from "./ui-context";

const GROUP_ICON: Record<NavGroup, React.ElementType> = { work: Briefcase, sales: TrendingUp, properties: Building2, insights: BarChart3, learn: Sprout, tools: Wrench };
const SHORT: Record<NavGroup, string> = { work: "Work", sales: "Sales", properties: "Props", insights: "Stats", learn: "Learn", tools: "Tools" };

function useBadges() {
  const { data: me } = useMe(); const { can, restricted } = useAccess();
  const tasks = useQuery({ queryKey: ["tasks-summary-badge"], enabled: can("tasks.read"), queryFn: () => api.get<{ today: number; overdue: number }>("/api/v1/tasks/summary", { mine: "true" }), refetchInterval: 60_000 });
  const chat = useChatPulse(!!me?.user && !restricted);
  return (href: string) => (href === "/app/tasks" ? (tasks.data?.overdue ?? 0) + (tasks.data?.today ?? 0) : href === "/app/chat" ? chat.data?.unread_total ?? 0 : 0);
}

function RailButton({ label, short, icon: Icon, active, open, badge, href, onClick, onHover }: { label: string; short: string; icon: React.ElementType; active: boolean; open?: boolean; badge?: number; href?: string; onClick?: () => void; onHover?: () => void }) {
  const cls = cn("group relative flex w-full flex-col items-center gap-1 rounded-md py-2 text-[0.625rem] font-medium uppercase tracking-[0.08em] transition-colors font-mono",
    active ? "text-fg" : "text-fg-subtle hover:text-fg", open && "bg-surface-hover text-fg");
  const body = (
    <>
      {active && <span aria-hidden className="absolute -left-2 top-1/2 h-6 w-[3px] -translate-y-1/2 rounded-r-sm bg-[var(--signal)]" />}
      <span className={cn("grid size-9 place-items-center rounded-md border transition-colors", active ? "border-border-strong bg-surface-hover" : "border-transparent group-hover:border-border")}><Icon className="size-[18px]" /></span>
      <span className="max-w-full truncate px-0.5">{short}</span>
      {!!badge && <span className="absolute right-2 top-1.5 grid h-4 min-w-4 place-items-center rounded-sm bg-[var(--signal)] px-1 font-mono text-[0.625rem] leading-none text-black">{badge}</span>}
    </>
  );
  return href
    ? <Link href={href} aria-label={label} aria-current={active ? "page" : undefined} data-tour={`ai-${navKey(href)}`} className={cls} onMouseEnter={onHover}>{body}</Link>
    : <button type="button" aria-label={label} aria-expanded={open} onClick={onClick} onMouseEnter={onHover} className={cls}>{body}</button>;
}

export function AiRail() {
  const current = usePathname(); const pathname = usePendingPath() ?? current; const items = useNavItems(); const badge = useBadges();
  const [open, setOpen] = React.useState<NavGroup | null>(null);
  const timer = React.useRef(0);
  const ref = React.useRef<HTMLDivElement>(null);
  React.useEffect(() => setOpen(null), [pathname]);
  React.useEffect(() => {
    if (!open) return;
    const away = (e: PointerEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(null); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(null); };
    document.addEventListener("pointerdown", away); document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("pointerdown", away); document.removeEventListener("keydown", esc); };
  }, [open]);
  const here = groupOf(pathname);
  const home = items.find((n) => n.href === "/app"); const settings = items.find((n) => n.href === "/app/settings");
  const groups = NAV_GROUPS.map((g) => ({ ...g, items: items.filter((n) => n.group === g.key) })).filter((g) => g.items.length);
  const panel = groups.find((g) => g.key === open);
  const peek = (g: NavGroup | null) => { window.clearTimeout(timer.current); timer.current = window.setTimeout(() => setOpen(g), g ? 120 : 220); };
  return (
    <div ref={ref} className="sticky top-0 z-40 hidden h-dvh shrink-0 ai:md:flex" onMouseLeave={() => peek(null)}>
      <nav aria-label="Sections" className="flex h-full w-[76px] flex-col items-center border-r border-border bg-surface-solid px-2 py-3">
        <Link href="/app" aria-label="Home" className="mb-4 grid size-10 place-items-center"><LogoMark /></Link>
        <div className="flex w-full flex-1 flex-col gap-1 overflow-y-auto hide-scrollbar">
          {home && <RailButton label="Home" short="Home" icon={home.icon} href="/app" active={pathname === "/app"} onHover={() => peek(null)} />}
          {items.filter(isMainNav).map((n) => <RailButton key={n.href} label={n.label} short={n.href === "/app/leads" ? "Leads" : n.label} icon={n.icon} href={n.href} active={navActive(n.href, pathname)} onHover={() => peek(null)} />)}
          <div className="mx-auto my-1.5 h-px w-8 bg-border" />
          {groups.map((g) => <RailButton key={g.key} label={g.label} short={SHORT[g.key]} icon={GROUP_ICON[g.key]} active={here === g.key} open={open === g.key}
            badge={g.items.reduce((s, n) => s + badge(n.href), 0)} onClick={() => setOpen(open === g.key ? null : g.key)} onHover={() => peek(g.key)} />)}
        </div>
        <div className="flex w-full flex-col items-center gap-1 border-t border-border pt-2" onMouseEnter={() => peek(null)}>
          {settings && <RailButton label="Settings" short="Setup" icon={settings.icon} href="/app/settings" active={pathname.startsWith("/app/settings")} />}
          <HelpMenu collapsed />
          <NotificationsPopover collapsed />
          <div className="w-full"><UserMenu collapsed /></div>
        </div>
      </nav>
      {panel && (
        <div role="region" aria-label={panel.label} onMouseEnter={() => peek(panel.key)}
          className="anim-pop absolute inset-y-0 left-[76px] w-64 border-r border-border bg-surface-pop shadow-lg" data-state="open">
          <div className="flex h-14 items-center justify-between border-b border-border px-4">
            <p className="font-mono text-[0.6875rem] uppercase tracking-[0.12em] text-fg-subtle">// {panel.label}</p>
            <span className="font-mono text-[0.6875rem] text-fg-subtle">{panel.items.length}</span>
          </div>
          <ul className="space-y-0.5 p-2">
            {panel.items.map((n) => {
              const a = navActive(n.href, pathname); const b = badge(n.href);
              return (
                <li key={n.href}>
                  <Link href={n.href} aria-current={a ? "page" : undefined} className={cn("group flex h-10 items-center gap-3 rounded-md px-2.5 text-[0.875rem] transition-colors", a ? "bg-surface-hover font-medium text-fg" : "text-fg-muted hover:bg-surface-hover hover:text-fg")}>
                    <n.icon className={cn("size-4 shrink-0", a && "text-[var(--signal-ink)]")} />
                    <span className="min-w-0 flex-1 truncate">{n.label}</span>
                    {b > 0 && <span className="rounded-sm bg-[var(--signal-soft)] px-1.5 font-mono text-[0.6875rem] text-[var(--signal-ink)]">{b}</span>}
                    {n.chord && <span className="hidden gap-0.5 group-hover:flex"><Kbd>G</Kbd><Kbd>{n.chord.toUpperCase()}</Kbd></span>}
                  </Link>
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </div>
  );
}

/** "~/properties/projects" for the page you're on, from the menu's own names. */
export function usePagePath() {
  const pathname = usePathname();
  const item = [...NAV].sort((a, b) => b.href.length - a.href.length).find((n) => navActive(n.href, pathname) || pathname.startsWith(n.href + "/"));
  const group = item?.group ? NAV_GROUPS.find((g) => g.key === item.group)?.label : null;
  const slug = (s: string) => s.toLowerCase().replace(/&/g, "and").replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
  return ["~", group && slug(group), item && slug(item.label)].filter(Boolean).join("/");
}

export function AiTopbar() {
  const practice = !!useMe().data?.workspace?.sandbox_of; const ws = useMe().data?.workspace;
  const ui = useUI(); const mod = useModKey(); const path = usePagePath();
  return (
    <header className="sticky top-0 z-30 hidden h-14 items-center gap-3 border-b border-border bg-[color-mix(in_oklab,var(--surface-solid)_88%,transparent)] px-3 backdrop-blur-md ai:flex sm:px-6">
      <Link href="/app" className="shrink-0 md:hidden" aria-label="Home"><LogoMark /></Link>
      <div className="hidden min-w-0 items-center gap-2 font-mono text-[0.75rem] lg:flex">
        <span className="truncate text-fg-subtle">{ws?.name}</span><span className="text-fg-subtle">/</span>
        <span className="truncate text-fg">{path}</span>
      </div>
      <button onClick={() => ui.openCommand()} aria-label="Search or run a command"
        className="group mx-auto flex h-9 min-w-0 max-w-xl flex-1 items-center gap-2.5 rounded-md border border-border bg-bg-subtle px-3 text-sm text-fg-subtle transition-colors hover:border-border-strong hover:text-fg-muted">
        <Command className="hidden size-4 shrink-0 sm:block" /><Search className="size-4 shrink-0 sm:hidden" />
        <span className="min-w-0 flex-1 truncate text-left"><span className="sm:hidden">Search</span><span className="hidden sm:inline">Type a command, a name or a phone number…</span></span>
        <span className="hidden gap-1 sm:flex"><Kbd>{mod}</Kbd><Kbd>K</Kbd></span>
      </button>
      <div className="flex items-center gap-2">{!practice && <AttendanceChip />}<MiraButton /><div className="md:hidden"><NotificationsPopover collapsed mobile /></div><QuickCreateMenu /></div>
    </header>
  );
}

/** The live status strip under the command bar on wide screens: clock and where you are, in mono. */
export function AiStatus() {
  const [now, setNow] = React.useState<Date | null>(null);
  React.useEffect(() => { setNow(new Date()); const t = window.setInterval(() => setNow(new Date()), 30_000); return () => window.clearInterval(t); }, []);
  const path = usePagePath();
  return (
    <p aria-hidden className="mb-2 hidden items-center gap-2 font-mono text-[0.6875rem] uppercase tracking-[0.12em] text-fg-subtle ai:flex">
      <span className="size-1.5 rounded-full bg-[var(--signal)]" />
      <span>{path}</span>
      {now && <span className="hidden sm:inline">· {now.toLocaleDateString("en-IN", { weekday: "short", day: "2-digit", month: "short" })} {now.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" })}</span>}
    </p>
  );
}

export { Tooltip };
