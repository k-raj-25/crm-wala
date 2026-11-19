"use client";
/**
 * Calling a lead or client on WhatsApp, from the CRM page, while their 24-hour window is open.
 * The browser makes the WebRTC offer, the server hands it to Meta, Meta's answer comes back through the webhook and we poll for it.
 * One call at a time per tab, kept in a tiny store so the header button and the floating call card share it.
 * The page never learns the client's number: it only sends the lead's or client's id.
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Mic, MicOff, PhoneCall, PhoneOff } from "lucide-react";
import * as React from "react";
import { Button, Dialog, DialogContent, DialogFooter, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { useAccess } from "@/lib/queries";

type Entity = "lead" | "contact";
type CallView = { id: string; status: "ringing" | "in_progress" | "completed" | "missed" | "failed"; sdp_answer: string | null; duration_seconds: number | null };
export type WaCallStatus = { state: "off" | "window_closed" | "needs_permission" | "asked" | "ready"; asked_at?: string | null };
type Live = { id: string; name: string; phase: "starting" | "ringing" | "live" | "ended"; muted: boolean; note: string | null; since: number };

let live: Live | null = null;
const subs = new Set<() => void>();
const set = (v: Live | null) => { live = v; subs.forEach((f) => f()); };
const patch = (p: Partial<Live>) => live && set({ ...live, ...p });

let pc: RTCPeerConnection | null = null;
let stream: MediaStream | null = null;
let audioEl: HTMLAudioElement | null = null;
let timer: ReturnType<typeof setInterval> | null = null;

function cleanup() {
  if (timer) clearInterval(timer);
  timer = null;
  stream?.getTracks().forEach((t) => t.stop());
  pc?.close();
  if (audioEl) { audioEl.srcObject = null; audioEl.remove(); }
  pc = null; stream = null; audioEl = null;
}

const gathered = (c: RTCPeerConnection) => new Promise<void>((done) => {
  if (c.iceGatheringState === "complete") return done();
  const t = setTimeout(done, 4000); // Meta needs the candidates inside the offer; don't wait forever on a slow network
  c.addEventListener("icegatheringstatechange", () => { if (c.iceGatheringState === "complete") { clearTimeout(t); done(); } });
});

/** Start a WhatsApp call. Throws with the server's error (its `code` says if the client still has to allow calls). */
export async function startWaCall(entity: Entity, id: string, name: string) {
  if (live && live.phase !== "ended") throw new Error("You're already on a WhatsApp call.");
  if (typeof RTCPeerConnection === "undefined") throw new Error("This browser can't make calls. Try Chrome, Edge, Safari or Firefox.");
  set({ id: "", name, phase: "starting", muted: false, note: null, since: Date.now() });
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    pc = new RTCPeerConnection({ iceServers: [{ urls: "stun:stun.l.google.com:19302" }] });
    stream.getTracks().forEach((t) => pc!.addTrack(t, stream!));
    audioEl = document.createElement("audio"); audioEl.autoplay = true; document.body.appendChild(audioEl);
    pc.ontrack = (e) => { if (audioEl) audioEl.srcObject = e.streams[0]; };
    await pc.setLocalDescription(await pc.createOffer());
    await gathered(pc);
    const call = await api.post<CallView>("/api/v1/whatsapp/calls", { [`${entity}_id`]: id, sdp: pc.localDescription!.sdp });
    patch({ id: call.id, phase: "ringing", since: Date.now() });
    let applied = false;
    timer = setInterval(async () => {
      try {
        const v = await api.get<CallView>(`/api/v1/whatsapp/calls/${call.id}`);
        if (v.sdp_answer && !applied && pc) { applied = true; await pc.setRemoteDescription({ type: "answer", sdp: v.sdp_answer }); }
        if (v.status === "in_progress" && live?.phase === "ringing") patch({ phase: "live", since: Date.now() });
        if (v.status !== "ringing" && v.status !== "in_progress") {
          cleanup();
          patch({ phase: "ended", note: v.status === "completed" ? "Call ended." : v.status === "failed" ? "The call couldn't connect." : "No answer." });
        }
      } catch { /* a missed poll is fine; the next one catches up */ }
    }, 1500);
  } catch (e) {
    cleanup(); set(null);
    if ((e as Error).name === "NotAllowedError") throw new Error("Allow the microphone for this site, then try again.");
    throw e;
  }
}

export async function hangUpWaCall() {
  const id = live?.id;
  cleanup();
  if (id) await api.post(`/api/v1/whatsapp/calls/${id}/end`).catch(() => undefined);
  set(null);
}

function muteWaCall(on: boolean) { stream?.getAudioTracks().forEach((t) => { t.enabled = !on; }); patch({ muted: on }); }

const useLive = () => React.useSyncExternalStore((f) => { subs.add(f); return () => { subs.delete(f); }; }, () => live, () => live);

export function useWaCallStatus(entity: Entity, id: string, on: boolean) {
  return useQuery({
    queryKey: ["wa-call-status", entity, id], enabled: on, retry: false, staleTime: 30_000,
    refetchInterval: (q) => (q.state.data?.state === "asked" ? 15_000 : 60_000),
    queryFn: () => api.get<WaCallStatus>("/api/v1/whatsapp/calls/status", { [`${entity}_id`]: id }),
  });
}

/** The round "call on WhatsApp" button next to Call. It only appears while the client's 24-hour window is open. */
export function WaCallButton({ entity, id, name, className }: { entity: Entity; id: string; name: string; className?: string }) {
  const { can } = useAccess(); const toast = useToast(); const qc = useQueryClient();
  const q = useWaCallStatus(entity, id, can("calls.place"));
  const [ask, setAsk] = React.useState(false); const [busy, setBusy] = React.useState(false);
  const st = q.data?.state;
  if (!can("calls.place") || !st || st === "off" || st === "window_closed") return null;
  const refresh = () => qc.invalidateQueries({ queryKey: ["wa-call-status", entity, id] });
  const call = async () => {
    if (st === "needs_permission") { setAsk(true); return; }
    if (st === "asked") { toast.toast({ tone: "info", title: `Waiting for ${name}`, description: "We asked them to allow calls on WhatsApp. This button rings them as soon as they tap Allow." }); return; }
    setBusy(true);
    try { await startWaCall(entity, id, name); }
    catch (e) {
      if ((e as { code?: string }).code === "whatsapp_call_no_permission") { refresh(); setAsk(true); }
      else toast.error("Couldn't start the WhatsApp call", (e as Error).message);
    } finally { setBusy(false); }
  };
  const send = async () => {
    setBusy(true);
    try { await api.post("/api/v1/whatsapp/calls/ask", { [`${entity}_id`]: id }); toast.success("Request sent", `${name} will see an Allow button in WhatsApp.`); setAsk(false); qc.invalidateQueries({ queryKey: ["wa-conversation"] }); refresh(); }
    catch (e) { toast.error("Couldn't send the request", (e as Error).message); } finally { setBusy(false); }
  };
  return (
    <>
      <Button variant="secondary" size="icon" loading={busy && !ask} onClick={call} className={className} data-action="whatsapp-call" aria-label={`Call ${name} on WhatsApp`}
        title={st === "ready" ? "Call on WhatsApp" : st === "asked" ? "Waiting for them to allow calls" : "Ask to call on WhatsApp"}><PhoneCall style={{ color: "#25d366" }} /></Button>
      <Dialog open={ask} onOpenChange={setAsk}>
        <DialogContent size="sm" title="Ask to call on WhatsApp" description={`WhatsApp only lets you ring ${name} after they allow it.`}>
          <p className="text-sm text-fg-muted">We'll send them a message with an Allow button. Once they tap it, this button rings them on WhatsApp, for the next 7 days. WhatsApp allows one request a day and two a week.</p>
          <DialogFooter><Button variant="secondary" onClick={() => setAsk(false)}>Not now</Button><Button loading={busy} onClick={send}>Send request</Button></DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}

/** The floating card for the WhatsApp call in progress (bottom right). Mounted once in the app shell. */
export function WaCallCard() {
  const c = useLive();
  const [, tick] = React.useState(0);
  React.useEffect(() => { if (!c) return; const t = setInterval(() => tick((n) => n + 1), 1000); return () => clearInterval(t); }, [c]);
  React.useEffect(() => { if (c?.phase !== "ended") return; const t = setTimeout(() => set(null), 4000); return () => clearTimeout(t); }, [c?.phase]);
  if (!c) return null;
  const s = Math.max(0, Math.floor((Date.now() - c.since) / 1000));
  const clock = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
  const line = c.phase === "starting" ? "Starting…" : c.phase === "ringing" ? `Ringing on WhatsApp · ${clock}` : c.phase === "live" ? `On the call · ${clock}` : c.note;
  return (
    <div className="pointer-events-none fixed inset-x-3 bottom-[calc(208px+env(safe-area-inset-bottom))] z-40 flex flex-col items-end gap-2 sm:inset-x-auto sm:right-6 md:bottom-[88px]" aria-live="polite">
      <div className="glass-pop pointer-events-auto w-full max-w-sm rounded-2xl border border-border p-4 shadow-lg sm:w-80" role="status">
        <div className="flex items-center gap-3">
          <span className="relative grid size-10 shrink-0 place-items-center rounded-full bg-primary-soft text-primary"><PhoneCall className="size-5" style={{ color: "#25d366" }} /></span>
          <div className="min-w-0 flex-1"><p className="truncate font-semibold">{c.name}</p><p className="text-[0.8125rem] text-fg-muted">{line}</p></div>
        </div>
        {c.phase !== "ended" && (
          <div className="mt-3 flex gap-2">
            <Button size="sm" variant="secondary" onClick={() => muteWaCall(!c.muted)} aria-pressed={c.muted} disabled={c.phase === "starting"}>{c.muted ? <><MicOff /> Unmute</> : <><Mic /> Mute</>}</Button>
            <Button size="sm" variant="danger-soft" className="flex-1" onClick={() => hangUpWaCall()}><PhoneOff /> {c.phase === "ringing" ? "Cancel" : "Hang up"}</Button>
          </div>
        )}
      </div>
    </div>
  );
}
