"use client";
import { Keyboard, Mic, Square, Volume2, VolumeX } from "lucide-react";
import * as React from "react";
import { Button, NativeSelect, Segmented, cn } from "@crm/ui";
import { type AiProposal, type AssistantMode, proposalControls, useAiStatus } from "@/lib/ai";
import { useLanguage } from "@/lib/i18n";
import type { ChatReply, PageCtx } from "./chat";

/* The voice assistant: the browser listens (speech recognition) and reads answers aloud (speech synthesis), so there is
   no extra paid service and no audio leaves the CRM's own servers. The words go to the same /ai/chat as typing, with the same
   tools, permissions and cards. A spoken "yes" presses Approve only on cards the server marked `voice_confirm`. */

export type VoiceLang = "en-IN" | "hi-IN" | "pa-IN";
const LANGS: { value: VoiceLang; label: string }[] = [{ value: "en-IN", label: "English" }, { value: "hi-IN", label: "हिन्दी" }, { value: "pa-IN", label: "ਪੰਜਾਬੀ" }];
const FROM_UI: Record<string, VoiceLang> = { en: "en-IN", hi: "hi-IN", "hi-Latn": "hi-IN", pa: "pa-IN" };
const SAY: Record<VoiceLang, { done: string; cancelled: string; tap: string; failed: string; nothing: string }> = {
  "en-IN": { done: "Done.", cancelled: "Okay, cancelled.", tap: "This one needs a tap. Please check the card on the screen and press Approve.", failed: "That didn't work.", nothing: "There is nothing waiting for a yes or no." },
  "hi-IN": { done: "हो गया।", cancelled: "ठीक है, रद्द कर दिया।", tap: "इसके लिए स्क्रीन पर कार्ड देखकर Approve दबाइए।", failed: "यह नहीं हो पाया।", nothing: "अभी कुछ भी हाँ या ना का इंतज़ार नहीं कर रहा।" },
  "pa-IN": { done: "ਹੋ ਗਿਆ।", cancelled: "ਠੀਕ ਹੈ, ਰੱਦ ਕਰ ਦਿੱਤਾ।", tap: "ਇਸ ਲਈ ਸਕਰੀਨ ਉੱਤੇ ਕਾਰਡ ਵੇਖ ਕੇ Approve ਦਬਾਓ।", failed: "ਇਹ ਨਹੀਂ ਹੋ ਸਕਿਆ।", nothing: "ਹੁਣ ਕੁਝ ਵੀ ਹਾਂ ਜਾਂ ਨਾਂਹ ਦੀ ਉਡੀਕ ਨਹੀਂ ਕਰ ਰਿਹਾ।" },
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
const scriptLang = (text: string, fallback: VoiceLang): VoiceLang => /[਀-੿]/.test(text) ? "pa-IN" : /[ऀ-ॿ]/.test(text) ? "hi-IN" : fallback === "en-IN" ? "en-IN" : /[a-z]{3}/i.test(text) ? "en-IN" : fallback;
const store = { get: (k: string) => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k: string, v: string) => { try { localStorage.setItem(k, v); } catch { /* private window */ } } };

export type VoicePhase = "idle" | "listening" | "thinking" | "speaking";
type Chat = { busy: boolean; send: (m: string, page?: PageCtx, opts?: { voice?: boolean }) => Promise<ChatReply | false> };

/** One spoken conversation. After the first tap it runs hands-free: listen, answer aloud, listen again, until a pause or Stop. */
export function useVoice(chat: Chat, page: () => PageCtx) {
  const ui = useLanguage().lang;
  const [phase, setPhase] = React.useState<VoicePhase>("idle"); const [interim, setInterim] = React.useState(""); const [error, setError] = React.useState<string | null>(null);
  const [muted, setMutedState] = React.useState(false); const [lang, setLangState] = React.useState<VoiceLang>(FROM_UI[ui] ?? "en-IN");
  const [supported, setSupported] = React.useState(true); const [waiting, setWaiting] = React.useState<"voice" | "tap" | null>(null);
  const rec = React.useRef<SR | null>(null); const active = React.useRef(false); const pending = React.useRef<AiProposal[]>([]);
  const st = React.useRef({ lang, muted, chat, page }); st.current = { lang, muted, chat, page };

  React.useEffect(() => { setSupported(!!recognizer()); const l = store.get("crm-voice-lang") as VoiceLang | null; if (l && SAY[l]) setLangState(l); else setLangState(FROM_UI[ui] ?? "en-IN"); setMutedState(store.get("crm-voice-muted") === "1"); }, [ui]);
  const setLang = (l: VoiceLang) => { setLangState(l); store.set("crm-voice-lang", l); };
  const setMuted = (m: boolean) => { setMutedState(m); store.set("crm-voice-muted", m ? "1" : "0"); if (m && typeof window !== "undefined") window.speechSynthesis?.cancel(); };

  const openPending = () => pending.current.filter((p) => proposalControls.get(p.id)?.isOpen());
  const refreshWaiting = () => { const open = openPending(); setWaiting(open.length ? (open.some((p) => p.voice_confirm) ? "voice" : "tap") : null); };

  const listen = React.useCallback(() => {
    const C = recognizer(); if (!C) { setSupported(false); return; }
    rec.current?.abort(); if (typeof window !== "undefined") window.speechSynthesis?.cancel();
    const r = new C(); r.lang = st.current.lang; r.continuous = false; r.interimResults = true; let final = "";
    r.onresult = (e) => { let live = ""; for (let i = e.resultIndex; i < e.results.length; i++) { const t = e.results[i][0].transcript; if (e.results[i].isFinal) final += t + " "; else live += t; } setInterim((final + live).trim()); };
    r.onerror = (e) => {
      if (e.error === "aborted") return;
      if (e.error === "not-allowed" || e.error === "service-not-allowed") setError("Allow the microphone for this site to talk to the assistant, or switch to Text.");
      else if (e.error === "network") setError("Voice needs an internet connection. Try again, or switch to Text.");
      else if (e.error !== "no-speech") setError("I couldn't hear that. Tap the mic and try again.");
      active.current = false;
    };
    r.onend = () => { if (rec.current !== r) return; rec.current = null; const said = final.trim(); setInterim(""); if (said && active.current) void handle(said); else { active.current = false; setPhase("idle"); } };
    rec.current = r; setError(null); setInterim(""); refreshWaiting();
    try { r.start(); setPhase("listening"); } catch { active.current = false; setPhase("idle"); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const speak = React.useCallback((text: string, then?: () => void) => {
    const synth = typeof window !== "undefined" ? window.speechSynthesis : undefined;
    const next = () => { if (then) then(); else if (active.current) listen(); else setPhase("idle"); };
    if (!synth || st.current.muted || !text.trim()) { next(); return; }
    const want = scriptLang(text, st.current.lang); const voices = synth.getVoices();
    const voice = voices.find((v) => v.lang === want) ?? voices.find((v) => v.lang.slice(0, 2) === want.slice(0, 2));
    // Chrome stops reading a long passage part-way, so read it a sentence or two at a time.
    const parts = (text.match(/[^.!?।]+[.!?।]*/g) ?? [text]).reduce<string[]>((a, s) => { const last = a[a.length - 1]; if (last !== undefined && (last + s).length < 180) a[a.length - 1] = last + s; else a.push(s); return a; }, []).map((s) => s.trim()).filter(Boolean);
    synth.cancel(); setPhase("speaking"); let left = parts.length; let ended = false;
    const finish = () => { if (ended) return; ended = true; next(); };
    for (const part of parts) { const u = new SpeechSynthesisUtterance(part); u.lang = voice?.lang ?? want; if (voice) u.voice = voice; u.rate = 1.03; u.onend = () => { if (--left <= 0) finish(); }; u.onerror = () => finish(); synth.speak(u); }
  }, [listen]);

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
    const r = await st.current.chat.send(said, st.current.page(), { voice: true });
    if (!r) { active.current = false; setPhase("idle"); return; }
    pending.current = (r.proposals ?? []).filter((p) => p.kind !== "navigate");
    setWaiting(pending.current.length ? (pending.current.some((p) => p.voice_confirm) ? "voice" : "tap") : null);
    speak(r.speech ?? r.answer);
  };

  const stop = React.useCallback(() => { active.current = false; rec.current?.abort(); rec.current = null; if (typeof window !== "undefined") window.speechSynthesis?.cancel(); setInterim(""); setPhase("idle"); }, []);
  /** The mic button: start talking, interrupt the answer to talk again, or stop listening. */
  const toggle = () => {
    if (phase === "listening") { active.current = false; rec.current?.stop(); return; }
    if (phase === "thinking") return;
    // Phones only let a page talk after a tap, so claim that right here with a silent utterance.
    try { if (!st.current.muted && phase === "idle") window.speechSynthesis?.speak(new SpeechSynthesisUtterance("")); } catch { /* no speech on this device */ }
    active.current = true; listen();
  };
  /** A typed or tapped request while in voice mode: answered aloud, like a spoken one. */
  const ask = (text: string) => { if (phase === "thinking" || st.current.chat.busy) return; rec.current?.abort(); rec.current = null; void handle(text); };
  React.useEffect(() => stop, [stop]);
  return { phase, interim, error, supported, muted, setMuted, lang, setLang, toggle, stop, ask, waiting };
}
export type Voice = ReturnType<typeof useVoice>;

/** Voice or Text for this chat. It opens in the person's own default (Settings → AI assistant) and falls back to Text where the browser can't listen. */
export function useAssistantMode() {
  const s = useAiStatus().data; const [picked, setPicked] = React.useState<AssistantMode | null>(null); const [canListen, setCanListen] = React.useState(true);
  React.useEffect(() => setCanListen(!!recognizer()), []);
  const mode: AssistantMode = picked ?? (canListen ? s?.assistant_mode ?? "voice" : "text");
  return { mode, setMode: setPicked, canListen };
}

export function ModeSwitch({ mode, onChange, className }: { mode: AssistantMode; onChange: (m: AssistantMode) => void; className?: string }) {
  return <Segmented size="sm" className={className} value={mode} onChange={onChange} options={[{ value: "voice", label: "Voice", icon: <Mic /> }, { value: "text", label: "Text", icon: <Keyboard /> }]} />;
}

const STATUS: Record<VoicePhase, string> = { idle: "Tap the mic and talk", listening: "Listening…", thinking: "Thinking…", speaking: "Speaking… tap the mic to cut in" };

/** The bottom of the chat in voice mode: a big mic, what it hears, and what it is waiting for. */
export function VoiceBar({ voice, onText, compact }: { voice: Voice; onText: () => void; compact?: boolean }) {
  const { phase, waiting } = voice;
  if (!voice.supported) return (
    <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border bg-surface p-3 text-[0.8125rem] text-fg-muted">
      <span>This browser can&apos;t listen. Voice works in Chrome, Edge and Safari.</span><Button size="sm" variant="secondary" onClick={onText}><Keyboard /> Use Text</Button>
    </div>
  );
  const live = phase === "listening" || phase === "speaking";
  return (
    <div className={cn("flex flex-col items-center", compact ? "gap-1.5" : "gap-2.5")}>
      <p aria-live="polite" className={cn("min-h-5 max-w-full px-2 text-center text-[0.8125rem]", voice.interim ? "font-medium text-fg" : "text-fg-muted")}>{voice.interim || (phase === "idle" && waiting === "voice" ? "Tap the mic and say yes or no" : STATUS[phase])}</p>
      <div className="flex w-full items-center justify-between gap-2">
        <NativeSelect aria-label="Language you speak" value={voice.lang} onChange={(e) => voice.setLang(e.target.value as VoiceLang)} disabled={phase !== "idle"} className="h-8 w-[6.5rem] text-xs">{LANGS.map((l) => <option key={l.value} value={l.value}>{l.label}</option>)}</NativeSelect>
        <button type="button" onClick={voice.toggle} disabled={phase === "thinking"} aria-pressed={phase === "listening"} aria-label={phase === "listening" ? "Stop listening" : phase === "speaking" ? "Interrupt and talk" : "Talk to the assistant"} data-phase={phase}
          className={cn("voice-orb relative flex shrink-0 items-center justify-center rounded-full text-primary-fg shadow-lg transition-transform hover:scale-105 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-[var(--ring)] disabled:hover:scale-100", compact ? "size-14" : "size-16", phase === "listening" ? "bg-danger" : "bg-primary")}>
          {live && <span aria-hidden className={cn("absolute inset-0 rounded-full opacity-40", phase === "listening" ? "animate-ping bg-danger" : "animate-pulse bg-primary ring-8 ring-primary/25")} />}
          {phase === "thinking" ? <span className="relative flex gap-1" aria-hidden>{[0, 1, 2].map((d) => <span key={d} className="size-1.5 animate-bounce rounded-full bg-current" style={{ animationDelay: `${d * 120}ms` }} />)}</span>
            : phase === "listening" ? <Square className="relative size-5 fill-current" /> : <Mic className={cn("relative", compact ? "size-6" : "size-7")} />}
        </button>
        <div className="flex w-[6.5rem] justify-end gap-0.5">
          <Button type="button" size="icon-sm" variant="ghost" aria-pressed={voice.muted} aria-label={voice.muted ? "Read answers aloud" : "Stop reading answers aloud"} title={voice.muted ? "Answers are silent. Tap to hear them." : "Answers are read aloud. Tap to silence."} onClick={() => voice.setMuted(!voice.muted)}>{voice.muted ? <VolumeX /> : <Volume2 />}</Button>
          <Button type="button" size="icon-sm" variant="ghost" aria-label="Type instead" title="Type instead" onClick={onText}><Keyboard /></Button>
        </div>
      </div>
      {voice.error ? <p role="alert" className="text-center text-xs text-danger">{voice.error}</p>
        : waiting === "voice" ? <p className="text-center text-xs text-fg-muted">Say <b className="font-semibold text-fg">yes</b> to go ahead or <b className="font-semibold text-fg">no</b> to cancel, or use the buttons on the card.</p>
        : waiting === "tap" ? <p className="text-center text-xs text-warning">This change needs a tap: check the card and press Approve.</p> : null}
    </div>
  );
}
