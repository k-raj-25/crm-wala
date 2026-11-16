"use client";
import { useQueryClient } from "@tanstack/react-query";
import { AnimatePresence, MotionConfig, motion } from "framer-motion";
import { Keyboard, Mic, MicOff, Settings2, Square, Volume2, VolumeX, X } from "lucide-react";
import * as React from "react";
import { Button, Popover, PopoverContent, PopoverTrigger, Segmented, cn } from "@crm/ui";
import { type AiChart, type AiProposal, type AiView, type AssistantMode, proposalControls, reportOutcome, runProposal, fillText, useAiStatus } from "@/lib/ai";
import { api } from "@/lib/api";
import { ChartView, type ChatReply, type PageCtx } from "./chat";
import { createNaturalPlayer } from "./natural-voice";
import Orb from "./orb";
import { VoiceLiquid } from "./voice-liquid";
import { ProposalList } from "./proposal-card";
import { DetailView, StatsView, TableView } from "./result-views";

/* The voice assistant. It is its own view, not a chat: a sphere of dots in the middle of the screen that listens as soon as
   it opens, answers aloud, and puts what was asked for (a table, one record, numbers, a chart, the entry it just made)
   right there, so nobody has to go into the CRM pages.

   The browser listens (speech recognition) and speaks (speech synthesis), so there is no extra paid service. The words go
   to the same /ai/chat as typing, with the same tools and permissions. New entries and small edits are saved straight
   away (the server marks them `auto`); important changes wait for a spoken yes (`voice_confirm`) or a tap on the card. */

/** Hinglish ("hi-Latn") is heard as Hindi: the Hindi recogniser follows mixed Hindi-English speech far better than the English one,
    which turns "kal Priya ko call karna" into nonsense. The answer is shown in English letters and read from a Devanagari copy by
    a Hindi voice, because an English voice reads "aaj aapke" like broken English. */
export type VoiceLang = "en-IN" | "hi-IN" | "hi-Latn";
/** Mona works out the language herself: the answer says which of the three it came in, and her ready-made lines follow it. */
const FROM_REPLY: Record<string, VoiceLang> = { en: "en-IN", hi: "hi-IN", hinglish: "hi-Latn" };
/** A browser listens in one language at a time, so Mona starts with English and switches the listener to Hindi (which also follows Hinglish) when she hears nothing,
    or when the person's last answer was in Hindi or Hinglish, and back again. Whichever one picks up their words stays. */
const OTHER_EAR: Record<string, string> = { "en-IN": "hi-IN", "hi-IN": "en-IN" };
/** The language a browser voice reads each of them in (only used when the natural voice is not available). */
const HEAR: Record<VoiceLang, string> = { "en-IN": "en-IN", "hi-IN": "hi-IN", "hi-Latn": "hi-IN" };
type Lines = { done: string; cancelled: string; tap: string; failed: string };
const SAY: Record<VoiceLang, Lines> = {
  "en-IN": { done: "Done.", cancelled: "Okay, cancelled.", tap: "This one needs a tap. Please check the card on the screen and press Approve.", failed: "That didn't work." },
  "hi-IN": { done: "हो गया।", cancelled: "ठीक है, रद्द कर दिया।", tap: "इसके लिए स्क्रीन पर कार्ड देखकर Approve दबाइए।", failed: "यह नहीं हो पाया।" },
  "hi-Latn": { done: "Ho gaya.", cancelled: "Theek hai, cancel kar diya.", tap: "Iske liye screen par card dekhkar Approve dabaiye.", failed: "Yeh nahin ho paaya." },
};
/** What Hinglish says aloud for the same lines (shown in English letters, spoken by the Hindi voice). */
const SPOKEN: Partial<Record<VoiceLang, Lines>> = { "hi-Latn": { done: "हो गया।", cancelled: "ठीक है, कैंसल कर दिया।", tap: "इसके लिए स्क्रीन पर कार्ड देखकर अप्रूव दबाइए।", failed: "यह नहीं हो पाया।" } };
/** A short "let me look" while the answer is on its way, so a slow answer never feels like silence. */
const HOLD: Record<VoiceLang, string[]> = {
  "en-IN": ["Hmm, let me check.", "Just a moment.", "Bear with me.", "Looking into it.", "Let me pull that up.", "One moment, checking now.", "Hold on, I'm on it.", "Let me see.", "Almost there.", "Still looking, won't be long."],
  "hi-IN": ["एक सेकंड।", "देखती हूँ।", "ठीक है, देखती हूँ।", "बस एक मिनट।", "ज़रा रुकिए, देख रही हूँ।", "अभी बताती हूँ।", "थोड़ा समय दीजिए।"],
  "hi-Latn": ["एक सेकंड।", "चेक करती हूँ।", "ठीक है, देखती हूँ।", "बस एक मिनट।", "ज़रा रुकिए, देख रही हूँ।", "अभी बताती हूँ।", "थोड़ा समय दीजिए।"],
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
/** Voices that sound like a person rather than a reader: Edge "Online (Natural)", Safari "Enhanced"/"Premium", Google's network voices. */
const NATURAL = /natural|neural|online|enhanced|premium|wavenet|studio/i;
/** The best voice for the language: the same language, female, natural-sounding and served online first. The old offline desktop
    voices (Windows "Desktop", eSpeak) are the robotic ones, so they come last. Falls back to a female Indian English voice. */
export function pickVoice(voices: SpeechSynthesisVoice[], lang: string): SpeechSynthesisVoice | undefined {
  const score = (v: SpeechSynthesisVoice) => {
    const l = v.lang.replace("_", "-");
    return (l === lang ? 8 : l.slice(0, 2) === lang.slice(0, 2) ? 4 : 0) + (FEMALE.test(v.name) && !/\bmale\b/i.test(v.name) ? 3 : MALE.test(v.name) ? -3 : 0)
      + (NATURAL.test(v.name) ? 5 : 0) + (/^google/i.test(v.name) ? 3 : 0) + (v.localService === false ? 1 : 0) - (/desktop|espeak|compact/i.test(v.name) ? 2 : 0);
  };
  const near = voices.filter((v) => v.lang.slice(0, 2) === lang.slice(0, 2));
  const pool = near.length ? near : voices.filter((v) => v.lang.startsWith("en-IN"));
  return [...pool].sort((x, y) => score(y) - score(x))[0];
}
/** The device's best voice for the language: only used when the natural voice (Marin) is not available. */
const voiceFor = (voices: SpeechSynthesisVoice[], lang: string) => pickVoice(voices, lang);

/* ---------- waiting for them to finish ---------- */

/** How long a silence must last before it answers. People stop to think, so it never answers the moment they stop. */
export const PAUSES = { quick: 1100, normal: 1900, long: 3000 } as const;
export type Pause = keyof typeof PAUSES;
/** A sentence left hanging ("call Priya and", "kal ke liye", "um") means they are still thinking. */
const HANGING = /(?:^|\s)(?:and|or|but|so|then|also|the|a|an|to|of|for|with|in|on|at|from|is|are|was|my|his|her|their|because|like|which|that|um+|uh+|hmm+|er+|aur|ya|ki|ke|ka|ko|se|mein|me|par|toh|phir|fir|matlab|jo|lekin|ab|aur|और|या|कि|के|का|की|को|से|में|पर|तो|फिर|मतलब|जो|लेकिन|अब|ਅਤੇ|ਜਾਂ|ਕਿ|ਦੇ|ਦਾ|ਦੀ|ਨੂੰ|ਤੋਂ|ਵਿੱਚ|ਤੇ)[\s,.…-]*$/i;
export function waitAfter(text: string, pause: Pause, expectingYes = false): number {
  const base = PAUSES[pause]; const t = text.trim();
  if (expectingYes && yesNo(t)) return Math.min(base, 800); // a plain yes or no to a question it asked
  if (HANGING.test(t) || /[,…-]$/.test(t)) return base + 1500;
  if (t.split(/\s+/).length <= 2) return base + 500; // a word or two is usually the start of a sentence
  return base;
}
/** Adds a new piece of what was heard. Some phones repeat the whole sentence so far in every piece; that is not said twice. */
export function joinHeard(a: string, b: string): string {
  const A = a.trim(); const B = b.trim(); const la = A.toLowerCase(); const lb = B.toLowerCase();
  if (!A) return B; if (!B) return A; if (lb.startsWith(la)) return B; if (la.endsWith(lb)) return A; return A + " " + B;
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
  const qc = useQueryClient();
  const [phase, setPhase] = React.useState<VoicePhase>("idle"); const [interim, setInterim] = React.useState(""); const [error, setError] = React.useState<string | null>(null);
  const [muted, setMutedState] = React.useState(false); const [micOff, setMicOffState] = React.useState(false); const [lang, setLangState] = React.useState<VoiceLang>("en-IN");
  const [supported, setSupported] = React.useState(true); const [waiting, setWaiting] = React.useState<"voice" | "tap" | null>(null);
  const [result, setResult] = React.useState<VoiceResult | null>(null);
  const status = useAiStatus().data; const natural = !!status?.natural_voice;
  const player = React.useRef<ReturnType<typeof createNaturalPlayer> | null>(null);
  const naturalPlayer = () => (player.current ??= createNaturalPlayer());
  const [pause, setPauseState] = React.useState<Pause>("normal"); const [voices, setVoices] = React.useState<SpeechSynthesisVoice[]>([]);
  /** The wait after they stop talking, and the way to answer at once (a tap on the sphere). */
  const quiet = React.useRef<number | undefined>(undefined); const flush = React.useRef<(() => void) | null>(null); const hold = React.useRef<string>("");
  const showNow = React.useRef<(() => void) | null>(null); const ear = React.useRef("en-IN"); const quietRounds = React.useRef(0); const netTries = React.useRef(0); const rec = React.useRef<SR | null>(null); const active = React.useRef(false); const pending = React.useRef<AiProposal[]>([]); const again = React.useRef<number | undefined>(undefined);
  /** What it is saying right now (to tell their voice from its own echo), and the way to end that speech early. */
  const talk = React.useRef<{ text: string; end: (() => void) | null }>({ text: "", end: null });
  const st = React.useRef({ lang, muted, micOff, chat, page, pause, natural }); st.current = { lang, muted, micOff, chat, page, pause, natural };

  React.useEffect(() => {
    setSupported(!!recognizer()); setMutedState(store.get("crm-voice-muted") === "1");
    const pz = store.get("crm-voice-pause") as Pause | null; if (pz && PAUSES[pz]) setPauseState(pz);
  }, []);
  // Voices load late in Chrome; asking once makes them ready by the first answer, and the list in the voice settings fills in when they arrive.
  React.useEffect(() => {
    const synth = typeof window !== "undefined" ? window.speechSynthesis : undefined; if (!synth) return;
    const load = () => { try { setVoices(synth.getVoices()); } catch { /* none */ } }; load();
    synth.addEventListener?.("voiceschanged", load); return () => synth.removeEventListener?.("voiceschanged", load);
  }, []);

  const openPending = () => pending.current.filter((p) => proposalControls.get(p.id)?.isOpen());
  const refreshWaiting = () => { const open = openPending(); setWaiting(open.length ? (open.some((p) => p.voice_confirm) ? "voice" : "tap") : null); };

  /** Ends the current speech now. `listenNext`: carry on listening (unless the mic is off). */
  const hush = React.useCallback((listenNext = true) => {
    showNow.current?.(); // an answer still waiting for its voice goes on screen now
    const end = talk.current.end; talk.current = { text: "", end: null };
    try { window.speechSynthesis?.cancel(); } catch { /* none */ }
    player.current?.cancel();
    if (end && listenNext) end();
  }, []);

  /** Opens the microphone. `whileTalking`: it is still speaking, so only real speech from the person (not its own echo) cuts it off.
      It keeps listening through short pauses and only answers once they have been quiet for a while (`waitAfter`), so people can
      stop to think mid-sentence. `carry`: what they had already said when the browser stopped listening on its own. */
  /* Mona's own ears. A browser's listener only understands the one language it is set to, so with the workspace's OpenAI key the
     microphone is also recorded while they talk and written down by OpenAI, which works out English, Hindi or Hinglish by itself.
     The browser's listener still shows the words live and knows when they stop; a loudness check covers a language it missed. */
  const take = React.useRef<{ rec: MediaRecorder; chunks: Blob[]; loud: number; stopVad: () => void } | null>(null);
  const micStream = React.useRef<MediaStream | null>(null); const onVoice = React.useRef<(() => void) | null>(null);
  const startTake = React.useCallback(async () => {
    if (take.current || !st.current.natural || typeof MediaRecorder === "undefined" || !navigator.mediaDevices?.getUserMedia) return;
    try {
      const s = micStream.current?.active ? micStream.current : (micStream.current = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } }));
      if (take.current || !active.current) return;
      const r = new MediaRecorder(s); const t = { rec: r, chunks: [] as Blob[], loud: 0, stopVad: () => {} };
      r.ondataavailable = (e) => { if (e.data.size) t.chunks.push(e.data); };
      r.start(250);
      const ctx = new AudioContext(); const an = ctx.createAnalyser(); an.fftSize = 1024; ctx.createMediaStreamSource(s).connect(an);
      const buf = new Float32Array(an.fftSize); let run = 0;
      const iv = window.setInterval(() => {
        an.getFloatTimeDomainData(buf); let sum = 0; for (let i = 0; i < buf.length; i++) sum += buf[i] * buf[i];
        if (Math.sqrt(sum / buf.length) > 0.02) { t.loud++; if (++run >= 2) onVoice.current?.(); } else run = 0; // two loud moments in a row: someone is talking
      }, 100);
      t.stopVad = () => { window.clearInterval(iv); void ctx.close().catch(() => undefined); };
      take.current = t;
    } catch { /* no recording here: the browser's listener alone is used */ }
  }, []);
  /** Ends the recording. `keep`: hand back what was said (only when there was real talking in it). */
  const endTake = React.useCallback((keep = false) => new Promise<Blob | null>((resolve) => {
    const t = take.current; take.current = null; if (!t) { resolve(null); return; }
    t.stopVad();
    if (!keep || t.loud < 6) { try { t.rec.stop(); } catch { /* already stopped */ } resolve(null); return; }
    t.rec.onstop = () => resolve(new Blob(t.chunks, { type: t.rec.mimeType || "audio/webm" }));
    try { t.rec.stop(); } catch { resolve(null); }
  }), []);
  const releaseMic = () => { void endTake(false); micStream.current?.getTracks().forEach((k) => k.stop()); micStream.current = null; };

  const listen = React.useCallback((whileTalking = false, carry = "") => {
    const C = recognizer(); if (!C) { setSupported(false); return; }
    window.clearTimeout(quiet.current); flush.current = null;
    if (st.current.micOff) { rec.current?.abort(); rec.current = null; void endTake(false); if (!whileTalking) setPhase("idle"); return; }
    window.clearTimeout(again.current); const old = rec.current; rec.current = null; old?.abort();
    if (!whileTalking) hush(false);
    const r = new C(); r.lang = ear.current; r.continuous = true; r.interimResults = true;
    let heard = carry; let from = 0; let fatal = false; let barging = whileTalking;
    /** They have finished: stop listening and answer what they said. */
    const send = () => {
      if (rec.current !== r) return; window.clearTimeout(quiet.current); flush.current = null; rec.current = null; r.abort(); onVoice.current = null;
      const said = heard.trim(); const recorded = (take.current?.loud ?? 0) >= 6;
      if (!active.current || (!said && !recorded)) { void endTake(false); setInterim(""); setPhase("idle"); return; }
      if (!recorded) { void endTake(false); setInterim(""); void handle(said); return; }
      // Their own words, in whatever language they spoke, written down by OpenAI; the browser's guess is the fallback.
      setPhase("thinking");
      void endTake(true).then(async (blob) => {
        let text = said;
        if (blob) { try { const fd = new FormData(); fd.append("file", blob, "speech.webm"); const h = await api.upload<{ text: string }>("/api/v1/ai/hear", fd); if (h.text?.trim()) text = h.text.trim(); } catch { /* keep the browser's words */ } }
        setInterim("");
        if (text && active.current) void handle(text); else { setPhase("idle"); if (active.current) listen(); }
      });
    };
    const wait = () => { window.clearTimeout(quiet.current); if (!heard.trim() && (take.current?.loud ?? 0) < 6) return; flush.current = send; quiet.current = window.setTimeout(send, waitAfter(heard, st.current.pause, openPending().some((p) => p.voice_confirm))); };
    r.onresult = (e) => {
      let fin = ""; let now = "";
      for (let i = from; i < e.results.length; i++) { const t = e.results[i][0].transcript; if (e.results[i].isFinal) fin = joinHeard(fin, t); else now = joinHeard(now, t); }
      if (barging) {
        if (isEcho(fin + " " + now, talk.current.text)) { let k = e.results.length; while (k > from && !e.results[k - 1].isFinal) k--; from = k; return; } // its own voice coming back through the speaker
        barging = false; hush(false); setPhase("listening"); void endTake(false).then(() => startTake()); onVoice.current = () => { if (rec.current === r) wait(); }; // they started talking: stop and listen (and record from here)
      }
      netTries.current = 0; quietRounds.current = 0; heard = joinHeard(joinHeard(carry, fin), now); setInterim(heard); wait(); // every new word restarts the wait
    };
    r.onerror = (e) => {
      if (e.error === "aborted" || e.error === "no-speech") return;
      // The browser's listener reaches its speech service over the network and sometimes fails once on a good connection: try again quietly before showing an error.
      if (e.error === "network" && netTries.current < 3) { netTries.current++; again.current = window.setTimeout(() => { if (active.current) listen(whileTalking); }, 700 * netTries.current); return; }
      fatal = true; active.current = false;
      setError(e.error === "not-allowed" || e.error === "service-not-allowed" ? "Allow the microphone for this site to talk to the assistant, or type instead." : e.error === "network" ? "The browser's speech service didn't respond. Tap the sphere to try again, or type instead. (Chrome, Edge and Safari support it; Brave and some VPNs or blockers stop it.)" : "I couldn't hear that. Tap the sphere and try again.");
    };
    r.onend = () => {
      if (rec.current !== r) return; rec.current = null; window.clearTimeout(quiet.current); flush.current = null; const said = heard.trim();
      if ((said || (take.current?.loud ?? 0) >= 6) && active.current) { listen(false, said); return; } // the browser stopped listening on its own mid-thought: keep listening, keeping what they said
      setInterim("");
      if (barging && talk.current.end) { if (active.current && !fatal) listen(true); return; } // still talking and they haven't spoken: keep the ear open
      setPhase("idle");
      void endTake(false);
      // Nothing came through (nobody spoke, or the listener did not understand the language): try the other language next round.
      if (!barging || !talk.current.end) { quietRounds.current++; ear.current = OTHER_EAR[ear.current] ?? "en-IN"; if (quietRounds.current === 3) setError("I can't hear you yet. Check that this site is allowed to use the microphone and that the right microphone is selected, then speak or tap the ball."); }
      // Nobody spoke: keep waiting for them for as long as the view is open, without any button.
      if (active.current && !fatal && !document.hidden && !st.current.micOff) again.current = window.setTimeout(() => { if (active.current) listen(); }, 350); else if (fatal) active.current = false;
    };
    rec.current = r; if (quietRounds.current < 3) setError(null); setInterim(carry); refreshWaiting();
    if (!whileTalking) { void startTake(); onVoice.current = () => { if (rec.current === r && !barging) { quietRounds.current = 0; wait(); } }; } // talking the listener can't follow still counts
    try { r.start(); if (!whileTalking) setPhase("listening"); if (carry || (take.current?.loud ?? 0) >= 6) wait(); } catch { if (!whileTalking) { active.current = false; setPhase("idle"); } }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hush, startTake, endTake]);

  /** `onStart` puts the answer on screen the moment the voice is heard, so the words and the voice arrive together (until then "Mona is thinking" stays). */
  const speak = React.useCallback((text: string, onStart?: () => void) => {
    const synth = typeof window !== "undefined" ? window.speechSynthesis : undefined;
    const next = () => { if (active.current) listen(); else setPhase("idle"); };
    const online = st.current.natural; // Marin reads every language
    let begun = false; const begin = () => { if (begun) return; begun = true; showNow.current = null; window.clearTimeout(late); onStart?.(); setPhase((p) => (p === "listening" ? p : "speaking")); };
    showNow.current = begin; const late = window.setTimeout(begin, online ? 2500 : 1200); // never hold the answer back for long if the voice is slow
    if ((!synth && !online) || st.current.muted || !text.trim()) { begin(); next(); return; }
    const want = scriptLang(text, st.current.lang); const voice = synth ? voiceFor(synth.getVoices(), want) : undefined;
    // One sentence at a time: Chrome stops reading a long passage part-way, and the small gap between sentences sounds like a breath.
    // The first piece is kept short (one sentence) so its voice is ready quickly; the rest are joined into longer pieces.
    const parts = (text.match(/[^.!?।]+[.!?।]*/g) ?? [text]).reduce<string[]>((a, s) => { const last = a[a.length - 1]; if (last !== undefined && (last.length < 24 || (a.length > 1 && (last + s).length < 90))) a[a.length - 1] = last + s; else a.push(s); return a; }, []).map((s) => s.trim()).filter(Boolean);
    if (!hold.current) synth?.cancel(); // a "one sec" still being said finishes first, so it never stops mid-word
    let ended = false;
    const finish = () => { if (ended) return; ended = true; begin(); talk.current = { text: "", end: null }; if (rec.current) setPhase("listening"); else next(); }; // if the ear is already open, just keep listening
    talk.current = { text: `${hold.current} ${text}`, end: finish };
    /** The browser's own voice: used when there is no natural voice, and for what the natural voice could not read. */
    const browser = (list: string[]) => {
      if (!synth || !list.length) { finish(); return; }
      let left = list.length;
      for (const part of list) { const u = new SpeechSynthesisUtterance(part); u.lang = voice?.lang ?? want; if (voice) u.voice = voice; u.rate = 1; u.pitch = 1; u.onstart = begin; u.onend = () => { if (--left <= 0) finish(); }; u.onerror = () => finish(); synth.speak(u); }
    };
    if (online) {
      const mine = talk.current;
      // The natural voice goes sentence by sentence, the next one prepared while the first is read. If it fails, the browser voice takes over.
      void naturalPlayer().play(parts, begin).then((r) => { if (talk.current !== mine) return; if (r.status === "done") finish(); else if (r.status === "failed") { synth?.cancel(); browser(parts.slice(r.from)); } });
    } else browser(parts);
    if (active.current) listen(true);
  }, [listen]);

  /** Says a short "one sec" when an answer is slow to come. */
  /** How long answers usually take (a running average), so a phrase is only said when this one is slower than usual. */
  const usual = React.useRef(0); const lastHold = React.useRef("");
  const holdOn = () => {
    if (st.current.muted) return;
    const list = HOLD[st.current.lang]; const fresh = list.filter((l) => l !== lastHold.current); const line = fresh[Math.floor(Math.random() * fresh.length)]; lastHold.current = line; const want = scriptLang(line, st.current.lang); hold.current = line;
    if (st.current.natural) { const mine = hold.current; void naturalPlayer().play([line]).then(() => { if (hold.current === mine) hold.current = ""; }); return; }
    const synth = window.speechSynthesis; if (!synth) { hold.current = ""; return; }
    const voice = voiceFor(synth.getVoices(), want);
    const u = new SpeechSynthesisUtterance(line); u.lang = voice?.lang ?? want; if (voice) u.voice = voice;
    u.onend = u.onerror = () => { hold.current = ""; }; synth.cancel(); synth.speak(u);
  };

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
    const words = SAY[st.current.lang]; const spoken = SPOKEN[st.current.lang] ?? words; const answer = yesNo(said); const open = openPending();
    if (answer && open.length) {
      if (answer === "no") { open.forEach((p) => proposalControls.get(p.id)?.cancel()); pending.current = []; setWaiting(null); speak(spoken.cancelled); return; }
      const byVoice = open.filter((p) => p.voice_confirm);
      if (!byVoice.length) { setWaiting("tap"); speak(spoken.tap); return; }
      setPhase("thinking"); let failed: string | null = null;
      for (const p of byVoice) { const r = await proposalControls.get(p.id)?.approve(); if (r !== true && r !== undefined) failed = r; }
      pending.current = open.filter((p) => !p.voice_confirm); refreshWaiting();
      speak(failed ? `${spoken.failed} ${failed}` : pending.current.length ? `${spoken.done} ${spoken.tap}` : spoken.done); return;
    }
    pending.current = []; setWaiting(null); setPhase("thinking");
    if (/[\u0900-\u097F]/.test(said) && st.current.lang === "en-IN") { setLangState("hi-Latn"); st.current.lang = "hi-Latn"; } // they spoke Hindi: the "one sec" line is in Hindi too
    const t0 = Date.now(); const slow = window.setTimeout(holdOn, Math.max(2500, usual.current * 1.5)); // a normal answer is said at once, with no phrase
    const r = await st.current.chat.send(said, st.current.page(), { voice: true, lang: "auto" });
    window.clearTimeout(slow); usual.current = usual.current ? usual.current * 0.7 + (Date.now() - t0) * 0.3 : Date.now() - t0;
    if (!r) { setPhase("idle"); setError("I couldn't get an answer just now. Say it again, or type instead."); if (active.current) again.current = window.setTimeout(() => { if (active.current) listen(); }, 1500); return; }
    const heard = FROM_REPLY[r.lang ?? "en"] ?? "en-IN"; setLangState(heard); st.current.lang = heard; ear.current = heard === "en-IN" ? "en-IN" : "hi-IN"; // her ready-made lines follow the language she just answered in
    const proposals = r.proposals ?? [];
    const failed = await saveNow(proposals.filter((p) => p.auto));
    pending.current = proposals.filter((p) => p.kind !== "navigate" && !p.auto);
    // Hinglish is read from a Devanagari copy, so the screen shows the answer itself, in English letters
    const shown = r.speech && /[\u0900-\u097F]/.test(r.speech) && !/[\u0900-\u097F]/.test(r.answer) ? plain(r.answer) : r.speech ?? plain(r.answer);
    const show = () => { setResult({ said, answer: failed ? `${words.failed} ${failed}` : shown, views: r.views ?? [], charts: r.charts ?? [], proposals }); setWaiting(pending.current.length ? (pending.current.some((p) => p.voice_confirm) ? "voice" : "tap") : null); };
    speak(failed ? `${spoken.failed} ${failed}` : r.speech ?? r.answer, show);
  };

  const stop = React.useCallback(() => { active.current = false; releaseMic(); window.clearTimeout(again.current); window.clearTimeout(quiet.current); flush.current = null; const r = rec.current; rec.current = null; r?.abort(); hush(false); setInterim(""); setPhase("idle"); }, [hush]);
  /** Starts listening. Phones only let a page talk after a tap, so the tap that opened the view claims that right here. */
  const start = React.useCallback(() => {
    try { if (!st.current.muted) { window.speechSynthesis?.speak(new SpeechSynthesisUtterance("")); if (st.current.natural) naturalPlayer().unlock(); } } catch { /* no speech on this device */ }
    active.current = true; listen();
  }, [listen]);
  /** The sphere: tap to answer now without waiting out the pause, to cut in while it talks, or to wake it after an error. */
  const tap = () => { if (phase === "thinking") return; if (flush.current) { flush.current(); return; } if (st.current.micOff) setMicOff(false); else start(); };
  /** The stop button: it stops talking at once and listens (if the mic is on). */
  const stopTalking = () => { if (phase !== "speaking") return; const r = rec.current; rec.current = null; r?.abort(); hush(true); };
  /** The mic button: off means it doesn't listen at all (it still answers aloud); on again starts listening. */
  const setMicOff = (off: boolean) => {
    setMicOffState(off); st.current.micOff = off;
    if (off) { releaseMic(); window.clearTimeout(again.current); window.clearTimeout(quiet.current); flush.current = null; const r = rec.current; rec.current = null; r?.abort(); setInterim(""); if (phase === "listening") setPhase("idle"); }
    else if (phase !== "thinking" && phase !== "speaking") { active.current = true; listen(); }
    else if (phase === "speaking") listen(true);
  };
  /** Answers aloud on or off. Off also stops what it is saying now. */
  const setMuted = (m: boolean) => { setMutedState(m); store.set("crm-voice-muted", m ? "1" : "0"); if (m && phase === "speaking") stopTalking(); };
  const setPause = (p: Pause) => { setPauseState(p); store.set("crm-voice-pause", p); st.current.pause = p; };
  /** "" goes back to the best voice for the language. */
  /** A fresh session: nothing on screen, a new conversation (the old one stays in History), mic on. */
  const clear = () => { pending.current = []; setWaiting(null); setResult(null); setError(null); setMicOffState(false); st.current.micOff = false; st.current.chat.reset(); };
  React.useEffect(() => { if (live) start(); else stop(); }, [live, start, stop]);
  React.useEffect(() => stop, [stop]);
  return { phase, interim, error, supported, muted, setMuted, micOff, setMicOff, stopTalking, lang, tap, stop, clear, waiting, result, pause, setPause, natural };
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
      const still = false; // the voice view ignores "Less motion": the sphere always moves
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

/** How the orb behaves in each state: [speed, wobble, glow, highlight, trail, hover awake]. It breathes at rest, swirls while it listens, spins its light fast while it
    thinks and ripples while it talks. */
const ORB_MOOD: Record<VoicePhase, { speed: number; wobble: number; glow: number; highlight: number; trail: number; awake: boolean }> = {
  idle: { speed: 0.6, wobble: 0.8, glow: 1, highlight: 0.8, trail: 1, awake: false },
  listening: { speed: 1.1, wobble: 1.5, glow: 1.2, highlight: 1, trail: 1.2, awake: true },
  thinking: { speed: 2.6, wobble: 1, glow: 1, highlight: 1.5, trail: 2, awake: false },
  speaking: { speed: 1.7, wobble: 2.4, glow: 1.4, highlight: 1.2, trail: 1.4, awake: true },
};
const rgbOf = (css: string) => { const m = css.match(/[\d.]+/g)?.slice(0, 3).map(Number); return m && m.length === 3 && m.every((n) => !Number.isNaN(n)) ? m : [47, 107, 255]; };
const hex = (c: number[]) => "#" + c.map((n) => Math.round(Math.max(0, Math.min(255, n))).toString(16).padStart(2, "0")).join("");
const mix = (a: number[], b: number[], t: number) => a.map((n, i) => n + (b[i] - n) * t);

/** Mona's orb (React Bits Orb): a glowing ring in the theme colour on the screen's own background, light or dark. Without WebGL 2 the dot sphere is drawn instead. */
export function MonaOrb({ phase, className }: { phase: VoicePhase; className?: string }) {
  const probe = React.useRef<HTMLDivElement>(null); const [ok, setOk] = React.useState(true);
  const [look, setLook] = React.useState<{ colors: string[]; bg: string }>({ colors: ["#4f7cff", "#9fd0ff", "#101a5c"], bg: "#000000" });
  React.useEffect(() => {
    try { setOk(!!document.createElement("canvas").getContext("webgl2")); } catch { setOk(false); }
    const read = () => {
      const el = probe.current; if (!el) return; const cs = getComputedStyle(el); const main = rgbOf(cs.color); const bg = rgbOf(cs.backgroundColor);
      const light = (bg[0] * 0.299 + bg[1] * 0.587 + bg[2] * 0.114) > 150;
      // the ring swirls between the theme colour and a lighter shade of it; the glow behind is a deep shade
      // Light theme: the React Bits Orb as given (purple and cyan on white). Dark theme: the theme colour on the view's dark background.
      const next = light ? { colors: ["#9c43fe", "#4cc2e9", "#101499"], bg: "#ffffff" } : { colors: [hex(main), hex(mix(main, [255, 255, 255], 0.5)), hex(mix(main, [0, 0, 20], 0.7))], bg: hex(bg) };
      setLook((p) => (p.bg === next.bg && p.colors.join() === next.colors.join() ? p : next));
    };
    read(); const iv = window.setInterval(read, 1500); return () => window.clearInterval(iv); // follows a theme or light/dark change
  }, []);
  const m = ORB_MOOD[phase];
  if (!ok) return <DotSphere phase={phase} className={className} />;
  return (
    <div className={cn("relative aspect-square", className)} style={{ background: "transparent", WebkitMaskImage: "radial-gradient(closest-side, #000 86%, transparent 100%)", maskImage: "radial-gradient(closest-side, #000 86%, transparent 100%)" }}> {/* only the round orb shows: nothing square can be seen around it */}
      <div ref={probe} aria-hidden className="pointer-events-none absolute size-0 bg-bg text-primary" />
      <Orb colors={look.colors} backgroundColor={look.bg} speed={m.speed} wobble={m.wobble} glow={m.glow} highlight={m.highlight} trail={m.trail} forceHoverState={m.awake}
        hoverIntensity={1} rotateOnHover={false} size={0.95} alwaysMotion />
    </div>
  );
}

/* ---------- what an answer shows ---------- */

/** Everything the last answer brought: the entry it made, one record, numbers, charts and lists, in that order. */
function Results({ r, onGo }: { r: VoiceResult; onGo: () => void }) {
  const cards = r.proposals; const order = { detail: 0, stats: 1, table: 2 } as const;
  const views = [...r.views].sort((a, b) => order[a.type] - order[b.type]);
  if (!cards.length && !views.length && !r.charts.length) return null;
  return (
    <div className="space-y-3">
      {cards.length > 0 && <div onClickCapture={(e) => { const t = (e.target as HTMLElement).closest<HTMLElement>("a, [data-nav]"); if (t && t.getAttribute("target") !== "_blank") onGo(); /* Open (a link or a button that navigates) leaves the voice view so the page shows; links to other tabs stay */ }}><ProposalList items={cards} /></div>}
      {views.filter((v) => v.type !== "table").map((v, i) => v.type === "detail" ? <DetailView key={i} v={v} onGo={onGo} /> : v.type === "stats" ? <StatsView key={i} v={v} /> : null)}
      {r.charts.map((c, i) => <ChartView key={i} c={c} />)}
      {views.map((v, i) => v.type === "table" ? <TableView key={i} v={v} onGo={onGo} /> : null)}
    </div>
  );
}

/** The whole voice view: the sphere in the middle of a blurred screen and, once there is an answer, the answer under it. */
/** The two buttons under the sphere: the microphone on or off, and stop talking. */
/** The rim light on a glass button follows the pointer: it sits on the side of the button the pointer is on. */
const rimLight = (e: React.PointerEvent<HTMLElement>) => { const r = e.currentTarget.getBoundingClientRect(); const a = Math.atan2(e.clientY - (r.top + r.height / 2), e.clientX - (r.left + r.width / 2)) * 180 / Math.PI + 90; e.currentTarget.style.setProperty("--rim", `${Math.round(a)}deg`); };
const rimRest = (e: React.PointerEvent<HTMLElement>) => e.currentTarget.style.removeProperty("--rim");
function Controls({ voice }: { voice: Voice }) {
  const talking = voice.phase === "speaking";
  const label = "rounded-full bg-bg/85 px-1.5 text-[0.6875rem] text-fg-muted";
  return (
    <div className="mt-4 flex items-center justify-center gap-5">
      <div className="flex flex-col items-center gap-1.5">
        <button type="button" onClick={() => voice.setMicOff(!voice.micOff)} aria-pressed={voice.micOff} aria-label={voice.micOff ? "Turn the microphone on" : "Mute the microphone"} title={voice.micOff ? "The microphone is off. Tap to talk again." : "Mute the microphone"}
          onPointerMove={rimLight} onPointerLeave={rimRest} className={cn("voice-orb", voice.micOff && "voice-orb-off")}>{voice.micOff ? <MicOff /> : <Mic />}</button>
        <span className={label}>{voice.micOff ? "Mic off" : "Mute mic"}</span>
      </div>
      <div className="flex flex-col items-center gap-1.5">
        <button type="button" onClick={voice.stopTalking} disabled={!talking} aria-label="Stop talking" title="Stop talking (or just start speaking)"
          onPointerMove={rimLight} onPointerLeave={rimRest} className="voice-orb"><Square className="fill-current !size-4" /></button>
        <span className={label}>Stop talking</span>
      </div>
    </div>
  );
}

const PAUSE_OPTIONS: { value: Pause; label: string }[] = [{ value: "quick", label: "Quick" }, { value: "normal", label: "Normal" }, { value: "long", label: "Long" }];
/** How long Mona waits after you stop talking. Kept on this device. */
function VoiceSettings({ voice }: { voice: Voice }) {
  return (
    <Popover>
      <PopoverTrigger asChild><Button type="button" size="icon-sm" variant="ghost" aria-label="Voice settings" title="Voice settings"><Settings2 /></Button></PopoverTrigger>
      <PopoverContent align="start" className="w-[min(20rem,calc(100vw-2rem))] space-y-4">
        <div>
          <p className="mb-1.5 text-[0.8125rem] font-medium text-fg">Wait before answering</p>
          <Segmented size="sm" value={voice.pause} onChange={voice.setPause} options={PAUSE_OPTIONS} />
          <p className="mt-1.5 text-xs text-fg-muted">How long a silence means you have finished. Pick Long if you like to stop and think.</p>
        </div>
        <p className="text-xs text-fg-muted">Mona listens and answers in whichever of English, Hindi or Hinglish you speak, and always uses the same warm voice, Marin.</p>
      </PopoverContent>
    </Popover>
  );
}

export function VoiceOverlay({ open, voice, onClose, onText }: { open: boolean; voice: Voice; onClose: () => void; onText: () => void }) {
  const { phase, result, waiting } = voice; const has = !!result;
  React.useEffect(() => { if (!open) return; const f = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); }; window.addEventListener("keydown", f); const o = document.body.style.overflow; document.body.style.overflow = "hidden"; return () => { window.removeEventListener("keydown", f); document.body.style.overflow = o; }; }, [open, onClose]);
  const line = voice.interim; // what it is hearing, as they say it
  return (
    <MotionConfig reducedMotion="never"> {/* the voice view's motion always runs, whatever Less motion says */}
    <AnimatePresence>
      {open && (
        <motion.div role="dialog" aria-modal="true" aria-label="Mona, the voice assistant" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.2 }}
          className="voice-veil fixed inset-0 z-[70] flex flex-col overflow-y-auto overscroll-contain">
          <VoiceLiquid phase={phase} />
          <div className="pointer-events-none sticky top-0 z-10 flex items-center justify-between gap-2 p-3 sm:p-4">
            <div className="pointer-events-auto flex items-center gap-1 opacity-60 transition-opacity focus-within:opacity-100 hover:opacity-100">
              <VoiceSettings voice={voice} />
              <Button type="button" size="icon-sm" variant="ghost" aria-pressed={voice.muted} aria-label={voice.muted ? "Read answers aloud" : "Answers on screen only"} title={voice.muted ? "Answers are on screen only. Tap to hear them too." : "Answers are read aloud. Tap for screen only."} onClick={() => voice.setMuted(!voice.muted)}>{voice.muted ? <VolumeX /> : <Volume2 />}</Button>
            </div>
            <div className="pointer-events-auto flex items-center gap-1 opacity-60 transition-opacity focus-within:opacity-100 hover:opacity-100">
              <Button type="button" size="icon-sm" variant="ghost" aria-label="Type instead" title="Type instead" onClick={onText}><Keyboard /></Button>
              <Button type="button" size="icon-sm" variant="ghost" aria-label="Close voice assistant" title="Close (Esc)" onClick={onClose}><X /></Button>
            </div>
          </div>
          <div className={cn("relative mx-auto flex w-full max-w-4xl flex-1 flex-col items-center px-4 pb-10", !has && "justify-center")}>
            <motion.button layout type="button" onClick={voice.tap} disabled={phase === "thinking"} transition={{ type: "spring", stiffness: 210, damping: 26 }}
              aria-label={voice.micOff ? "Turn the microphone on" : phase === "speaking" ? "Interrupt and talk" : phase === "listening" ? "Listening" : phase === "thinking" ? "Thinking" : "Talk to Mona"}
              className={cn("shrink-0 rounded-full outline-none focus-visible:ring-4 focus-visible:ring-[var(--ring)]", has ? "w-[8.5rem] sm:w-40" : "w-[min(74vw,58vh,27rem)]")}>
              <MonaOrb phase={phase} className="w-full" />
            </motion.button>
            <div aria-live="polite" className={cn("w-full text-center", has ? "mt-1" : "mt-2 min-h-14")}>
              {voice.supported ? <>
                {phase === "thinking" && <p role="status" className="voice-think">Mona is thinking...</p>}
                {line && <p className="mx-auto max-w-2xl text-lg font-medium leading-snug text-fg sm:text-xl">{line}</p>}
                {line && phase === "listening" && <p className="mt-1.5 text-xs text-fg-subtle">Take your time. I&apos;ll answer when you pause, or tap the ball to send now.</p>}
                {!voice.interim && result && phase !== "thinking" && <><p className="mx-auto max-w-2xl text-xs text-fg-subtle">“{result.said}”</p><p className="mx-auto mt-1.5 max-w-2xl whitespace-pre-wrap text-base leading-relaxed text-fg sm:text-lg">{result.answer}</p></>}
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
    </MotionConfig>
  );
}
/** The answer as words on the screen: the lists and links are shown properly underneath, so the markdown marks go. */
function plain(s: string) { return s.replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1").replace(/^\s*[-*•]\s.*$/gm, "").replace(/^\s*\d+[.)]\s.*$/gm, "").replace(/[*_`#|]+/g, "").replace(/\n{2,}/g, "\n").trim(); }
