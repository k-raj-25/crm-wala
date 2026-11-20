"use client";
import { Circle, Hand, Maximize2, Mic, MicOff, Minimize2, MonitorUp, Phone, PhoneOff, Video, VideoOff, X } from "lucide-react";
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

/** Plays everyone else's sound. Kept outside the tiles, so the call is still heard with the window made small. */
function CallAudio({ remote }: { remote: Record<string, MediaStream> }) {
  return <>{Object.entries(remote).map(([uid, stream]) => <RemoteSound key={uid} stream={stream} />)}</>;
}
function RemoteSound({ stream }: { stream: MediaStream }) {
  const a = React.useRef<HTMLAudioElement>(null);
  const tracks = stream.getAudioTracks().map((t) => t.id).join(",");
  React.useEffect(() => {
    const el = a.current; if (!el) return;
    const sound = new MediaStream(stream.getAudioTracks());
    el.srcObject = sound; void el.play().catch(() => undefined);
  }, [tracks]); // eslint-disable-line react-hooks/exhaustive-deps
  return <audio ref={a} autoPlay className="hidden" />;
}

function MediaTile({ stream, name, avatar, muted, self, screen, speaking, hand }: { stream: MediaStream | null; name: string; avatar?: string | null; muted?: boolean; self?: boolean; screen?: boolean; speaking?: boolean; hand?: number | null }) {
  const v = React.useRef<HTMLVideoElement>(null);
  const hasVideo = !!stream?.getVideoTracks().some((t) => t.readyState === "live" && t.enabled && !t.muted);
  React.useEffect(() => { if (v.current && v.current.srcObject !== stream) v.current.srcObject = stream; }, [stream, hasVideo]);
  return (
    <div className={cn("relative flex min-h-0 items-center justify-center overflow-hidden rounded-2xl bg-[#0f1424] text-white ring-2 ring-transparent transition-shadow duration-200", speaking && "ring-success shadow-[0_0_0_4px_rgba(34,197,94,0.25)]")}>
      <video ref={v} autoPlay playsInline muted className={cn("size-full", screen ? "object-contain" : "object-cover", self && !screen && "-scale-x-100", !hasVideo && "hidden")} />
      {!hasVideo && (
        <div className="flex flex-col items-center gap-2 p-4">
          <span className="relative">
            {/* a soft ripple around the person while their voice comes through */}
            {speaking && <><span className="absolute -inset-2 animate-ping rounded-full bg-success/30 [animation-duration:1.4s] motion-reduce:animate-none" aria-hidden /><span className="absolute -inset-1 rounded-full ring-2 ring-success" aria-hidden /></>}
            <Avatar name={name} src={avatar} size={72} className="relative" />
          </span>
          <span className="text-sm font-medium opacity-90">{name}</span>
        </div>
      )}
      {hand != null && <span className="absolute right-2 top-2 inline-flex items-center gap-1 rounded-full bg-warning px-2 py-0.5 text-xs font-semibold text-black" aria-label={`${self ? "You" : name} raised a hand`}><Hand className="size-3.5" />{hand > 0 ? hand : ""}</span>}
      <span className="absolute bottom-2 left-2 inline-flex max-w-[80%] items-center gap-1 truncate rounded-full bg-black/55 px-2 py-0.5 text-xs">
        {muted ? <MicOff className="size-3 shrink-0" /> : speaking ? <SpeakingBars /> : null}<span className="truncate">{self ? "You" : name}</span>
      </span>
    </div>
  );
}

/** Three small bars that bounce while the person is talking. */
function SpeakingBars() {
  return (
    <span className="inline-flex h-3 items-end gap-[2px]" aria-label="Talking">
      {[0, 150, 300].map((d) => <span key={d} className="w-[3px] animate-[tc-bars_0.9s_ease-in-out_infinite] rounded-full bg-success motion-reduce:animate-none" style={{ animationDelay: `${d}ms`, height: "100%" }} />)}
    </span>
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
  const small = !!s && s.minimized;
  // On a phone the small call sits in a slim bar at the very top (like WhatsApp), and the page moves down to make room.
  React.useEffect(() => {
    const root = document.documentElement;
    const phone = window.matchMedia("(max-width: 767px)").matches;
    root.style.setProperty("--call-bar", small && phone ? "calc(2.75rem + env(safe-area-inset-top))" : "0px");
    root.toggleAttribute("data-call-bar", small && phone);
    return () => { root.style.setProperty("--call-bar", "0px"); root.removeAttribute("data-call-bar"); };
  }, [small]);
  if (!s) return null;
  const others = engine.othersIn(s.call);
  const joined = others.filter((p) => p.state === "joined");
  const elapsed = s.phase === "live" ? Math.floor((Date.now() - s.since) / 1000) : 0;
  const status = s.phase === "outgoing" ? "Ringing…" : s.phase === "connecting" ? "Connecting…" : s.phase === "live" ? clock(elapsed) : s.note;
  const run = (f: () => Promise<unknown> | void) => async () => { try { await f(); } catch (e) { toast.error("Couldn't do that", (e as Error).message); } };
  const recBy = s.call.recording?.by;

  const talking = joined.filter((p) => s.speaking[p.id]).map((p) => p.name.split(" ")[0]);
  const hands = [...joined.filter((p) => p.hand).sort((a, b) => (a.hand ?? "").localeCompare(b.hand ?? ""))];
  const handNo = (uid: string) => { const i = hands.findIndex((p) => p.id === uid); return i < 0 ? null : hands.length > 1 ? i + 1 : 0; };

  if (s.minimized) {
    const line = talking.length ? `${talking.join(", ")} talking` : hands.length ? `✋ ${hands.map((p) => p.name.split(" ")[0]).join(", ")}` : status;
    // a slim bar along the top: never covers the message box or the Send button
    return (
      <>
        <CallAudio remote={s.remote} />
        <div className="fixed inset-x-0 top-0 z-[70] flex justify-center md:inset-x-auto md:left-1/2 md:top-[calc(0.75rem+env(safe-area-inset-top))] md:-translate-x-1/2" role="status" aria-live="polite">
          <div className="flex h-[var(--call-bar,2.75rem)] min-h-11 w-full items-center gap-2 bg-success px-3 pt-[env(safe-area-inset-top)] text-white shadow-md md:h-14 md:w-auto md:min-w-[22rem] md:rounded-full md:pt-0 md:pl-2 md:pr-2">
            <button type="button" className="flex min-w-0 flex-1 cursor-pointer items-center gap-2 text-left" onClick={() => engine.setMinimized(false)} aria-label="Back to the call">
              <span className={cn("relative grid size-8 shrink-0 place-items-center rounded-full bg-white/20", talking.length && "ring-2 ring-white/80")}><Phone className="size-4" /></span>
              <span className="min-w-0 flex-1 leading-tight">
                <span className="block truncate text-sm font-semibold">{s.title}</span>
                <span className="block truncate text-xs opacity-90">{(s.recording || recBy) && <span className="mr-1">● Rec</span>}{line}{line !== status ? ` · ${status}` : ""}</span>
              </span>
            </button>
            {s.phase !== "ended" && <>
              <button type="button" aria-label={s.muted ? "Unmute" : "Mute"} onClick={() => engine.toggleMute()} className={cn("grid size-8 shrink-0 cursor-pointer place-items-center rounded-full [&_svg]:size-4", s.muted ? "bg-white text-success" : "bg-white/20")}>{s.muted ? <MicOff /> : <Mic />}</button>
              <button type="button" aria-label="Hang up" onClick={run(engine.hangUp)} className="grid size-8 shrink-0 cursor-pointer place-items-center rounded-full bg-danger [&_svg]:size-4"><PhoneOff /></button>
            </>}
            <button type="button" aria-label="Open call" onClick={() => engine.setMinimized(false)} className="grid size-8 shrink-0 cursor-pointer place-items-center rounded-full bg-white/20 [&_svg]:size-4"><Maximize2 /></button>
          </div>
        </div>
      </>
    );
  }

  const tiles = [
    { key: "me", stream: s.local, name: "You", self: true, muted: s.muted, screen: s.screen, avatar: null as string | null, speaking: !!s.speaking[engine.myId()], hand: s.hand ? 0 : null },
    ...joined.map((p) => ({ key: p.id, stream: s.remote[p.id] ?? null, name: p.name, self: false, muted: p.muted, screen: p.screen, avatar: p.avatar_url, speaking: !!s.speaking[p.id], hand: handNo(p.id) })),
  ];
  const cols = tiles.length <= 1 ? "grid-cols-1" : tiles.length <= 2 ? "grid-cols-1 sm:grid-cols-2" : tiles.length <= 4 ? "grid-cols-2" : "grid-cols-2 sm:grid-cols-3";
  return (
    <div className="fixed inset-0 z-[70] flex items-stretch justify-center bg-black/55 p-0 sm:p-6" role="dialog" aria-label={`Call with ${s.title}`}>
      <CallAudio remote={s.remote} />
      <div className="flex w-full max-w-5xl flex-col overflow-hidden bg-[#161c30] text-white shadow-2xl sm:rounded-3xl">
        <div className="flex items-center gap-3 px-4 pb-2 pt-[calc(0.75rem+env(safe-area-inset-top))] sm:pt-3">
          <div className="min-w-0 flex-1">
            <p className="truncate text-base font-semibold">{s.title}</p>
            <p className="flex items-center gap-2 text-[0.8125rem] text-white/70" aria-live="polite">
              {status}
              {(s.recording || recBy) && <span className="inline-flex items-center gap-1 rounded-full bg-danger px-2 py-0.5 text-[0.6875rem] font-semibold text-white"><Circle className="size-2 fill-current" />Recording{recBy && !s.recording ? ` · ${recBy}` : ""}</span>}
              {s.uploading && <span className="inline-flex items-center gap-1"><Spinner className="size-3" /> Saving recording…</span>}
              {hands.length > 0 && <span className="inline-flex min-w-0 items-center gap-1 truncate rounded-full bg-warning px-2 py-0.5 text-[0.6875rem] font-semibold text-black"><Hand className="size-3" />{hands.map((p) => p.name.split(" ")[0]).join(", ")}</span>}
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
              : tiles.map((t) => <MediaTile key={t.key} stream={t.stream} name={t.name} avatar={t.avatar} self={t.self} muted={t.muted} screen={t.screen} speaking={t.speaking} hand={t.hand} />)}
        </div>
        {s.phase !== "ended" && (
          <div className="flex flex-wrap items-center justify-center gap-3 px-4 pb-[calc(1rem+env(safe-area-inset-bottom))] pt-2">
            <Control label={s.muted ? "Unmute" : "Mute"} on={s.muted} onClick={() => engine.toggleMute()}>{s.muted ? <MicOff /> : <Mic />}</Control>
            <Control label={s.camera ? "Turn camera off" : "Turn camera on"} on={s.camera} onClick={run(engine.toggleCamera)}>{s.camera ? <Video /> : <VideoOff />}</Control>
            {engine.canShareScreen() && <span className="hidden sm:inline-flex"><Control label={s.screen ? "Stop sharing your screen" : "Share your screen"} on={s.screen} onClick={run(engine.toggleScreen)}><MonitorUp /></Control></span>}
            {engine.canRecord() && <Control label={s.recording ? "Stop recording (saves it to the chat)" : recBy ? `${recBy} is recording` : "Record the call window (everyone sees it)"} on={s.recording} disabled={s.phase !== "live" || (!!recBy && !s.recording)}
              onClick={run(s.recording ? engine.stopRecording : engine.startRecording)}><Circle className={cn(s.recording && "fill-danger text-danger")} /></Control>}
            {joined.length > 0 && <Control label={s.hand ? "Lower your hand" : "Raise your hand"} on={s.hand} onClick={() => engine.toggleHand()}><Hand /></Control>}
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
