import { Activity, BarChart3, BookOpen, Bot, Building2, CalendarDays, CheckSquare, Clock, Database, DoorOpen, FileClock, GraduationCap, Handshake, Home, Kanban, Landmark, MapPinned, Megaphone, MessageSquareHeart, MessagesSquare, Plug, School, Settings, Sprout, UserRound, Users, Workflow } from "lucide-react";
import type { LucideIcon } from "lucide-react";

export type NavGroup = "work" | "sales" | "properties" | "insights" | "learn" | "tools";
export type NavItem = { href: string; label: string; icon: LucideIcon; perm?: string; feature?: string | string[]; chord?: string; group?: NavGroup };
/** The sidebar's folding sections, top to bottom. Home sits above them and Settings below; only one section is open at a time. */
export const NAV_GROUPS: { key: NavGroup; label: string }[] = [
  { key: "work", label: "Work" },
  { key: "sales", label: "Sales" },
  { key: "properties", label: "Properties" },
  { key: "insights", label: "Insights" },
  { key: "learn", label: "Learn & Grow" },
  { key: "tools", label: "Tools" },
];
/** Built for realtors: Home, All Leads and Pipeline on top, then the pages grouped by the job they help with, Settings at the bottom. */
export const NAV: NavItem[] = [
  { href: "/app", label: "Home", icon: Home, chord: "h" },
  // the two big buttons under Home
  { href: "/app/leads", label: "All Leads", icon: Users, perm: "leads.read", chord: "l" },
  { href: "/app/pipeline", label: "Pipeline", icon: Kanban, perm: "deals.read", chord: "p" },
  { href: "/app/tasks", label: "Today's Plan", icon: CheckSquare, perm: "tasks.read", chord: "t", group: "work" },
  // Chats holds team chat and email (the old Inbox) on one page, with a switch at the top
  { href: "/app/chat", label: "Chats", icon: MessagesSquare, feature: "team_chat", chord: "x", group: "work" },
  { href: "/app/calendar", label: "Calendar", icon: CalendarDays, perm: "meetings.read", feature: "team_chat", chord: "k", group: "work" },
  { href: "/app/attendance", label: "Attendance", icon: Clock, chord: "e", group: "work" },
  { href: "/app/visit-feedback", label: "Visit feedback", icon: MessageSquareHeart, perm: "meetings.read", feature: "map", chord: "f", group: "sales" },
  // queries from brokers outside the CRM: their flat needs a buyer/tenant, or their client needs a flat
  { href: "/app/broker-requirements", label: "Broker Requirements", icon: Handshake, perm: "leads.read", feature: "broker_requirements", chord: "d", group: "sales" },
  { href: "/app/campaigns", label: "Campaigns", icon: Megaphone, perm: "campaigns.manage", feature: "whatsapp_integration", chord: "m", group: "sales" },
  { href: "/app/projects", label: "Projects", icon: Building2, perm: "projects.read", chord: "b", group: "properties" },
  { href: "/app/inventory", label: "Inventory", icon: DoorOpen, perm: "units.read", chord: "v", group: "properties" },
  // real projects shared by every workspace, to look up and copy into Projects (every letter is taken, so no shortcut)
  { href: "/app/database", label: "Database", icon: Database, perm: "projects.read", group: "properties" },
  // people whose flats we sell or let; buyers and tenants are leads
  { href: "/app/contacts", label: "Flat owners", icon: UserRound, perm: "contacts.read", chord: "c", group: "properties" },
  { href: "/app/rentals", label: "Rentals", icon: FileClock, perm: "units.read", feature: "rentals", chord: "y", group: "properties" },
  // societies on a map: the office, distances, the site-visit route and Client mode
  { href: "/app/map", label: "Map", icon: MapPinned, perm: "projects.read", feature: "map", chord: "q", group: "properties" },
  { href: "/app/reports", label: "Reports", icon: BarChart3, perm: "reports.read", feature: "advanced_reports", chord: "r", group: "insights" },
  { href: "/app/activities", label: "Activities", icon: Activity, perm: "activities.read", feature: "advanced_reports", chord: "a", group: "insights" },
  // Learn & Grow: Builders moved here from Properties (same page and data, same /app/companies address), with the team's learning
  { href: "/app/learn", label: "Overview", icon: Sprout, feature: "learn", chord: "g", group: "learn" },
  { href: "/app/companies", label: "Builders", icon: Landmark, perm: "companies.read", feature: "learn", chord: "o", group: "learn" },
  { href: "/app/learn/training", label: "Employee Training", icon: GraduationCap, feature: "learn", chord: "i", group: "learn" },
  { href: "/app/learn/societies", label: "Society Knowledge", icon: School, feature: "learn", chord: "z", group: "learn" },
  { href: "/app/learn/library", label: "Real Estate Learning", icon: BookOpen, feature: "learn", chord: "w", group: "learn" },
  { href: "/app/ai", label: "AI Assistant", icon: Bot, perm: "ai.use", feature: "ai_assistant", chord: "j", group: "tools" },
  { href: "/app/automations", label: "Automations", icon: Workflow, perm: "automations.read", feature: "automation_builder", chord: "u", group: "tools" },
  { href: "/app/integrations", label: "Integrations", icon: Plug, feature: ["integrations", "whatsapp_integration", "email", "calling", "advanced_reports"], chord: "n", group: "tools" },
  { href: "/app/settings", label: "Settings", icon: Settings, chord: "s" },
];
/** Starter mode: a menu item with a feature shows when the workspace has it (a list = any of them). */
export const featureOn = (f: string | string[] | undefined, has: (f: string) => boolean) => !f || (Array.isArray(f) ? f.some(has) : has(f));
/** Settings sections that belong to an add-on pack (a list = any of them). Sections not listed are always there. */
export const SETTINGS_FEATURE: Record<string, string | string[]> = {
  ai: "ai_assistant", reminders: "reminders", notifications: "reminders", "first-call": "reminders", "quiet-leads": "reminders",
  email: "email", welcome: ["email", "whatsapp_integration"], rentals: "rentals", motivation: "motivation", training: "learn",
  "lead-assignment": "advanced_permissions", "lead-visibility": "advanced_permissions", "project-access": "advanced_permissions", tags: "advanced_permissions", audit: "advanced_permissions",
};
/** shortcut: no billing for now (Kamal 2026-12-17): trials end in "Contact sales to renew". Set true when online payments start. */
export const BILLING = false;
/** Pages outside the menu that belong to a pack. */
const EXTRA_PAGES: [string, string][] = [["/app/inbox", "team_chat"], ["/app/training", "learn"], ...(BILLING ? [] : [["/app/billing", "billing"] as [string, string]])];
/** The feature the page at this address needs, if any (opened from an old link or typed in). */
export function pageFeature(pathname: string): string | string[] | undefined {
  const item = NAV.filter((n) => n.href !== "/app" && n.feature && (pathname === n.href || pathname.startsWith(n.href + "/"))).sort((a, b) => b.href.length - a.href.length)[0];
  if (item) return item.feature;
  const extra = EXTRA_PAGES.find(([p]) => pathname === p || pathname.startsWith(p + "/"));
  if (extra) return extra[1];
  const sec = pathname.startsWith("/app/settings/") ? pathname.split("/")[3] : undefined;
  return sec ? SETTINGS_FEATURE[sec] : undefined;
}
/** Whether a menu item is the page you're on (a deal page counts as Pipeline). */
export const navActive = (href: string, pathname: string) =>
  href === "/app" || href === "/app/learn" ? pathname === href : pathname.startsWith(href) || (href === "/app/pipeline" && pathname.startsWith("/app/deals")) || (href === "/app/chat" && pathname.startsWith("/app/inbox"));
/** All Leads and Pipeline: outside the folding sections, always in sight. */
export const isMainNav = (n: NavItem) => n.href === "/app/leads" || n.href === "/app/pipeline";
/** The section holding the page you're on, if any. */
export const groupOf = (pathname: string) => NAV.find((n) => n.group && navActive(n.href, pathname))?.group;
/** What a guided tour step points at for each menu item: `nav-leads`, `nav-home`… (see components/training). */
export const navKey = (href: string) => `nav-${href === "/app" ? "home" : href.slice(5)}`;
export const MOBILE_PRIMARY = ["/app", "/app/leads", "/app/pipeline", "/app/tasks"];
