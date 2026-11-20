"use client";
import { FileText, Loader2, Phone, Sparkles, Video } from "lucide-react";
import * as React from "react";
import { Avatar, Button, Dialog, DialogContent, Spinner, formatDate, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { useAccess } from "@/lib/queries";
import { clock, type CallView, type ChatAttachment } from "@/lib/team-chat";
import { AiNotesCard } from "./bits";

type Recording = ChatAttachment & { message_id: string; by: string | null; at: string };
type Details = CallView & { recordings: Recording[]; has_transcript: boolean };

const STATE: Record<string, string> = { joined: "Joined", left: "Joined", declined: "Declined", missed: "Missed", invited: "Didn't answer", dropped: "Dropped off" };

/** Everything about one call: who was in it, how long, its recordings (play and jump to any point), AI notes and the transcript. */
export function CallDetails({ callId, onClose, onCallAgain }: { callId: string | null; onClose: () => void; onCallAgain?: (c: CallView) => void }) {
  const toast = useToast(); const { can, has } = useAccess(); const ai = can("ai.use") && has("ai_assistant");
  const [d, setD] = React.useState<Details | null>(null); const [err, setErr] = React.useState<string | null>(null);
  const [transcript, setTranscript] = React.useState<string | null | undefined>(undefined); const [busy, setBusy] = React.useState(false);
  const load = React.useCallback(async () => {
    if (!callId) return;
    try { setD(await api.get<Details>(`/api/v1/chat/calls/${callId}`, { details: "1" })); } catch (e) { setErr((e as Error).message); }
  }, [callId]);
  React.useEffect(() => { setD(null); setErr(null); setTranscript(undefined); void load(); }, [load]);
  // while AI is still writing the notes, look again every few seconds
  React.useEffect(() => { if (d?.summary?.status !== "working") return; const t = setInterval(() => void load(), 4000); return () => clearInterval(t); }, [d?.summary?.status, load]);
  const showTranscript = async () => {
    if (!callId) return;
    setTranscript(null);
    try { setTranscript((await api.get<{ transcript: string | null }>(`/api/v1/chat/calls/${callId}/transcript`)).transcript ?? ""); } catch (e) { setTranscript(undefined); toast.error("Couldn't load the transcript", (e as Error).message); }
  };
  const notes = async () => {
    setBusy(true);
    try { await api.post(`/api/v1/chat/calls/${callId}/summary`, {}); await load(); } catch (e) { toast.error("Couldn't make AI notes", (e as Error).message); } finally { setBusy(false); }
  };
  const who = d?.participants ?? [];
  return (
    <Dialog open={!!callId} onOpenChange={(o) => !o && onClose()}>
      <DialogContent size="lg" title={d ? `${d.media === "video" ? "Video" : "Voice"} call${d.conversation_title ? ` · ${d.conversation_title}` : ""}` : "Call"}
        description={d ? `${formatDate(d.started_at, "datetime")}${d.duration_seconds ? ` · talked for ${clock(d.duration_seconds)}` : d.status === "missed" ? " · missed" : ""}` : undefined}>
        {err ? <p className="py-4 text-sm text-danger">{err}</p> : !d ? <div className="flex justify-center py-8"><Spinner /></div> : (
          <div className="space-y-5">
            <section>
              <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-fg-subtle">People</h3>
              <ul className="flex flex-wrap gap-2">
                {who.map((p) => <li key={p.id} className="flex items-center gap-2 rounded-full border border-border py-1 pl-1 pr-3 text-sm"><Avatar name={p.name} src={p.avatar_url} size={24} /><span className="font-medium">{p.name}</span><span className="text-xs text-fg-muted">{p.id === d.started_by ? "Started it" : STATE[p.state] ?? p.state}</span></li>)}
              </ul>
            </section>
            <section>
              <h3 className="mb-2 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-fg-subtle"><span className="size-2 rounded-full bg-danger" />Recordings</h3>
              {!d.recordings.length ? <p className="text-sm text-fg-muted">This call wasn&apos;t recorded.</p> : (
                <ul className="space-y-3">
                  {d.recordings.map((r) => (
                    <li key={r.file_id} className="rounded-xl border border-border p-2.5">
                      <p className="mb-1.5 flex items-center gap-1.5 text-xs text-fg-muted">{r.mime.startsWith("video/") ? <Video className="size-3.5" /> : <Phone className="size-3.5" />}
                        Saved by {r.by ?? "someone"} · {formatDate(r.at, "datetime")}{r.seconds ? ` · ${clock(r.seconds)}` : ""}
                        <a href={`${r.url}?download=1`} className="ml-auto font-medium text-primary hover:underline">Download</a></p>
                      {r.mime.startsWith("video/") ? <video src={r.url} controls playsInline preload="metadata" className="max-h-80 w-full rounded-lg bg-black" />
                        : <audio src={r.url} controls preload="metadata" className="w-full" />}
                    </li>
                  ))}
                </ul>
              )}
            </section>
            {(d.summary || (ai && d.recordings.length > 0)) && (
              <section>
                <h3 className="mb-2 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-fg-subtle"><Sparkles className="size-3.5 text-primary" />AI notes</h3>
                {d.summary ? <AiNotesCard ai={d.summary} onRetry={ai ? () => void notes() : undefined} retrying={busy} />
                  : <Button size="sm" variant="secondary" loading={busy} onClick={() => void notes()}><Sparkles /> Make AI notes from the recording</Button>}
              </section>
            )}
            {ai && d.has_transcript && (
              <section>
                <h3 className="mb-2 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-fg-subtle"><FileText className="size-3.5" />Transcript</h3>
                {transcript === undefined ? <Button size="sm" variant="secondary" onClick={() => void showTranscript()}><FileText /> Show the transcript</Button>
                  : transcript === null ? <p className="flex items-center gap-2 text-sm text-fg-muted"><Loader2 className="size-4 animate-spin" /> Loading…</p>
                  : <p className="max-h-72 overflow-y-auto whitespace-pre-wrap rounded-xl bg-bg-subtle p-3 text-sm leading-relaxed">{transcript || "The transcript is empty."}</p>}
              </section>
            )}
            {onCallAgain && <div className="flex justify-end"><Button variant="secondary" onClick={() => onCallAgain(d)}>{d.media === "video" ? <Video /> : <Phone />} Call again</Button></div>}
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
