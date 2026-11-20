"use client";
import { useQueryClient } from "@tanstack/react-query";
import { Mic, Play, Sparkles, Square, UploadCloud } from "lucide-react";
import * as React from "react";
import { Button, Dialog, DialogContent, DialogFooter, useToast } from "@crm/ui";
import { AiNotesCard } from "@/components/chat/bits";
import { api } from "@/lib/api";
import { useAccess } from "@/lib/queries";
import { clock, type AiNotes } from "@/lib/team-chat";

/** Asks again every few seconds while AI is still writing the notes. */
function useWhileWorking(working: boolean, refresh: () => Promise<unknown>) {
  const f = React.useRef(refresh); f.current = refresh;
  React.useEffect(() => {
    if (!working) return;
    const t = window.setInterval(() => void f.current(), 4000);
    return () => window.clearInterval(t);
  }, [working]);
}

/** AI notes on a client call made through the company number: AI listens to the recording and writes a summary,
 *  action items (each can become a to-do) and the next step. */
export function CallAiNotes({ callId, initial, taskDefaults }: { callId: string; initial?: AiNotes | null; taskDefaults?: Record<string, unknown> }) {
  const { can, has } = useAccess(); const toast = useToast(); const qc = useQueryClient();
  const [ai, setAi] = React.useState<AiNotes | null>(initial ?? null); const [busy, setBusy] = React.useState(false);
  React.useEffect(() => { setAi(initial ?? null); }, [initial]);
  const refresh = async () => {
    const c = await api.get<{ data?: { ai?: AiNotes } }>(`/api/v1/calls/${callId}`).catch(() => null);
    const next = c?.data?.ai ?? null;
    setAi(next);
    if (next && next.status !== "working") { void qc.invalidateQueries({ queryKey: ["calls"] }); void qc.invalidateQueries({ queryKey: ["timeline"] }); }
  };
  useWhileWorking(ai?.status === "working", refresh);
  if (!has("ai_assistant") || !can("ai.use")) return ai?.status === "done" ? <div className="mt-2"><AiNotesCard ai={ai} compact /></div> : null;
  const run = async () => {
    setBusy(true);
    try { setAi((await api.post<{ ai: AiNotes }>(`/api/v1/calls/${callId}/ai-notes`, {})).ai); } catch (e) { toast.error("Couldn't make AI notes", (e as Error).message); } finally { setBusy(false); }
  };
  if (!ai) return <Button className="mt-2" size="xs" variant="secondary" loading={busy} onClick={() => void run()}><Sparkles /> AI notes from the recording</Button>;
  return <div className="mt-2"><AiNotesCard ai={ai} taskDefaults={taskDefaults} onRetry={() => void run()} retrying={busy} /></div>;
}

const TYPES = ["audio/webm;codecs=opus", "audio/ogg;codecs=opus", "audio/mp4", "audio/webm"];
const MAX_SECONDS = 2 * 60 * 60; // about 22 MB at this quality, under the upload and transcription limits

/** Record a meeting or site visit on this device (or pick an audio file), save it with the lead's files and,
 *  where AI is on, get notes from it. */
export function MeetingRecorder({ meetingId, title, open, onOpenChange, onSaved }: { meetingId: string; title: string; open: boolean; onOpenChange: (o: boolean) => void; onSaved: () => void }) {
  const { can, has } = useAccess(); const toast = useToast();
  const ai = has("ai_assistant") && can("ai.use");
  const [state, setState] = React.useState<"idle" | "recording" | "saving">("idle");
  const [secs, setSecs] = React.useState(0);
  const rec = React.useRef<MediaRecorder | null>(null); const parts = React.useRef<Blob[]>([]); const timer = React.useRef<number | null>(null);
  const pick = React.useRef<HTMLInputElement>(null);
  const stopAll = () => { if (timer.current) window.clearInterval(timer.current); timer.current = null; rec.current?.stream.getTracks().forEach((t) => t.stop()); rec.current = null; };
  React.useEffect(() => () => { if (rec.current?.state === "recording") { rec.current.onstop = null; rec.current.stop(); } stopAll(); }, []);

  const save = async (blob: Blob, name: string) => {
    setState("saving");
    const f = new FormData(); f.append("file", blob, name); if (ai) f.append("summarize", "1");
    try {
      await api.upload(`/api/v1/meetings/${meetingId}/recording`, f);
      toast.success("Recording saved", ai ? "AI is writing the notes. They show on the meeting in about a minute." : "It's in the lead's files.");
      onSaved(); onOpenChange(false);
    } catch (e) { toast.error("Couldn't save the recording", (e as Error).message); } finally { setState("idle"); setSecs(0); }
  };
  const start = async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
      const mimeType = TYPES.find((t) => MediaRecorder.isTypeSupported(t));
      const r = new MediaRecorder(stream, mimeType ? { mimeType, audioBitsPerSecond: 24000 } : undefined);
      parts.current = []; r.ondataavailable = (e) => { if (e.data.size) parts.current.push(e.data); };
      r.start(1000); rec.current = r; setState("recording"); setSecs(0);
      const began = Date.now();
      timer.current = window.setInterval(() => { const s = Math.floor((Date.now() - began) / 1000); setSecs(s); if (s >= MAX_SECONDS) void stop(); }, 500);
    } catch { toast.error("Microphone blocked", "Allow the microphone for this site to record the meeting."); }
  };
  const stop = async () => {
    const r = rec.current; if (!r) return;
    await new Promise<void>((res) => { r.onstop = () => res(); r.stop(); });
    const type = (r.mimeType || "audio/webm").split(";")[0];
    stopAll();
    const ext = type.includes("ogg") ? "ogg" : type.includes("mp4") ? "m4a" : "webm";
    await save(new Blob(parts.current, { type }), `meeting.${ext}`);
  };
  const close = (o: boolean) => { if (!o && state === "recording") return; onOpenChange(o); };
  return (
    <Dialog open={open} onOpenChange={close}>
      <DialogContent title={`Record: ${title}`} description={ai ? "Keep this screen open while you talk. When you stop, the recording is saved with the lead's files and AI writes the notes: summary, to-dos and the next step." : "Keep this screen open while you talk. When you stop, the recording is saved with the lead's files."}>
        <div className="flex flex-col items-center gap-3 py-4">
          <span className={state === "recording" ? "grid size-20 place-items-center rounded-full bg-danger-soft text-danger" : "grid size-20 place-items-center rounded-full bg-primary-soft text-primary"}><Mic className="size-8" /></span>
          <p className="text-2xl font-semibold tabular-nums">{clock(secs)}</p>
          <p className="text-center text-xs text-fg-muted">{state === "recording" ? "Recording… tell the client you're recording." : state === "saving" ? "Saving…" : "Up to 2 hours. Ask the client before you record."}</p>
        </div>
        <input ref={pick} type="file" accept="audio/*" hidden onChange={(e) => { const f = e.target.files?.[0]; if (f) void save(f, f.name); e.target.value = ""; }} />
        <DialogFooter>
          {state === "idle" && <Button variant="secondary" className="mr-auto" onClick={() => pick.current?.click()}><UploadCloud /> Upload a recording</Button>}
          {state === "recording" ? <Button variant="danger" onClick={() => void stop()}><Square /> Stop and save</Button>
            : <Button onClick={() => void start()} loading={state === "saving"}><Mic /> Start recording</Button>}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** The meeting's recording (played on demand) and its AI notes. */
export function MeetingRecording({ meetingId, fileId, ai: initial, taskDefaults, onChanged }: { meetingId: string; fileId: string | null; ai: AiNotes | null; taskDefaults?: Record<string, unknown>; onChanged: () => void }) {
  const { can, has } = useAccess(); const toast = useToast();
  const [src, setSrc] = React.useState<string | null>(null); const [busy, setBusy] = React.useState(false);
  const [ai, setAi] = React.useState<AiNotes | null>(initial); React.useEffect(() => setAi(initial), [initial]);
  const refresh = async () => {
    const m = await api.get<{ ai: AiNotes | null }>(`/api/v1/meetings/${meetingId}`).catch(() => null);
    if (m) { setAi(m.ai); if (m.ai?.status !== "working") onChanged(); }
  };
  useWhileWorking(ai?.status === "working", refresh);
  const play = async () => { try { setSrc((await api.get<{ url: string }>(`/api/v1/files/${fileId}/url`)).url); } catch (e) { toast.error("Couldn't load the recording", (e as Error).message); } };
  const notes = async () => {
    setBusy(true);
    try { setAi((await api.post<{ ai: AiNotes | null }>(`/api/v1/meetings/${meetingId}/ai-notes`, {})).ai); } catch (e) { toast.error("Couldn't make AI notes", (e as Error).message); } finally { setBusy(false); }
  };
  if (!fileId) return null;
  return (
    <div className="mt-2 space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        {src ? <audio className="h-9 w-full max-w-sm" controls autoPlay src={src} aria-label="Meeting recording" /> : <Button size="xs" variant="secondary" onClick={() => void play()}><Play /> Play recording</Button>}
        {!ai && has("ai_assistant") && can("ai.use") && <Button size="xs" variant="secondary" loading={busy} onClick={() => void notes()}><Sparkles /> AI notes</Button>}
      </div>
      {ai && <AiNotesCard ai={ai} taskDefaults={taskDefaults} onRetry={() => void notes()} retrying={busy} />}
    </div>
  );
}
