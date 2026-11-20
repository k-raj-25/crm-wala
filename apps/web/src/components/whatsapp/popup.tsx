"use client";
import { useQuery } from "@tanstack/react-query";
import { MessagesSquare, Minus, X } from "lucide-react";
import { usePathname, useRouter } from "next/navigation";
import * as React from "react";
import { Avatar, Button, EmptyState, ErrorState, Skeleton, WhatsAppIcon, cn } from "@crm/ui";
import { navigate } from "@/components/shell/pending-nav";
import { api } from "@/lib/api";
import { useAccess } from "@/lib/queries";
import { TeamChatBody, TeamList, TeamTabChip, useTeamUnread } from "@/components/chat/popup-team";
import { popupKey, useWaPopup, windowOpen, type PopupChat, type PopupMode } from "@/lib/wa-popup";
import { WhatsAppTab } from "./whatsapp";

type Person = { name?: string | null; first_name?: string | null };
const recordHref = (c: PopupChat) => `/app/${c.entity === "lead" ? "leads" : "contacts"}/${c.id}`;

/** Who a popped-out chat is with. Shares the record page's query, so opening the lead later costs no extra request. */
function usePerson(c: PopupChat) {
  const q = useQuery({ queryKey: ["record", c.entity, c.id], staleTime: 60_000, retry: 1, queryFn: () => api.get<Person>(`/api/v1/${c.entity === "lead" ? "leads" : "contacts"}/${c.id}`) });
  const name = q.data?.name || c.name;
  return { q, name, first: q.data?.first_name || name.split(" ")[0] || "them" };
}

/** One chat's tab in the strip across the top of the window: avatar, first name, unread count, and a small X to close it. */
function ChatTab({ chat, active, onSelect, onClose }: { chat: PopupChat; active: boolean; onSelect: () => void; onClose: () => void }) {
  const { name, first } = usePerson(chat);
  const label = name || (chat.entity === "lead" ? "Lead" : "Client");
  return (
    <div id={`wa-tab-${popupKey(chat)}`} className={cn("flex h-9 shrink-0 items-center rounded-full border pl-1 pr-1 transition-colors", active ? "border-[#25D366] bg-[#25D366]/15" : "border-border hover:bg-surface-hover")}>
      <button type="button" role="tab" aria-selected={active} onClick={onSelect} title={label} className="flex min-w-0 max-w-[9.5rem] items-center gap-1.5 rounded-full pl-0.5 pr-1.5 outline-none focus-visible:ring-2 focus-visible:ring-primary">
        <Avatar name={label} size={26} />
        <span translate="no" className={cn("truncate text-[0.8125rem]", active ? "font-semibold" : "font-medium")}>{first === "them" ? label : first}</span>
        {chat.unread > 0 && <span className="min-w-4 shrink-0 rounded-full bg-[#25D366] px-1 text-center text-[0.625rem] font-bold leading-4 text-white" aria-label={`${chat.unread} new`}>{chat.unread > 9 ? "9+" : chat.unread}</span>}
      </button>
      <button type="button" onClick={onClose} aria-label={`Close chat with ${label}`} className="grid size-6 shrink-0 place-items-center rounded-full text-fg-subtle outline-none hover:bg-surface-hover hover:text-fg focus-visible:ring-2 focus-visible:ring-primary"><X className="size-3.5" /></button>
    </div>
  );
}

/** The chat itself: the same WhatsApp tab as on the lead's page. Kept mounted while another chat shows, so a half-typed message survives switching. */
function PopupChatBody({ chat, active, onOpenRecord, onClose }: { chat: PopupChat; active: boolean; onOpenRecord: () => void; onClose: () => void }) {
  const { q, name, first } = usePerson(chat);
  const gone = (q.error as { status?: number } | null)?.status === 404;
  return (
    <div className="absolute inset-0 flex flex-col" style={{ display: active ? undefined : "none" }} role="tabpanel" aria-label={`Chat with ${name || "this person"}`}>
      {q.isLoading && !name ? <div className="space-y-3 p-4"><Skeleton className="h-14 w-full" /><Skeleton className="h-40 w-full" /></div>
        : q.isError && !name ? <ErrorState compact title={gone ? `This ${chat.entity === "lead" ? "lead" : "client"} doesn't exist any more` : "Couldn't open this chat"} description={gone ? "It may have been deleted." : undefined} onRetry={gone ? undefined : () => q.refetch()} action={<Button size="sm" variant="secondary" onClick={onClose}>Close chat</Button>} />
        : <WhatsAppTab entity={chat.entity} id={chat.id} firstName={first} name={name || first} active={active} popup={{ onOpenRecord }} />}
    </div>
  );
}

const isPhone = () => typeof window !== "undefined" && window.matchMedia("(max-width: 767px)").matches;

/** One side of the switch at the top of the window, with its own unread count. */
function SideButton({ on, onClick, icon, label, unread }: { on: boolean; onClick: () => void; icon: React.ReactNode; label: string; unread: number }) {
  return (
    <button type="button" role="tab" aria-selected={on} onClick={onClick} aria-label={unread ? `${label}, ${unread} new` : label}
      className={cn("flex h-8 min-w-0 items-center justify-center gap-1.5 rounded-full px-3 text-[0.8125rem] font-semibold outline-none transition-colors focus-visible:ring-2 focus-visible:ring-primary [&_svg]:size-4", on ? "bg-surface text-fg shadow-xs" : "text-fg-muted hover:text-fg")}>
      {icon}{label}
      {unread > 0 && <span className={cn("min-w-4 rounded-full px-1 text-center text-[0.625rem] font-bold leading-4 text-white", on ? "bg-danger" : "bg-danger")}>{unread > 9 ? "9+" : unread}</span>}
    </button>
  );
}

/** A round floating button: an icon, and a red count only when something is unread. */
function FloatButton({ label, unread, on, onClick, children }: { label: string; unread: number; on: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button type="button" onClick={onClick} aria-expanded={on} aria-label={`${label}${unread ? `, ${unread} new` : ""}`} title={label}
      className={cn("glass-pop relative grid size-12 animate-fade-in cursor-pointer place-items-center rounded-full border border-border shadow-lg outline-none transition-transform hover:scale-105 focus-visible:ring-2 focus-visible:ring-primary", on && "ring-2 ring-[var(--toggle)]")}>
      {children}
      {unread > 0 && <span className="absolute -right-1 -top-1 min-w-5 rounded-full bg-danger px-1 text-center text-[0.6875rem] font-bold leading-5 text-white shadow-sm ring-2 ring-[var(--bg)]">{unread > 99 ? "99+" : unread}</span>}
    </button>
  );
}

/** The floating Chats window, with a Team | WhatsApp switch at the top. Team holds the chats with colleagues (a list of all
    of them, and the ones you open as tabs); WhatsApp holds the customer chats you popped out. Either way, open chats sit as
    tabs across the top and the one you pick fills the window below. A computer shows it bottom-right (beside the AI button)
    and a phone as a full-screen sheet.
    Two round buttons float bottom-right: Chats (always there for anyone who can chat) and WhatsApp (only while WhatsApp
    chats are popped out). Each shows a red count only when something is unread, and opens or folds its side of the window.
    Folding (the minus button) keeps every chat open with what you'd typed. */
export function WaPopup() {
  const pop = useWaPopup(); const router = useRouter(); const { has, restricted } = useAccess(); const pathname = usePathname();
  const team = useTeamUnread();
  const state = pop?.state;
  const waOk = has("whatsapp_integration"); const teamOk = !restricted;
  // The Chats page is the team chat itself: the window steps aside there, rather than showing the same chat twice.
  const onChatsPage = pathname.startsWith("/app/chat");
  const mode: PopupMode | null = !state ? null : state.mode === "wa" ? (waOk ? "wa" : teamOk ? "team" : null) : teamOk ? "team" : waOk ? "wa" : null;
  const open = !!state && windowOpen(state) && mode !== null && (teamOk || state.chats.length > 0) && !(mode === "team" && onChatsPage);
  const expanded = open && !state!.minimized;
  // Full screen on a phone: stop the page behind it from pulling to refresh while it's up.
  React.useEffect(() => {
    if (!expanded || !isPhone()) return;
    document.documentElement.setAttribute("data-sheet-open", "");
    return () => document.documentElement.removeAttribute("data-sheet-open");
  }, [expanded]);
  const active = state?.active; const teamActive = state?.teamActive;
  React.useEffect(() => { if (expanded && mode === "wa" && active) document.getElementById(`wa-tab-${active}`)?.scrollIntoView({ block: "nearest", inline: "nearest" }); }, [expanded, mode, active, state?.chats.length]);
  React.useEffect(() => { if (expanded && mode === "team" && teamActive) document.getElementById(`team-tab-${teamActive}`)?.scrollIntoView({ block: "nearest", inline: "nearest" }); }, [expanded, mode, teamActive, state?.teams.length]);
  if (!pop || !state) return null;
  const { chats, teams, minimized } = state;
  const waUnread = chats.reduce((n, c) => n + c.unread, 0);
  const showWaButton = waOk && chats.length > 0;
  const showChatsButton = teamOk && !onChatsPage; // on the Chats page the page itself is the chat
  const teamShowing = expanded && mode === "team"; const waShowing = expanded && mode === "wa";
  const pressChats = () => {
    if (teamShowing) { pop.setMinimized(true); return; }
    if (teams.length || state.home) { pop.setMode("team"); pop.setMinimized(false); } else pop.openTeam();
  };
  const pressWa = () => { if (waShowing) pop.setMinimized(true); else { pop.setMode("wa"); pop.setMinimized(false); } };
  const buttons = (showChatsButton || showWaButton) && (
    <div data-float-chats className="fixed bottom-[calc(5.75rem+env(safe-area-inset-bottom))] right-3 z-[45] flex flex-col items-center gap-3 md:bottom-6 md:right-6">
      {showWaButton && <FloatButton label="WhatsApp chats" unread={waUnread} on={waShowing} onClick={pressWa}><WhatsAppIcon className="size-6" /></FloatButton>}
      {showChatsButton && <FloatButton label="Team chats" unread={team.total} on={teamShowing} onClick={pressChats}><MessagesSquare className="size-[22px] text-[var(--toggle)]" /></FloatButton>}
    </div>
  );
  if (!open || !mode) return buttons || null;
  const openRecord = (c: PopupChat) => { navigate(router, recordHref(c)); if (isPhone()) pop.setMinimized(true); };
  const lead = chats.find((c) => popupKey(c) === active) ?? chats[0];
  const showTeamChat = mode === "team" && !minimized && teamActive && teams.some((t) => t.id === teamActive) ? teamActive : null;
  const title = waOk && teamOk ? "Chats" : mode === "wa" ? "WhatsApp" : "Team chats";

  return (
    <>
      {buttons}
      {/* On a phone the window is a full-screen sheet over the bottom menu (z-40) and the round buttons (z-45), but under dialogs (z-50),
          so a dialog opened from inside a chat (Call to cabin, chat details, delete…) shows in front of it. */}
      <section role="dialog" aria-label="Chats" style={{ display: minimized ? "none" : undefined }}
        className="glass-pop fixed inset-0 z-[48] flex animate-fade-in flex-col overflow-hidden pb-[env(safe-area-inset-bottom)] pt-[env(safe-area-inset-top)] md:inset-auto md:bottom-6 md:right-[5.5rem] md:z-[45] md:h-[min(42rem,calc(100dvh-7rem))] md:w-[26rem] md:rounded-2xl md:border md:border-border md:p-0 md:shadow-lg">
        <header className="flex h-12 shrink-0 items-center gap-2 border-b border-border pl-2 pr-2">
          {waOk && teamOk && chats.length > 0 ? (
            <div role="tablist" aria-label="Team or WhatsApp" className="inline-flex min-w-0 items-center gap-0.5 rounded-full bg-bg-subtle p-0.5">
              <SideButton on={mode === "team"} onClick={() => pop.setMode("team")} icon={<MessagesSquare />} label="Team" unread={team.total} />
              <SideButton on={mode === "wa"} onClick={() => pop.setMode("wa")} icon={<WhatsAppIcon className="!size-4" />} label="WhatsApp" unread={waUnread} />
            </div>
          ) : <h2 className="flex min-w-0 items-center gap-2 pl-1.5 text-sm font-semibold">{mode === "wa" ? <WhatsAppIcon className="size-5 shrink-0" /> : <MessagesSquare className="size-5 shrink-0 text-primary" />}<span className="truncate">{mode === "team" ? "Team chats" : title}</span></h2>}
          <span className="flex-1" />
          <Button variant="ghost" size="icon-sm" aria-label="Minimise chats" title="Minimise: chats stay open" onClick={() => pop.setMinimized(true)}><Minus /></Button>
          <Button variant="ghost" size="icon-sm" aria-label="Close all chats" title="Close all chats" onClick={pop.closeWindow}><X /></Button>
        </header>
        {/* WhatsApp chats stay mounted (drafts kept) while the Team side shows, but only the chat on screen refreshes. */}
        <div className="flex min-h-0 flex-1 flex-col" style={{ display: mode === "wa" ? undefined : "none" }}>
          <div role="tablist" aria-label="Open WhatsApp chats" className="flex shrink-0 gap-1.5 overflow-x-auto border-b border-border px-2 py-2 [scrollbar-width:thin]">
            {chats.map((c) => <ChatTab key={popupKey(c)} chat={c} active={popupKey(c) === popupKey(lead)} onSelect={() => pop.select(popupKey(c))} onClose={() => pop.close(popupKey(c))} />)}
            {!chats.length && <span className="px-2 text-[0.8125rem] text-fg-subtle">No WhatsApp chats open</span>}
          </div>
          <div className="relative min-h-0 flex-1">
            {chats.map((c) => <PopupChatBody key={popupKey(c)} chat={c} active={mode === "wa" && !minimized && popupKey(c) === popupKey(lead)} onOpenRecord={() => openRecord(c)} onClose={() => pop.close(popupKey(c))} />)}
            {!chats.length && <EmptyState compact icon={<WhatsAppIcon className="size-8" />} title="No WhatsApp chats open" description="Open a lead or client and press the pop-out button on its WhatsApp chat, or press Open on a new-reply alert. It stays here while you move around." />}
          </div>
        </div>
        {mode === "team" && (
          <>
            <div role="tablist" aria-label="Open team chats" className="flex shrink-0 gap-1.5 overflow-x-auto border-b border-border px-2 py-2 [scrollbar-width:thin]">
              <button type="button" role="tab" aria-selected={!teamActive} onClick={() => pop.selectTeam(null)} className={cn("flex h-9 shrink-0 items-center gap-1.5 rounded-full border px-3 text-[0.8125rem] outline-none transition-colors focus-visible:ring-2 focus-visible:ring-primary", !teamActive ? "border-primary bg-primary-soft font-semibold" : "border-border font-medium hover:bg-surface-hover")}>
                <MessagesSquare className="size-4" />All chats
              </button>
              {teams.map((t) => <TeamTabChip key={t.id} tab={t} active={t.id === teamActive} unread={team.byChat[t.id] ?? 0} onSelect={() => pop.selectTeam(t.id)} onClose={() => pop.closeTeam(t.id)} />)}
            </div>
            <div className="relative min-h-0 flex-1">
              {showTeamChat
                ? <TeamChatBody id={showTeamChat} onBack={() => pop.selectTeam(null)} onClosed={() => pop.closeTeam(showTeamChat)} onOpenOther={(id) => pop.openTeam({ id })} />
                : !teamActive && <div className="absolute inset-0"><TeamList onOpen={(c) => pop.openTeam({ id: c.id, title: c.title })} /></div>}
            </div>
          </>
        )}
      </section>
    </>
  );
}

