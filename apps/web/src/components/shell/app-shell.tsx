"use client";
import { useQuery } from "@tanstack/react-query";
import { AnimatePresence, motion, useDragControls } from "framer-motion";
import { AlertTriangle, Ban, CreditCard, Download, HelpCircle, LifeBuoy, MailWarning, Menu, MoreHorizontal, Search, ShieldAlert, Smartphone, Sparkles, X } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import * as React from "react";
import { setCurrency, Button, ColumnPrefsProvider, Dialog, DialogContent, ErrorState, Kbd, Logo, Skeleton, cn, humanDuration, useChord, useHotkey, useLocalStorage, useModKey, useTheme, useToast, applyAppearance } from "@crm/ui";
import { api } from "@/lib/api";
import { signOut } from "@/lib/session";
import { usePwa } from "@/lib/pwa";
import { OfflineBanner } from "@/components/pwa/pwa";
import { BILLING, MOBILE_PRIMARY, NAV_GROUPS, featureOn, navKey, pageFeature } from "@/lib/nav";
import { useAccess, useAppearance, useMe } from "@/lib/queries";
import { ComposeEmail } from "../forms/compose-email";
import { AiDock, MiraButton } from "../ai/ai-dock";
import { CommandPalette } from "./command-palette";
import { QuickCreateDrawer, QuickCreateMenu } from "./quick-create";
import { CompareTray } from "@/components/compare/compare-tray";
import { LeadReturnLink } from "@/components/records/lead-quick-bar";
import { LiveCalls } from "@/components/calls/calling";
import { DialPrompt } from "@/components/calls/dial";
import { WaCallCard } from "@/components/whatsapp/wa-call";
import { ChatAgent } from "@/components/chat/chat-agent";
import { WaPopup } from "@/components/whatsapp/popup";
import { WaPopupProvider } from "@/lib/wa-popup";
import { ReminderPopups } from "@/components/reminders/reminders";
import { Celebrations } from "@/components/motivation/celebration";
import { CallNowPopup } from "@/components/leads/first-call";
import { QuietLeadsPopup } from "@/components/leads/quiet-leads";
import { AttendanceChip } from "@/components/attendance/attendance";
import { LocationTracker } from "@/components/attendance/location-tracker";
import { PortalTime } from "@/components/attendance/portal-time";
import { Sidebar, UserMenu, WorkspaceSwitcher, useNavItems } from "./sidebar";
import { AiRail, AiTopbar } from "./ai-shell";
import { UIProvider, useUI } from "./ui-context";
import { NotificationsPopover } from "./notifications";
import { AlertToasts } from "./alert-toasts";
import { PendingNavigation, startNavigation, usePendingPath } from "./pending-nav";
import { RouteSkeleton } from "./route-skeleton";
import { TourProvider } from "@/components/training/tour";
import { TrainingGate } from "@/components/training/training";
import { ContactSales } from "@/components/shell/contact-sales";
import { usePickLanguage } from "@/components/i18n/language-picker";
import { takeSignedOutPick, useLanguage } from "@/lib/i18n";

function TrialBanner() {
  const { data: me } = useMe();
  const sub = me?.subscription;
  const [dismissed, setDismissed] = useLocalStorage<Record<string, boolean>>("banner-dismissed", {});
  if (!sub) return null;
  const a = sub.access;
  let msg: React.ReactNode = null, tone = "bg-primary-soft text-primary", key = "", cta = "Choose a plan";
  if (sub.status === "trialing" && a.state === "full" && a.seconds_left != null) {
    const day = new Date().toDateString();
    if (a.trial_stage === "day1") { key = `t1-${me!.workspace!.id}`; msg = <><strong>Welcome!</strong> Your free trial has started.</>; cta = "See plans"; }
    else if (a.trial_stage === "day2") { key = `t2-${day}`; msg = <><strong>Your trial ends tomorrow.</strong> {humanDuration(a.seconds_left)} left.</>; tone = "bg-warning-soft text-warning"; }
    else if (a.trial_stage === "final") { key = `t3-${day}`; msg = <><strong>Your trial ends {a.seconds_left < 86400 / 2 ? "soon" : "today"}.</strong> {humanDuration(a.seconds_left)} left.{BILLING ? " Upgrade now to keep access to your CRM." : ""}</>; tone = "bg-warning-soft text-warning"; }
  } else if (a.state === "grace") { key = `g-${new Date().toDateString()}`; msg = <><strong>Payment failed.</strong> You keep full access for {humanDuration(a.seconds_left ?? 0)} while we retry — please update your payment method.</>; tone = "bg-danger-soft text-danger"; cta = "Update billing"; }
  else if (sub.status === "canceled" && sub.current_period_end) { key = `c-${sub.current_period_end}`; msg = <>Your subscription ends on <strong>{new Date(sub.current_period_end).toLocaleDateString("en-IN", { day: "numeric", month: "short" })}</strong>.</>; cta = "Resume"; }
  else if (sub.cancel_at_period_end && sub.current_period_end) { key = `cp-${sub.current_period_end}`; msg = <>Your plan is set to cancel on <strong>{new Date(sub.current_period_end).toLocaleDateString("en-IN", { day: "numeric", month: "short" })}</strong>.</>; cta = "Resume"; }
  if (!msg || dismissed[key]) return null;
  return (
    <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} className={cn("glass mx-3 mt-3 overflow-hidden rounded-2xl border border-border text-[0.8125rem] sm:mx-8 sm:rounded-full ai:mx-0 ai:mt-0 ai:rounded-none ai:border-x-0 ai:border-t-0 ai:font-mono ai:text-[0.75rem] sm:ai:mx-0 sm:ai:rounded-none", tone)} role="status">
      <div className="mx-auto flex max-w-[1600px] items-center justify-center gap-3 px-4 py-1.5"><Sparkles className="hidden size-4 shrink-0 sm:block" /><span className="text-center">{msg}</span>{(BILLING || !key.startsWith("t")) && <Link href="/app/billing" className="shrink-0 rounded-full bg-current/10 px-2.5 py-1 font-semibold hover:bg-current/20"><span className="text-inherit">{cta} →</span></Link>}<button aria-label="Dismiss" onClick={() => setDismissed({ ...dismissed, [key]: true })} className="shrink-0 rounded-[2px] p-1 opacity-70 hover:opacity-100"><X className="size-3.5" /></button></div>
    </motion.div>
  );
}

function ImpersonationBanner() {
  const { data: me } = useMe();
  if (!me?.impersonating) return null;
  return <div role="alert" className="flex items-center justify-center gap-3 bg-danger px-4 py-2 text-[0.8125rem] font-medium text-white"><ShieldAlert className="size-4" />You're viewing {me.user.name}'s workspace as support. Every action is logged.<button className="rounded-[2px] bg-white/20 px-2.5 py-1 hover:bg-white/30" onClick={() => signOut()}>Exit</button></div>;
}

function VerifyBanner() {
  const { data: me } = useMe(); const toast = useToast();
  if (!me || me.user.email_verified) return null;
  return <div className="bg-info-soft px-4 py-2 text-center text-[0.8125rem] text-info"><MailWarning className="mr-2 inline size-4" />Please verify your email address. <button className="font-semibold underline" onClick={async () => { await api.post("/api/v1/auth/resend-verification"); toast.success("Verification email sent"); }}>Resend link</button></div>;
}

function RestrictedScreen() {
  const { data: me } = useMe(); const toast = useToast();
  const sub = me?.subscription; const reason = sub?.access.reason; const suspended = sub?.access.state === "suspended";
  const isOwnerLike = (me?.permissions ?? []).includes("*") || (me?.permissions ?? []).includes("billing.manage");
  const exp = async () => { const r = await api.raw("GET", "/api/v1/export/workspace"); if (!r.ok) { toast.error("Export failed"); return; } const b = await r.blob(); const u = URL.createObjectURL(b); const a = document.createElement("a"); a.href = u; a.download = `${me?.workspace?.slug}-export.zip`; a.click(); URL.revokeObjectURL(u); };
  const copy = suspended ? { title: "This workspace is suspended", body: "Access has been paused by the platform team. Contact support to restore it.", icon: <ShieldAlert /> }
    : reason === "payment_failed" ? { title: "Payment failed", body: "We couldn't collect your latest payment and the grace period has ended. Update your payment method to restore access.", icon: <CreditCard /> }
    : reason === "subscription_ended" ? { title: "Your subscription has ended", body: "Choose a plan to pick up right where you left off.", icon: <Ban /> }
    : { title: "Your trial has ended", body: "Choose a plan to continue.", icon: <Ban /> };
  if (!BILLING && !suspended && reason === "trial_expired") return <ContactSales onExport={exp} />;
  return (
    <div className="mx-auto flex min-h-[70dvh] max-w-xl flex-col items-center justify-center px-6 text-center">
      <div className="mb-6 flex size-16 items-center justify-center rounded-2xl bg-primary-soft text-primary [&_svg]:size-7">{copy.icon}</div>
      <h1 className="text-3xl font-semibold tracking-tight">{copy.title}</h1>
      <p className="mt-3 text-lg text-fg-muted">{copy.body}</p>
      <p className="mt-2 text-sm text-fg-subtle">Your data is safe — nothing has been deleted. You can still sign in, view billing and export everything.</p>
      <div className="mt-8 flex flex-wrap justify-center gap-3">
        {!suspended && (isOwnerLike ? <Button size="lg" asChild><Link href="/app/billing">{reason === "payment_failed" ? "Update payment" : "Choose a plan to continue"}</Link></Button> : <p className="text-sm text-fg-muted">Ask a workspace owner to choose a plan.</p>)}
        <Button size="lg" variant="secondary" onClick={exp}><Download /> Export my data</Button>
        {suspended && <Button size="lg" variant="secondary" asChild><a href="mailto:support@crmwala.com"><LifeBuoy /> Contact support</a></Button>}
      </div>
    </div>
  );
}

const SHORTCUTS = [["mod K", "Command palette / search"], ["mod J", "Open the AI assistant"], ["C", "Quick create menu"], ["G then B/L/C/P/K/T…", "Go to Projects, All Leads, Flat owners, Pipeline, Calendar, Today's plan…"], ["[", "Collapse / expand sidebar"], ["?", "Show this help"], ["Esc", "Close dialogs"]];
function ShortcutsDialog() {
  const ui = useUI(); const mod = useModKey();
  return <Dialog open={ui.shortcuts} onOpenChange={ui.setShortcuts}><DialogContent size="sm" title="Keyboard shortcuts"><ul className="divide-y divide-border">{SHORTCUTS.map(([k, d]) => <li key={k} className="flex items-center justify-between gap-4 py-2.5 text-sm"><span className="text-fg-muted">{d}</span><span className="flex shrink-0 gap-1">{k.split(" ").map((p, i) => <Kbd key={i}>{p === "mod" ? mod : p}</Kbd>)}</span></li>)}</ul></DialogContent></Dialog>;
}

function MobileNav() {
  const current = usePathname(); const pathname = usePendingPath() ?? current; const items = useNavItems(); const [more, setMore] = React.useState(false);
  const { standalone } = usePwa();
  const primary = items.filter((i) => MOBILE_PRIMARY.includes(i.href)); const rest = items.filter((i) => !MOBILE_PRIMARY.includes(i.href));
  const act = (h: string) => (h === "/app" ? pathname === "/app" : pathname.startsWith(h));
  React.useEffect(() => setMore(false), [pathname]);
  const drag = useDragControls();
  // While the sheet is open, lock the page behind it and stop the phone's pull-to-refresh from firing.
  React.useEffect(() => {
    if (!more) return;
    document.documentElement.setAttribute("data-sheet-open", "");
    return () => document.documentElement.removeAttribute("data-sheet-open");
  }, [more]);
  const tile = (i: (typeof items)[number]) => <Link key={i.href} href={i.href} data-tour={navKey(i.href)} aria-current={act(i.href) ? "page" : undefined} className={cn("flex flex-col items-center gap-2 rounded-xl border border-border p-3.5 text-center text-xs font-medium hover:bg-surface-hover", act(i.href) && "border-primary/40 bg-primary-soft text-primary")}><i.icon className="size-5 text-primary" />{i.label}</Link>;
  return (
    <>
      <nav data-refract data-fab-bottom className="glass-pop fixed inset-x-3 bottom-[calc(0.75rem+env(safe-area-inset-bottom))] z-40 rounded-full border border-border shadow-lg md:hidden ai:inset-x-0 ai:bottom-0 ai:rounded-none ai:border-x-0 ai:border-b-0 ai:bg-surface-solid ai:pb-[env(safe-area-inset-bottom)] ai:shadow-none" aria-label="Primary">
        <ul className="grid grid-cols-5">
          {primary.map((i) => <li key={i.href}><Link href={i.href} aria-current={act(i.href) ? "page" : undefined} data-tour={navKey(i.href)} className={cn("relative flex min-h-16 flex-col items-center justify-start gap-1 px-0.5 pt-3 pb-1.5 text-[0.6875rem] font-medium leading-tight ai:font-mono ai:text-[0.625rem] ai:uppercase ai:tracking-[0.06em]", act(i.href) ? "text-primary ai:text-fg ai:before:absolute ai:before:inset-x-4 ai:before:top-0 ai:before:h-[2px] ai:before:bg-[var(--signal)]" : "text-fg-subtle")}><i.icon className="size-5 shrink-0" /><span className="line-clamp-2 max-w-full text-center">{i.label}</span></Link></li>)}
          <li><button data-tour="nav-more" onClick={() => setMore(true)} className={cn("flex min-h-16 w-full flex-col items-center justify-start gap-1 px-0.5 pt-3 pb-1.5 text-[0.6875rem] font-medium leading-tight ai:font-mono ai:text-[0.625rem] ai:uppercase ai:tracking-[0.06em]", more ? "text-primary" : "text-fg-subtle")}><MoreHorizontal className="size-5 shrink-0" /><span className="line-clamp-2 max-w-full text-center">More</span></button></li>
        </ul>
      </nav>
      <AnimatePresence>
        {more && (
          <>
            <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="fixed inset-0 z-50 touch-none bg-[var(--overlay)] md:hidden" onClick={() => setMore(false)} />
            <motion.div initial={{ y: "100%" }} animate={{ y: 0 }} exit={{ y: "100%" }} transition={{ type: "spring", stiffness: 420, damping: 38 }} drag="y" dragControls={drag} dragListener={false} dragConstraints={{ top: 0, bottom: 0 }} dragElastic={{ top: 0, bottom: 0.6 }} onDragEnd={(_, info) => { if (info.offset.y > 80 || info.velocity.y > 500) setMore(false); }} className="fixed inset-x-0 bottom-0 z-50 max-h-[85dvh] overflow-y-auto overscroll-contain will-change-transform glass-pop rounded-t-2xl border-t border-border p-4 pb-[calc(2rem+env(safe-area-inset-bottom))] shadow-lg md:hidden" role="dialog" aria-label="More">
              <div className="-mt-4 mb-0 flex h-9 cursor-grab touch-none items-center justify-center" onPointerDown={(e) => drag.start(e)} aria-hidden><div className="h-1 w-10 rounded-full bg-border-strong" /></div>
              {/* Same sections as the computer's sidebar, all shown (a phone sheet has room and nothing to fold). */}
              {NAV_GROUPS.map((g) => ({ ...g, items: rest.filter((i) => i.group === g.key) })).filter((g) => g.items.length).map((g) => (
                <section key={g.key} aria-label={g.label} className="mb-4">
                  <h3 className="mb-2 px-1 text-[0.6875rem] font-semibold uppercase tracking-wider text-fg-subtle">{g.label}</h3>
                  <div className="grid grid-cols-3 gap-2">{g.items.map(tile)}</div>
                </section>
              ))}
              <div className="grid grid-cols-3 gap-2 border-t border-border pt-4">{rest.filter((i) => !i.group).map(tile)}
                <Link href="/app/help" data-tour="help" className="flex flex-col items-center gap-2 rounded-xl border border-border p-3.5 text-xs font-medium hover:bg-surface-hover"><HelpCircle className="size-5 text-primary" />Help</Link>
                {!standalone && <Link href="/app/settings/install" className="flex flex-col items-center gap-2 rounded-xl border border-border p-3.5 text-xs font-medium hover:bg-surface-hover"><Smartphone className="size-5 text-primary" />Install app</Link>}</div>
              <div className="mt-4 space-y-1 border-t border-border pt-3"><WorkspaceSwitcher /><UserMenu /></div>
            </motion.div>
          </>
        )}
      </AnimatePresence>
    </>
  );
}

function Topbar() {
  const practice = !!useMe().data?.workspace?.sandbox_of; // attendance belongs to the real CRM, not a training workspace
  const ui = useUI(); const mod = useModKey();
  return (
    <header data-refract data-fab-top className="ai:!hidden glass-pop sticky top-[calc(0.75rem+env(safe-area-inset-top))] z-30 mx-3 mt-[calc(0.75rem+env(safe-area-inset-top))] flex h-14 items-center gap-3 rounded-full border border-border px-2.5 pl-4 shadow-sm sm:mx-8 sm:pl-2.5">
      <div className="shrink-0 md:hidden"><Link href="/app"><Logo collapsed /></Link></div>
      <button data-tour="search" onClick={() => ui.openCommand()} className="group flex h-9 min-w-0 max-w-md flex-1 items-center gap-2.5 rounded-full border border-transparent bg-bg-subtle px-3.5 text-sm text-fg-subtle transition-colors hover:border-border-strong" aria-label="Search or run a command">
        <Search className="size-4 shrink-0" /><span className="min-w-0 flex-1 truncate text-left"><span className="sm:hidden">Search</span><span className="hidden sm:inline">Search or jump to…</span></span><span className="hidden gap-1 sm:flex"><Kbd>{mod}</Kbd><Kbd>K</Kbd></span>
      </button>
      <div className="ml-auto flex items-center gap-2">{!practice && <AttendanceChip />}<MiraButton /><div className="md:hidden"><NotificationsPopover collapsed mobile /></div><QuickCreateMenu /></div>
    </header>
  );
}

function Shell({ children }: { children: React.ReactNode }) {
  const router = useRouter(); const pathname = usePathname(); const ui = useUI();
  const rawPending = usePendingPath();
  /* Moving between Settings sections keeps the Settings menu on screen (its own layout shows the section skeleton), so the menu's highlight can slide instead of the whole page being swapped for a skeleton. */
  const pendingPath = rawPending && rawPending.startsWith("/app/settings/") && pathname.startsWith("/app/settings/") ? null : rawPending;
  const [collapsed, setCollapsed] = useLocalStorage("sidebar-collapsed", false);
  const { data: me, isLoading, error } = useMe();
  const { restricted, has } = useAccess();
  const cfg = useQuery({ queryKey: ["auth-config"], queryFn: () => api.get<{ require_email_verification: boolean }>("/api/v1/auth/config"), staleTime: Infinity });
  const items = useNavItems();
  useHotkey("mod+k", (e) => { e.preventDefault(); ui.openCommand(); });
  useHotkey("[", () => setCollapsed((c) => !c));
  useHotkey("?", () => ui.openShortcuts());
  useHotkey("c", (e) => { e.preventDefault(); ui.openCommand("Create "); }, [items.length]);
  useChord("g", Object.fromEntries(items.filter((n) => n.chord).map((n) => [n.chord!, () => { startNavigation(n.href); router.push(n.href); }])));

  React.useEffect(() => {
    if (!me) return;
    if (!me.workspace) { router.replace("/onboarding"); return; }
    if (!me.user.email_verified && cfg.data?.require_email_verification) router.replace("/verify-email");
    else if (!me.workspace.onboarding_completed_at && me.role?.key === "owner" && !me.workspace.is_demo) router.replace("/onboarding");
  }, [me, cfg.data, router]);
  React.useEffect(() => { if (me?.user.preferences?.sidebar_collapsed !== undefined && localStorage.getItem("sidebar-collapsed") === null) setCollapsed(!!me.user.preferences.sidebar_collapsed); }, [me?.user.id]); // eslint-disable-line react-hooks/exhaustive-deps

  if (error) {
    const code = (error as { code?: string }).code;
    if (code === "unauthenticated" || code === "session_revoked" || code === "token_expired" || code === "invalid_token") { if (typeof window !== "undefined") window.location.href = `/login?next=${encodeURIComponent(pathname)}`; return null; }
    return <div className="flex min-h-dvh items-center justify-center"><ErrorState kind={(error as { status?: number }).status === 0 ? "network" : "unavailable"} onRetry={() => window.location.reload()} /></div>;
  }
  if (isLoading || !me?.workspace) return <div className="flex min-h-dvh"><div className="glass my-3 ml-3 hidden w-[248px] rounded-2xl border border-border bg-surface p-4 md:block"><Skeleton className="h-8 w-32" /><div className="mt-8 space-y-3">{Array.from({ length: 9 }).map((_, i) => <Skeleton key={i} className="h-8" />)}</div></div><div className="flex-1 p-8"><Skeleton className="h-9 w-64" /><Skeleton className="mt-6 h-40" /><Skeleton className="mt-4 h-72" /></div></div>;

  setCurrency(me.workspace.currency); // every amount without its own currency uses the workspace one
  const allowedWhenRestricted = pathname.startsWith("/app/billing") || pathname.startsWith("/app/settings/profile") || pathname.startsWith("/app/settings/appearance") || pathname.startsWith("/app/settings/security") || pathname.startsWith("/app/settings/install") || pathname.startsWith("/app/help");
  return (
    <div className="flex min-h-dvh">
      <Sidebar collapsed={collapsed} onToggle={() => setCollapsed((c) => !c)} />
      <AiRail />
      <div className="flex min-w-0 flex-1 flex-col">
        <ImpersonationBanner /><VerifyBanner /><TrialBanner /><OfflineBanner />
        <Topbar />
        <AiTopbar />
        <main className="min-w-0 flex-1 overflow-x-clip pb-[calc(6rem+env(safe-area-inset-bottom))] md:pb-0" id="main">
          <LeadReturnLink />
          <AnimatePresence mode="wait" initial={false}>
            <motion.div key={pathname.split("/").slice(0, 3).join("/")} hidden={!!pendingPath} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.18, ease: "easeOut" }}>
              {restricted && !allowedWhenRestricted ? <RestrictedScreen /> : !featureOn(pageFeature(pathname), has) ? <div className="flex min-h-[60dvh] items-center justify-center px-6"><ErrorState kind="permission" title="Not turned on for your workspace" description="This part of the CRM isn't switched on for your workspace yet. Ask us through Help and we'll turn it on for you." /></div> : <TrainingGate>{children}</TrainingGate>}
            </motion.div>
          </AnimatePresence>
          {/* The clicked page's skeleton, shown at once while the route itself is still on its way. */}
          {pendingPath && <RouteSkeleton path={pendingPath} />}
        </main>
      </div>
      <MobileNav />
      <CompareTray />
      <LiveCalls /><DialPrompt />
      <WaCallCard />
      {has("team_chat") && <ChatAgent />}
      {has("reminders") && <><ReminderPopups /><CallNowPopup /><QuietLeadsPopup /></>}
      <AlertToasts />
      <WaPopup />
      {has("motivation") && <Celebrations />}
      {!me.workspace.sandbox_of && <><LocationTracker />{has("integrations") && <PortalTime />}</>}
      <PendingNavigation /><CommandPalette /><AiDock /><QuickCreateDrawer /><ShortcutsDialog />
      <ComposeEmail open={!!ui.compose} onOpenChange={(o) => !o && ui.closeCompose()} defaults={ui.compose?.defaults} />
    </div>
  );
}

/** Applies the look from Settings → Appearance (the owner's, or this person's own when allowed) on every device they sign in on,
    and takes it off again when they leave the app, so the landing page keeps its own look. */
function AppearanceSync({ children }: { children: React.ReactNode }) {
  const eff = useAppearance()?.effective; const { setPref, setAccent } = useTheme();
  const key = eff ? JSON.stringify(eff) : "";
  React.useEffect(() => { if (!eff) return; setPref(eff.mode); setAccent(eff.accent); applyAppearance(eff); }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  React.useEffect(() => () => applyAppearance(null), []);
  return <>{children}</>;
}

/** Shows the app in the language saved on the person's account (their own pick, or else the company's starting language).
    A language picked on this device before signing in, by someone who hasn't picked one yet, is saved to their account. */
function LanguageSync() {
  const lv = useMe().data?.language; const { lang, setLanguage } = useLanguage(); const pick = usePickLanguage();
  const asked = React.useRef<ReturnType<typeof takeSignedOutPick>>(null);
  React.useEffect(() => { asked.current = takeSignedOutPick(); }, []); // runs before the one below
  React.useEffect(() => {
    if (!lv) return;
    const device = asked.current; asked.current = null;
    // picked on the sign-in page by someone who hasn't chosen one for their account yet: that becomes their choice
    if (!lv.mine && device) { void pick(device); return; }
    if (lv.effective !== lang) void setLanguage(lv.effective);
  }, [lv?.effective, lv?.mine]); // eslint-disable-line react-hooks/exhaustive-deps
  return null;
}

/** Gives every table's Columns picker the signed-in person's id, so each person's choice is kept apart on a shared browser. */
function ColumnsUser({ children }: { children: React.ReactNode }) { const { data: me } = useMe(); return <ColumnPrefsProvider userKey={me?.user?.id}>{children}</ColumnPrefsProvider>; }

export function AppShell({ children }: { children: React.ReactNode }) {
  return <UIProvider><ColumnsUser><AppearanceSync><LanguageSync /><TourProvider><WaPopupProvider><Shell>{children}</Shell></WaPopupProvider></TourProvider></AppearanceSync></ColumnsUser></UIProvider>;
}
export { Menu, AlertTriangle };
