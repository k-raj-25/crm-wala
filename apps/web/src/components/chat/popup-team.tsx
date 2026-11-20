"use client";
import { MessagesSquare, Plus, Search, X } from "lucide-react";
import * as React from "react";
import { Button, EmptyState, Input, Segmented, SkeletonRows, Tooltip, cn, useToast } from "@crm/ui";
import { openDirectChat, useChatDetail, useChatList, useChatPulse, type ChatSummary } from "@/lib/team-chat";
import { useAccess, useMe } from "@/lib/queries";
import { type TeamTab } from "@/lib/wa-popup";
import { ChatRow, OnlineStrip } from "./chat-page";
import { PersonAvatar } from "./bits";
import { ChatInfo, NewChatDialog } from "./panels";
import { ChatThread } from "./thread";

/** The unread count for each team chat, from the same pulse that drives the bell, so a tab updates without its own request. */
export function useTeamUnread() {
  const { restricted } = useAccess(); const me = useMe().data?.user?.id;
  const p = useChatPulse(!!me && !restricted).data;
  return { total: p?.unread_total ?? 0, byChat: p?.unread ?? {} };
}

/** One team chat's tab in the strip: avatar or icon, short title, unread count and a small X. */
export function TeamTabChip({ tab, active, unread, onSelect, onClose }: { tab: TeamTab; active: boolean; unread: number; onSelect: () => void; onClose: () => void }) {
  const list = useChatList().data; const c = list?.find((x) => x.id === tab.id);
  const title = c?.title || tab.title || "Chat";
  return (
    <div id={`team-tab-${tab.id}`} className={cn("flex h-9 shrink-0 items-center rounded-full border pl-1 pr-1 transition-colors", active ? "border-primary bg-primary-soft" : "border-border hover:bg-surface-hover")}>
      <button type="button" role="tab" aria-selected={active} onClick={onSelect} title={title} className="flex min-w-0 max-w-[9.5rem] items-center gap-1.5 rounded-full pl-0.5 pr-1.5 outline-none focus-visible:ring-2 focus-visible:ring-primary">
        {c?.other ? <PersonAvatar person={c.other} size={26} /> : <span className="grid size-[26px] shrink-0 place-items-center rounded-full bg-primary-soft text-primary"><MessagesSquare className="size-3.5" /></span>}
        <span translate="no" className={cn("truncate text-[0.8125rem]", active ? "font-semibold" : "font-medium")}>{title}</span>
        {unread > 0 && !active && <span className="min-w-4 shrink-0 rounded-full bg-primary px-1 text-center text-[0.625rem] font-bold leading-4 text-primary-fg" aria-label={`${unread} new`}>{unread > 9 ? "9+" : unread}</span>}
      </button>
      <button type="button" onClick={onClose} aria-label={`Close chat ${title}`} className="grid size-6 shrink-0 place-items-center rounded-full text-fg-subtle outline-none hover:bg-surface-hover hover:text-fg focus-visible:ring-2 focus-visible:ring-primary"><X className="size-3.5" /></button>
    </div>
  );
}

/** All team chats in a compact list: search, unread filter, who is online, and a button for a new chat or group. */
export function TeamList({ onOpen }: { onOpen: (c: Pick<ChatSummary, "id" | "title">) => void }) {
  const list = useChatList(); const toast = useToast();
  const [q, setQ] = React.useState(""); const [tab, setTab] = React.useState<"all" | "unread">("all"); const [newOpen, setNewOpen] = React.useState(false);
  const s = q.trim().toLowerCase();
  const rows = (list.data ?? []).filter((c) => (tab === "unread" ? c.unread > 0 || c.mentions > 0 : true) && (!s || c.title.toLowerCase().includes(s)));
  const starred = rows.filter((c) => c.starred); const rest = rows.filter((c) => !c.starred);
  const unread = (list.data ?? []).reduce((n, c) => n + (c.muted ? 0 : c.unread), 0);
  const dm = async (uid: string) => { try { onOpen({ id: await openDirectChat(uid), title: "" }); } catch (e) { toast.error("Couldn't open the chat", (e as Error).message); } };
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex items-center gap-2 px-3 pb-2 pt-2.5">
        <Input icon={<Search />} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find a chat or colleague" aria-label="Find a chat" className="flex-1" />
        <Tooltip content="New chat or group"><Button size="icon" aria-label="New chat" onClick={() => setNewOpen(true)}><Plus /></Button></Tooltip>
      </div>
      <div className="px-3 pb-2"><Segmented size="sm" value={tab} onChange={setTab} className="w-full" options={[{ value: "all", label: "All" }, { value: "unread", label: unread ? `Unread ${unread}` : "Unread" }]} /></div>
      {!s && tab === "all" && <OnlineStrip onOpen={(uid) => void dm(uid)} />}
      <div className="min-h-0 flex-1 overflow-y-auto">
        {list.isLoading ? <div className="p-3"><SkeletonRows rows={6} /></div>
          : !rows.length ? <EmptyState compact icon={<MessagesSquare />} title={s ? "No chats match" : tab === "unread" ? "You're all caught up" : "No chats yet"} description={s ? "Try another name, or start a new chat." : "Message a colleague or make a group."} action={<Button size="sm" onClick={() => setNewOpen(true)}><Plus /> New chat</Button>} />
          : (
            <ul className="space-y-0.5 p-1.5">
              {starred.length > 0 && <li className="px-2.5 pb-0.5 pt-1 text-[0.6875rem] font-semibold uppercase tracking-wider text-fg-subtle">Starred</li>}
              {starred.map((c) => <ChatRow key={c.id} c={c} active={false} onOpen={() => onOpen(c)} />)}
              {starred.length > 0 && rest.length > 0 && <li className="px-2.5 pb-0.5 pt-2 text-[0.6875rem] font-semibold uppercase tracking-wider text-fg-subtle">Chats</li>}
              {rest.map((c) => <ChatRow key={c.id} c={c} active={false} onOpen={() => onOpen(c)} />)}
            </ul>
          )}
      </div>
      <NewChatDialog open={newOpen} onOpenChange={setNewOpen} onOpened={(id) => onOpen({ id, title: "" })} />
    </div>
  );
}

/** A team chat inside the window: the same conversation as on the Chats page, with its details panel. Only the one showing is
    mounted, so a chat you aren't looking at is never marked read. */
export function TeamChatBody({ id, onBack, onClosed, onOpenOther }: { id: string; onBack: () => void; onClosed: () => void; onOpenOther: (id: string) => void }) {
  const [info, setInfo] = React.useState(false); const detail = useChatDetail(id);
  React.useEffect(() => { setInfo(false); }, [id]);
  return (
    <div className="absolute inset-0" role="tabpanel" aria-label="Team chat">
      <ChatThread key={id} id={id} onBack={onBack} onInfo={() => setInfo(true)} popup />
      <ChatInfo open={info} onOpenChange={setInfo} chat={detail.data} onLeft={onClosed} onOpenChat={onOpenOther} />
    </div>
  );
}
