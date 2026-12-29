"use client";
import { useQuery } from "@tanstack/react-query";
import { AnimatePresence, motion } from "framer-motion";
import { Bell, BookOpen, Check, GraduationCap, PlayCircle, ChevronDown, ChevronsUpDown, HelpCircle, Keyboard, LifeBuoy, LogOut, Moon, Palette, PanelLeftClose, PanelLeftOpen, Plus, Settings2, Smartphone, Sun, User } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import * as React from "react";
import { Avatar, Badge, Button, DropdownContent, DropdownItem, DropdownLabel, DropdownMenu, DropdownSeparator, DropdownTrigger, Logo, LogoMark, Tooltip, cn, humanDuration, useLocalStorage, useModKey, useTheme } from "@crm/ui";
import { api } from "@/lib/api";
import { signOut } from "@/lib/session";
import { usePwa } from "@/lib/pwa";
import { BILLING, NAV, NAV_GROUPS, type NavGroup, featureOn, groupOf, isMainNav, navActive, navKey } from "@/lib/nav";
import { useChatPulse } from "@/lib/team-chat";
import { useAccess, useMe, useSetTheme } from "@/lib/queries";
import { NotificationsPopover } from "./notifications";
import { usePendingPath } from "./pending-nav";
import { useUI } from "./ui-context";
import { useStartTour } from "@/components/training/training";
import { LanguageSubmenu } from "@/components/i18n/language-picker";

export function useNavItems() {
  const { can, has } = useAccess();
  return NAV.filter((n) => (!n.perm || can(n.perm)) && featureOn(n.feature, has));
}

export function WorkspaceSwitcher({ collapsed }: { collapsed?: boolean }) {
  const { data: me } = useMe();
  const router = useRouter();
  const ws = me?.workspace;
  const switchTo = async (id: string) => { await api.post("/api/v1/auth/switch-workspace", { workspace_id: id }); window.location.href = "/app"; };
  const create = async () => {
    const name = window.prompt("Name your new workspace");
    if (!name?.trim()) return;
    const r = await api.post<{ workspace_id: string }>("/api/v1/workspaces", { name: name.trim() });
    await switchTo(r.workspace_id);
  };
  void router;
  return (
    <DropdownMenu>
      <DropdownTrigger asChild>
        <button className={cn("flex w-full items-center gap-2.5 rounded-lg p-2 text-left transition-colors hover:bg-surface-hover", collapsed && "justify-center")} aria-label="Switch workspace">
          <Avatar name={ws?.name} src={ws?.logo_url} size={28} square />
          {!collapsed && <><span className="min-w-0 flex-1"><span className="block truncate text-[0.8125rem] font-semibold leading-tight">{ws?.name}</span><span className="block truncate text-xs text-fg-subtle">{me?.subscription?.plan_name}</span></span><ChevronsUpDown className="size-3.5 text-fg-subtle" /></>}
        </button>
      </DropdownTrigger>
      <DropdownContent align="start" side="top" className="w-64">
        <DropdownLabel>Workspaces</DropdownLabel>
        {me?.workspaces.map((w) => (
          <DropdownItem key={w.workspace_id} icon={<Avatar name={w.name} size={20} square />} onSelect={() => w.workspace_id !== ws?.id && switchTo(w.workspace_id)}>
            <span className="flex items-center justify-between gap-2"><span className="truncate">{w.name}</span>{w.workspace_id === ws?.id && <Check className="!size-4 !text-primary" />}</span>
          </DropdownItem>
        ))}
        <DropdownSeparator />
        <DropdownItem icon={<Plus />} onSelect={create}>Create workspace</DropdownItem>
      </DropdownContent>
    </DropdownMenu>
  );
}

export function HelpMenu({ collapsed }: { collapsed?: boolean }) {
  const ui = useUI(); const mod = useModKey(); const router = useRouter(); const startTour = useStartTour(); const { standalone } = usePwa();
  return (
    <DropdownMenu>
      <Tooltip content="Help" side="right">
        <DropdownTrigger asChild><Button data-tour="help" variant="ghost" size={collapsed ? "icon" : "sm"} className={cn(!collapsed && "min-w-0 flex-1 justify-start")} aria-label="Help"><HelpCircle />{!collapsed && "Help"}</Button></DropdownTrigger>
      </Tooltip>
      <DropdownContent align="start" side="top">
        <DropdownItem icon={<BookOpen />} onSelect={() => router.push("/app/help")}>Guide and questions</DropdownItem>
        <DropdownItem icon={<PlayCircle />} onSelect={() => setTimeout(() => startTour(), 50)}>Take the tour</DropdownItem>
        <DropdownItem icon={<GraduationCap />} onSelect={() => router.push("/app/training")}>Training</DropdownItem>
        {!standalone && <DropdownItem icon={<Smartphone />} onSelect={() => router.push("/app/settings/install")}>Install the app</DropdownItem>}
        <DropdownItem icon={<Keyboard />} shortcut="?" onSelect={() => ui.openShortcuts()}>Keyboard shortcuts</DropdownItem>
        <DropdownItem icon={<LifeBuoy />} onSelect={() => window.open("mailto:support@crmwala.com")}>Contact support</DropdownItem>
        <DropdownItem icon={<Settings2 />} onSelect={() => ui.openCommand()} shortcut={`${mod} K`}>Open command palette</DropdownItem>
      </DropdownContent>
    </DropdownMenu>
  );
}

export function UserMenu({ collapsed }: { collapsed?: boolean }) {
  const { data: me } = useMe();
  const router = useRouter();
  const { resolved } = useTheme(); const setTheme = useSetTheme();
  const logout = () => signOut();
  const u = me?.user;
  return (
    <DropdownMenu>
      <DropdownTrigger asChild>
        <button className={cn("flex w-full items-center gap-2.5 rounded-lg p-2 text-left transition-colors hover:bg-surface-hover", collapsed && "justify-center")} aria-label="Account menu">
          <Avatar name={u?.name} src={u?.avatar_url} size={28} />
          {!collapsed && <span className="min-w-0 flex-1"><span className="block truncate text-[0.8125rem] font-medium leading-tight">{u?.name}</span><span className="block truncate text-xs text-fg-subtle">{me?.role?.name}</span></span>}
        </button>
      </DropdownTrigger>
      <DropdownContent align="start" side="top" className="w-60">
        <div className="px-2.5 py-2"><p className="truncate text-sm font-medium">{u?.name}</p><p className="truncate text-xs text-fg-muted">{u?.email}</p></div>
        <DropdownSeparator />
        <DropdownItem icon={<User />} onSelect={() => router.push("/app/settings/profile")}>Profile & preferences</DropdownItem>
        <DropdownItem icon={<Palette />} onSelect={() => router.push("/app/settings/appearance")}>Appearance</DropdownItem>
        <DropdownItem icon={resolved === "dark" ? <Sun /> : <Moon />} onSelect={() => { setTheme(resolved === "dark" ? "light" : "dark"); }}>{resolved === "dark" ? "Light mode" : "Dark mode"}</DropdownItem>
        <LanguageSubmenu />
        <DropdownSeparator />
        <DropdownItem icon={<LogOut />} danger onSelect={logout}>Sign out</DropdownItem>
      </DropdownContent>
    </DropdownMenu>
  );
}

export function Sidebar({ collapsed, onToggle }: { collapsed: boolean; onToggle: () => void }) {
  const current = usePathname(); const pathname = usePendingPath() ?? current;
  const items = useNavItems();
  const { data: me } = useMe();
  const { can, restricted } = useAccess();
  const tasks = useQuery({ queryKey: ["tasks-summary-badge"], enabled: can("tasks.read"), queryFn: () => api.get<{ today: number; overdue: number }>("/api/v1/tasks/summary", { mine: "true" }), refetchInterval: 60_000 });
  const chat = useChatPulse(!!me?.user && !restricted);
  const badge = (href: string) => (href === "/app/tasks" ? (tasks.data?.overdue ?? 0) + (tasks.data?.today ?? 0) : href === "/app/chat" ? chat.data?.unread_total ?? 0 : 0);
  const active = (href: string) => navActive(href, pathname);
  const renderItem = (n: (typeof items)[number]) => {
    const a = active(n.href);
    const b = badge(n.href);
    const link = (
      <Link key={n.href} href={n.href} aria-current={a ? "page" : undefined} data-tour={navKey(n.href)}
        className={cn("group relative flex h-9 items-center gap-3 rounded-lg px-3 text-[0.84375rem] font-medium transition-colors", a ? "text-primary" : "text-fg-muted hover:bg-surface-hover hover:text-fg", collapsed && "justify-center px-0")}>
        {a && <motion.span layoutId="nav-active" className="absolute inset-0 rounded-lg bg-primary-soft" transition={{ type: "spring", stiffness: 500, damping: 40 }} />}
        <n.icon className="relative size-[18px] shrink-0" />
        {!collapsed && <span className="relative flex-1 truncate">{n.label}</span>}
        {!collapsed && b > 0 && <Badge tone="primary" className="relative">{b}</Badge>}
        {collapsed && b > 0 && <span className="absolute right-2 top-1.5 size-2 rounded-full bg-primary ring-2 ring-surface" />}
      </Link>
    );
    return collapsed ? <Tooltip key={n.href} content={n.label} side="right">{link}</Tooltip> : link;
  };
  const home = items.filter((n) => n.href === "/app"); const main = items.filter(isMainNav);
  const tail = items.filter((n) => n.href === "/app/settings");
  // Same sections for everyone; a section whose pages this person can't open isn't shown at all.
  const groups = NAV_GROUPS.map((g) => ({ ...g, items: items.filter((n) => n.group === g.key) })).filter((g) => g.items.length);
  // Sections open and fold independently; the open set is remembered per person on this device. Opening a page opens its section.
  const [open, setOpen] = useLocalStorage<NavGroup[]>(`nav-open-groups:${me?.user?.id ?? "anon"}`, ["work"]);
  const openGroup = React.useCallback((g: NavGroup) => setOpen((p) => (p.includes(g) ? p : [...p, g])), [setOpen]);
  const here = groupOf(pathname);
  React.useEffect(() => { if (here) openGroup(here); }, [here, me?.user?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  // The guided tour asks for a menu item that may sit in a closed section: open that section for it.
  React.useEffect(() => {
    const reveal = (e: Event) => { const g = NAV.find((n) => navKey(n.href) === (e as CustomEvent<string>).detail)?.group; if (g) openGroup(g); };
    window.addEventListener("crm:reveal-nav", reveal);
    return () => window.removeEventListener("crm:reveal-nav", reveal);
  }, [openGroup]);
  const trialLeft = me?.subscription?.status === "trialing" ? me.subscription.access.seconds_left : null;
  return (
    <aside className={cn("ai:!hidden glass sticky top-3 my-3 ml-3 hidden h-[calc(100dvh-24px)] shrink-0 flex-col overflow-hidden rounded-2xl border border-border bg-surface shadow-sm transition-[width] duration-200 ease-out md:flex", collapsed ? "w-[68px]" : "w-[248px]")} aria-label="Sidebar">
      <div className={cn("flex h-14 items-center px-4", collapsed ? "justify-center" : "justify-between")}>
        <Link href="/app" aria-label={collapsed ? "Home and expand sidebar" : "Home"} onClick={collapsed ? onToggle : undefined}>{collapsed ? <LogoMark /> : <Logo />}</Link>
        {!collapsed && <Tooltip content="Collapse sidebar" shortcut="["><Button variant="ghost" size="icon-sm" onClick={onToggle} aria-label="Collapse sidebar"><PanelLeftClose /></Button></Tooltip>}
      </div>
      <nav className="hide-scrollbar flex-1 space-y-0.5 overflow-y-auto px-3 py-2" aria-label="Main">
        {home.map(renderItem)}
        {collapsed ? main.map(renderItem) : main.length > 0 && (
          <div className="flex gap-2 py-2">
            {main.map((n) => (
              <Link key={n.href} href={n.href} aria-current={active(n.href) ? "page" : undefined} data-tour={navKey(n.href)}
                className={cn("flex h-16 min-w-0 flex-1 flex-col items-center justify-center gap-1.5 rounded-xl border px-1 text-[0.8125rem] font-semibold transition-colors", active(n.href) ? "border-primary bg-primary text-primary-fg shadow-sm" : "border-primary/25 bg-primary-soft text-primary hover:border-primary")}>
                <n.icon className="size-[18px] shrink-0" /><span className="max-w-full truncate">{n.label}</span>
              </Link>
            ))}
          </div>
        )}
        {groups.map((g) => {
          if (collapsed) return <div key={g.key} role="group" aria-label={g.label} className="space-y-0.5"><div className="mx-3 my-2 h-px bg-border" />{g.items.map(renderItem)}</div>;
          const isOpen = open.includes(g.key);
          const due = g.items.reduce((s, n) => s + badge(n.href), 0);
          return (
            <div key={g.key} role="group" aria-label={g.label} className="pt-1.5">
              <button type="button" data-tour={`nav-group-${g.key}`} onClick={() => setOpen((p) => (isOpen ? p.filter((k) => k !== g.key) : [...p, g.key]))} aria-expanded={isOpen} aria-controls={`nav-group-${g.key}`}
                className={cn("flex h-8 w-full items-center gap-2 rounded-lg px-3 text-left text-[0.6875rem] font-semibold uppercase tracking-wider transition-colors hover:bg-surface-hover hover:text-fg", isOpen || g.items.some((n) => active(n.href)) ? "text-fg-muted" : "text-fg-subtle")}>
                <span className="flex-1 truncate">{g.label}</span>
                {!isOpen && due > 0 && <Badge tone="primary" className="normal-case tracking-normal">{due}</Badge>}
                <ChevronDown className={cn("size-3.5 shrink-0 transition-transform duration-200", !isOpen && "-rotate-90")} />
              </button>
              <AnimatePresence initial={false}>
                {isOpen && (
                  <motion.div id={`nav-group-${g.key}`} key="items" initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} transition={{ duration: 0.2, ease: "easeOut" }} className="overflow-hidden">
                    <div className="space-y-0.5 pt-0.5">{g.items.map(renderItem)}</div>
                  </motion.div>
                )}
              </AnimatePresence>
            </div>
          );
        })}
      </nav>
      {tail.length > 0 && <div className="border-t border-border px-3 py-2">{tail.map(renderItem)}</div>}
      {!collapsed && trialLeft != null && React.createElement(BILLING ? Link : "div", { href: BILLING ? "/app/billing" : undefined!, className: "mx-3 mb-2 block rounded-lg border border-primary/20 bg-primary-soft/60 p-3 transition-colors hover:bg-primary-soft" },
        <p className="text-xs font-semibold text-primary">Free trial</p>, <p className="mt-0.5 text-[0.8125rem] text-fg">{trialLeft > 0 ? `${humanDuration(trialLeft)} left` : "Ended"}</p>,
        BILLING && <p className="mt-1 text-xs font-medium text-primary">Choose a plan →</p>)}
      <div className={cn("space-y-1 border-t border-border p-3", collapsed && "flex flex-col items-center")}>
        <div className={cn("flex items-center gap-1", collapsed && "flex-col")}>
          <HelpMenu collapsed={collapsed} />
          <NotificationsPopover collapsed={collapsed} />
          {collapsed && <Tooltip content="Expand sidebar" shortcut="[" side="right"><Button variant="ghost" size="icon" onClick={onToggle} aria-label="Expand sidebar"><PanelLeftOpen /></Button></Tooltip>}
        </div>
        <WorkspaceSwitcher collapsed={collapsed} />
        <UserMenu collapsed={collapsed} />
      </div>
    </aside>
  );
}
