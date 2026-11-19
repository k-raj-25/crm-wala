"use client";
import { Download, FileText, ImageOff, Mic, Play, RotateCw, Video } from "lucide-react";
import * as React from "react";
import { ApiError, Button, Dialog, DialogContent, Spinner, cn } from "@crm/ui";
import { api } from "@/lib/api";
import { VoiceLoading, VoicePlayer } from "./voice-player";

export type WaMediaInfo = {
  type: "image" | "video" | "audio" | "sticker" | "document";
  /** pending: still being fetched from WhatsApp · ready: kept in the CRM · failed / error: WhatsApp didn't hand it over
   * (reason says why; a retry can fix it) · the rest can't be shown here */
  status: "pending" | "ready" | "failed" | "error" | "expired" | "removed" | "too_large" | "unsupported" | "no_space";
  mime_type: string | null; filename: string | null; size_bytes: number | null; voice: boolean;
  /** the true reason it can't be shown, in plain English (only "expired" means WhatsApp's 30 days are up) */
  reason?: string | null;
};

const LABEL = { image: "Photo", video: "Video", audio: "Audio", sticker: "Sticker", document: "Document" } as const;
const label = (m: WaMediaInfo) => (m.type === "audio" && m.voice ? "Voice note" : LABEL[m.type]);
const size = (b: number | null) => (!b ? "" : b < 1024 * 1024 ? `${Math.max(1, Math.round(b / 1024))} KB` : `${(b / (1024 * 1024)).toFixed(1)} MB`);
const WHY: Partial<Record<WaMediaInfo["status"], string>> = {
  expired: "No longer available. WhatsApp keeps files for about 30 days.",
  removed: "This file was deleted from the CRM.",
  too_large: "Too big to keep in the CRM. Open it in WhatsApp on your phone.",
  unsupported: "The CRM can't show this kind of file. Open it in WhatsApp on your phone.",
  no_space: "Not kept: your plan's storage is full.",
};

/** Files already loaded this visit, by message: switching tabs or chats and coming back shows them at once instead of fetching
 * them again. The oldest are let go past this many. */
const KEEP = 200;
const loaded = new Map<string, string>();
const keep = (messageId: string, url: string) => {
  const old = loaded.get(messageId); if (old && old !== url) URL.revokeObjectURL(old);
  loaded.delete(messageId); loaded.set(messageId, url);
  while (loaded.size > KEEP) { const [k, u] = loaded.entries().next().value as [string, string]; loaded.delete(k); URL.revokeObjectURL(u); }
};

/** Loads a chat file through the API (signed-in cookies, one refresh on expiry) and hands back a local link to it. */
function useMediaUrl(messageId: string) {
  const [url, setUrl] = React.useState<string | null>(() => loaded.get(messageId) ?? null);
  const [state, setState] = React.useState<"idle" | "loading" | "error">("idle");
  const [error, setError] = React.useState<string | null>(null);
  const live = React.useRef<string | null>(loaded.get(messageId) ?? null);
  const load = React.useCallback(async (download = false): Promise<string | null> => {
    if (live.current && !download) return live.current;
    setState("loading"); setError(null);
    try {
      const res = await api.raw("GET", `/api/v1/whatsapp/messages/${messageId}/media${download ? "?download=1" : ""}`);
      if (!res.ok) {
        const e = await res.json().catch(() => null);
        throw new ApiError(res.status, e?.error?.code ?? "error", e?.error?.message ?? "Couldn't load this file.");
      }
      const u = URL.createObjectURL(await res.blob());
      keep(messageId, u);
      live.current = u; setUrl(u); setState("idle");
      return u;
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't load this file."); setState("error");
      return null;
    }
  }, [messageId]);
  return { url, state, error, load };
}

function save(url: string, filename: string) {
  const a = document.createElement("a"); a.href = url; a.download = filename; document.body.appendChild(a); a.click(); a.remove();
}

/** A file that can't be shown: says why, and offers a retry when trying again could help. */
function Placeholder({ media, text, onRetry, busy }: { media: WaMediaInfo; text: string; onRetry?: () => void; busy?: boolean }) {
  const Icon = media.type === "video" ? Video : media.type === "audio" ? Mic : media.type === "document" ? FileText : ImageOff;
  return (
    <div className="wa-doc wa-media-missing">
      <Icon className="size-5 shrink-0" style={{ color: "var(--wa-meta)" }} />
      <span className="min-w-0 flex-1">
        <span className="block truncate">{media.filename || label(media)}</span>
        <span className="block text-xs font-normal" style={{ color: "var(--wa-meta)" }}>{text}</span>
      </span>
      {onRetry && <button type="button" className="wa-icon" aria-label="Try again" onClick={onRetry} disabled={busy}>{busy ? <Spinner className="size-4" /> : <RotateCw className="size-4" />}</button>}
    </div>
  );
}

/** The photo, video, sticker, voice note or document inside one chat bubble. */
export function WaMedia({ messageId, media, from, mine: mineNote }: { messageId: string; media: WaMediaInfo; from?: string; mine?: boolean }) {
  const f = useMediaUrl(messageId);
  const [open, setOpen] = React.useState(false);
  const [play, setPlay] = React.useState(false);
  const visual = media.type === "image" || media.type === "sticker";
  const retryable = media.status === "failed" || media.status === "error";
  const ready = media.status === "ready" || (retryable && !!f.url);
  const { load } = f;
  // Photos and stickers load straight away (like WhatsApp); videos, audio and documents only when pressed. One that
  // WhatsApp didn't hand over yet is asked for again once, so it shows as soon as the cause is fixed.
  React.useEffect(() => { if ((media.status === "ready" || retryable) && visual) void load(); }, [media.status, retryable, visual, load]);
  const name = media.filename || label(media);

  if (media.status === "pending") return <Placeholder media={media} text={`Getting the ${label(media).toLowerCase()} from WhatsApp…`} busy onRetry={() => undefined} />;
  if (retryable && !f.url) {
    const text = f.state === "error" ? f.error ?? "Couldn't get this from WhatsApp." : media.reason ?? "Couldn't get this from WhatsApp yet.";
    return <Placeholder media={media} text={text} busy={f.state === "loading"} onRetry={() => void load()} />;
  }
  if (!ready) return <Placeholder media={media} text={media.reason ?? WHY[media.status] ?? "Not available."} />;
  if (f.state === "error") return <Placeholder media={media} text={f.error ?? "Couldn't load this file."} busy={false} onRetry={() => void load()} />;

  if (visual) {
    if (!f.url) return <div className={cn("wa-media-load", media.type === "sticker" && "wa-sticker-img")}><Spinner className="size-5" /></div>;
    return (
      <>
        <button type="button" onClick={() => setOpen(true)} aria-label={`Open ${label(media).toLowerCase()}`} className="block">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={f.url} alt={label(media)} className={media.type === "sticker" ? "wa-sticker-img" : "wa-photo"} />
        </button>
        <Dialog open={open} onOpenChange={setOpen}>
          <DialogContent size="xl" title={from ? `${label(media)} from ${from}` : label(media)}>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={f.url} alt={label(media)} className="mx-auto max-h-[70vh] w-auto max-w-full rounded-lg object-contain" />
            <div className="mt-3 flex justify-end"><Button size="sm" variant="secondary" onClick={() => save(f.url!, name)}><Download /> Download</Button></div>
          </DialogContent>
        </Dialog>
      </>
    );
  }

  if (media.type === "video") {
    if (play && f.url) return <video src={f.url} controls autoPlay playsInline className="wa-photo bg-black" />;
    return (
      <button type="button" className="wa-video" onClick={async () => { if (await load()) setPlay(true); }} aria-label="Play video">
        {f.state === "loading" ? <Spinner className="size-6 text-white" /> : <span className="wa-play"><Play className="size-6 fill-current" /></span>}
        <span className="wa-video-meta"><Video className="size-3.5" /> {size(media.size_bytes) || "Video"}</span>
      </button>
    );
  }

  if (media.type === "audio") {
    if (media.voice) {
      if (play && f.url) return <VoicePlayer src={f.url} seed={messageId} mine={mineNote} />;
      if (f.state === "loading") return <VoiceLoading />;
      return (
        <button type="button" className="wa-voice wa-voice-start w-full text-left" aria-label="Play voice note" onClick={async () => { if (await load()) setPlay(true); }}>
          <span className="wa-voice-btn"><Play className="wa-voice-ic" aria-hidden /></span>
          <span className="wa-voice-main"><span className="wa-voice-track wa-voice-idle" /><span className="wa-voice-time">{size(media.size_bytes) || "Voice note"}</span></span>
        </button>
      );
    }
    if (play && f.url) return <audio src={f.url} controls autoPlay className="wa-audio" />;
    return (
      <button type="button" className="wa-doc w-full text-left" onClick={async () => { if (await load()) setPlay(true); }}>
        <span className="wa-play wa-play-sm">{f.state === "loading" ? <Spinner className="size-4" /> : <Play className="size-4 fill-current" />}</span>
        <span className="min-w-0 flex-1"><span className="block">{label(media)}</span><span className="block text-xs font-normal" style={{ color: "var(--wa-meta)" }}>{size(media.size_bytes) || "Press to play"}</span></span>
        <Mic className="size-4 shrink-0" style={{ color: "var(--wa-meta)" }} />
      </button>
    );
  }

  return (
    <button type="button" className="wa-doc w-full text-left" onClick={async () => { const u = await f.load(true); if (u) save(u, name); }} aria-label={`Download ${name}`}>
      <FileText className="size-6 shrink-0" style={{ color: "var(--wa-meta)" }} />
      <span className="min-w-0 flex-1"><span className="block truncate">{name}</span><span className="block text-xs font-normal uppercase" style={{ color: "var(--wa-meta)" }}>{[name.includes(".") ? name.split(".").pop()!.slice(0, 5) : null, size(media.size_bytes)].filter(Boolean).join(" · ")}</span></span>
      {f.state === "loading" ? <Spinner className="size-4" /> : <Download className="size-4 shrink-0" style={{ color: "var(--wa-meta)" }} />}
    </button>
  );
}

