"use client";
/**
 * Team chat: types and the shared data hooks. How it stays live without a held-open connection:
 * - `useChatPulse` asks the server every 10 s (30 s with the tab hidden) for unread counts, new messages and ringing calls.
 * - The open chat asks for changes every 2.5 s (see components/chat/thread.tsx).
 * - When this device allowed alerts, every new message and call also arrives as a web push; the service worker tells the
 *   page and `onChatPush` refreshes straight away, so it is usually instant.
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import * as React from "react";
import { api } from "./api";
import { useBackgroundPoll } from "./sleep-mode";
import { useAccess } from "./queries";

export type PresenceState = "online" | "busy" | "screen_sharing" | "away" | "offline";
export type Presence = { state: PresenceState; label: string; last_seen_at: string | null; until?: string | null };
/** The status a person picked themselves; null means automatic. */
export type MyStatus = { status: "busy" | "away" | "offline"; until: string | null } | null;
export type ChatPerson = { id: string; name: string; avatar_url: string | null; job_role?: string | null; role?: string; presence?: Presence | null };
export type ChatCard = { type: "lead" | "contact" | "deal" | "project" | "unit"; id: string; label: string; title: string; subtitle: string | null; lines: [string, string][]; url: string | null };
export type ChatAttachment = { file_id: string; name: string; mime: string; size: number; voice?: boolean; seconds?: number | null; recording?: boolean; url: string };
export type AiNotes = {
  status: "working" | "done" | "failed"; error?: string; summary?: string; key_points?: string[]; decisions?: string[];
  action_items?: { text: string; owner: string | null; due: string | null }[]; next_step?: string | null; follow_up_at?: string | null;
  sentiment?: "positive" | "neutral" | "negative"; language?: string; at?: string;
};
export type ChatMessage = {
  id: string; conversation_id: string; kind: "text" | "file" | "voice" | "card" | "system" | "call" | "ai";
  sender: ChatPerson | null; mine: boolean; body: string | null; attachments: ChatAttachment[]; card: ChatCard | null;
  reply_to: { id: string; sender: string | null; preview: string } | null; mentions: string[]; mentions_me: boolean;
  reactions: { emoji: string; count: number; mine: boolean; names: string[] }[]; pinned: boolean; edited: boolean; deleted: boolean;
  data: { call_id?: string; media?: "audio" | "video"; status?: string; duration_seconds?: number; recording?: boolean; summary?: AiNotes; handover?: boolean; lead_id?: string; pinned?: string };
  created_at: string; updated_at: string; conversation_title?: string | null;
  /** only on this device, while it is being sent */
  pending?: boolean; failed?: boolean;
};
export type CallParticipant = ChatPerson & { state: "invited" | "joined" | "left" | "declined" | "missed" | "dropped"; muted: boolean; video: boolean; screen: boolean; hand?: string | null };
export type CallView = {
  id: string; conversation_id: string; media: "audio" | "video"; status: "ringing" | "live" | "ended" | "missed"; started_by: string | null;
  started_at: string; answered_at: string | null; ended_at: string | null; duration_seconds: number; participants: CallParticipant[];
  me: string | null; recording: { by: string | null; since: string | null } | null; recording_file: string | null; summary: AiNotes | null;
  conversation_title?: string; incoming?: boolean;
};
export type ChatSummary = {
  id: string; kind: "direct" | "group" | "record"; title: string; record_type: string | null; record_id: string | null; member_count: number;
  other: ChatPerson | null; last_message_at: string; last_preview: string | null; last_sender: string | null; unread: number; mentions: number;
  muted: boolean; muted_until: string | null; starred: boolean; active_call: { id: string; media: string; status: string } | null;
};
export type ChatMember = ChatPerson & { role: "admin" | "member"; last_read_at: string | null };
export type ChatDetail = {
  id: string; kind: ChatSummary["kind"]; title: string; description: string | null; record_type: string | null; record_id: string | null; record_url: string | null;
  created_at: string; me: { role: string; admin: boolean; muted: boolean; muted_until: string | null; starred: boolean };
  members: ChatMember[]; pinned: ChatMessage[]; active_call: CallView | null; max_call: number; can_call_to_cabin?: boolean;
};
export type ChatPulse = {
  unread_total: number; unread: Record<string, number>; fresh: ChatMessage[]; ringing: CallView[]; live_call: CallView | null; server_time: string;
  me_status?: MyStatus; quiet?: boolean; cabin?: CabinCall[];
};
/** A manager or the owner asking this person to come to their cabin. */
export type CabinCall = { id: string; conversation_id: string; from: ChatPerson | null; note: string | null; at: string };
export type ChatConfig = { ice_servers: RTCIceServer[]; max_call: number; max_upload_mb: number; ai_notes: boolean; ai: boolean };

export const chatKeys = {
  pulse: ["chat-pulse"] as const,
  list: ["chat-list"] as const,
  detail: (id: string) => ["chat-detail", id] as const,
  people: ["chat-people"] as const,
  config: ["chat-config"] as const,
  calls: ["chat-calls"] as const,
};

/** The last moment the pulse covered, so the next one only brings messages newer than that. */
let pulseSince: string | null = null;

/** When the person last touched the CRM on this device. Five quiet minutes shows them as Away to colleagues. */
const IDLE_MS = 5 * 60_000;
let lastActive = Date.now();
if (typeof window !== "undefined") {
  const mark = () => { lastActive = Date.now(); };
  for (const ev of ["pointerdown", "keydown", "wheel", "touchstart"]) window.addEventListener(ev, mark, { passive: true, capture: true });
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") mark(); });
}
const isIdle = () => Date.now() - lastActive > IDLE_MS;

export function useChatPulse(on = true) {
  const enabled = useAccess().has("team_chat") && on;
  const [hidden, setHidden] = React.useState(false);
  React.useEffect(() => {
    const f = () => setHidden(document.visibilityState === "hidden");
    f(); document.addEventListener("visibilitychange", f); return () => document.removeEventListener("visibilitychange", f);
  }, []);
  const bgPoll = useBackgroundPoll();
  return useQuery({
    queryKey: chatKeys.pulse, enabled, retry: false, staleTime: 4_000, refetchInterval: hidden ? 30_000 : 10_000, refetchIntervalInBackground: bgPoll,
    queryFn: async () => {
      const p = await api.get<ChatPulse>("/api/v1/chat/pulse", { since: pulseSince ?? undefined, idle: isIdle() ? "1" : "0" });
      // the first answer only sets the starting point: messages already waiting aren't popped up again
      if (pulseSince === null) p.fresh = [];
      pulseSince = p.server_time;
      return p;
    },
  });
}

export const useChatList = () => useQuery({ queryKey: chatKeys.list, queryFn: () => api.get<ChatSummary[]>("/api/v1/chat/conversations"), refetchInterval: 20_000, staleTime: 5_000 });
export const useChatPeople = (enabled = true) => useQuery({ queryKey: chatKeys.people, enabled, queryFn: () => api.get<ChatPerson[]>("/api/v1/chat/people"), staleTime: 30_000 });
export const useChatConfig = () => useQuery({ queryKey: chatKeys.config, queryFn: () => api.get<ChatConfig>("/api/v1/chat/config"), staleTime: 10 * 60_000 });
export const useChatDetail = (id: string | null) =>
  useQuery({ queryKey: chatKeys.detail(id ?? ""), enabled: !!id, queryFn: () => api.get<ChatDetail>(`/api/v1/chat/conversations/${id}`), staleTime: 10_000, refetchInterval: 30_000 });

/** Push messages from the service worker about chats and calls. */
type PushHandler = (alert: { type?: string; conversation_id?: string; call_id?: string; link?: string }) => void;
const pushHandlers = new Set<PushHandler>();
export function onChatPush(f: PushHandler) { pushHandlers.add(f); return () => { pushHandlers.delete(f); }; }

/** Mounted once (in the chat agent): turns chat pushes into instant refreshes. */
export function useChatPushBridge() {
  const qc = useQueryClient();
  React.useEffect(() => {
    if (typeof navigator === "undefined" || !("serviceWorker" in navigator)) return;
    const onMsg = (e: MessageEvent) => {
      const d = e.data as { type?: string; alert?: { type?: string; conversation_id?: string; call_id?: string; link?: string } } | null;
      if (d?.type !== "crm-alert" || !d.alert?.type) return;
      const t = d.alert.type;
      if (t !== "team_chat" && t !== "team_call" && t !== "mention" && t !== "cabin") return;
      void qc.invalidateQueries({ queryKey: chatKeys.pulse });
      void qc.invalidateQueries({ queryKey: chatKeys.list });
      pushHandlers.forEach((f) => f(d.alert!));
    };
    navigator.serviceWorker.addEventListener("message", onMsg);
    return () => navigator.serviceWorker.removeEventListener("message", onMsg);
  }, [qc]);
}

export const chatLink = (id: string, extra?: string) => `/app/chat/${id}${extra ? `?${extra}` : ""}`;

export async function openDirectChat(userId: string): Promise<string> {
  const c = await api.post<ChatDetail>("/api/v1/chat/conversations", { kind: "direct", user_id: userId });
  return c.id;
}

export async function openRecordRoom(type: string, id: string): Promise<string> {
  const c = await api.post<ChatDetail>("/api/v1/chat/conversations", { kind: "record", record_type: type, record_id: id });
  return c.id;
}

export const PRESENCE_TONE: Record<PresenceState, string> = {
  online: "bg-success", busy: "bg-danger", screen_sharing: "bg-info", away: "bg-warning", offline: "bg-fg-subtle/60",
};
export const PRESENCE_NAME: Record<PresenceState, string> = { online: "Online", busy: "Busy", screen_sharing: "Screen sharing", away: "Away", offline: "Offline" };

export function clock(s: number) {
  s = Math.max(0, Math.floor(s || 0));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), r = s % 60;
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}` : `${m}:${String(r).padStart(2, "0")}`;
}

export function fileSize(b: number) {
  if (b < 1024) return `${b} B`;
  if (b < 1024 * 1024) return `${Math.round(b / 1024)} KB`;
  return `${(b / (1024 * 1024)).toFixed(1)} MB`;
}
