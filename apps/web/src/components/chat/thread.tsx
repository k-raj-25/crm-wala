"use client";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowLeft, AtSign, BellOff, Building2, Check, CheckCheck, CheckSquare, DoorOpen, Info, Loader2, Mic, MoreVertical, Paperclip, Phone, Pin, Search, SendHorizontal, Sparkles, Video, Wand2, X } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { Button, ConfirmDialog, Dialog, DialogContent, DropdownContent, DropdownItem, DropdownMenu, DropdownTrigger, Input, Spinner, Tooltip, cn, formatDate, useDebounce, useToast } from "@crm/ui";
import { useUI } from "@/components/shell/ui-context";
import { RecordingBar, useVoiceRecorder, voiceSupported } from "@/components/whatsapp/recorder";
import { api } from "@/lib/api";
import { useAccess, useMe } from "@/lib/queries";
import { chatKeys, useChatConfig, useChatDetail, type CallView, type ChatDetail, type ChatMessage } from "@/lib/team-chat";
import * as engine from "./call-engine";
import { useLiveCall } from "./call-ui";
import { AiNotesCard, PersonAvatar, presenceLine } from "./bits";
import { DayDivider, MessageRow, TypingBubble, type MessageActions } from "./message";
import { RecordPicker, type RecordRef } from "./share";
import { CallToCabinDialog } from "./cabin";
import { Lightbox, type LightboxImage } from "./lightbox";

/** Pressing Send must not take the focus off the message box: on a phone that closes the keyboard after every message. */
const keepKeyboard = (e: React.PointerEvent | React.MouseEvent) => e.preventDefault();
type Meta = { has_more?: boolean; typing?: string[]; reads?: Record<string, string | null>; delivered?: Record<string, string | null>; active_call?: CallView | null; server_time?: string };
const sortMsgs = (a: ChatMessage, b: ChatMessage) => a.created_at.localeCompare(b.created_at);
let tmpSeq = 0;

/** What each chat had on screen, kept while the CRM stays open, so going back to a chat (another tab in the Chats window, or
    another chat on the Chats page) shows it at once, where you left it, and only asks the server for what changed since. */
type Kept = { rows: ChatMessage[]; meta: Meta; cursor: string | null; hasMore: boolean; scroll: number | null };
const kept = new Map<string, Kept>();
const KEEP_CHATS = 12;
function keep(id: string, k: Kept) {
  kept.delete(id); kept.set(id, k); // newest last
  while (kept.size > KEEP_CHATS) kept.delete(kept.keys().next().value!);
}

/** Messages of one chat, kept fresh: every 2.5 s (8 s with the tab hidden) it asks only for what changed since the last ask. */
function useThread(id: string, around: string | null) {
  // Opening a chat to a particular message always loads around that message; otherwise a chat seen before starts from what was kept.
  const [start] = React.useState(() => (around ? undefined : kept.get(id)));
  const [rows, setRows] = React.useState<ChatMessage[]>(start?.rows ?? []);
  const [meta, setMeta] = React.useState<Meta>(start?.meta ?? {});
  const [state, setState] = React.useState<"loading" | "ready" | "error">(start ? "ready" : "loading");
  const [older, setOlder] = React.useState(false);
  const cursor = React.useRef<string | null>(start?.cursor ?? null);
  const hasMore = React.useRef(start?.hasMore ?? false);
  const scroll = React.useRef<number | null>(null);
  const qc = useQueryClient();

  const merge = React.useCallback((incoming: ChatMessage[], replaceAll = false) => {
    setRows((cur) => {
      const map = new Map((replaceAll ? [] : cur).map((m) => [m.id, m]));
      for (const m of incoming) map.set(m.id, m);
      return [...map.values()].sort(sortMsgs);
    });
  }, []);

  const load = React.useCallback(async (aroundId?: string | null) => {
    setState((s) => (s === "ready" && aroundId ? s : "loading"));
    try {
      const r = await api.page<ChatMessage>(`/api/v1/chat/conversations/${id}/messages`, { limit: 40, read: 1, around: aroundId ?? undefined });
      const m = r.meta as unknown as Meta;
      cursor.current = m.server_time ?? null; hasMore.current = !!m.has_more;
      merge(r.data, true); setMeta(m); setState("ready");
      void qc.invalidateQueries({ queryKey: chatKeys.list }); void qc.invalidateQueries({ queryKey: chatKeys.pulse });
    } catch { setState("error"); }
  }, [id, merge, qc]);

  React.useEffect(() => {
    const k = around ? undefined : kept.get(id);
    // shown from what was kept: just catch up (this also marks it read), and refresh the unread counts
    if (k && k.cursor) { void pollRef.current().then(() => qc.invalidateQueries({ queryKey: chatKeys.pulse })); return; }
    setRows([]); setMeta({}); cursor.current = null; void load(around);
  }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  // keep what's on screen (sent messages only, not ones still on their way) for the next visit
  React.useEffect(() => {
    if (state !== "ready" || !cursor.current) return;
    keep(id, { rows: rows.filter((m) => !m.pending && !m.failed), meta, cursor: cursor.current, hasMore: hasMore.current, scroll: scroll.current });
  }, [id, rows, meta, state]);

  const poll = React.useCallback(async () => {
    if (!cursor.current) return;
    const visible = document.visibilityState === "visible";
    try {
      const r = await api.page<ChatMessage>(`/api/v1/chat/conversations/${id}/messages`, { after: cursor.current, read: visible ? 1 : undefined });
      const m = r.meta as unknown as Meta;
      cursor.current = m.server_time ?? cursor.current;
      if (r.data.length) { merge(r.data); void qc.invalidateQueries({ queryKey: chatKeys.list }); }
      setMeta((old) => ({ ...m, has_more: old.has_more }));
    } catch { /* the next ask tries again */ }
  }, [id, merge, qc]);
  const pollRef = React.useRef(poll); pollRef.current = poll;

  React.useEffect(() => {
    if (state !== "ready") return;
    let t: ReturnType<typeof setTimeout>;
    const loop = () => { t = setTimeout(async () => { await poll(); loop(); }, document.visibilityState === "visible" ? 2500 : 8000); };
    loop();
    const wake = () => { if (document.visibilityState === "visible") void poll(); };
    document.addEventListener("visibilitychange", wake);
    return () => { clearTimeout(t); document.removeEventListener("visibilitychange", wake); };
  }, [state, poll]);

  const loadOlder = React.useCallback(async () => {
    if (older || !hasMore.current) return false;
    const first = rows.find((m) => !m.pending);
    if (!first) return false;
    setOlder(true);
    try {
      const r = await api.page<ChatMessage>(`/api/v1/chat/conversations/${id}/messages`, { before: first.created_at, limit: 40 });
      hasMore.current = !!(r.meta as unknown as Meta).has_more;
      merge(r.data);
      return r.data.length > 0;
    } catch { return false; } finally { setOlder(false); }
  }, [older, rows, id, merge]);

  /** Where the chat was scrolled to last time (null: at the newest message), and a way to note where it is now. */
  const saveScroll = React.useCallback((top: number | null) => { scroll.current = top; const k = kept.get(id); if (k) k.scroll = top; }, [id]);
  return { rows, setRows, merge, meta, state, load, poll, loadOlder, older, hasMore: hasMore.current, keptScroll: start?.scroll ?? null, saveScroll };
}

/** @name suggestions while typing: the people in this chat, plus "everyone" in groups. */
function mentionQuery(text: string, caret: number) {
  const m = /(^|\s)@([\p{L}\p{N}._]{0,30})$/u.exec(text.slice(0, caret));
  return m ? { q: m[2].toLowerCase(), start: caret - m[2].length - 1 } : null;
}

/** `popup`: shown in the floating Chats window, where the back arrow (to the list) is needed at every screen size. */
export function ChatThread({ id, onBack, onInfo, focusMessage, popup }: { id: string; onBack?: () => void; onInfo: () => void; focusMessage?: string | null; popup?: boolean }) {
  const me = useMe().data?.user?.id ?? "";
  const { can } = useAccess();
  const detail = useChatDetail(id); const d = detail.data;
  const config = useChatConfig().data;
  const t = useThread(id, focusMessage ?? null);
  const toast = useToast(); const ui = useUI(); const qc = useQueryClient();
  const live = useLiveCall();

  const scroller = React.useRef<HTMLDivElement>(null);
  const atBottom = React.useRef(true);
  const [showDown, setShowDown] = React.useState(false);
  const [highlight, setHighlight] = React.useState<string | null>(focusMessage ?? null);
  const [text, setText] = React.useState("");
  const [mentions, setMentions] = React.useState<Map<string, string>>(new Map());
  const [replyTo, setReplyTo] = React.useState<ChatMessage | null>(null);
  const [editing, setEditing] = React.useState<ChatMessage | null>(null);
  const [mq, setMq] = React.useState<{ q: string; start: number } | null>(null);
  const [mi, setMi] = React.useState(0);
  const [picker, setPicker] = React.useState(false);
  const [deleting, setDeleting] = React.useState<ChatMessage | null>(null);
  const [smart, setSmart] = React.useState<{ for: string; replies: string[] | null } | null>(null);
  const [catchUp, setCatchUp] = React.useState<{ busy: boolean; data?: { scope: string; count: number; summary: string; action_items: { text: string; owner?: string | null }[]; questions: string[] } } | null>(null);
  const [searchOpen, setSearchOpen] = React.useState(false);
  const [voiceBusy, setVoiceBusy] = React.useState(false);
  const [uploading, setUploading] = React.useState(0);
  const box = React.useRef<HTMLTextAreaElement>(null);
  const fileInput = React.useRef<HTMLInputElement>(null);
  const typingAt = React.useRef(0);
  const caretTo = React.useRef<number | null>(null);
  const coarse = React.useMemo(() => typeof window !== "undefined" && window.matchMedia?.("(pointer: coarse)").matches, []);

  // ---- scrolling -------------------------------------------------------------------------------------------------------
  const toBottom = React.useCallback((smooth = false) => {
    const el = scroller.current; if (!el) return;
    el.scrollTo({ top: el.scrollHeight, behavior: smooth ? "smooth" : "auto" });
  }, []);
  const jumpTo = React.useCallback((mid: string) => {
    const el = document.getElementById(`msg-${mid}`);
    if (el) { el.scrollIntoView({ block: "center", behavior: "smooth" }); setHighlight(mid); window.setTimeout(() => setHighlight((h) => (h === mid ? null : h)), 2500); return; }
    setHighlight(mid); void t.load(mid);
  }, [t]);

  const lastId = t.rows[t.rows.length - 1]?.id;
  const firstLoad = React.useRef(true);
  React.useEffect(() => { firstLoad.current = true; }, [id]);
  React.useLayoutEffect(() => {
    if (t.state !== "ready") return;
    if (firstLoad.current) {
      firstLoad.current = false;
      if (highlight) { requestAnimationFrame(() => jumpTo(highlight)); return; }
      // back to a chat you had scrolled up in: same place as before
      if (t.keptScroll != null && scroller.current) { scroller.current.scrollTop = t.keptScroll; atBottom.current = false; return; }
      toBottom(); return;
    }
    const last = t.rows[t.rows.length - 1];
    if (atBottom.current || last?.mine) toBottom(true); else setShowDown(true);
  }, [lastId, t.state]); // eslint-disable-line react-hooks/exhaustive-deps
  React.useEffect(() => { if (focusMessage && t.state === "ready") jumpTo(focusMessage); }, [focusMessage]); // eslint-disable-line react-hooks/exhaustive-deps

  const onScroll = async () => {
    const el = scroller.current; if (!el) return;
    atBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
    t.saveScroll(atBottom.current ? null : el.scrollTop); // to come back to the same place
    if (atBottom.current) setShowDown(false);
    if (el.scrollTop < 120 && t.hasMore && !t.older) {
      const h = el.scrollHeight;
      if (await t.loadOlder()) requestAnimationFrame(() => { if (scroller.current) scroller.current.scrollTop += scroller.current.scrollHeight - h; });
    }
  };

  // ---- sending ---------------------------------------------------------------------------------------------------------
  const others = (d?.members ?? []).filter((m) => m.id !== me);
  const mentionIds = () => [...mentions.entries()].filter(([, name]) => text.includes(`@${name}`)).map(([uid]) => uid);
  const temp = (p: Partial<ChatMessage>): ChatMessage => ({
    id: `tmp-${++tmpSeq}`, conversation_id: id, kind: "text", sender: null, mine: true, body: null, attachments: [], card: null, reply_to: null, mentions: [], mentions_me: false,
    reactions: [], pinned: false, edited: false, deleted: false, data: {}, created_at: new Date(Date.now() + 1000 * 60).toISOString(), updated_at: new Date().toISOString(), pending: true, ...p,
  });
  const replyView = (m: ChatMessage | null) => (m ? { id: m.id, sender: m.mine ? "You" : m.sender?.name ?? null, preview: (m.body ?? m.card?.title ?? m.attachments[0]?.name ?? "").slice(0, 120) } : null);

  const postText = async (tmp: ChatMessage, payload: Record<string, unknown>) => {
    t.setRows((r) => [...r.filter((x) => x.id !== tmp.id), { ...tmp, pending: true, failed: false }].sort(sortMsgs));
    try {
      const m = await api.post<ChatMessage>(`/api/v1/chat/conversations/${id}/messages`, payload);
      t.setRows((r) => [...r.filter((x) => x.id !== tmp.id && x.id !== m.id), m].sort(sortMsgs));
      void qc.invalidateQueries({ queryKey: chatKeys.list });
    } catch (e) {
      t.setRows((r) => r.map((x) => (x.id === tmp.id ? { ...x, pending: false, failed: true, data: { ...x.data, retry: JSON.stringify(payload) } as ChatMessage["data"] } : x)));
      toast.error("Message not sent", (e as Error).message);
    }
  };

  const send = async () => {
    const body = text.trim();
    if (editing) {
      if (!body) return;
      const m = editing; setEditing(null); setText("");
      try { t.merge([await api.patch<ChatMessage>(`/api/v1/chat/messages/${m.id}`, { body })]); } catch (e) { toast.error("Couldn't edit", (e as Error).message); }
      return;
    }
    if (!body) return;
    const payload = { body, reply_to_id: replyTo?.id, mentions: mentionIds() };
    const tmp = temp({ body, reply_to: replyView(replyTo), mentions: payload.mentions });
    setText(""); setReplyTo(null); setMentions(new Map()); setSmart(null);
    atBottom.current = true;
    await postText(tmp, payload);
    box.current?.focus();
  };

  const retry = (m: ChatMessage) => {
    const raw = (m.data as Record<string, unknown>).retry as string | undefined;
    if (raw) void postText(m, JSON.parse(raw));
  };

  const shareRecord = async (r: RecordRef) => {
    const tmp = temp({ kind: "card", body: text.trim() || null, card: { type: r.type, id: r.id, label: r.type, title: r.name, subtitle: null, lines: [], url: null } });
    const payload = { body: text.trim() || undefined, card: { type: r.type, id: r.id }, reply_to_id: replyTo?.id };
    setText(""); setReplyTo(null); atBottom.current = true;
    await postText(tmp, payload);
  };

  const upload = async (file: File, extra: Record<string, string> = {}) => {
    const maxMb = config?.max_upload_mb ?? 25;
    if (file.size > maxMb * 1024 * 1024) { toast.error("File too big", `${file.name} is over ${maxMb} MB.`); return; }
    const f = new FormData(); f.append("file", file, file.name);
    Object.entries(extra).forEach(([k, v]) => f.append(k, v));
    if (replyTo) f.append("reply_to_id", replyTo.id);
    setUploading((n) => n + 1); atBottom.current = true;
    try { t.merge([await api.upload<ChatMessage>(`/api/v1/chat/conversations/${id}/files`, f)]); setReplyTo(null); void qc.invalidateQueries({ queryKey: chatKeys.list }); }
    catch (e) { toast.error(`Couldn't send ${file.name}`, (e as Error).message); }
    finally { setUploading((n) => n - 1); }
  };
  const onFiles = async (files: FileList | null) => {
    if (!files?.length) return;
    for (const f of Array.from(files).slice(0, 10)) await upload(f);
    if (fileInput.current) fileInput.current.value = "";
  };

  const rec = useVoiceRecorder(() => void finishVoice());
  const startVoice = async () => {
    try { await rec.start(); } catch { toast.error("Microphone blocked", "Allow the microphone for this site to record a voice note."); }
  };
  const finishVoice = async () => {
    const secs = rec.seconds; setVoiceBusy(true);
    try {
      const blob = await rec.finish();
      if (blob) {
        const ext = blob.type.includes("ogg") ? "ogg" : blob.type.includes("mp4") ? "m4a" : "webm";
        await upload(new File([blob], `Voice note.${ext}`, { type: blob.type }), { voice: "1", seconds: String(secs) });
      }
    } finally { setVoiceBusy(false); }
  };

  // typing: tell the others at most every 4 s
  const onType = (v: string) => {
    setText(v);
    const caret = box.current?.selectionStart ?? v.length;
    const q = mentionQuery(v, caret); setMq(q); setMi(0);
    if (v.trim() && Date.now() - typingAt.current > 4000) { typingAt.current = Date.now(); void api.post(`/api/v1/chat/conversations/${id}/typing`).catch(() => undefined); }
  };
  const suggestions = React.useMemo(() => {
    if (!mq) return [] as { id: string; name: string; sub: string }[];
    const list = others.filter((m) => m.name.toLowerCase().includes(mq.q)).slice(0, 6).map((m) => ({ id: m.id, name: m.name, sub: presenceLine(m.presence) || m.job_role || "" }));
    if (d?.kind !== "direct" && "everyone".startsWith(mq.q)) list.push({ id: "all", name: "everyone", sub: "Alert everyone in this chat" });
    return list;
  }, [mq, others, d?.kind]);
  const pickMention = (s: { id: string; name: string }) => {
    if (!mq) return;
    const before = text.slice(0, mq.start); const after = text.slice(box.current?.selectionStart ?? text.length);
    const next = `${before}@${s.name} ${after}`;
    setText(next); setMq(null);
    if (s.id !== "all") setMentions((m) => new Map(m).set(s.id, s.name));
    caretTo.current = before.length + s.name.length + 2;
  };
  const onKey = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (suggestions.length) {
      if (e.key === "ArrowDown") { e.preventDefault(); setMi((i) => (i + 1) % suggestions.length); return; }
      if (e.key === "ArrowUp") { e.preventDefault(); setMi((i) => (i - 1 + suggestions.length) % suggestions.length); return; }
      if (e.key === "Enter" || e.key === "Tab") { e.preventDefault(); pickMention(suggestions[mi]); return; }
      if (e.key === "Escape") { setMq(null); return; }
    }
    if (e.key === "Escape" && (editing || replyTo)) { setEditing(null); setReplyTo(null); if (editing) setText(""); return; }
    if (e.key === "ArrowUp" && !text) {
      const mine = [...t.rows].reverse().find((m) => m.mine && !m.deleted && m.kind === "text" && !m.pending);
      if (mine) { e.preventDefault(); setEditing(mine); setText(mine.body ?? ""); }
      return;
    }
    if (e.key === "Enter" && !e.shiftKey && !coarse && !e.nativeEvent.isComposing) { e.preventDefault(); void send(); }
  };
  React.useLayoutEffect(() => {
    const el = box.current; if (!el) return;
    el.style.height = "auto"; el.style.height = `${Math.min(el.scrollHeight, 180)}px`;
    if (caretTo.current !== null) { const p = caretTo.current; caretTo.current = null; el.focus(); el.setSelectionRange(p, p); }
  }, [text]);

  // ---- message actions ---------------------------------------------------------------------------------------------------
  const react = async (m: ChatMessage, emoji: string) => {
    try { t.merge([await api.post<ChatMessage>(`/api/v1/chat/messages/${m.id}/react`, { emoji })]); } catch (e) { toast.error("Couldn't react", (e as Error).message); }
  };
  const pin = async (m: ChatMessage) => {
    try { t.merge([await api.post<ChatMessage>(`/api/v1/chat/messages/${m.id}/pin`, { pinned: !m.pinned })]); void detail.refetch(); } catch (e) { toast.error("Couldn't pin", (e as Error).message); }
  };
  const toNote = async (m: ChatMessage) => {
    try {
      const r = await api.post<{ url: string | null; record_type: string }>(`/api/v1/chat/messages/${m.id}/to-note`, {});
      toast.toast({ tone: "success", title: "Saved as a note", description: `Added to the ${r.record_type === "contact" ? "client" : r.record_type}'s notes.`, action: r.url ? { label: "Open", onClick: () => { window.location.href = r.url!; } } : undefined });
    } catch (e) { toast.error("Couldn't save the note", (e as Error).message); }
  };
  const makeTask = (m: ChatMessage) => {
    const rec = m.card ?? null; const room = d?.kind === "record" ? { type: d.record_type, id: d.record_id } : null;
    const link = rec && ["lead", "contact", "deal"].includes(rec.type) ? { [`${rec.type}_id`]: rec.id } : room && ["lead", "contact", "deal"].includes(room.type ?? "") ? { [`${room.type}_id`]: room.id } : {};
    ui.openCreate("task", { ...link, title: (m.body ?? `Look at ${m.card?.title ?? "this"}`).slice(0, 240) });
  };
  const suggestReplies = async (m: ChatMessage) => {
    setSmart({ for: m.id, replies: null });
    try { const r = await api.post<{ replies: string[] }>(`/api/v1/chat/messages/${m.id}/smart-replies`, {}); setSmart({ for: m.id, replies: r.replies }); }
    catch (e) { setSmart(null); toast.error("No suggestions right now", (e as Error).message); }
  };
  const joinCall = async (callId: string) => {
    try { await engine.joinCall(await api.get<CallView>(`/api/v1/chat/calls/${callId}`), d?.title ?? "Call", false); } catch (e) { toast.error("Couldn't join the call", (e as Error).message); }
  };
  const call = async (media: "audio" | "video") => {
    if (live && live.phase !== "ended") { toast.error("You're already on a call", "Hang up first, then start a new one."); return; }
    try { await engine.startCall(id, d?.title ?? "Call", media); } catch (e) { toast.error("Couldn't start the call", (e as Error).message); }
  };
  const runCatchUp = async () => {
    setCatchUp({ busy: true });
    try { setCatchUp({ busy: false, data: await api.post(`/api/v1/chat/conversations/${id}/catch-up`, {}) }); }
    catch (e) { setCatchUp(null); toast.error("Couldn't catch you up", (e as Error).message); }
  };

  const reads = t.meta.reads ?? {}; const delivered = t.meta.delivered ?? {};
  const seenBy = React.useCallback((m: ChatMessage) => {
    const ppl = others.filter((o) => (reads[o.id] ?? "") >= m.created_at);
    const got = others.filter((o) => (delivered[o.id] ?? reads[o.id] ?? "") >= m.created_at);
    return { all: others.length > 0 && ppl.length === others.length, delivered: others.length > 0 && got.length === others.length, names: ppl.map((p) => p.name.split(" ")[0]) };
  }, [others, reads, delivered]);
  const [infoFor, setInfoFor] = React.useState<ChatMessage | null>(null);
  const [cabinOpen, setCabinOpen] = React.useState(false);
  const images = React.useMemo<LightboxImage[]>(() => t.rows.flatMap((m) => (m.deleted ? [] : m.attachments.filter((a) => a.mime.startsWith("image/"))
    .map((a) => ({ key: `${m.id}:${a.file_id}`, url: a.url, name: a.name, by: m.mine ? "You" : m.sender?.name ?? "CRM Wala", at: m.created_at })))), [t.rows]);
  const [photo, setPhoto] = React.useState<number | null>(null);
  const isAdmin = !!d?.me.admin;
  const actions: MessageActions = {
    onReply: (m) => { setEditing(null); setReplyTo(m); box.current?.focus(); }, onReact: react, onEdit: (m) => { setReplyTo(null); setEditing(m); setText(m.body ?? ""); box.current?.focus(); },
    onDelete: (m) => setDeleting(m), onPin: pin, onToNote: toNote, onTask: can("tasks.create") ? makeTask : undefined, onSmartReply: config?.ai ? suggestReplies : undefined,
    onJoinCall: joinCall, onCallBack: (media) => void call(media), onJump: jumpTo, onRetry: retry,
    canAdmin: isAdmin && d?.kind !== "direct", canNote: can("notes.create"), seenBy, group: d?.kind !== "direct", onInfo: (m) => setInfoFor(m),
    onImage: (key) => { const i = images.findIndex((x) => x.key === key); if (i >= 0) setPhoto(i); },
  };

  // ---- render ----------------------------------------------------------------------------------------------------------
  const activeCall = t.meta.active_call ?? d?.active_call ?? null;
  const ringingMe = activeCall?.status === "ringing" && (activeCall.participants.find((p) => p.id === me)?.state ?? "invited") === "invited" ? activeCall.id : null;
  React.useEffect(() => { if (ringingMe) void qc.invalidateQueries({ queryKey: chatKeys.pulse }); }, [ringingMe, qc]);
  const inThisCall = live && live.phase !== "ended" && live.call.conversation_id === id;
  const other = d?.kind === "direct" ? d.members.find((m) => m.id !== me) : null;
  const sub = d ? (other ? presenceLine(other.presence) || other.job_role || "" : `${d.members.length} people${d.kind === "record" ? " · team discussion" : ""}`) : "";
  const typing = t.meta.typing ?? [];
  const lastPinned = d?.pinned[0];
  const lastSeen = [...t.rows].reverse().find((m) => m.mine && !m.pending && !m.failed && m.kind !== "system")?.id;

  return (
    <div className="tc-chat flex h-full min-h-0 flex-col" onDragOver={(e) => { if (e.dataTransfer.types.includes("Files")) e.preventDefault(); }} onDrop={(e) => { if (e.dataTransfer.files.length) { e.preventDefault(); void onFiles(e.dataTransfer.files); } }}>
      <header className="flex items-center gap-2 border-b border-border px-2 py-2 sm:px-4">
        {onBack && <Button variant="ghost" size="icon-sm" onClick={onBack} aria-label="Back to chats" className={popup ? undefined : "md:hidden"}><ArrowLeft /></Button>}
        <button type="button" onClick={onInfo} className="flex min-w-0 flex-1 cursor-pointer items-center gap-3 rounded-lg p-1 text-left hover:bg-surface-hover">
          {other ? <PersonAvatar person={other} size={38} presence={other.presence} />
            : <span className="grid size-[38px] shrink-0 place-items-center rounded-full bg-primary-soft text-primary">{d?.kind === "record" ? <Building2 className="size-4" /> : <AtSign className="size-4" />}</span>}
          <span className="min-w-0">
            <span className="flex items-center gap-1.5 truncate font-semibold">{d?.title ?? "…"}{d?.me.muted && <BellOff className="size-3.5 shrink-0 text-fg-subtle" aria-label="Muted" />}</span>
            <span className="block truncate text-xs text-fg-muted">{typing.length ? <span className="text-primary">{typing.length === 1 ? `${typing[0]} is typing…` : `${typing.length} people are typing…`}</span> : sub}</span>
          </span>
        </button>
        <div className="flex shrink-0 items-center gap-0.5">
          {activeCall && !inThisCall
            ? <Button size="sm" variant="go" onClick={() => void joinCall(activeCall.id)}><Phone /> Join call</Button>
            : <>
                <Tooltip content="Voice call"><Button variant="ghost" size="icon-sm" aria-label="Voice call" onClick={() => void call("audio")} disabled={!!inThisCall}><Phone /></Button></Tooltip>
                <Tooltip content="Video call"><Button variant="ghost" size="icon-sm" aria-label="Video call" onClick={() => void call("video")} disabled={!!inThisCall}><Video /></Button></Tooltip>
              </>}
          {d?.can_call_to_cabin && other && <Tooltip content="Call to cabin"><Button variant="ghost" size="icon-sm" className={popup ? "hidden" : "max-sm:hidden"} aria-label="Call to cabin" onClick={() => setCabinOpen(true)}><DoorOpen /></Button></Tooltip>}
          <Tooltip content="Search this chat"><Button variant="ghost" size="icon-sm" className={popup ? "hidden" : "max-sm:hidden"} aria-label="Search this chat" onClick={() => setSearchOpen(true)}><Search /></Button></Tooltip>
          {config?.ai && <Tooltip content="Catch me up (AI)"><Button variant="ghost" size="icon-sm" className={popup ? "hidden" : "max-sm:hidden"} aria-label="Catch me up" onClick={() => void runCatchUp()}><Sparkles /></Button></Tooltip>}
          <DropdownMenu>
            <DropdownTrigger asChild><Button variant="ghost" size="icon-sm" className={popup ? undefined : "sm:hidden"} aria-label="More"><MoreVertical /></Button></DropdownTrigger>
            <DropdownContent align="end" className="w-56">
              {d?.can_call_to_cabin && other && <DropdownItem icon={<DoorOpen />} onSelect={() => setTimeout(() => setCabinOpen(true), 0)}>Call to cabin</DropdownItem>}
              <DropdownItem icon={<Search />} onSelect={() => setTimeout(() => setSearchOpen(true), 0)}>Search this chat</DropdownItem>
              {config?.ai && <DropdownItem icon={<Sparkles />} onSelect={() => void runCatchUp()}>Catch me up (AI)</DropdownItem>}
              <DropdownItem icon={<Info />} onSelect={onInfo}>Chat details</DropdownItem>
            </DropdownContent>
          </DropdownMenu>
          <Tooltip content="Chat details"><Button variant="ghost" size="icon-sm" className={popup ? "hidden" : "max-sm:hidden"} aria-label="Chat details" onClick={onInfo}><Info /></Button></Tooltip>
        </div>
      </header>

      {lastPinned && (
        <button type="button" onClick={() => jumpTo(lastPinned.id)} className="flex cursor-pointer items-center gap-2 border-b border-border bg-bg-subtle/60 px-4 py-1.5 text-left text-xs hover:bg-surface-hover">
          <Pin className="size-3.5 shrink-0 text-primary" /><span className="shrink-0 font-semibold text-primary">Pinned{d!.pinned.length > 1 ? ` (${d!.pinned.length})` : ""}</span>
          <span className="min-w-0 flex-1 truncate text-fg-muted">{lastPinned.body ?? lastPinned.card?.title ?? lastPinned.attachments[0]?.name}</span>
        </button>
      )}
      {d?.kind === "record" && d.record_url && (
        <Link href={d.record_url} className="flex items-center gap-2 border-b border-border px-4 py-1.5 text-xs font-medium text-primary hover:bg-surface-hover"><Building2 className="size-3.5" /> Open the {d.record_type === "contact" ? "client" : d.record_type === "unit" ? "flat" : d.record_type} this chat is about →</Link>
      )}

      <div className="relative min-h-0 flex-1">
        <div ref={scroller} onScroll={onScroll} className="absolute inset-0 overflow-y-auto overscroll-contain pb-3" aria-live="polite">
          {t.state === "loading" && !t.rows.length ? <div className="grid h-full place-items-center"><Spinner /></div>
            : t.state === "error" ? <div className="grid h-full place-items-center p-6 text-center text-sm text-fg-muted"><div>Couldn&apos;t load this chat.<div className="mt-2"><Button size="sm" variant="secondary" onClick={() => void t.load()}>Try again</Button></div></div></div>
            : <>
                {t.older && <div className="flex justify-center py-2"><Loader2 className="size-4 animate-spin text-fg-subtle" /></div>}
                {!t.hasMore && <Intro d={d} me={me} />}
                {t.rows.map((m, i) => {
                  const prev = t.rows[i - 1];
                  const newDay = !prev || new Date(prev.created_at).toDateString() !== new Date(m.created_at).toDateString();
                  const sameAs = (x?: ChatMessage) => x && x.kind !== "system" && (x.sender?.id ?? (x.mine ? me : "")) === (m.sender?.id ?? (m.mine ? me : "")) && Math.abs(Date.parse(x.created_at) - Date.parse(m.created_at)) < 5 * 60_000;
                  const first = newDay || !sameAs(prev);
                  return <React.Fragment key={m.id}>{newDay && <DayDivider iso={m.created_at} />}<MessageRow m={m} first={first} last={m.id === lastSeen} actions={actions} highlight={highlight === m.id} /></React.Fragment>;
                })}
                <TypingBubble names={typing} group={d?.kind !== "direct"} />
                {uploading > 0 && <div className="mt-2 flex justify-end px-5 text-xs text-fg-muted"><Loader2 className="mr-1.5 size-3.5 animate-spin" /> Sending {uploading > 1 ? `${uploading} files` : "file"}…</div>}
              </>}
        </div>
        {showDown && <button type="button" onClick={() => { toBottom(true); setShowDown(false); }} className="absolute bottom-3 left-1/2 flex -translate-x-1/2 cursor-pointer items-center gap-1.5 rounded-full border border-border bg-surface px-3 py-1.5 text-xs font-medium shadow-md hover:bg-surface-hover"><ArrowDown className="size-3.5" /> New messages</button>}
      </div>

      {smart && (
        <div className="flex flex-wrap items-center gap-1.5 border-t border-border px-3 py-2">
          <Wand2 className="size-3.5 text-primary" />
          {smart.replies === null ? <span className="text-xs text-fg-muted">Thinking of replies…</span>
            : smart.replies.map((r) => <button key={r} type="button" onClick={() => { setText(r); setReplyTo(t.rows.find((m) => m.id === smart.for) ?? null); setSmart(null); box.current?.focus(); }} className="cursor-pointer rounded-full border border-primary/30 bg-primary-soft px-3 py-1 text-xs text-primary hover:bg-primary/15">{r}</button>)}
          <button type="button" onClick={() => setSmart(null)} aria-label="Close suggestions" className="ml-auto cursor-pointer text-fg-subtle hover:text-fg"><X className="size-4" /></button>
        </div>
      )}

      <div data-fab-avoid className="border-t border-border p-2 sm:p-3">
        {(replyTo || editing) && (
          <div className="mb-2 flex items-center gap-2 rounded-lg border-l-2 border-primary bg-bg-subtle px-3 py-1.5 text-xs">
            <span className="min-w-0 flex-1"><span className="block font-semibold text-primary">{editing ? "Editing your message" : `Replying to ${replyTo!.mine ? "yourself" : replyTo!.sender?.name ?? "message"}`}</span>
              <span className="block truncate text-fg-muted">{(editing ?? replyTo)!.body ?? (editing ?? replyTo)!.card?.title ?? (editing ?? replyTo)!.attachments[0]?.name}</span></span>
            <button type="button" aria-label="Cancel" className="cursor-pointer text-fg-subtle hover:text-fg" onClick={() => { if (editing) setText(""); setEditing(null); setReplyTo(null); }}><X className="size-4" /></button>
          </div>
        )}
        {rec.state === "recording"
          ? <RecordingBar seconds={rec.seconds} busy={voiceBusy} onCancel={() => { void rec.cancel(); }} onSend={() => void finishVoice()} />
          : (
            <div className="relative flex items-end gap-1.5">
              {suggestions.length > 0 && (
                <ul className="glass-pop absolute bottom-full left-0 z-10 mb-2 w-72 overflow-hidden rounded-xl border border-border p-1 shadow-lg" role="listbox" aria-label="Mention someone">
                  {suggestions.map((s, i) => <li key={s.id}><button type="button" role="option" aria-selected={i === mi} onMouseDown={(e) => { e.preventDefault(); pickMention(s); }}
                    className={cn("flex w-full cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 text-left text-sm", i === mi ? "bg-primary-soft text-primary" : "hover:bg-surface-hover")}>
                    <span className="grid size-7 shrink-0 place-items-center rounded-full bg-bg-subtle text-xs font-semibold"><AtSign className="size-3.5" /></span>
                    <span className="min-w-0"><span className="block truncate font-medium">{s.name}</span>{s.sub && <span className="block truncate text-xs text-fg-subtle">{s.sub}</span>}</span></button></li>)}
                </ul>
              )}
              <DropdownMenu>
                <DropdownTrigger asChild><Button variant="ghost" size="icon" aria-label="Attach" className="shrink-0"><Paperclip /></Button></DropdownTrigger>
                <DropdownContent align="start" side="top" className="w-60">
                  <DropdownItem icon={<Paperclip />} onSelect={() => fileInput.current?.click()}>Photo, video or document</DropdownItem>
                  <DropdownItem icon={<Building2 />} onSelect={() => setTimeout(() => setPicker(true), 0)}>Lead, client, deal, project or flat</DropdownItem>
                  {can("tasks.create") && <DropdownItem icon={<CheckSquare />} onSelect={() => ui.openCreate("task", d?.kind === "record" && ["lead", "contact", "deal"].includes(d.record_type ?? "") ? { [`${d.record_type}_id`]: d.record_id } : {})}>New to-do</DropdownItem>}
                </DropdownContent>
              </DropdownMenu>
              <input ref={fileInput} type="file" multiple hidden onChange={(e) => void onFiles(e.target.files)} />
              <textarea ref={box} rows={1} value={text} onChange={(e) => onType(e.target.value)} onKeyDown={onKey} onBlur={() => setTimeout(() => setMq(null), 150)}
                onPaste={(e) => { const files = e.clipboardData.files; if (files.length) { e.preventDefault(); void onFiles(files); } }}
                placeholder={editing ? "Edit your message" : `Message ${d?.kind === "direct" ? d.title.split(" ")[0] : d?.title ?? ""}`} aria-label="Message"
                className="max-h-[180px] min-h-10 flex-1 resize-none rounded-2xl border border-border bg-surface px-3.5 py-2 text-[0.9375rem] leading-snug outline-none placeholder:text-fg-subtle focus:border-primary/50 focus:ring-2 focus:ring-primary/20" />
              {text.trim() || editing || !voiceSupported()
                ? <Button size="icon" aria-label={editing ? "Save" : "Send"} onPointerDown={keepKeyboard} onMouseDown={keepKeyboard} onClick={() => { void send(); box.current?.focus(); }} disabled={!text.trim()} className="shrink-0 rounded-full"><SendHorizontal /></Button>
                : <Button size="icon" variant="soft" aria-label="Record a voice note" onPointerDown={keepKeyboard} onMouseDown={keepKeyboard} onClick={() => void startVoice()} className="shrink-0 rounded-full"><Mic /></Button>}
            </div>
          )}
      </div>

      <RecordPicker open={picker} onOpenChange={setPicker} onPick={(r) => void shareRecord(r)} />
      <ConfirmDialog open={!!deleting} onOpenChange={(o) => !o && setDeleting(null)} title="Delete this message?" description="It is removed for everyone in this chat." confirmLabel="Delete"
        onConfirm={async () => { const m = deleting!; await api.delete(`/api/v1/chat/messages/${m.id}`); t.setRows((r) => r.map((x) => (x.id === m.id ? { ...x, deleted: true, body: null, attachments: [], card: null } : x))); void detail.refetch(); }} />
      <MessageInfo m={infoFor} onClose={() => setInfoFor(null)} />
      <Lightbox images={images} index={photo} onIndex={setPhoto} onClose={() => setPhoto(null)} />
      <CallToCabinDialog user={other ?? null} open={cabinOpen} onOpenChange={setCabinOpen} onSent={() => void t.poll()} />
      <SearchDialog open={searchOpen} onOpenChange={setSearchOpen} conversationId={id} onPick={(mid) => { setSearchOpen(false); jumpTo(mid); }} />
      <Dialog open={!!catchUp} onOpenChange={(o) => !o && setCatchUp(null)}>
        <DialogContent title="Catch me up" description={catchUp?.data ? (catchUp.data.scope === "unread" ? `What you missed (${catchUp.data.count} messages). Only you see this.` : `The last ${catchUp.data.count} messages. Only you see this.`) : "Reading the chat…"}>
          {catchUp?.busy || !catchUp?.data ? <div className="flex items-center gap-2 py-6 text-sm text-fg-muted"><Loader2 className="size-4 animate-spin" /> AI is reading the chat…</div> : (
            <AiNotesCard ai={{ status: "done", summary: catchUp.data.summary, action_items: catchUp.data.action_items.map((a) => ({ text: a.text, owner: a.owner ?? null, due: null })), key_points: catchUp.data.questions.map((q) => `Still open: ${q}`) }}
              taskDefaults={d?.kind === "record" && ["lead", "contact", "deal"].includes(d.record_type ?? "") ? { [`${d.record_type}_id`]: d.record_id } : undefined} />
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}

type Receipt = { id: string; name: string; avatar_url: string | null; at?: string | null };
/** Message info: who read your message and when, who has it but hasn't opened the chat, and who hasn't got it yet. */
function MessageInfo({ m, onClose }: { m: ChatMessage | null; onClose: () => void }) {
  const [r, setR] = React.useState<{ read: Receipt[]; delivered: Receipt[]; waiting: Receipt[] } | null>(null); const [err, setErr] = React.useState<string | null>(null);
  React.useEffect(() => {
    setR(null); setErr(null); if (!m) return;
    let live = true;
    api.get<{ read: Receipt[]; delivered: Receipt[]; waiting: Receipt[] }>(`/api/v1/chat/messages/${m.id}/receipts`).then((x) => live && setR(x)).catch((e) => live && setErr((e as Error).message));
    return () => { live = false; };
  }, [m]);
  const when = (iso?: string | null) => (iso ? formatDate(iso, "datetime") : "");
  const section = (title: string, rows: Receipt[], tone: string, icon: React.ReactNode) => rows.length > 0 && (
    <section className="mt-3">
      <h3 className={cn("mb-1 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider", tone)}>{icon}{title}</h3>
      <ul className="divide-y divide-border">{rows.map((p) => <li key={p.id} className="flex items-center gap-2.5 py-2"><PersonAvatar person={p} size={30} /><span className="min-w-0 flex-1 truncate text-sm font-medium">{p.name}</span><span className="shrink-0 text-xs text-fg-muted">{when(p.at)}</span></li>)}</ul>
    </section>
  );
  return (
    <Dialog open={!!m} onOpenChange={(o) => !o && onClose()}>
      <DialogContent size="sm" title="Message info" description={m ? `Sent ${formatDate(m.created_at, "datetime")}` : undefined}>
        {m?.body && <p className="line-clamp-3 rounded-xl bg-primary-soft px-3 py-2 text-sm">{m.body}</p>}
        {err ? <p className="py-4 text-sm text-danger">{err}</p> : !r ? <div className="flex justify-center py-6"><Spinner /></div> : <>
          {section("Read by", r.read, "text-primary", <CheckCheck className="size-3.5" />)}
          {section("Delivered to", r.delivered, "text-fg-muted", <CheckCheck className="size-3.5" />)}
          {section("Not delivered yet", r.waiting, "text-fg-subtle", <Check className="size-3.5" />)}
          {!r.read.length && !r.delivered.length && !r.waiting.length && <p className="py-4 text-sm text-fg-muted">Nobody else is in this chat yet.</p>}
        </>}
      </DialogContent>
    </Dialog>
  );
}

function Intro({ d, me }: { d?: ChatDetail; me: string }) {
  if (!d) return null;
  const other = d.kind === "direct" ? d.members.find((m) => m.id !== me) : null;
  return (
    <div className="mx-auto mt-8 mb-4 max-w-sm px-4 text-center">
      {other ? <PersonAvatar person={other} size={56} /> : <span className="mx-auto grid size-14 place-items-center rounded-full bg-primary-soft text-primary">{d.kind === "record" ? <Building2 className="size-6" /> : <AtSign className="size-6" />}</span>}
      <p className="mt-3 font-semibold">{d.title}</p>
      <p className="mt-1 text-sm text-fg-muted">{other ? `This is the start of your chat with ${other.name.split(" ")[0]}. Only the two of you can see it.`
        : d.kind === "record" ? "The team's discussion about this record. Mention someone with @ to bring them in." : `Group started ${formatDate(d.created_at)}. Only members can see the messages.`}</p>
    </div>
  );
}

function SearchDialog({ open, onOpenChange, conversationId, onPick }: { open: boolean; onOpenChange: (o: boolean) => void; conversationId?: string; onPick: (messageId: string, conversationId: string) => void }) {
  const [q, setQ] = React.useState(""); const dq = useDebounce(q, 250);
  const [res, setRes] = React.useState<ChatMessage[] | null>(null);
  React.useEffect(() => { if (open) { setQ(""); setRes(null); } }, [open]);
  React.useEffect(() => {
    if (dq.trim().length < 2) { setRes(null); return; }
    let live = true;
    api.get<ChatMessage[]>("/api/v1/chat/search", { q: dq.trim(), conversation_id: conversationId }).then((r) => live && setRes(r)).catch(() => live && setRes([]));
    return () => { live = false; };
  }, [dq, conversationId]);
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title={conversationId ? "Search this chat" : "Search all chats"}>
        <Input icon={<Search />} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Words, file names or a record" autoFocus aria-label="Search messages" />
        <ul className="mt-3 max-h-80 space-y-1 overflow-y-auto">
          {res?.map((m) => (
            <li key={m.id}><button type="button" onClick={() => onPick(m.id, m.conversation_id)} className="flex w-full cursor-pointer items-start gap-2.5 rounded-lg px-2.5 py-2 text-left hover:bg-surface-hover">
              <PersonAvatar person={m.sender} size={28} />
              <span className="min-w-0 flex-1"><span className="flex items-baseline justify-between gap-2 text-xs"><span className="truncate font-semibold">{m.mine ? "You" : m.sender?.name}{!conversationId && m.conversation_title ? ` · ${m.conversation_title}` : ""}</span><span className="shrink-0 text-fg-subtle">{formatDate(m.created_at, "datetime")}</span></span>
                <span className="line-clamp-2 text-sm">{m.body ?? m.card?.title ?? m.attachments[0]?.name}</span></span>
            </button></li>
          ))}
          {res && !res.length && <li className="py-6 text-center text-sm text-fg-muted">No messages match “{dq}”.</li>}
        </ul>
      </DialogContent>
    </Dialog>
  );
}
export { SearchDialog };
