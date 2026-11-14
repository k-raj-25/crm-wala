"use client";
import { SendHorizontal, Trash2 } from "lucide-react";
import * as React from "react";
import { Spinner } from "@crm/ui";

/** Longest voice note we record; it stops and sends itself at this point (WhatsApp's own limit is far higher). */
export const VOICE_MAX_SECONDS = 5 * 60;
// Ogg Opus first (Firefox), then Opus in WebM (Chrome, Edge, Android; the server repacks it as Ogg), then MP4 (Safari).
const TYPES = ["audio/ogg;codecs=opus", "audio/webm;codecs=opus", "audio/mp4", "audio/webm"];

export function voiceSupported() {
  return typeof window !== "undefined" && typeof window.MediaRecorder !== "undefined" && !!navigator.mediaDevices?.getUserMedia;
}

/** Records one voice note from the microphone. `start` asks for the mic; `finish` hands back the recording; `cancel` throws it away. */
export function useVoiceRecorder(onLimit: () => void) {
  const [state, setState] = React.useState<"idle" | "recording">("idle");
  const [seconds, setSeconds] = React.useState(0);
  const rec = React.useRef<MediaRecorder | null>(null);
  const parts = React.useRef<Blob[]>([]);
  const timer = React.useRef<number | null>(null);
  const limit = React.useRef(onLimit);
  limit.current = onLimit;

  const cleanup = React.useCallback(() => {
    if (timer.current) window.clearInterval(timer.current);
    timer.current = null;
    rec.current?.stream.getTracks().forEach((t) => t.stop());
    rec.current = null;
    setState("idle"); setSeconds(0);
  }, []);
  React.useEffect(() => () => { if (rec.current?.state === "recording") rec.current.stop(); cleanup(); }, [cleanup]);

  const start = async () => {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
    const mimeType = TYPES.find((t) => MediaRecorder.isTypeSupported(t));
    const r = new MediaRecorder(stream, mimeType ? { mimeType, audioBitsPerSecond: 32000 } : undefined);
    parts.current = [];
    r.ondataavailable = (e) => { if (e.data.size) parts.current.push(e.data); };
    r.start(250);
    rec.current = r; setState("recording"); setSeconds(0);
    const began = Date.now();
    timer.current = window.setInterval(() => {
      const s = Math.floor((Date.now() - began) / 1000);
      setSeconds(s);
      if (s >= VOICE_MAX_SECONDS) limit.current();
    }, 250);
  };

  const finish = () => new Promise<Blob | null>((resolve) => {
    const r = rec.current;
    if (!r) return resolve(null);
    r.onstop = () => {
      const type = (r.mimeType || parts.current[0]?.type || "audio/webm").split(";")[0];
      const blob = new Blob(parts.current, { type });
      cleanup();
      resolve(blob.size ? blob : null);
    };
    r.stop();
  });

  const cancel = () => { const r = rec.current; if (r) { r.onstop = null; if (r.state === "recording") r.stop(); } cleanup(); };
  return { state, seconds, start, finish, cancel };
}

const clock = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;

/** The bottom bar while recording, like WhatsApp's: bin to throw it away, a red dot and the time, and send. */
export function RecordingBar({ seconds, busy, onCancel, onSend }: { seconds: number; busy: boolean; onCancel: () => void; onSend: () => void }) {
  return (
    <div className="flex items-center gap-1">
      <button type="button" className="wa-icon" aria-label="Delete recording" onClick={onCancel} disabled={busy}><Trash2 className="size-5" /></button>
      <div className="wa-field flex h-10 min-w-0 flex-1 items-center gap-2 rounded-3xl px-4" role="status" aria-live="polite">
        <span className="wa-rec-dot" aria-hidden />
        <span className="tabular-nums text-[0.9375rem]">{clock(seconds)}</span>
        <span className="truncate text-xs" style={{ color: "var(--wa-meta)" }}>{busy ? "Sending voice note…" : "Recording a voice note"}</span>
      </div>
      <button type="button" onClick={onSend} disabled={busy} aria-label="Send voice note" className="wa-send">{busy ? <Spinner className="size-4" /> : <SendHorizontal className="size-5" />}</button>
    </div>
  );
}
