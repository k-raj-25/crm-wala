"use client";
/* Sounds made with Web Audio, so there is no sound file to download. */
import * as React from "react";

let ctx: AudioContext | null = null;
export function audio(): AudioContext | null {
  if (typeof window === "undefined") return null;
  const AC = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (!AC) return null;
  ctx ??= new AC();
  return ctx;
}
/* A running AudioContext keeps the computer's sound output busy (playing silence) for as long as the tab is open, which
   made videos in other tabs stutter. So it only runs while a sound plays and goes back to sleep a few seconds after. */
let sleepTimer = 0;
export function wakeAudio(holdMs = 4000): AudioContext | null {
  const ac = audio(); if (!ac) return null;
  void ac.resume().catch(() => {});
  window.clearTimeout(sleepTimer);
  sleepTimer = window.setTimeout(() => { void ac.suspend().catch(() => {}); }, holdMs);
  return ac;
}
/** Browsers only allow sound after the person has clicked or typed on the page once, so wake the audio on the first one
    (it then sleeps again; once allowed, later sounds may wake it without a click). */
export function useUnlockAudio() {
  React.useEffect(() => {
    const unlock = () => { wakeAudio(500); };
    window.addEventListener("pointerdown", unlock, { once: true }); window.addEventListener("keydown", unlock, { once: true });
    return () => { window.removeEventListener("pointerdown", unlock); window.removeEventListener("keydown", unlock); };
  }, []);
}

export function tone(ac: BaseAudioContext, out: AudioNode, freq: number, start: number, length: number, peak: number, type: OscillatorType = "sine", attack = 0.012) {
  const o = ac.createOscillator(); const g = ac.createGain();
  o.type = type; o.frequency.value = freq;
  g.gain.setValueAtTime(0.0001, start);
  g.gain.exponentialRampToValueAtTime(peak, start + attack);
  g.gain.exponentialRampToValueAtTime(0.0001, start + length);
  o.connect(g).connect(out); o.start(start); o.stop(start + length + 0.05);
}

const noises = new WeakMap<BaseAudioContext, AudioBuffer>();
function noise(ac: BaseAudioContext): AudioBuffer {
  let b = noises.get(ac);
  if (!b) {
    b = ac.createBuffer(1, Math.floor(ac.sampleRate * 0.4), ac.sampleRate);
    const d = b.getChannelData(0); for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
    noises.set(ac, b);
  }
  return b;
}
/** A short burst of filtered noise: the clack of the drawer and the rattle of coins. */
function hiss(ac: BaseAudioContext, out: AudioNode, start: number, length: number, peak: number, freq: number, q = 1, kind: BiquadFilterType = "bandpass") {
  const s = ac.createBufferSource(); s.buffer = noise(ac);
  const f = ac.createBiquadFilter(); f.type = kind; f.frequency.value = freq; f.Q.value = q;
  const g = ac.createGain();
  g.gain.setValueAtTime(0.0001, start); g.gain.exponentialRampToValueAtTime(peak, start + 0.004); g.gain.exponentialRampToValueAtTime(0.0001, start + length);
  s.connect(f).connect(g).connect(out); s.start(start, Math.random() * 0.2); s.stop(start + length + 0.02);
}

/** "Cha-ching": the drawer clacks open, coins rattle, then the register bell rings. About 1.3 seconds. */
export function cashRegister(ac: BaseAudioContext, out: AudioNode, t: number) {
  // "cha": the drawer
  hiss(ac, out, t, 0.05, 0.9, 2200, 0.8);
  const thunk = ac.createOscillator(); const tg = ac.createGain();
  thunk.type = "triangle"; thunk.frequency.setValueAtTime(180, t); thunk.frequency.exponentialRampToValueAtTime(55, t + 0.09);
  tg.gain.setValueAtTime(0.0001, t); tg.gain.exponentialRampToValueAtTime(0.7, t + 0.005); tg.gain.exponentialRampToValueAtTime(0.0001, t + 0.11);
  thunk.connect(tg).connect(out); thunk.start(t); thunk.stop(t + 0.15);
  // coins settling
  [0.06, 0.1, 0.13, 0.17, 0.2, 0.26].forEach((d, i) => hiss(ac, out, t + d, 0.04, 0.55 - i * 0.06, 4800 + (i % 3) * 900, 4));
  // "ching": a bright bell, slightly out-of-tune overtones so it sounds like metal
  const b = t + 0.17;
  tone(ac, out, 2093, b, 1.15, 0.55, "sine", 0.003);
  tone(ac, out, 2637, b, 0.95, 0.38, "sine", 0.003);
  tone(ac, out, 3140, b, 0.7, 0.22, "sine", 0.003);
  tone(ac, out, 4190, b, 0.45, 0.12, "sine", 0.003);
  tone(ac, out, 5778, b, 0.25, 0.06, "sine", 0.002);
}

export function playCashRegister(volume = 60) {
  const ac = wakeAudio(); if (!ac) return;
  const out = ac.createGain(); out.gain.value = Math.max(0.05, Math.min(1, volume / 100)) * 0.32; out.connect(ac.destination);
  cashRegister(ac, out, ac.currentTime + 0.02);
}

/* A pop-up that is still waiting (a missed reminder, a cabin call) comes back after a page reload, and its sound used to
   play again each time. So the keys that already rang are remembered on this device for a day, shared by all tabs. */
const RANG = "crm-sounds-rang";
const RANG_FOR_MS = 24 * 60 * 60 * 1000;
function readRang(): Record<string, number> {
  try {
    const all = JSON.parse(window.localStorage.getItem(RANG) ?? "{}") as Record<string, number>;
    const now = Date.now(); const kept: Record<string, number> = {};
    for (const [k, at] of Object.entries(all)) if (typeof at === "number" && now - at < RANG_FOR_MS) kept[k] = at;
    return kept;
  } catch { return {}; }
}
/** True the first time a key is seen on this device (and remembers it); false if it already rang, even before a reload. */
export function firstRing(key: string): boolean {
  if (typeof window === "undefined") return false;
  const rang = readRang();
  if (rang[key]) return false;
  rang[key] = Date.now();
  try { window.localStorage.setItem(RANG, JSON.stringify(rang)); } catch { /* storage blocked: it may ring again after a reload */ }
  return true;
}
