"use client";
import { Pause, Play } from "lucide-react";
import * as React from "react";
import { Spinner, cn } from "@crm/ui";

const BARS = 40;
const SPEEDS = [1, 1.5, 2] as const;

/** A steady, WhatsApp-looking set of bar heights (0.2–1) made from the message id, so a note always draws the same. */
function bars(seed: string): number[] {
  let h = 2166136261;
  for (let i = 0; i < seed.length; i++) { h ^= seed.charCodeAt(i); h = Math.imul(h, 16777619); }
  const out: number[] = [];
  for (let i = 0; i < BARS; i++) {
    h ^= h << 13; h ^= h >>> 17; h ^= h << 5; h >>>= 0;
    const wave = 0.55 + 0.35 * Math.sin(i / 3.1 + (h % 7));
    out.push(Math.min(1, Math.max(0.2, wave * 0.6 + ((h % 1000) / 1000) * 0.5)));
  }
  return out;
}

const clock = (s: number) => {
  if (!Number.isFinite(s) || s < 0) s = 0;
  const m = Math.floor(s / 60), r = Math.floor(s % 60);
  return `${m}:${String(r).padStart(2, "0")}`;
};

/** The voice note player inside a chat bubble: play/pause, waveform that fills as it plays (tap or drag to jump),
 * time and a 1x / 1.5x / 2x speed button. Starts playing as soon as it mounts, because it only appears once pressed. */
export function VoicePlayer({ src, seed, mine, autoPlay = true }: { src: string; seed: string; mine?: boolean; autoPlay?: boolean }) {
  const audio = React.useRef<HTMLAudioElement>(null);
  const track = React.useRef<HTMLDivElement>(null);
  const [playing, setPlaying] = React.useState(false);
  const [time, setTime] = React.useState(0);
  const [length, setLength] = React.useState(0);
  const [speed, setSpeed] = React.useState<(typeof SPEEDS)[number]>(1);
  const [scrub, setScrub] = React.useState<number | null>(null);
  const [failed, setFailed] = React.useState(false);
  const heights = React.useMemo(() => bars(seed), [seed]);
  const progress = scrub ?? (length > 0 ? Math.min(1, time / length) : 0);

  // Recorded voice notes often report an endless length until the browser has read to the end; nudging to the end
  // once makes it work out the real one.
  const onMeta = () => {
    const a = audio.current; if (!a) return;
    if (Number.isFinite(a.duration)) { setLength(a.duration); return; }
    const fix = () => { a.removeEventListener("timeupdate", fix); if (Number.isFinite(a.duration)) setLength(a.duration); a.currentTime = 0; };
    a.addEventListener("timeupdate", fix); a.currentTime = 1e6;
  };
  const toggle = () => {
    const a = audio.current; if (!a) return;
    if (a.paused) { if (a.ended || (length && a.currentTime >= length - 0.05)) a.currentTime = 0; void a.play().catch(() => setFailed(true)); } else a.pause();
  };
  const cycle = () => {
    const next = SPEEDS[(SPEEDS.indexOf(speed) + 1) % SPEEDS.length];
    setSpeed(next); if (audio.current) audio.current.playbackRate = next;
  };
  const at = (clientX: number) => {
    const r = track.current?.getBoundingClientRect(); if (!r || !r.width) return 0;
    return Math.min(1, Math.max(0, (clientX - r.left) / r.width));
  };
  const seek = (p: number) => { const a = audio.current; if (a && length > 0) { a.currentTime = p * length; setTime(p * length); } };
  const onKey = (e: React.KeyboardEvent) => {
    const a = audio.current; if (!a || !length) return;
    const step = e.key === "ArrowRight" || e.key === "ArrowUp" ? 5 : e.key === "ArrowLeft" || e.key === "ArrowDown" ? -5 : 0;
    if (step) { e.preventDefault(); a.currentTime = Math.min(length, Math.max(0, a.currentTime + step)); setTime(a.currentTime); }
    if (e.key === "Home") { e.preventDefault(); a.currentTime = 0; }
    if (e.key === "End") { e.preventDefault(); a.currentTime = Math.max(0, length - 0.1); }
  };

  const shown = playing || time > 0 ? time : length; // WhatsApp shows the total until it starts, then the elapsed time

  return (
    <div className={cn("wa-voice", mine && "wa-voice-mine")} data-playing={playing || undefined}>
      <audio
        ref={audio} src={src} preload="metadata" autoPlay={autoPlay}
        onLoadedMetadata={onMeta}
        onDurationChange={() => { const a = audio.current; if (a && Number.isFinite(a.duration)) setLength(a.duration); }}
        onPlay={() => setPlaying(true)} onPause={() => setPlaying(false)}
        onEnded={() => { setPlaying(false); setTime(0); }}
        onTimeUpdate={() => { if (scrub === null && audio.current) setTime(audio.current.currentTime); }}
        onError={() => setFailed(true)}
      />
      <button type="button" className="wa-voice-btn" onClick={toggle} aria-label={playing ? "Pause voice note" : "Play voice note"}>
        <Play className="wa-voice-ic wa-voice-play" aria-hidden /><Pause className="wa-voice-ic wa-voice-pause" aria-hidden />
      </button>
      <div className="wa-voice-main">
        <div
          ref={track} className="wa-voice-track" role="slider" tabIndex={0}
          aria-label="Voice note position" aria-valuemin={0} aria-valuemax={Math.round(length)} aria-valuenow={Math.round(progress * length)}
          aria-valuetext={`${clock(progress * length)} of ${clock(length)}`}
          onKeyDown={onKey}
          onPointerDown={(e) => { e.currentTarget.setPointerCapture(e.pointerId); setScrub(at(e.clientX)); }}
          onPointerMove={(e) => { if (scrub !== null) setScrub(at(e.clientX)); }}
          onPointerUp={(e) => { seek(at(e.clientX)); setScrub(null); }}
          onPointerCancel={() => setScrub(null)}
        >
          {heights.map((h, i) => (
            <span key={i} className={cn("wa-voice-bar", (i + 0.5) / BARS <= progress && "wa-voice-bar-on")} style={{ height: `${Math.round(h * 100)}%` }} />
          ))}
          <span className="wa-voice-knob" style={{ left: `${progress * 100}%` }} />
        </div>
        <span className="wa-voice-time">{failed ? "Can't play this" : clock(shown)}</span>
      </div>
      <button type="button" className="wa-voice-speed" onClick={cycle} aria-label={`Playback speed ${speed} times. Press to change`}>
        {speed}×
      </button>
    </div>
  );
}

export function VoiceLoading() {
  return <div className="wa-voice"><span className="wa-voice-btn"><Spinner className="size-4" /></span><div className="wa-voice-main"><div className="wa-voice-track wa-voice-idle" /></div></div>;
}
