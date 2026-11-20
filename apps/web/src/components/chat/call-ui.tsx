"use client";
import { Circle, Maximize2, Mic, MicOff, Minimize2, MonitorUp, Phone, PhoneOff, Video, VideoOff, X } from "lucide-react";
import * as React from "react";
import { Avatar, Button, Spinner, Tooltip, cn, useToast } from "@crm/ui";
import { clock, type CallView } from "@/lib/team-chat";
import { tone, wakeAudio } from "@/lib/sound";
import * as engine from "./call-engine";

export const useLiveCall = () => React.useSyncExternalStore(engine.subscribe, engine.snapshot, () => null);

function useTick(on: boolean) {
  const [, set] = React.useState(0);
  React.useEffect(() => { if (!on) return; const t = setInterval(() => set((n) => n + 1), 1000); return () => clearInterval(t); }, [on]);
}

/** A soft two-note ring, repeated while `on` (incoming) or a gentle beep (outgoing ringback). Made with Web Audio. */
export function useRingtone(on: boolean, kind: "incoming" | "outgoing") {
  React.useEffect(() => {
    if (!on) return;
    const ring = () => {
      const ac = wakeAudio(3000); if (!ac) return;
      const out = ac.createGain(); out.gain.value = kind === "incoming" ? 0.18 : 0.08; out.connect(ac.destination);
      const t = ac.currentTime + 0.02;
      if (kind === "incoming") { tone(ac, out, 880, t, 0.35, 0.8); tone(ac, out, 660, t + 0.4, 0.45, 0.8); tone(ac, out, 880, t + 1.0, 0.35, 0.6); tone(ac, out, 660, t + 1.4, 0.45, 0.6); }
      else tone(ac, out, 440, t, 1.2, 0.5);
    };
    ring();
    const i = setInterval(ring, kind === "incoming" ? 3000 : 4000);
    return () => clearInterval(i);
  }, [on, kind]);
}

function MediaTile({ stream, name, avatar, muted, self, screen, speaking }: { stream: MediaStream | null; name: string; avatar?: string | null; muted?: boolean; self?: boolean; screen?: boolean; speaking?: boolean }) {
  const v = React.useRef<HTMLVideoElement>(null);
  const a = React.useRef<HTMLAudioElement>(null);
  const hasVideo = !!stream?.getVideoTracks().some((t) => t.readyState === "live" && t.enabled && !t.muted);
  React.useEffect(() => { if (v.current && v.current.srcObject !== stream) v.current.srcObject = stream; }, [stream, hasVideo]);
  React.useEffect(() => { if (!self && a.current && a.current.srcObject !== stream) { a.current.srcObject = stream; void a.current.play().catch(() => undefined); } }, [stream, self]);
  return (
    <div className={cn("relative flex min-h-0 items-center justify-center overflow-hidden rounded-2xl bg-[#0f1424] text-white", speaking && "ring-2 ring-success")}>
      {/* sound plays from a separate element, so it keeps playing with the camera off */}
      {!self && <audio ref={a} autoPlay />}
      <video ref={v} autoPlay playsInline muted className={cn("size-full", screen ? "object-contain" : "object-cover", self && !screen && "-scale-x-100", !hasVideo && "hidden")} />
      {!hasVideo && <div className="flex flex-col items-center gap-2 p-4"><Avatar name={name} src={avatar} size={72} /><span className="text-sm font-medium opacity-90">{name}</span></div>}
      <span className="absolute bottom-2 left-2 inline-flex max-w-[80%] items-center gap-1 truncate rounded-full bg-black/55 px-2 py-0.5 text-xs">
        {muted && <MicOff className="size-3 shrink-0" />}<span className="truncate">{self ? "You" : name}</span>
      </span>
    </div>
  );
}

function Control({ label, on, danger, onClick, children, disabled }: { label: string; on?: boolean; danger?: boolean; onClick: () => void; children: React.ReactNode; disabled?: boolean }) {
  return (
    <Tooltip content={label}>
      <button type="button" aria-label={label} aria-pressed={on} disabled={disabled} onClick={onClick}
        className={cn("grid size-12 cursor-pointer place-items-center rounded-full transition-colors disabled:cursor-not-allowed disabled:opacity-40 [&_svg]:size-5",
          danger ? "bg-danger text-white hover:brightness-110" : on ? "bg-white text-[#0f1424]" : "bg-white/12 text-white hover:bg-white/20")}>{children}</button>
    </Tooltip>
  );
}

/** The call in progress: a full window (full screen on a phone) or a small card when minimised. Mounted once in the app shell. */
export function CallWindow() {
  const s = useLiveCall(); const toast = useToast();
  useTick(!!s && s.phase !== "ended");
  useRingtone(s?.phase === "outgoing", "outgoing");
  if (!s) return null;
  const others = engine.othersIn(s.call);
  const joined = others.filter((p) => p.state === "joined");
  const elapsed = s.phase === "live" ? Math.floor((Date.now() - s.since) / 1000) : 0;
  const status = s.phase === "outgoing" ? "Ringing…" : s.phase === "connecting" ? "Connecting…" : s.phase === "live" ? clock(elapsed) : s.note;
  const run = (f: () => Promise<unknown> | void) => async () => { try { await f(); } catch (e) { toast.error("Couldn't do that", (e as Error).message); } };
  const recBy = s.call.recording?.by;

  if (s.minimized) {
    return (
      <div className="fixed inset-x-3 bottom-[calc(6.5rem+env(safe-area-inset-bottom))] z-[70] flex justify-end sm:inset-x-auto sm:right-6 md:bottom-6">
        <div className="glass-pop flex w-full max-w-sm items-center gap-3 rounded-2xl border border-border p-3 shadow-lg sm:w-80" role="status" aria-live="polite">
          <span className="relative grid size-10 shrink-0 place-items-center rounded-full bg-success-soft text-success"><Phone className="size-5" /></span>
          <button type="button" className="min-w-0 flex-1 cursor-pointer text-left" onClick={() => engine.setMinimized(false)}>
            <p className="truncate font-semibold">{s.title}</p>
            <p className="truncate text-[0.8125rem] text-fg-muted">{(s.recording || recBy) && <span className="mr-1 text-danger">● Rec</span>}{status}</p>
          </button>
          {s.phase !== "ended" && <><Button size="icon-sm" variant="secondary" aria-label={s.muted ? "Unmute" : "Mute"} onClick={() => engine.toggleMute()}>{s.muted ? <MicOff /> : <Mic />}</Button>
            <Button size="icon-sm" variant="danger" aria-label="Hang up" onClick={run(engine.hangUp)}><PhoneOff /></Button></>}
          <Button size="icon-sm" variant="ghost" aria-label="Open call" onClick={() => engine.setMinimized(false)}><Maximize2 /></Button>
        </div>
      </div>
    );
  }

  const tiles = [
    { key: "me", stream: s.local, name: "You", self: true, muted: s.muted, screen: s.screen, avatar: null as string | null },
    ...joined.map((p) => ({ key: p.id, stream: s.remote[p.id] ?? null, name: p.name, self: false, muted: p.muted, screen: p.screen, avatar: p.avatar_url })),
  ];
  const cols = tiles.length <= 1 ? "grid-cols-1" : tiles.length <= 2 ? "grid-cols-1 sm:grid-cols-2" : tiles.length <= 4 ? "grid-cols-2" : "grid-cols-2 sm:grid-cols-3";
  return (
    <div className="fixed inset-0 z-[70] flex items-stretch justify-center bg-black/55 p-0 sm:p-6" role="dialog" aria-label={`Call with ${s.title}`}>
      <div className="flex w-full max-w-5xl flex-col overflow-hidden bg-[#161c30] text-white shadow-2xl sm:rounded-3xl">
        <div className="flex items-center gap-3 px-4 pb-2 pt-[calc(0.75rem+env(safe-area-inset-top))] sm:pt-3">
          <div className="min-w-0 flex-1">
            <p className="truncate text-base font-semibold">{s.title}</p>
            <p className="flex items-center gap-2 text-[0.8125rem] text-white/70" aria-live="polite">
              {status}
              {(s.recording || recBy) && <span className="inline-flex items-center gap-1 rounded-full bg-danger px-2 py-0.5 text-[0.6875rem] font-semibold text-white"><Circle className="size-2 fill-current" />Recording{recBy && !s.recording ? ` · ${recBy}` : ""}</span>}
              {s.uploading && <span className="inline-flex items-center gap-1"><Spinner className="size-3" /> Saving recording…</span>}
            </p>
          </div>
          {s.phase === "ended"
            ? <Button size="icon-sm" variant="ghost" className="text-white hover:bg-white/10" aria-label="Close" onClick={() => engine.dismiss()}><X /></Button>
            : <Button size="icon-sm" variant="ghost" className="text-white hover:bg-white/10" aria-label="Make the call small" onClick={() => engine.setMinimized(true)}><Minimize2 /></Button>}
        </div>
        <div className={cn("grid min-h-0 flex-1 gap-2 p-2 sm:p-3", cols)}>
          {s.phase === "outgoing" || (s.phase !== "ended" && !joined.length)
            ? <div className="col-span-full flex flex-col items-center justify-center gap-4">
                <div className="flex -space-x-3">{others.slice(0, 4).map((p) => <Avatar key={p.id} name={p.name} src={p.avatar_url} size={80} className="ring-4 ring-[#161c30]" />)}</div>
                <p className="text-lg font-medium">{s.phase === "outgoing" ? `Calling ${s.title}…` : "Waiting for others to join…"}</p>
                <p className="text-sm text-white/60">{others.map((p) => `${p.name.split(" ")[0]}: ${p.state === "invited" ? "ringing" : p.state}`).join(" · ")}</p>
              </div>
            : s.phase === "ended"
              ? <div className="col-span-full flex flex-col items-center justify-center gap-3 text-center"><PhoneOff className="size-10 text-white/60" /><p className="text-lg font-medium">{s.note}</p>
                  {s.call.duration_seconds > 0 && <p className="text-sm text-white/60">Talked for {clock(s.call.duration_seconds)}</p>}
                  {s.uploading && <p className="text-sm text-white/60">Saving the recording to the chat…</p>}</div>
              : tiles.map((t) => <MediaTile key={t.key} stream={t.stream} name={t.name} avatar={t.avatar} self={t.self} muted={t.muted} screen={t.screen} />)}
        </div>
        {s.phase !== "ended" && (
          <div className="flex flex-wrap items-center justify-center gap-3 px-4 pb-[calc(1rem+env(safe-area-inset-bottom))] pt-2">
            <Control label={s.muted ? "Unmute" : "Mute"} on={s.muted} onClick={() => engine.toggleMute()}>{s.muted ? <MicOff /> : <Mic />}</Control>
            <Control label={s.camera ? "Turn camera off" : "Turn camera on"} on={s.camera} onClick={run(engine.toggleCamera)}>{s.camera ? <Video /> : <VideoOff />}</Control>
            {engine.canShareScreen() && <span className="hidden sm:inline-flex"><Control label={s.screen ? "Stop sharing your screen" : "Share your screen"} on={s.screen} onClick={run(engine.toggleScreen)}><MonitorUp /></Control></span>}
            {engine.canRecord() && <Control label={s.recording ? "Stop recording (saves it to the chat)" : recBy ? `${recBy} is recording` : "Record the call (everyone sees it)"} on={s.recording} disabled={s.phase !== "live" || (!!recBy && !s.recording)}
              onClick={run(s.recording ? engine.stopRecording : engine.startRecording)}><Circle className={cn(s.recording && "fill-danger text-danger")} /></Control>}
            <Control label="Hang up" danger onClick={run(engine.hangUp)}><PhoneOff /></Control>
          </div>
        )}
      </div>
    </div>
  );
}

/** "Rohit is calling": answer with sound, with video, or decline. Shown over any page. */
export function IncomingCallCard({ call, title, onDone }: { call: CallView; title: string; onDone: () => void }) {
  const toast = useToast(); const [busy, setBusy] = React.useState(false);
  const caller = call.participants.find((p) => p.id === call.started_by);
  useRingtone(true, "incoming");
  const answer = async (video: boolean) => {
    setBusy(true);
    try { await engine.joinCall(call, title, video); onDone(); } catch (e) { toast.error("Couldn't answer", (e as Error).message); } finally { setBusy(false); }
  };
  return (
    <div className="glass-pop pointer-events-auto w-full max-w-sm rounded-2xl border border-border p-4 shadow-xl sm:w-80" role="alertdialog" aria-label={`${caller?.name ?? "Someone"} is calling`}>
      <div className="flex items-center gap-3">
        <span className="relative"><Avatar name={caller?.name} src={caller?.avatar_url} size={44} /><span className="absolute -inset-1 animate-ping rounded-full border-2 border-success/50 motion-reduce:animate-none" aria-hidden /></span>
        <div className="min-w-0 flex-1"><p className="truncate font-semibold">{caller?.name ?? "A colleague"}</p>
          <p className="truncate text-[0.8125rem] text-fg-muted">{call.media === "video" ? "Video call" : "Voice call"}{title && title !== caller?.name ? ` · ${title}` : ""}</p></div>
      </div>
      <div className="mt-3 flex gap-2">
        <Button size="sm" variant="danger-soft" className="flex-1" disabled={busy} onClick={async () => { await engine.declineCall(call.id); onDone(); }}><PhoneOff /> Decline</Button>
        <Button size="sm" variant="go" className="flex-1" loading={busy} onClick={() => answer(false)}><Phone /> Answer</Button>
        {call.media === "video" && <Button size="icon-sm" variant="go" aria-label="Answer with video" disabled={busy} onClick={() => answer(true)}><Video /></Button>}
      </div>
    </div>
  );
}
