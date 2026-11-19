"use client";
import { useQuery } from "@tanstack/react-query";
import { Minus, X } from "lucide-react";
import { useRouter } from "next/navigation";
import * as React from "react";
import { Avatar, Button, ErrorState, Skeleton, WhatsAppIcon, cn } from "@crm/ui";
import { navigate } from "@/components/shell/pending-nav";
import { api } from "@/lib/api";
import { useAccess } from "@/lib/queries";
import { popupKey, useWaPopup, type PopupChat } from "@/lib/wa-popup";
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

/** The floating WhatsApp window. Open chats sit as tabs across the top; the one you pick fills the window below.
    A computer shows it bottom-right (beside the AI button) and a phone as a full-screen sheet. Fold it away with the minus
    button: it becomes a small bubble that counts new messages, and every chat stays open and keeps what you'd typed. */
export function WaPopup() {
  const pop = useWaPopup(); const router = useRouter(); const { has } = useAccess();
  const state = pop?.state;
  const open = !!state && state.chats.length > 0 && has("whatsapp_integration");
  const expanded = open && !state!.minimized;
  // Full screen on a phone: stop the page behind it from pulling to refresh while it's up.
  React.useEffect(() => {
    if (!expanded || !isPhone()) return;
    document.documentElement.setAttribute("data-sheet-open", "");
    return () => document.documentElement.removeAttribute("data-sheet-open");
  }, [expanded]);
  const active = state?.active;
  React.useEffect(() => { if (expanded && active) document.getElementById(`wa-tab-${active}`)?.scrollIntoView({ block: "nearest", inline: "nearest" }); }, [expanded, active, state?.chats.length]);
  if (!pop || !state || !open) return null;
  const { chats, minimized } = state;
  const unread = chats.reduce((n, c) => n + c.unread, 0);
  const openRecord = (c: PopupChat) => { navigate(router, recordHref(c)); if (isPhone()) pop.setMinimized(true); };
  const lead = chats.find((c) => popupKey(c) === active) ?? chats[0];

  return (
    <>
      {minimized && (
        <button type="button" onClick={() => pop.setMinimized(false)} aria-label={`Open WhatsApp chats${unread ? `, ${unread} new` : ""}`}
          className="glass-pop fixed bottom-[calc(5.75rem+env(safe-area-inset-bottom))] left-3 z-[45] flex h-12 max-w-[calc(100vw-6.5rem)] animate-fade-in items-center gap-2.5 rounded-full border border-border pl-3.5 pr-4 shadow-lg transition-transform hover:scale-[1.02] md:bottom-6 md:left-auto md:right-[5.5rem]">
          <span className="relative shrink-0"><WhatsAppIcon className="size-6" />{unread > 0 && <span className="absolute -right-2 -top-2 min-w-4 rounded-full bg-danger px-1 text-center text-[0.625rem] font-bold leading-4 text-white">{unread > 9 ? "9+" : unread}</span>}</span>
          <span translate="no" className="min-w-0 truncate text-sm font-medium">{chats.length === 1 ? <UsualName chat={chats[0]} /> : `${chats.length} chats`}</span>
        </button>
      )}
      <section role="dialog" aria-label="WhatsApp chats" style={{ display: minimized ? "none" : undefined }}
        className="glass-pop fixed inset-0 z-[55] flex animate-fade-in flex-col overflow-hidden pb-[env(safe-area-inset-bottom)] pt-[env(safe-area-inset-top)] md:inset-auto md:bottom-6 md:right-[5.5rem] md:z-[45] md:h-[min(42rem,calc(100dvh-7rem))] md:w-[26rem] md:rounded-2xl md:border md:border-border md:p-0 md:shadow-lg">
        <header className="flex h-12 shrink-0 items-center gap-2 border-b border-border pl-3.5 pr-2">
          <WhatsAppIcon className="size-5 shrink-0" />
          <h2 className="min-w-0 flex-1 truncate text-sm font-semibold">WhatsApp chats <span className="font-normal text-fg-subtle">· {chats.length}</span></h2>
          <Button variant="ghost" size="icon-sm" aria-label="Minimise chats" title="Minimise: chats stay open" onClick={() => pop.setMinimized(true)}><Minus /></Button>
          <Button variant="ghost" size="icon-sm" aria-label="Close all chats" title="Close all chats" onClick={pop.closeAll}><X /></Button>
        </header>
        <div role="tablist" aria-label="Open chats" className="flex shrink-0 gap-1.5 overflow-x-auto border-b border-border px-2 py-2 [scrollbar-width:thin]">
          {chats.map((c) => <ChatTab key={popupKey(c)} chat={c} active={popupKey(c) === popupKey(lead)} onSelect={() => pop.select(popupKey(c))} onClose={() => pop.close(popupKey(c))} />)}
        </div>
        <div className="relative min-h-0 flex-1">
          {chats.map((c) => <PopupChatBody key={popupKey(c)} chat={c} active={popupKey(c) === popupKey(lead)} onOpenRecord={() => openRecord(c)} onClose={() => pop.close(popupKey(c))} />)}
        </div>
      </section>
    </>
  );
}

function UsualName({ chat }: { chat: PopupChat }) { const { name, first } = usePerson(chat); return <>{first === "them" ? name || "WhatsApp" : first}</>; }
