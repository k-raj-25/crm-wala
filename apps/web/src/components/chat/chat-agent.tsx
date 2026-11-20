"use client";
import { useQueryClient } from "@tanstack/react-query";
import { MessagesSquare } from "lucide-react";
import { usePathname } from "next/navigation";
import * as React from "react";
import { useToast } from "@crm/ui";
import { useAccess, useMe } from "@/lib/queries";
import { useOpenTeamChat, useWaPopup, windowOpen } from "@/lib/wa-popup";
import { chatKeys, onChatPush, useChatPulse, useChatPushBridge, type CallView } from "@/lib/team-chat";
import * as engine from "./call-engine";
import { CallWindow, IncomingCallCard, useLiveCall } from "./call-ui";
import { CabinPopup } from "./cabin";

/** The id of the chat open on screen right now (set by the chat page), so its messages don't also pop up as toasts. */
let openChat: string | null = null;
export function setOpenChat(id: string | null) { openChat = id; }

/** Mounted once in the app shell: keeps unread counts fresh, pops up new messages, rings for calls and shows the call window. */
export function ChatAgent() {
  const { restricted } = useAccess();
  const me = useMe().data?.user?.id;
  const pulse = useChatPulse(!!me && !restricted);
  const toast = useToast(); const pathname = usePathname(); const qc = useQueryClient();
  const live = useLiveCall();
  const pop = useWaPopup(); const popRef = React.useRef(pop); popRef.current = pop;
  const openTeam = useOpenTeamChat(); const openTeamRef = React.useRef(openTeam); openTeamRef.current = openTeam;
  const [dismissed, setDismissed] = React.useState<Set<string>>(new Set());
  useChatPushBridge();

  React.useEffect(() => { if (me) engine.setCallUser(me); }, [me]);
  React.useEffect(() => {
    engine.onCallEnded((c) => {
      void qc.invalidateQueries({ queryKey: ["chat-messages", c.conversation_id] });
      void qc.invalidateQueries({ queryKey: chatKeys.list });
      void qc.invalidateQueries({ queryKey: chatKeys.calls });
    });
  }, [qc]);
  // a call push: ask straight away instead of waiting for the next check
  React.useEffect(() => onChatPush((a) => { if (a.type === "team_call" || a.type === "cabin") void pulse.refetch(); }), [pulse]);

  const fresh = pulse.data?.fresh; const quiet = !!pulse.data?.quiet || (live?.screen ?? false);
  React.useEffect(() => {
    if (!fresh?.length) return;
    // Busy, or sharing the screen: only @mentions pop up (a colleague's message shouldn't appear in front of everyone)
    const show = fresh.filter((m) => !((openChat === m.conversation_id || popRef.current?.visibleTeamChat() === m.conversation_id) && document.visibilityState === "visible") && (!quiet || m.mentions_me));
    if (show.length > 2) {
      toast.toast({ tone: "info", icon: <MessagesSquare className="size-5" />, title: `${show.length} new chat messages`, action: { label: "Open chat", onClick: () => openTeamRef.current(null) }, duration: 7000 });
    } else {
      for (const m of show.slice(0, 2).reverse()) {
        toast.toast({ tone: "info", icon: <MessagesSquare className="size-5" />, title: `${m.sender?.name ?? "Team chat"}${m.conversation_title ? ` · ${m.conversation_title}` : ""}${m.mentions_me ? " mentioned you" : ""}`,
                      description: (m.deleted ? "Message deleted" : m.kind === "voice" ? "🎤 Voice note" : m.body ?? m.card?.title ?? m.attachments[0]?.name ?? "").slice(0, 140),
                      action: { label: "Reply", onClick: () => openTeamRef.current(m.conversation_id, m.conversation_title ?? "") }, duration: 7000 });
      }
    }
    void qc.invalidateQueries({ queryKey: chatKeys.list });
  }, [fresh, toast, qc]); // eslint-disable-line react-hooks/exhaustive-deps

  // Opening the app from a call alert (?call=) answers nothing by itself, but brings the ringing card up at once.
  React.useEffect(() => { if (typeof window !== "undefined" && new URLSearchParams(window.location.search).get("call")) void pulse.refetch(); }, [pathname]); // eslint-disable-line react-hooks/exhaustive-deps

  const ringing: CallView[] = (pulse.data?.ringing ?? []).filter((c) => !dismissed.has(c.id) && live?.call.id !== c.id);
  return (
    <>
      <CallWindow />
      {!!pulse.data?.cabin?.length && <CabinPopup calls={pulse.data.cabin} onAnswered={() => { void pulse.refetch(); void qc.invalidateQueries({ queryKey: chatKeys.list }); }} />}
      {ringing.length > 0 && (
        <div className="pointer-events-none fixed inset-x-3 top-[calc(5rem+env(safe-area-inset-top))] z-[75] flex flex-col items-center gap-2 sm:inset-x-auto sm:right-6 sm:items-end">
          {ringing.slice(0, 3).map((c) => <IncomingCallCard key={c.id} call={c} title={c.conversation_title ?? ""} onDone={() => { setDismissed((d) => new Set(d).add(c.id)); void pulse.refetch(); }} />)}
        </div>
      )}
    </>
  );
}

/** The chat button in the top bar, with the unread count (team and WhatsApp together). It opens the floating Chats window over
    the page you're on; on the Chats page itself it just stays there. */
export function ChatTopButton() {
  const { restricted } = useAccess(); const me = useMe().data?.user?.id;
  const pop = useWaPopup(); const openTeam = useOpenTeamChat(); const pathname = usePathname();
  const team = useChatPulse(!!me && !restricted).data?.unread_total ?? 0;
  const n = team + (pop?.state.chats.reduce((k, c) => k + c.unread, 0) ?? 0);
  if (restricted) return null;
  const shown = !!pop && windowOpen(pop.state) && !pop.state.minimized;
  return (
    <button type="button" aria-label={n ? `Chats, ${n} unread` : "Chats"} aria-expanded={shown} aria-current={pathname.startsWith("/app/chat") ? "page" : undefined}
      onClick={() => { if (shown) pop!.setMinimized(true); else if (pop && windowOpen(pop.state)) pop.setMinimized(false); else openTeam(null); }}
      className="relative grid size-9 cursor-pointer place-items-center rounded-full text-fg-muted hover:bg-surface-hover hover:text-fg">
      <MessagesSquare className="size-[18px]" />
      {n > 0 && <span className="absolute -right-0.5 -top-0.5 min-w-4 rounded-full bg-primary px-1 text-center text-[0.625rem] font-semibold leading-4 text-primary-fg">{n > 99 ? "99+" : n}</span>}
    </button>
  );
}
