"use client";
import { Check, CheckCheck, CheckSquare, Copy, Download, FileText, Mic, MoreHorizontal, NotebookPen, Pencil, Phone, PhoneIncoming, PhoneMissed, Pin, PinOff, Reply, SmilePlus, Sparkles, Trash2, Video, Wand2 } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { Button, DropdownContent, DropdownItem, DropdownMenu, DropdownSeparator, DropdownTrigger, Spinner, cn, formatDate } from "@crm/ui";
import { VoicePlayer } from "@/components/whatsapp/voice-player";
import { clock, fileSize, type ChatAttachment, type ChatCard, type ChatMessage } from "@/lib/team-chat";
import { AiNotesCard, PersonAvatar } from "./bits";

export const QUICK_REACTIONS = ["👍", "❤️", "😂", "🎉", "🙏", "✅"];

const time = (iso: string) => new Date(iso).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });

/** Text with @mentions highlighted and links made clickable. */
function RichText({ text, mine }: { text: string; mine: boolean }) {
  const parts = text.split(/(https?:\/\/[^\s]+|@[A-Za-z][\w.]*(?: [A-Z][\w.]*)?)/g);
  return <>{parts.map((p, i) => /^https?:\/\//.test(p)
    ? <a key={i} href={p} target="_blank" rel="noreferrer noopener" className="break-all text-primary underline underline-offset-2">{p}</a>
    : p.startsWith("@") ? <span key={i} className={cn("rounded px-0.5 font-medium", mine ? "bg-primary/15 text-primary" : "bg-primary-soft text-primary")}>{p}</span> : <React.Fragment key={i}>{p}</React.Fragment>)}</>;
}

export function RecordCardView({ card }: { card: ChatCard }) {
  const inner = (
    <span className="block w-72 max-w-full rounded-xl border border-border bg-surface p-3 text-left text-fg transition-colors hover:border-primary/40">
      <span className="block text-[0.6875rem] font-semibold uppercase tracking-wider text-primary">{card.label}</span>
      <span className="mt-0.5 block truncate text-sm font-semibold">{card.title}</span>
      {card.subtitle && <span className="block truncate text-xs text-fg-muted">{card.subtitle}</span>}
      {!!card.lines.length && <span className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-xs">{card.lines.map(([k, v]) => <React.Fragment key={k}><span className="text-fg-subtle">{k}</span><span className="truncate">{v}</span></React.Fragment>)}</span>}
      {card.url && <span className="mt-2 block text-xs font-medium text-primary">Open {card.label.toLowerCase()} →</span>}
    </span>
  );
  return card.url ? <Link href={card.url} className="block cursor-pointer">{inner}</Link> : inner;
}

function Attachment({ a, mine, id }: { a: ChatAttachment; mine: boolean; id: string }) {
  const [play, setPlay] = React.useState(false);
  if (a.voice || (a.mime.startsWith("audio/") && a.recording)) {
    return play
      ? <div className="tc-voice"><VoicePlayer src={a.url} seed={id} mine={mine} /></div>
      : <button type="button" className="tc-voice flex cursor-pointer items-center gap-2 rounded-xl py-1 pr-2" onClick={() => setPlay(true)} aria-label={a.recording ? "Play the call recording" : "Play voice note"}>
          <span className="grid size-10 place-items-center rounded-full bg-primary text-primary-fg">{a.recording ? <Phone className="size-4" /> : <Mic className="size-4" />}</span>
          <span className="text-sm">{a.recording ? "Call recording" : "Voice note"}{a.seconds ? ` · ${clock(a.seconds)}` : ""}</span>
        </button>;
  }
  if (a.mime.startsWith("image/")) {
    return <a href={a.url} target="_blank" rel="noreferrer" className="block cursor-zoom-in overflow-hidden rounded-xl"><img src={a.url} alt={a.name} loading="lazy" className="max-h-72 w-auto max-w-[min(18rem,70vw)] object-cover" /></a>;
  }
  if (a.mime.startsWith("video/")) return <video src={a.url} controls preload="metadata" className="max-h-72 max-w-[min(20rem,72vw)] rounded-xl" />;
  if (a.mime.startsWith("audio/")) return <audio src={a.url} controls preload="metadata" className="h-10 max-w-[min(18rem,70vw)]" />;
  return (
    <a href={`${a.url}?download=1`} className="flex w-[min(17rem,68vw)] cursor-pointer items-center gap-3 rounded-xl border border-border bg-surface p-2.5 text-fg hover:border-primary/40">
      <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-primary-soft text-primary"><FileText className="size-4" /></span>
      <span className="min-w-0 flex-1"><span className="block truncate text-sm font-medium">{a.name}</span><span className="block text-xs text-fg-muted">{fileSize(a.size)}</span></span>
      <Download className="size-4 shrink-0 text-fg-muted" />
    </a>
  );
}

function CallLine({ m, onJoin, onCallBack }: { m: ChatMessage; onJoin?: (callId: string) => void; onCallBack?: (media: "audio" | "video") => void }) {
  const st = m.data.status; const video = m.data.media === "video";
  const Icon = st === "missed" ? PhoneMissed : video ? Video : st === "live" || st === "ringing" ? PhoneIncoming : Phone;
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
      <span className={cn("grid size-9 shrink-0 place-items-center rounded-full", st === "missed" ? "bg-danger-soft text-danger" : "bg-success-soft text-success")}><Icon className="size-4" /></span>
      <span className="min-w-[7.5rem] flex-1"><span className="block text-sm font-medium">{m.body}</span><span className="block text-xs text-fg-muted">{time(m.created_at)}</span></span>
      {(st === "live" || st === "ringing") && onJoin && m.data.call_id && <Button size="xs" variant="go" onClick={() => onJoin(m.data.call_id!)}>Join</Button>}
      {(st === "missed" || st === "ended") && onCallBack && <Button size="xs" variant="secondary" onClick={() => onCallBack(video ? "video" : "audio")}>Call back</Button>}
    </div>
  );
}

export type MessageActions = {
  onReply: (m: ChatMessage) => void; onReact: (m: ChatMessage, emoji: string) => void; onEdit: (m: ChatMessage) => void; onDelete: (m: ChatMessage) => void;
  onPin: (m: ChatMessage) => void; onToNote?: (m: ChatMessage) => void; onTask?: (m: ChatMessage) => void; onSmartReply?: (m: ChatMessage) => void;
  onJoinCall?: (callId: string) => void; onCallBack?: (media: "audio" | "video") => void; onJump: (id: string) => void; onRetry?: (m: ChatMessage) => void;
  canAdmin: boolean; canNote: boolean; seenBy?: (m: ChatMessage) => { all: boolean; names: string[] };
};

export function MessageRow({ m, first, last, actions, highlight }: { m: ChatMessage; first: boolean; last: boolean; actions: MessageActions; highlight?: boolean }) {
  if (m.kind === "system") {
    return <div id={`msg-${m.id}`} className="my-2 flex justify-center px-4"><span className="max-w-[90%] rounded-full bg-bg-subtle px-3 py-1 text-center text-xs text-fg-muted">{m.body}</span></div>;
  }
  const mine = m.mine; const seen = mine && actions.seenBy ? actions.seenBy(m) : null;
  const editable = mine && !m.deleted && ["text", "card", "file"].includes(m.kind) && Date.now() - Date.parse(m.created_at) < 24 * 3600_000;
  const bubble = cn("relative max-w-[min(34rem,82%)] rounded-2xl px-3 py-2 text-[0.9375rem] leading-snug",
    mine ? "bg-primary-soft text-fg" : "border border-border bg-surface text-fg", mine ? (first ? "rounded-tr-md" : "") : (first ? "rounded-tl-md" : ""),
    m.kind === "ai" && "w-[min(34rem,90%)] max-w-none border-primary/25", m.card && !m.body && "p-1.5", m.kind === "call" && "min-w-[min(16rem,100%)]", highlight && "ring-2 ring-primary/60", m.failed && "opacity-70");
  const menu = !m.deleted && !m.pending && (
    <div className={cn("flex shrink-0 items-start gap-0.5 self-center opacity-100 transition-opacity md:opacity-0 md:group-hover:opacity-100 md:group-focus-within:opacity-100", mine ? "order-first" : "")}>
      <DropdownMenu>
        <DropdownTrigger asChild><button type="button" aria-label="React" className="hidden size-7 md:grid cursor-pointer place-items-center rounded-full text-fg-subtle hover:bg-surface-hover hover:text-fg"><SmilePlus className="size-4" /></button></DropdownTrigger>
        <DropdownContent align={mine ? "end" : "start"} className="flex w-auto gap-0.5 p-1">
          {QUICK_REACTIONS.map((e) => <DropdownItem key={e} className="justify-center px-2 text-lg" onSelect={() => actions.onReact(m, e)}>{e}</DropdownItem>)}
        </DropdownContent>
      </DropdownMenu>
      <DropdownMenu>
        <DropdownTrigger asChild><button type="button" aria-label="Message options" className="grid size-7 cursor-pointer place-items-center rounded-full text-fg-subtle hover:bg-surface-hover hover:text-fg"><MoreHorizontal className="size-4" /></button></DropdownTrigger>
        <DropdownContent align={mine ? "end" : "start"} className="w-56">
          <div className="flex justify-between gap-0.5 px-1 pb-1 md:hidden">{QUICK_REACTIONS.map((e) => <DropdownItem key={e} className="justify-center px-1.5 text-lg" onSelect={() => actions.onReact(m, e)}>{e}</DropdownItem>)}</div>
          <DropdownItem icon={<Reply />} onSelect={() => actions.onReply(m)}>Reply</DropdownItem>
          {m.body && <DropdownItem icon={<Copy />} onSelect={() => void navigator.clipboard?.writeText(m.body ?? "")}>Copy text</DropdownItem>}
          {editable && <DropdownItem icon={<Pencil />} onSelect={() => actions.onEdit(m)}>Edit</DropdownItem>}
          <DropdownItem icon={m.pinned ? <PinOff /> : <Pin />} onSelect={() => actions.onPin(m)}>{m.pinned ? "Unpin" : "Pin to the top"}</DropdownItem>
          {!mine && actions.onSmartReply && m.body && <DropdownItem icon={<Wand2 />} onSelect={() => actions.onSmartReply!(m)}>Suggest replies (AI)</DropdownItem>}
          {actions.onTask && (m.body || m.card) && <DropdownItem icon={<CheckSquare />} onSelect={() => actions.onTask!(m)}>Make a to-do</DropdownItem>}
          {actions.canNote && actions.onToNote && (m.body || m.card) && <DropdownItem icon={<NotebookPen />} onSelect={() => actions.onToNote!(m)}>Save as a note on the record</DropdownItem>}
          {(mine || actions.canAdmin) && <><DropdownSeparator /><DropdownItem icon={<Trash2 />} danger onSelect={() => actions.onDelete(m)}>Delete</DropdownItem></>}
        </DropdownContent>
      </DropdownMenu>
    </div>
  );
  return (
    <div id={`msg-${m.id}`} className={cn("group flex gap-2 px-3 sm:px-5", mine ? "justify-end" : "justify-start", first ? "mt-3" : "mt-0.5")}>
      {!mine && <div className="w-8 shrink-0">{first && <PersonAvatar person={m.sender} size={32} />}</div>}
      <div className={cn("flex min-w-0 items-end gap-1", mine ? "flex-row" : "flex-row")}>
        {mine && menu}
        <div className={cn("flex min-w-0 flex-col", mine ? "items-end" : "items-start")}>
          {first && !mine && <span className="mb-0.5 px-1 text-xs font-medium text-fg-muted">{m.sender?.name ?? "CRM Wala"}</span>}
          <div className={bubble}>
            {m.deleted ? <span className="italic text-fg-subtle">This message was deleted</span> : <>
              {m.reply_to && <button type="button" onClick={() => actions.onJump(m.reply_to!.id)} className="mb-1.5 block w-full cursor-pointer rounded-lg border-l-2 border-primary bg-bg-subtle/70 px-2 py-1 text-left text-xs">
                <span className="block font-semibold text-primary">{m.reply_to.sender ?? "Message"}</span><span className="line-clamp-2 text-fg-muted">{m.reply_to.preview}</span></button>}
              {m.kind === "call" ? <CallLine m={m} onJoin={actions.onJoinCall} onCallBack={actions.onCallBack} /> : <>
                {m.kind === "ai" && <AiNotesCard ai={m.data.summary} />}
                {m.attachments.map((a) => <div key={a.file_id} className="mb-1"><Attachment a={a} mine={mine} id={m.id} /></div>)}
                {m.card && <div className="mb-1"><RecordCardView card={m.card} /></div>}
                {m.body && m.kind !== "ai" && <p className="whitespace-pre-wrap break-words"><RichText text={m.body} mine={mine} /></p>}
              </>}
            </>}
            {m.kind !== "call" && (
              <span className={cn("mt-0.5 flex items-center justify-end gap-1 text-[0.6875rem] text-fg-subtle", m.card && !m.body && "px-1.5")}>
                {m.pinned && <Pin className="size-3" aria-label="Pinned" />}{m.edited && <span>edited</span>}<span>{time(m.created_at)}</span>
                {m.pending && <Spinner className="size-3" />}
                {m.failed && actions.onRetry && <button type="button" className="cursor-pointer font-medium text-danger underline" onClick={() => actions.onRetry!(m)}>Not sent · retry</button>}
                {seen && !m.pending && !m.failed && (seen.all ? <CheckCheck className="size-3.5 text-primary" aria-label="Seen" /> : <Check className="size-3.5" aria-label="Sent" />)}
              </span>
            )}
          </div>
          {!!m.reactions.length && (
            <div className={cn("-mt-1.5 flex flex-wrap gap-1 px-1", mine ? "justify-end" : "justify-start")}>
              {m.reactions.map((r) => <button key={r.emoji} type="button" title={r.names.join(", ")} onClick={() => actions.onReact(m, r.emoji)}
                className={cn("inline-flex cursor-pointer items-center gap-1 rounded-full border px-1.5 py-0.5 text-xs shadow-xs", r.mine ? "border-primary/40 bg-primary-soft" : "border-border bg-surface")}>{r.emoji}<span className="tabular-nums">{r.count}</span></button>)}
            </div>
          )}
          {last && seen && seen.names.length > 0 && !seen.all && <span className="mt-0.5 px-1 text-[0.6875rem] text-fg-subtle">Seen by {seen.names.slice(0, 3).join(", ")}{seen.names.length > 3 ? ` +${seen.names.length - 3}` : ""}</span>}
        </div>
        {!mine && menu}
      </div>
    </div>
  );
}

export function DayDivider({ iso }: { iso: string }) {
  const d = new Date(iso); const today = new Date(); const y = new Date(); y.setDate(today.getDate() - 1);
  const same = (a: Date, b: Date) => a.toDateString() === b.toDateString();
  const label = same(d, today) ? "Today" : same(d, y) ? "Yesterday" : formatDate(iso, "long");
  return <div className="sticky top-1 z-[1] my-3 flex justify-center"><span className="rounded-full border border-border bg-surface px-3 py-0.5 text-xs font-medium text-fg-muted shadow-xs">{label}</span></div>;
}

export function AiBadge() { return <Sparkles className="size-3.5 text-primary" />; }
