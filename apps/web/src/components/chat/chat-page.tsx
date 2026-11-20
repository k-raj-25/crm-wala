"use client";
import { useQuery } from "@tanstack/react-query";
import { AtSign, BellOff, Building2, MessagesSquare, Phone, PhoneIncoming, PhoneMissed, PhoneOutgoing, Plus, Search, Sparkles, Star, Users, Video } from "lucide-react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import * as React from "react";
import { Button, EmptyState, Input, Segmented, SkeletonRows, Tooltip, cn, timeAgo, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { chatKeys, chatLink, clock, openDirectChat, useChatDetail, useChatList, useChatPeople, type CallView, type ChatSummary } from "@/lib/team-chat";
import * as engine from "./call-engine";
import { setOpenChat } from "./chat-agent";
import { MyStatusMenu, PersonAvatar, shortAgo } from "./bits";
import { ChatsTabs } from "./chats-tabs";
import { CallDetails } from "./call-details";
import { NewChatDialog, ChatInfo } from "./panels";
import { ChatThread, SearchDialog } from "./thread";

type Tab = "all" | "unread" | "groups" | "calls";

export function ChatRow({ c, active, onOpen }: { c: ChatSummary; active: boolean; onOpen: () => void }) {
  const icon = c.kind === "record" ? <Building2 className="size-4" /> : <Users className="size-4" />;
  return (
    <li>
      <button type="button" onClick={onOpen} aria-current={active ? "page" : undefined}
        className={cn("flex w-full cursor-pointer items-center gap-3 rounded-xl px-2.5 py-2.5 text-left transition-colors hover:bg-surface-hover", active && "bg-primary-soft/70")}>
        {c.other ? <PersonAvatar person={c.other} size={42} presence={c.other.presence} /> : <span className="grid size-[42px] shrink-0 place-items-center rounded-full bg-primary-soft text-primary">{icon}</span>}
        <span className="min-w-0 flex-1">
          <span className="flex items-baseline gap-2">
            <span className={cn("min-w-0 flex-1 truncate text-sm", c.unread ? "font-semibold" : "font-medium")}>{c.title}</span>
            <span className={cn("shrink-0 text-[0.6875rem]", c.unread ? "font-semibold text-primary" : "text-fg-subtle")}>{timeAgo(c.last_message_at)}</span>
          </span>
          <span className="mt-0.5 flex items-center gap-1.5">
            {c.active_call && <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-success-soft px-1.5 text-[0.6875rem] font-medium text-success"><Phone className="size-3" /> On a call</span>}
            <span className={cn("min-w-0 flex-1 truncate text-[0.8125rem]", c.unread ? "text-fg" : "text-fg-muted")}>{c.last_sender && c.kind !== "direct" ? <span className="font-medium">{c.last_sender}: </span> : null}{c.last_preview ?? "No messages yet"}</span>
            {c.starred && <Star className="size-3.5 shrink-0 fill-warning text-warning" aria-label="Starred" />}
            {c.muted && <BellOff className="size-3.5 shrink-0 text-fg-subtle" aria-label="Muted" />}
            {c.mentions > 0 && <span className="grid size-5 shrink-0 place-items-center rounded-full bg-primary text-primary-fg" aria-label="You were mentioned"><AtSign className="size-3" /></span>}
            {c.unread > 0 && <span className={cn("min-w-5 shrink-0 rounded-full px-1.5 text-center text-[0.6875rem] font-semibold leading-5", c.muted ? "bg-bg-subtle text-fg-muted" : "bg-primary text-primary-fg")}>{c.unread > 99 ? "99+" : c.unread}</span>}
          </span>
        </span>
      </button>
    </li>
  );
}

function CallsList() {
  const q = useQuery({ queryKey: chatKeys.calls, queryFn: () => api.get<CallView[]>("/api/v1/chat/calls"), refetchInterval: 30_000 });
  const toast = useToast(); const [open, setOpen] = React.useState<string | null>(null);
  const again = async (c: CallView) => { try { await engine.startCall(c.conversation_id, c.conversation_title ?? "Call", c.media); } catch (e) { toast.error("Couldn't call", (e as Error).message); } };
  if (q.isLoading) return <div className="p-3"><SkeletonRows rows={6} /></div>;
  if (!q.data?.length) return <EmptyState compact icon={<Phone />} title="No calls yet" description="Call a colleague from any chat with the phone or camera button." />;
  return (
    <ul className="space-y-0.5 p-1.5">
      {q.data.map((c) => {
        const missed = c.status === "missed" || (c.incoming && !c.answered_at && c.status === "ended");
        const Icon = missed ? PhoneMissed : c.incoming ? PhoneIncoming : PhoneOutgoing;
        return (
          <li key={c.id} className="flex items-center gap-2 rounded-xl px-2 py-2 hover:bg-surface-hover">
            <button type="button" onClick={() => setOpen(c.id)} aria-label={`Details of the call with ${c.conversation_title}`} className="flex min-w-0 flex-1 cursor-pointer items-center gap-3 text-left">
              <span className={cn("grid size-10 shrink-0 place-items-center rounded-full", missed ? "bg-danger-soft text-danger" : "bg-bg-subtle text-fg-muted")}><Icon className="size-4" /></span>
              <span className="min-w-0 flex-1"><span className={cn("flex items-center gap-1.5 truncate text-sm font-medium", missed && "text-danger")}><span className="truncate">{c.conversation_title}</span>
                  {c.recording_file && <span className="size-2 shrink-0 rounded-full bg-danger" title="Recorded" aria-label="Recorded" />}
                  {c.summary?.status === "done" && <Sparkles className="size-3.5 shrink-0 text-primary" aria-label="AI notes" />}</span>
                <span className="block truncate text-xs text-fg-muted">{c.media === "video" ? "Video" : "Voice"} · {missed ? "Missed" : c.incoming ? "Incoming" : "Outgoing"} · {shortAgo(c.started_at)}{c.duration_seconds ? ` · ${clock(c.duration_seconds)}` : ""}</span></span>
            </button>
            <Button size="icon-sm" variant="ghost" aria-label="Call again" onClick={() => void again(c)}>{c.media === "video" ? <Video /> : <Phone />}</Button>
          </li>
        );
      })}
      <CallDetails callId={open} onClose={() => setOpen(null)} onCallAgain={(c) => { setOpen(null); void again(c); }} />
    </ul>
  );
}

/** The people who are at work right now, so starting a chat is one tap. */
export function OnlineStrip({ onOpen }: { onOpen: (userId: string) => void }) {
  const people = useChatPeople();
  const here = (people.data ?? []).filter((p) => p.presence && ["online", "busy", "screen_sharing"].includes(p.presence.state)).slice(0, 14);
  if (!here.length) return null;
  return (
    <div className="border-b border-border px-3 pb-2.5 pt-1">
      <p className="mb-1.5 text-[0.6875rem] font-semibold uppercase tracking-wider text-fg-subtle">Online now</p>
      <div className="-mx-1 flex gap-2 overflow-x-auto px-1 pb-0.5 [scrollbar-width:none]">
        {here.map((p) => (
          <button key={p.id} type="button" onClick={() => onOpen(p.id)} title={`${p.name} · ${p.presence?.label}`} className="flex w-14 shrink-0 cursor-pointer flex-col items-center gap-1 rounded-lg py-1 hover:bg-surface-hover">
            <PersonAvatar person={p} size={38} presence={p.presence} /><span className="w-full truncate text-center text-[0.6875rem]">{p.name.split(" ")[0]}</span>
          </button>
        ))}
      </div>
    </div>
  );
}

/** While a chat is open on a phone: the size and place of the visible screen (it shrinks when the keyboard opens). */
function useFullScreenChat(open: boolean): React.CSSProperties | null {
  const [box, setBox] = React.useState<{ h: number; y: number } | null>(null);
  const [phone, setPhone] = React.useState(false);
  React.useEffect(() => {
    const mq = window.matchMedia("(max-width: 767px)");
    const f = () => setPhone(mq.matches); f(); mq.addEventListener("change", f);
    return () => mq.removeEventListener("change", f);
  }, []);
  const on = open && phone;
  React.useEffect(() => {
    if (!on) { setBox(null); return; }
    const vv = window.visualViewport;
    const f = () => setBox({ h: vv?.height ?? window.innerHeight, y: vv?.offsetTop ?? 0 });
    f(); vv?.addEventListener("resize", f); vv?.addEventListener("scroll", f); window.addEventListener("resize", f);
    const root = document.documentElement; root.setAttribute("data-chat-full", "");
    return () => { vv?.removeEventListener("resize", f); vv?.removeEventListener("scroll", f); window.removeEventListener("resize", f); root.removeAttribute("data-chat-full"); };
  }, [on]);
  if (!on || !box) return null;
  // a call made small sits in a slim bar at the very top; the chat starts below it
  return { top: `calc(${box.y}px + var(--call-bar, 0px))`, height: `calc(${box.h}px - var(--call-bar, 0px))` };
}

function ChatPageInner() {
  const pathname = usePathname(); const router = useRouter(); const sp = useSearchParams(); const toast = useToast();
  const id = pathname.startsWith("/app/chat/") ? pathname.split("/")[3] || null : null;
  const focus = sp.get("m");
  const list = useChatList(); const detail = useChatDetail(id);
  const [tab, setTab] = React.useState<Tab>("all"); const [q, setQ] = React.useState("");
  const [newOpen, setNewOpen] = React.useState(false); const [info, setInfo] = React.useState(false); const [searchAll, setSearchAll] = React.useState(false);
  // The chat fills the screen below the top bar (and any banner above it), so only the messages scroll.
  const frame = React.useRef<HTMLDivElement>(null); const [top, setTop] = React.useState(128);
  React.useLayoutEffect(() => {
    const measure = () => { const el = frame.current; if (el) setTop(Math.max(0, Math.round(el.getBoundingClientRect().top + window.scrollY))); };
    measure();
    const ro = new ResizeObserver(measure); ro.observe(document.body);
    window.addEventListener("resize", measure);
    return () => { ro.disconnect(); window.removeEventListener("resize", measure); };
  }, []);

  React.useEffect(() => { setOpenChat(id); return () => setOpenChat(null); }, [id]);
  // On a phone an open chat fills the whole screen (like WhatsApp): no top bar or bottom menu, and it follows the
  // keyboard so the message box always sits right above it.
  const full = useFullScreenChat(!!id);
  React.useEffect(() => { setInfo(false); }, [id]);
  const open = (cid: string, extra?: string) => router.push(chatLink(cid, extra));
  const dm = async (uid: string) => { try { open(await openDirectChat(uid)); } catch (e) { toast.error("Couldn't open the chat", (e as Error).message); } };

  const s = q.trim().toLowerCase();
  const rows = (list.data ?? []).filter((c) => (tab === "unread" ? c.unread > 0 || c.mentions > 0 : tab === "groups" ? c.kind !== "direct" : true) && (!s || c.title.toLowerCase().includes(s)));
  const starred = rows.filter((c) => c.starred); const rest = rows.filter((c) => !c.starred);
  const unread = (list.data ?? []).reduce((n, c) => n + (c.muted ? 0 : c.unread), 0);

  return (
    <div className="px-3 pb-3 pt-4 sm:px-8 sm:pb-6 sm:pt-6">
      <div ref={frame} style={{ "--chat-top": `${top}px`, ...full } as React.CSSProperties}
        className={cn("glass flex overflow-hidden border-border bg-surface",
          full ? "fixed inset-x-0 top-0 z-[41] rounded-none border-0 pb-[env(safe-area-inset-bottom)] pt-[env(safe-area-inset-top)] shadow-none"
            : "h-[calc(100dvh-var(--chat-top)-7rem-env(safe-area-inset-bottom))] min-h-[26rem] rounded-2xl border shadow-sm md:h-[calc(100dvh-var(--chat-top)-1.5rem)]")}>
        <aside className={cn("flex w-full min-w-0 flex-col border-r border-border md:w-[340px] md:shrink-0 lg:w-[360px]", id && "hidden md:flex")}>
          <div className="flex items-center gap-2 px-3 pb-2 pt-3">
            <ChatsTabs active="chats" />
            <span className="flex-1" />
            <MyStatusMenu />
            <Tooltip content="Search all messages"><Button size="icon-sm" variant="ghost" aria-label="Search all messages" onClick={() => setSearchAll(true)}><Search /></Button></Tooltip>
            <Tooltip content="New chat or group"><Button size="icon-sm" aria-label="New chat" onClick={() => setNewOpen(true)}><Plus /></Button></Tooltip>
          </div>
          <div className="space-y-2 px-3 pb-2">
            <Input icon={<Search />} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find a chat or colleague" aria-label="Find a chat" />
            <Segmented size="sm" value={tab} onChange={setTab} className="w-full"
              options={[{ value: "all", label: "All" }, { value: "unread", label: unread ? `Unread ${unread}` : "Unread" }, { value: "groups", label: "Groups" }, { value: "calls", label: "Calls" }]} />
          </div>
          {tab !== "calls" && !s && <OnlineStrip onOpen={(uid) => void dm(uid)} />}
          <div className="min-h-0 flex-1 overflow-y-auto">
            {tab === "calls" ? <CallsList />
              : list.isLoading ? <div className="p-3"><SkeletonRows rows={7} /></div>
              : !rows.length ? (
                <EmptyState compact icon={<MessagesSquare />} title={s ? "No chats match" : tab === "unread" ? "You're all caught up" : "No chats yet"}
                  description={s ? "Try another name, or start a new chat." : "Message a colleague, make a group, or press Team chat on any lead to discuss it with the team."}
                  action={<Button size="sm" onClick={() => setNewOpen(true)}><Plus /> New chat</Button>} />
              ) : (
                <ul className="space-y-0.5 p-1.5">
                  {starred.length > 0 && <li className="px-2.5 pb-0.5 pt-1 text-[0.6875rem] font-semibold uppercase tracking-wider text-fg-subtle">Starred</li>}
                  {starred.map((c) => <ChatRow key={c.id} c={c} active={c.id === id} onOpen={() => open(c.id)} />)}
                  {starred.length > 0 && rest.length > 0 && <li className="px-2.5 pb-0.5 pt-2 text-[0.6875rem] font-semibold uppercase tracking-wider text-fg-subtle">Chats</li>}
                  {rest.map((c) => <ChatRow key={c.id} c={c} active={c.id === id} onOpen={() => open(c.id)} />)}
                </ul>
              )}
          </div>
        </aside>
        <section className={cn("min-w-0 flex-1", !id && "hidden md:block")}>
          {id ? <ChatThread key={id} id={id} focusMessage={focus} onBack={() => router.push("/app/chat")} onInfo={() => setInfo(true)} />
            : (
              <div className="grid h-full place-items-center p-8">
                <EmptyState icon={<MessagesSquare />} title="Talk to your team, right inside the CRM"
                  description="Chat one-on-one or in groups, send files and voice notes, share leads and flats as cards, and call each other. Phone numbers are never shown in chat cards."
                  action={<Button onClick={() => setNewOpen(true)}><Plus /> New chat</Button>} />
              </div>
            )}
        </section>
      </div>
      <NewChatDialog open={newOpen} onOpenChange={setNewOpen} onOpened={(cid) => open(cid)} />
      <ChatInfo open={info} onOpenChange={setInfo} chat={detail.data} onLeft={() => router.push("/app/chat")} onOpenChat={(cid) => open(cid)} />
      <SearchDialog open={searchAll} onOpenChange={setSearchAll} onPick={(mid, cid) => { setSearchAll(false); open(cid, `m=${mid}`); }} />
    </div>
  );
}

export function ChatPage() { return <React.Suspense><ChatPageInner /></React.Suspense>; }
