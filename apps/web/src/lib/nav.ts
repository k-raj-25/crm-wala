import { Activity, BarChart3, BookOpen, Bot, Building2, CalendarDays, CheckSquare, Clock, DoorOpen, FileClock, GraduationCap, Handshake, Home, Kanban, Landmark, MapPinned, Megaphone, MessageSquareHeart, MessagesSquare, Plug, School, Settings, Sprout, UserRound, Users, Workflow } from "lucide-react";
import type { LucideIcon } from "lucide-react";

export type NavGroup = "work" | "sales" | "properties" | "insights" | "learn" | "tools";
export type NavItem = { href: string; label: string; icon: LucideIcon; perm?: string; feature?: string; chord?: string; group?: NavGroup };
/** The sidebar's folding sections, top to bottom. Home sits above them and Settings below; only one section is open at a time. */
export const NAV_GROUPS: { key: NavGroup; label: string }[] = [
  { key: "work", label: "Work" },
  { key: "sales", label: "Sales" },
  { key: "properties", label: "Properties" },
  { key: "insights", label: "Insights" },
  { key: "learn", label: "Learn & Grow" },
  { key: "tools", label: "Tools" },
];
/** Built for realtors: Home on top, then the pages grouped by the job they help with, Settings at the bottom. */
export const NAV: NavItem[] = [
  { href: "/app", label: "Home", icon: Home, chord: "h" },
  { href: "/app/tasks", label: "Today's Plan", icon: CheckSquare, perm: "tasks.read", chord: "t", group: "work" },
  // Chats holds team chat and email (the old Inbox) on one page, with a switch at the top
  { href: "/app/chat", label: "Chats", icon: MessagesSquare, chord: "x", group: "work" },
  { href: "/app/calendar", label: "Calendar", icon: CalendarDays, perm: "meetings.read", chord: "k", group: "work" },
  { href: "/app/attendance", label: "Attendance", icon: Clock, chord: "e", group: "work" },
  { href: "/app/leads", label: "Leads", icon: Users, perm: "leads.read", chord: "l", group: "sales" },
  { href: "/app/contacts", label: "Clients", icon: UserRound, perm: "contacts.read", chord: "c", group: "sales" },
  { href: "/app/pipeline", label: "Pipeline", icon: Kanban, perm: "deals.read", chord: "p", group: "sales" },
  { href: "/app/visit-feedback", label: "Visit feedback", icon: MessageSquareHeart, perm: "meetings.read", chord: "f", group: "sales" },
  // queries from brokers outside the CRM: their flat needs a buyer/tenant, or their client needs a flat
  { href: "/app/broker-requirements", label: "Broker Requirements", icon: Handshake, perm: "leads.read", chord: "d", group: "sales" },
  { href: "/app/campaigns", label: "Campaigns", icon: Megaphone, perm: "campaigns.manage", feature: "whatsapp_integration", chord: "m", group: "sales" },
  { href: "/app/projects", label: "Projects", icon: Building2, perm: "projects.read", chord: "b", group: "properties" },
  { href: "/app/inventory", label: "Inventory", icon: DoorOpen, perm: "units.read", chord: "v", group: "properties" },
  { href: "/app/rentals", label: "Rentals", icon: FileClock, perm: "units.read", chord: "y", group: "properties" },
  // societies on a map: the office, distances, the site-visit route and Client mode
  { href: "/app/map", label: "Map", icon: MapPinned, perm: "projects.read", chord: "q", group: "properties" },
  { href: "/app/reports", label: "Reports", icon: BarChart3, perm: "reports.read", chord: "r", group: "insights" },
  { href: "/app/activities", label: "Activities", icon: Activity, perm: "activities.read", chord: "a", group: "insights" },
  // Learn & Grow: Builders moved here from Properties (same page and data, same /app/companies address), with the team's learning
  { href: "/app/learn", label: "Overview", icon: Sprout, chord: "g", group: "learn" },
  { href: "/app/companies", label: "Builders", icon: Landmark, perm: "companies.read", chord: "o", group: "learn" },
  { href: "/app/learn/training", label: "Employee Training", icon: GraduationCap, chord: "i", group: "learn" },
  { href: "/app/learn/societies", label: "Society Knowledge", icon: School, chord: "z", group: "learn" },
  { href: "/app/learn/library", label: "Real Estate Learning", icon: BookOpen, chord: "w", group: "learn" },
  { href: "/app/ai", label: "AI Assistant", icon: Bot, perm: "ai.use", chord: "j", group: "tools" },
  { href: "/app/automations", label: "Automations", icon: Workflow, perm: "automations.read", chord: "u", group: "tools" },
  { href: "/app/integrations", label: "Integrations", icon: Plug, chord: "n", group: "tools" },
  { href: "/app/settings", label: "Settings", icon: Settings, chord: "s" },
];
/** Whether a menu item is the page you're on (a deal page counts as Pipeline). */
export const navActive = (href: string, pathname: string) =>
  href === "/app" || href === "/app/learn" ? pathname === href : pathname.startsWith(href) || (href === "/app/pipeline" && pathname.startsWith("/app/deals")) || (href === "/app/chat" && pathname.startsWith("/app/inbox"));
/** The section holding the page you're on, if any. */
export const groupOf = (pathname: string) => NAV.find((n) => n.group && navActive(n.href, pathname))?.group;
/** What a guided tour step points at for each menu item: `nav-leads`, `nav-home`… (see components/training). */
export const navKey = (href: string) => `nav-${href === "/app" ? "home" : href.slice(5)}`;
export const MOBILE_PRIMARY = ["/app", "/app/projects", "/app/leads", "/app/tasks"];
