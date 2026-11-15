"use client";
import { useQueryClient } from "@tanstack/react-query";
import { AnimatePresence, motion } from "framer-motion";
import { Keyboard, Mic, MicOff, Square, Volume2, VolumeX, X } from "lucide-react";
import * as React from "react";
import { Button, NativeSelect, Segmented, cn } from "@crm/ui";
import { type AiChart, type AiProposal, type AiView, type AssistantMode, proposalControls, reportOutcome, runProposal, fillText, useAiStatus } from "@/lib/ai";
import { useLanguage } from "@/lib/i18n";
import { ChartView, type ChatReply, type PageCtx } from "./chat";
import { ProposalList } from "./proposal-card";
import { DetailView, StatsView, TableView } from "./result-views";

/* The voice assistant. It is its own view, not a chat: a sphere of dots in the middle of the screen that listens as soon as
   it opens, answers aloud, and puts what was asked for (a table, one record, numbers, a chart, the entry it just made)
   right there, so nobody has to go into the CRM pages.

   The browser listens (speech recognition) and speaks (speech synthesis), so there is no extra paid service. The words go
   to the same /ai/chat as typing, with the same tools and permissions. New entries and small edits are saved straight
   away (the server marks them `auto`); important changes wait for a spoken yes (`voice_confirm`) or a tap on the card. */

/** Hinglish ("hi-Latn") is heard as Indian English, so it comes back in English letters, and the answer is asked for in Hinglish. */
export type VoiceLang = "en-IN" | "hi-IN" | "hi-Latn" | "pa-IN";
const LANGS: { value: VoiceLang; label: string }[] = [{ value: "en-IN", label: "English" }, { value: "hi-IN", label: "हिन्दी" }, { value: "hi-Latn", label: "Hinglish" }, { value: "pa-IN", label: "ਪੰਜਾਬੀ" }];
const FROM_UI: Record<string, VoiceLang> = { en: "en-IN", hi: "hi-IN", "hi-Latn": "hi-Latn", pa: "pa-IN" };
/** The language the browser listens in. */
const HEAR: Record<VoiceLang, string> = { "en-IN": "en-IN", "hi-IN": "hi-IN", "hi-Latn": "en-IN", "pa-IN": "pa-IN" };
const SAY: Record<VoiceLang, { done: string; cancelled: string; tap: string; failed: string }> = {
  "en-IN": { done: "Done.", cancelled: "Okay, cancelled.", tap: "This one needs a tap. Please check the card on the screen and press Approve.", failed: "That didn't work." },
  "hi-IN": { done: "हो गया।", cancelled: "ठीक है, रद्द कर दिया।", tap: "इसके लिए स्क्रीन पर कार्ड देखकर Approve दबाइए।", failed: "यह नहीं हो पाया।" },
  "hi-Latn": { done: "Ho gaya.", cancelled: "Theek hai, cancel kar diya.", tap: "Iske liye screen par card dekhkar Approve dabaiye.", failed: "Yeh nahin ho paaya." },
  "pa-IN": { done: "ਹੋ ਗਿਆ।", cancelled: "ਠੀਕ ਹੈ, ਰੱਦ ਕਰ ਦਿੱਤਾ।", tap: "ਇਸ ਲਈ ਸਕਰੀਨ ਉੱਤੇ ਕਾਰਡ ਵੇਖ ਕੇ Approve ਦਬਾਓ।", failed: "ਇਹ ਨਹੀਂ ਹੋ ਸਕਿਆ।" },
};
const YES = ["yes", "yeah", "yep", "yup", "ok", "okay", "sure", "confirm", "confirmed", "approve", "approved", "go ahead", "do it", "please do", "save it", "haan", "han", "haa", "ha", "ji", "ji haan", "theek hai", "thik hai", "kar do", "kar dijiye", "हाँ", "हां", "जी", "जी हाँ", "जी हां", "ठीक है", "कर दो", "कर दीजिए", "ਹਾਂ", "ਹਾਂਜੀ", "ਠੀਕ ਹੈ", "ਕਰ ਦਿਓ"];
const NO = ["no", "nope", "nah", "cancel", "cancel it", "stop", "don't", "do not", "leave it", "never mind", "nahi", "nahin", "nahi karna", "mat karo", "rehne do", "नहीं", "नही", "मत करो", "रहने दो", "ਨਹੀਂ", "ਨਾ", "ਰਹਿਣ ਦਿਓ"];
/** "yes" / "no" only when that is (nearly) all they said, so "no, call him tomorrow instead" still goes to the assistant. */
export function yesNo(text: string): "yes" | "no" | null {
  const t = text.toLowerCase().replace(/[.,!?।]/g, " ").replace(/\s+/g, " ").trim();
  if (!t || t.split(" ").length > 4) return null;
  const hit = (list: string[]) => list.some((w) => t === w || t.startsWith(w + " ") || t.endsWith(" " + w));
  return hit(NO) ? "no" : hit(YES) ? "yes" : null;
}

type SR = { lang: string; continuous: boolean; interimResults: boolean; start: () => void; stop: () => void; abort: () => void; onresult: ((e: { resultIndex: number; results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }> }) => void) | null; onend: (() => void) | null; onerror: ((e: { error: string }) => void) | null };
const recognizer = () => { if (typeof window === "undefined") return null; const W = window as unknown as { SpeechRecognition?: new () => SR; webkitSpeechRecognition?: new () => SR }; return W.SpeechRecognition ?? W.webkitSpeechRecognition ?? null; };
/** Which voice should read this text: Devanagari and Gurmukhi need a Hindi or Punjabi voice, English letters (English or Hinglish) an Indian English one. */
const scriptLang = (text: string, fallback: VoiceLang): string => /[\u0A00-\u0A7F]/.test(text) ? "pa-IN" : /[\u0900-\u097F]/.test(text) ? "hi-IN" : /[a-z]{3}/i.test(text) ? "en-IN" : HEAR[fallback];
// Browsers don't say which voices are female, so go by the names they ship with (Chrome, Edge, Safari, Android, iOS).
const FEMALE = /female|woman|heera|kalpana|swara|neerja|lekha|veena|aditi|raveena|isha|sangeeta|priya|ananya|kajal|zira|samantha|karen|moira|tessa|fiona|victoria|susan|hazel|libby|sonia|aria|jenny|ava|allison|google (us english|हिन्दी|हिंदी)|vaani|gurleen/i;
const MALE = /\bmale\b|ravi|hemant|prabhat|madhur|rishi|david|mark|daniel|alex|fred|george|guy|ryan|thomas|arthur|google uk english male/i;
/** A female voice for the language: same language and female first, then any not-male voice of that language, then a female Indian English voice. */
export function pickVoice(voices: SpeechSynthesisVoice[], lang: string): SpeechSynthesisVoice | undefined {
  const same = voices.filter((v) => v.lang.replace("_", "-") === lang); const near = voices.filter((v) => v.lang.slice(0, 2) === lang.slice(0, 2));
  const female = (l: SpeechSynthesisVoice[]) => l.find((v) => FEMALE.test(v.name) && !/\bmale\b/i.test(v.name));
  const notMale = (l: SpeechSynthesisVoice[]) => l.find((v) => !MALE.test(v.name));
  return female(same) ?? female(near) ?? notMale(same) ?? notMale(near) ?? female(voices.filter((v) => v.lang.startsWith("en-IN"))) ?? same[0] ?? near[0];
}
/** The words they said are the assistant's own words heard back through the speaker (not them talking over it). */
const words = (t: string) => t.toLowerCase().replace(/[^\p{L}\p{N}\s]/gu, " ").split(/\s+/).filter(Boolean);
export function isEcho(heard: string, spoken: string): boolean {
  const h = words(heard); if (!h.length) return true; const said = new Set(words(spoken));
  return h.filter((w) => said.has(w)).length / h.length >= 0.6;
}
const store = { get: (k: string) => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k: string, v: string) => { try { localStorage.setItem(k, v); } catch { /* private window */ } } };

const OPEN_EVENT = "crm-voice-assistant"; let wanted = false;
/** Opens the voice view from anywhere (the AI Assistant page uses it). A request made before the view is ready is kept for it. */
export const openVoiceAssistant = () => { if (typeof window === "undefined") return; wanted = true; window.dispatchEvent(new Event(OPEN_EVENT)); };
export const onOpenVoiceAssistant = (fn: () => void) => { const f = () => { wanted = false; fn(); }; window.addEventListener(OPEN_EVENT, f); if (wanted) f(); return () => window.removeEventListener(OPEN_EVENT, f); };

export type VoicePhase = "idle" | "listening" | "thinking" | "speaking";
type Chat = { busy: boolean; send: (m: string, page?: PageCtx, opts?: { voice?: boolean; lang?: string }) => Promise<ChatReply | false>; reset: () => void };
/** What is on the screen right now: the last thing they said and everything the answer brought with it. */
export type VoiceResult = { said: string; answer: string; views: AiView[]; charts: AiChart[]; proposals: AiProposal[] };

/** One spoken conversation. While `live` it keeps going hands-free: listen, answer aloud, listen again.
    While it talks the microphone stays open, so the moment the person starts speaking it stops and listens (barge-in). */
export function useVoice(chat: Chat, page: () => PageCtx, live: boolean) {
  const ui = useLanguage().lang; const qc = useQueryClient();
  const [phase, setPhase] = React.useState<VoicePhase>("idle"); const [interim, setInterim] = React.useState(""); const [error, setError] = React.useState<string | null>(null);
  const [muted, setMutedState] = React.useState(false); const [micOff, setMicOffState] = React.useState(false); const [lang, setLangState] = React.useState<VoiceLang>(FROM_UI[ui] ?? "en-IN");
  const [supported, setSupported] = React.useState(true); const [waiting, setWaiting] = React.useState<"voice" | "tap" | null>(null);
  const [result, setResult] = React.useState<VoiceResult | null>(null);
  const rec = React.useRef<SR | null>(null); const active = React.useRef(false); const pending = React.useRef<AiProposal[]>([]); const again = React.useRef<number | undefined>(undefined);
  /** What it is saying right now (to tell their voice from its own echo), and the way to end that speech early. */
  const talk = React.useRef<{ text: string; end: (() => void) | null }>({ text: "", end: null });
  const st = React.useRef({ lang, muted, micOff, chat, page }); st.current = { lang, muted, micOff, chat, page };

  React.useEffect(() => { setSupported(!!recognizer()); const l = store.get("crm-voice-lang") as VoiceLang | null; setLangState(l && SAY[l] ? l : FROM_UI[ui] ?? "en-IN"); setMutedState(store.get("crm-voice-muted") === "1"); }, [ui]);
  // Voices load late in Chrome; asking once makes them ready by the first answer.
  React.useEffect(() => { try { window.speechSynthesis?.getVoices(); } catch { /* none */ } }, []);

  const openPending = () => pending.current.filter((p) => proposalControls.get(p.id)?.isOpen());
  const refreshWaiting = () => { const open = openPending(); setWaiting(open.length ? (open.some((p) => p.voice_confirm) ? "voice" : "tap") : null); };

  /** Ends the current speech now. `listenNext`: carry on listening (unless the mic is off). */
  const hush = React.useCallback((listenNext = true) => {
    const end = talk.current.end; talk.current = { text: "", end: null };
    try { window.speechSynthesis?.cancel(); } catch { /* none */ }
    if (end && listenNext) end();
  }, []);

  /** Opens the microphone. `whileTalking`: it is still speaking, so only real speech from the person (not its own echo) cuts it off. */
  const listen = React.useCallback((whileTalking = false) => {
    const C = recognizer(); if (!C) { setSupported(false); return; }
    if (st.current.micOff) { rec.current?.abort(); rec.current = null; if (!whileTalking) setPhase("idle"); return; }
    window.clearTimeout(again.current); const old = rec.current; rec.current = null; old?.abort();
    if (!whileTalking) hush(false);
    const r = new C(); r.lang = HEAR[st.current.lang]; r.continuous = false; r.interimResults = true;
    let final = ""; let fatal = false; let barging = whileTalking;
    r.onresult = (e) => {
      let now = ""; let fin = "";
      for (let i = e.resultIndex; i < e.results.length; i++) { const t = e.results[i][0].transcript; if (e.results[i].isFinal) fin += t + " "; else now += t; }
      if (barging) {
        if (isEcho(fin + now, talk.current.text)) return; // its own voice coming back through the speaker
        barging = false; hush(false); setPhase("listening"); // they started talking: stop and listen
      }
      final += fin; setInterim((final + now).trim());
    };
    r.onerror = (e) => {
      if (e.error === "aborted" || e.error === "no-speech") return;
      fatal = true; active.current = false;
      setError(e.error === "not-allowed" || e.error === "service-not-allowed" ? "Allow the microphone for this site to talk to the assistant, or type instead." : e.error === "network" ? "Voice needs an internet connection. Try again, or type instead." : "I couldn't hear that. Tap the sphere and try again.");
    };
    r.onend = () => {
      if (rec.current !== r) return; rec.current = null; const said = final.trim(); setInterim("");
      if (said && active.current) { void handle(said); return; }
      if (barging && talk.current.end) { if (active.current && !fatal) listen(true); return; } // still talking and they haven't spoken: keep the ear open
      setPhase("idle");
      // Nobody spoke: keep waiting for them for as long as the view is open, without any button.
      if (active.current && !fatal && !document.hidden && !st.current.micOff) again.current = window.setTimeout(() => { if (active.current) listen(); }, 350); else if (fatal) active.current = false;
    };
    rec.current = r; setError(null); setInterim(""); refreshWaiting();
    try { r.start(); if (!whileTalking) setPhase("listening"); } catch { if (!whileTalking) { active.current = false; setPhase("idle"); } }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hush]);

  const speak = React.useCallback((text: string) => {
    const synth = typeof window !== "undefined" ? window.speechSynthesis : undefined;
    const next = () => { if (active.current) listen(); else setPhase("idle"); };
    if (!synth || st.current.muted || !text.trim()) { next(); return; }
    const want = scriptLang(text, st.current.lang); const voice = pickVoice(synth.getVoices(), want);
    // Chrome stops reading a long passage part-way, so read it a sentence or two at a time.
    const parts = (text.match(/[^.!?।]+[.!?।]*/g) ?? [text]).reduce<string[]>((a, s) => { const last = a[a.length - 1]; if (last !== undefined && (last + s).length < 180) a[a.length - 1] = last + s; else a.push(s); return a; }, []).map((s) => s.trim()).filter(Boolean);
    synth.cancel(); setPhase("speaking"); let left = parts.length; let ended = false;
    const finish = () => { if (ended) return; ended = true; talk.current = { text: "", end: null }; if (rec.current) setPhase("listening"); else next(); }; // if the ear is already open, just keep listening
    talk.current = { text, end: finish };
    for (const part of parts) { const u = new SpeechSynthesisUtterance(part); u.lang = voice?.lang ?? want; if (voice) u.voice = voice; u.rate = 1.02; u.pitch = 1.08; u.onend = () => { if (--left <= 0) finish(); }; u.onerror = () => finish(); synth.speak(u); }
    if (active.current) listen(true);
  }, [listen]);

  /** Saves the entries the server said need no question, as the signed-in person, and settles their cards as done. */
  const saveNow = async (list: AiProposal[]) => {
    let failed: string | null = null;
    for (const p of list) {
      try {
        const results = await runProposal(p); const filled = p.open_result ? fillText(p.open_result, results) : null; const url = filled && !filled.includes("undefined") ? filled : null;
        p.auto_results = results; void reportOutcome(p, "approved", undefined, url);
      } catch (e) { failed = (e as Error).message; p.auto = false; void reportOutcome(p, "failed", failed); } // it stays on screen as a normal card they can fix and approve
    }
    if (list.length) void qc.invalidateQueries();
    return failed;
  };

  const handle = async (said: string) => {
    const words = SAY[st.current.lang]; const answer = yesNo(said); const open = openPending();
    if (answer && open.length) {
      if (answer === "no") { open.forEach((p) => proposalControls.get(p.id)?.cancel()); pending.current = []; setWaiting(null); speak(words.cancelled); return; }
      const byVoice = open.filter((p) => p.voice_confirm);
      if (!byVoice.length) { setWaiting("tap"); speak(words.tap); return; }
      setPhase("thinking"); let failed: string | null = null;
      for (const p of byVoice) { const r = await proposalControls.get(p.id)?.approve(); if (r !== true && r !== undefined) failed = r; }
      pending.current = open.filter((p) => !p.voice_confirm); refreshWaiting();
      speak(failed ? `${words.failed} ${failed}` : pending.current.length ? `${words.done} ${words.tap}` : words.done); return;
    }
    pending.current = []; setWaiting(null); setPhase("thinking");
    const r = await st.current.chat.send(said, st.current.page(), { voice: true, lang: st.current.lang });
    if (!r) { setPhase("idle"); setError("I couldn't get an answer just now. Say it again, or type instead."); if (active.current) again.current = window.setTimeout(() => { if (active.current) listen(); }, 1500); return; }
    const proposals = r.proposals ?? [];
    const failed = await saveNow(proposals.filter((p) => p.auto));
    pending.current = proposals.filter((p) => p.kind !== "navigate" && !p.auto);
    setResult({ said, answer: failed ? `${words.failed} ${failed}` : r.speech ?? plain(r.answer), views: r.views ?? [], charts: r.charts ?? [], proposals });
    setWaiting(pending.current.length ? (pending.current.some((p) => p.voice_confirm) ? "voice" : "tap") : null);
    speak(failed ? `${words.failed} ${failed}` : r.speech ?? r.answer);
  };

  const stop = React.useCallback(() => { active.current = false; window.clearTimeout(again.current); const r = rec.current; rec.current = null; r?.abort(); hush(false); setInterim(""); setPhase("idle"); }, [hush]);
  /** Starts listening. Phones only let a page talk after a tap, so the tap that opened the view claims that right here. */
  const start = React.useCallback(() => {
    try { if (!st.current.muted) window.speechSynthesis?.speak(new SpeechSynthesisUtterance("")); } catch { /* no speech on this device */ }
    active.current = true; listen();
  }, [listen]);
  /** The sphere: tap to cut in while it talks, or to wake it after an error. */
  const tap = () => { if (phase === "thinking") return; if (st.current.micOff) setMicOff(false); else start(); };
  /** The stop button: it stops talking at once and listens (if the mic is on). */
  const stopTalking = () => { if (phase !== "speaking") return; const r = rec.current; rec.current = null; r?.abort(); hush(true); };
  /** The mic button: off means it doesn't listen at all (it still answers aloud); on again starts listening. */
  const setMicOff = (off: boolean) => {
    setMicOffState(off); st.current.micOff = off;
    if (off) { window.clearTimeout(again.current); const r = rec.current; rec.current = null; r?.abort(); setInterim(""); if (phase === "listening") setPhase("idle"); }
    else if (phase !== "thinking" && phase !== "speaking") { active.current = true; listen(); }
    else if (phase === "speaking") listen(true);
  };
  /** Answers aloud on or off. Off also stops what it is saying now. */
  const setMuted = (m: boolean) => { setMutedState(m); store.set("crm-voice-muted", m ? "1" : "0"); if (m && phase === "speaking") stopTalking(); };
  const setLang = (l: VoiceLang) => { setLangState(l); store.set("crm-voice-lang", l); st.current.lang = l; if (active.current && phase === "listening") listen(); };
  /** A fresh session: nothing on screen, a new conversation (the old one stays in History), mic on. */
  const clear = () => { pending.current = []; setWaiting(null); setResult(null); setError(null); setMicOffState(false); st.current.micOff = false; st.current.chat.reset(); };
  React.useEffect(() => { if (live) start(); else stop(); }, [live, start, stop]);
  React.useEffect(() => stop, [stop]);
  return { phase, interim, error, supported, muted, setMuted, micOff, setMicOff, stopTalking, lang, setLang, tap, stop, clear, waiting, result };
}
export type Voice = ReturnType<typeof useVoice>;

/** Voice or Text. It opens in the person's own default (Settings → AI assistant) and falls back to Text where the browser can't listen. */
export function useAssistantMode() {
  const s = useAiStatus().data; const [picked, setPicked] = React.useState<AssistantMode | null>(null); const [canListen, setCanListen] = React.useState(true);
  React.useEffect(() => setCanListen(!!recognizer()), []);
  const mode: AssistantMode = !canListen ? "text" : picked ?? s?.assistant_mode ?? "voice";
  return { mode, setMode: setPicked, canListen, ready: !!s };
}

export function ModeSwitch({ mode, onChange, className }: { mode: AssistantMode; onChange: (m: AssistantMode) => void; className?: string }) {
  return <Segmented size="sm" className={className} value={mode} onChange={onChange} options={[{ value: "voice", label: "Voice", icon: <Mic /> }, { value: "text", label: "Text", icon: <Keyboard /> }]} />;
}

/* ---------- the sphere ---------- */

const N = 720;
const POINTS = Array.from({ length: N }, (_, i) => { const y = 1 - (i / (N - 1)) * 2; const r = Math.sqrt(1 - y * y); const a = i * Math.PI * (3 - Math.sqrt(5)); return [Math.cos(a) * r, y, Math.sin(a) * r] as const; });
/** How lively the dots are in each state: [wave height, flow speed, spin speed, overall size]. */
const MOOD: Record<VoicePhase, [number, number, number, number]> = { idle: [0.03, 0.5, 0.16, 0.94], listening: [0.06, 1.3, 0.3, 1], thinking: [0.03, 1.1, 1.25, 0.9], speaking: [0.075, 2.4, 0.42, 0.98] };

/** A ball of dots whose surface flows like slow water. It swells while it listens, spins while it thinks and ripples while it talks. */
export function DotSphere({ phase, className }: { phase: VoicePhase; className?: string }) {
  const ref = React.useRef<HTMLCanvasElement>(null); const mood = React.useRef(phase); mood.current = phase;
  React.useEffect(() => {
    const cv = ref.current; const ctx = cv?.getContext("2d"); if (!cv || !ctx) return;
    const root = document.documentElement; let raf = 0; let last = performance.now(); let flow = 0; let spin = 0; const cur = [...MOOD.idle];
    const paint = (now: number) => {
      const dt = Math.min(0.05, (now - last) / 1000); last = now;
      const still = root.getAttribute("data-motion") === "reduced"; // "Less motion" keeps the ball, without the movement
      const want = MOOD[mood.current]; for (let i = 0; i < 4; i++) cur[i] += (want[i] - cur[i]) * Math.min(1, dt * 4);
      if (!still) { flow += dt * cur[1]; spin += dt * cur[2]; }
      const dpr = Math.min(2, window.devicePixelRatio || 1); const size = cv.clientWidth; if (!size) { raf = requestAnimationFrame(paint); return; }
      if (cv.width !== Math.round(size * dpr)) { cv.width = cv.height = Math.round(size * dpr); }
      const css = getComputedStyle(cv); ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, size, size); ctx.fillStyle = css.color;
      const R = size * 0.36 * cur[3]; const c = size / 2; const cs = Math.cos(spin); const sn = Math.sin(spin); const tilt = 0.38; const ct = Math.cos(tilt); const stl = Math.sin(tilt);
      for (const [x0, y0, z0] of POINTS) {
        // three slow waves crossing the surface push each dot in and out
        const w = Math.sin(x0 * 3.1 + flow) * Math.cos(y0 * 2.7 - flow * 0.8) + Math.sin(z0 * 3.7 + flow * 1.3) * 0.6 + Math.sin((x0 + y0 + z0) * 2.2 - flow * 0.6) * 0.4;
        const k = 1 + w * cur[0];
        const x1 = (x0 * cs + z0 * sn) * k; const z1 = (z0 * cs - x0 * sn) * k; const y1 = y0 * k;
        const y2 = y1 * ct - z1 * stl; const z2 = z1 * ct + y1 * stl;
        const depth = (z2 + 1.3) / 2.6; const p = 0.9 + depth * 0.2; // nearer dots are bigger and brighter
        ctx.globalAlpha = Math.max(0.08, Math.min(1, 0.12 + depth * depth * 0.95));
        ctx.beginPath(); ctx.arc(c + x1 * R * p, c + y2 * R * p, Math.max(0.6, size / 300) * (0.55 + depth * 1.25), 0, 6.2832); ctx.fill();
      }
      raf = requestAnimationFrame(paint);
    };
    raf = requestAnimationFrame(paint);
    return () => cancelAnimationFrame(raf);
  }, []);
  return <canvas ref={ref} aria-hidden className={cn("aspect-square text-primary", className)} />;
}

/* ---------- what an answer shows ---------- */

/** Everything the last answer brought: the entry it made, one record, numbers, charts and lists, in that order. */
function Results({ r, onGo }: { r: VoiceResult; onGo: () => void }) {
  const cards = r.proposals; const order = { detail: 0, stats: 1, table: 2 } as const;
  const views = [...r.views].sort((a, b) => order[a.type] - order[b.type]);
  if (!cards.length && !views.length && !r.charts.length) return null;
  return (
    <div className="space-y-3">
      {cards.length > 0 && <div onClickCapture={(e) => { if ((e.target as HTMLElement).closest("a")) onGo(); }}><ProposalList items={cards} /></div>}
      {views.filter((v) => v.type !== "table").map((v, i) => v.type === "detail" ? <DetailView key={i} v={v} onGo={onGo} /> : v.type === "stats" ? <StatsView key={i} v={v} /> : null)}
      {r.charts.map((c, i) => <ChartView key={i} c={c} />)}
      {views.map((v, i) => v.type === "table" ? <TableView key={i} v={v} onGo={onGo} /> : null)}
    </div>
  );
}

/** The whole voice view: the sphere in the middle of a blurred screen and, once there is an answer, the answer under it. */
/** The two buttons under the sphere: the microphone on or off, and stop talking. */
function Controls({ voice }: { voice: Voice }) {
  const talking = voice.phase === "speaking";
  const btn = "flex size-12 items-center justify-center rounded-full border shadow-sm transition-colors focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-[var(--ring)] disabled:pointer-events-none disabled:opacity-40 [&_svg]:size-5";
  return (
    <div className="mt-4 flex items-center justify-center gap-5">
      <div className="flex flex-col items-center gap-1">
        <button type="button" onClick={() => voice.setMicOff(!voice.micOff)} aria-pressed={voice.micOff} aria-label={voice.micOff ? "Turn the microphone on" : "Mute the microphone"} title={voice.micOff ? "The microphone is off. Tap to talk again." : "Mute the microphone"}
          className={cn(btn, voice.micOff ? "border-danger/40 bg-danger text-white hover:bg-danger/90" : "glass border-border text-fg hover:bg-surface-hover")}>{voice.micOff ? <MicOff /> : <Mic />}</button>
        <span className="text-[0.6875rem] text-fg-muted">{voice.micOff ? "Mic off" : "Mute mic"}</span>
      </div>
      <div className="flex flex-col items-center gap-1">
        <button type="button" onClick={voice.stopTalking} disabled={!talking} aria-label="Stop talking" title="Stop talking (or just start speaking)"
          className={cn(btn, "glass border-border text-fg hover:bg-surface-hover")}><Square className="fill-current !size-4" /></button>
        <span className="text-[0.6875rem] text-fg-muted">Stop talking</span>
      </div>
    </div>
  );
}

export function VoiceOverlay({ open, voice, onClose, onText }: { open: boolean; voice: Voice; onClose: () => void; onText: () => void }) {
  const { phase, result, waiting } = voice; const has = !!result;
  React.useEffect(() => { if (!open) return; const f = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); }; window.addEventListener("keydown", f); const o = document.body.style.overflow; document.body.style.overflow = "hidden"; return () => { window.removeEventListener("keydown", f); document.body.style.overflow = o; }; }, [open, onClose]);
  const line = voice.interim; // what it is hearing, as they say it
  return (
    <AnimatePresence>
      {open && (
        <motion.div role="dialog" aria-modal="true" aria-label="Voice assistant" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.2 }}
          className="voice-veil fixed inset-0 z-[70] flex flex-col overflow-y-auto overscroll-contain">
          <div className="pointer-events-none sticky top-0 z-10 flex items-center justify-between gap-2 p-3 sm:p-4">
            <div className="pointer-events-auto flex items-center gap-1 opacity-60 transition-opacity focus-within:opacity-100 hover:opacity-100">
              <NativeSelect aria-label="Language you speak" value={voice.lang} onChange={(e) => voice.setLang(e.target.value as VoiceLang)} className="h-8 w-[6.75rem] text-xs">{LANGS.map((l) => <option key={l.value} value={l.value}>{l.label}</option>)}</NativeSelect>
              <Button type="button" size="icon-sm" variant="ghost" aria-pressed={voice.muted} aria-label={voice.muted ? "Read answers aloud" : "Answers on screen only"} title={voice.muted ? "Answers are on screen only. Tap to hear them too." : "Answers are read aloud. Tap for screen only."} onClick={() => voice.setMuted(!voice.muted)}>{voice.muted ? <VolumeX /> : <Volume2 />}</Button>
            </div>
            <div className="pointer-events-auto flex items-center gap-1 opacity-60 transition-opacity focus-within:opacity-100 hover:opacity-100">
              <Button type="button" size="icon-sm" variant="ghost" aria-label="Type instead" title="Type instead" onClick={onText}><Keyboard /></Button>
              <Button type="button" size="icon-sm" variant="ghost" aria-label="Close voice assistant" title="Close (Esc)" onClick={onClose}><X /></Button>
            </div>
          </div>
          <div className={cn("mx-auto flex w-full max-w-4xl flex-1 flex-col items-center px-4 pb-10", !has && "justify-center")}>
            <motion.button layout type="button" onClick={voice.tap} disabled={phase === "thinking"} transition={{ type: "spring", stiffness: 210, damping: 26 }}
              aria-label={voice.micOff ? "Turn the microphone on" : phase === "speaking" ? "Interrupt and talk" : phase === "listening" ? "Listening" : phase === "thinking" ? "Thinking" : "Talk to the assistant"}
              className={cn("shrink-0 rounded-full outline-none focus-visible:ring-4 focus-visible:ring-[var(--ring)]", has ? "w-[8.5rem] sm:w-40" : "w-[min(74vw,58vh,27rem)]")}>
              <DotSphere phase={phase} className="w-full" />
            </motion.button>
            <div aria-live="polite" className={cn("w-full text-center", has ? "mt-1" : "mt-2 min-h-14")}>
              {voice.supported ? <>
                {line && <p className="mx-auto max-w-2xl text-lg font-medium leading-snug text-fg sm:text-xl">{line}</p>}
                {!voice.interim && result && <><p className="mx-auto max-w-2xl text-xs text-fg-subtle">“{result.said}”</p><p className="mx-auto mt-1.5 max-w-2xl whitespace-pre-wrap text-base leading-relaxed text-fg sm:text-lg">{result.answer}</p></>}
                {voice.micOff && !line && <p className="mt-2 text-sm text-fg-muted">The microphone is off. Turn it on to talk.</p>}
                {voice.error ? <p role="alert" className="mx-auto mt-2 max-w-md text-sm text-danger">{voice.error}</p>
                  : waiting === "voice" ? <p className="mt-2 text-sm text-fg-muted">Say <b className="font-semibold text-fg">yes</b> to go ahead or <b className="font-semibold text-fg">no</b> to cancel.</p>
                  : waiting === "tap" ? <p className="mt-2 text-sm text-warning">This change needs a tap: check the card and press Approve.</p> : null}
              </> : <div className="mx-auto max-w-sm space-y-3"><p className="text-sm text-fg-muted">This browser can&apos;t listen. Voice works in Chrome, Edge and Safari.</p><Button variant="secondary" onClick={onText}><Keyboard /> Type instead</Button></div>}
            </div>
            {voice.supported && <Controls voice={voice} />}
            {result && <motion.div key={result.said + result.answer} initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.25 }} className="mt-5 w-full"><Results r={result} onGo={onClose} /></motion.div>}
          </div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
/** The answer as words on the screen: the lists and links are shown properly underneath, so the markdown marks go. */
function plain(s: string) { return s.replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1").replace(/^\s*[-*•]\s.*$/gm, "").replace(/^\s*\d+[.)]\s.*$/gm, "").replace(/[*_`#|]+/g, "").replace(/\n{2,}/g, "\n").trim(); }
