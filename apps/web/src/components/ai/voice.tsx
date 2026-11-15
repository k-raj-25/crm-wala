"use client";
import { useQueryClient } from "@tanstack/react-query";
import { AnimatePresence, motion } from "framer-motion";
import { ArrowUpRight, Keyboard, Mic, Volume2, VolumeX, X } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { Badge, Button, NativeSelect, Segmented, cn, formatDate, formatMoneyCompact } from "@crm/ui";
import { type AiChart, type AiProposal, type AiView, type AiViewColumn, type AssistantMode, proposalControls, reportOutcome, runProposal, fillText, useAiStatus } from "@/lib/ai";
import { useLanguage } from "@/lib/i18n";
import { ChartView, type ChatReply, type PageCtx } from "./chat";
import { ProposalList } from "./proposal-card";

/* The voice assistant. It is its own view, not a chat: a sphere of dots in the middle of the screen that listens as soon as
   it opens, answers aloud, and puts what was asked for (a table, one record, numbers, a chart, the entry it just made)
   right there, so nobody has to go into the CRM pages.

   The browser listens (speech recognition) and speaks (speech synthesis), so there is no extra paid service. The words go
   to the same /ai/chat as typing, with the same tools and permissions. New entries and small edits are saved straight
   away (the server marks them `auto`); important changes wait for a spoken yes (`voice_confirm`) or a tap on the card. */

export type VoiceLang = "en-IN" | "hi-IN" | "pa-IN";
const LANGS: { value: VoiceLang; label: string }[] = [{ value: "en-IN", label: "English" }, { value: "hi-IN", label: "हिन्दी" }, { value: "pa-IN", label: "ਪੰਜਾਬੀ" }];
const FROM_UI: Record<string, VoiceLang> = { en: "en-IN", hi: "hi-IN", "hi-Latn": "hi-IN", pa: "pa-IN" };
const SAY: Record<VoiceLang, { done: string; cancelled: string; tap: string; failed: string }> = {
  "en-IN": { done: "Done.", cancelled: "Okay, cancelled.", tap: "This one needs a tap. Please check the card on the screen and press Approve.", failed: "That didn't work." },
  "hi-IN": { done: "हो गया।", cancelled: "ठीक है, रद्द कर दिया।", tap: "इसके लिए स्क्रीन पर कार्ड देखकर Approve दबाइए।", failed: "यह नहीं हो पाया।" },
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
const scriptLang = (text: string, fallback: VoiceLang): VoiceLang => /[਀-੿]/.test(text) ? "pa-IN" : /[ऀ-ॿ]/.test(text) ? "hi-IN" : "en-IN" === fallback || /[a-z]{3}/i.test(text) ? "en-IN" : fallback;
const store = { get: (k: string) => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k: string, v: string) => { try { localStorage.setItem(k, v); } catch { /* private window */ } } };

const OPEN_EVENT = "crm-voice-assistant"; let wanted = false;
/** Opens the voice view from anywhere (the AI Assistant page uses it). A request made before the view is ready is kept for it. */
export const openVoiceAssistant = () => { if (typeof window === "undefined") return; wanted = true; window.dispatchEvent(new Event(OPEN_EVENT)); };
export const onOpenVoiceAssistant = (fn: () => void) => { const f = () => { wanted = false; fn(); }; window.addEventListener(OPEN_EVENT, f); if (wanted) f(); return () => window.removeEventListener(OPEN_EVENT, f); };

export type VoicePhase = "idle" | "listening" | "thinking" | "speaking";
type Chat = { busy: boolean; send: (m: string, page?: PageCtx, opts?: { voice?: boolean }) => Promise<ChatReply | false> };
/** What is on the screen right now: the last thing they said and everything the answer brought with it. */
export type VoiceResult = { said: string; answer: string; views: AiView[]; charts: AiChart[]; proposals: AiProposal[] };

/** One spoken conversation. While `live` it keeps going hands-free: listen, answer aloud, listen again. */
export function useVoice(chat: Chat, page: () => PageCtx, live: boolean) {
  const ui = useLanguage().lang; const qc = useQueryClient();
  const [phase, setPhase] = React.useState<VoicePhase>("idle"); const [interim, setInterim] = React.useState(""); const [error, setError] = React.useState<string | null>(null);
  const [muted, setMutedState] = React.useState(false); const [lang, setLangState] = React.useState<VoiceLang>(FROM_UI[ui] ?? "en-IN");
  const [supported, setSupported] = React.useState(true); const [waiting, setWaiting] = React.useState<"voice" | "tap" | null>(null);
  const [result, setResult] = React.useState<VoiceResult | null>(null);
  const rec = React.useRef<SR | null>(null); const active = React.useRef(false); const pending = React.useRef<AiProposal[]>([]); const again = React.useRef<number | undefined>(undefined);
  const st = React.useRef({ lang, muted, chat, page }); st.current = { lang, muted, chat, page };

  React.useEffect(() => { setSupported(!!recognizer()); const l = store.get("crm-voice-lang") as VoiceLang | null; if (l && SAY[l]) setLangState(l); else setLangState(FROM_UI[ui] ?? "en-IN"); setMutedState(store.get("crm-voice-muted") === "1"); }, [ui]);
  const setMuted = (m: boolean) => { setMutedState(m); store.set("crm-voice-muted", m ? "1" : "0"); if (m && typeof window !== "undefined") window.speechSynthesis?.cancel(); };

  const openPending = () => pending.current.filter((p) => proposalControls.get(p.id)?.isOpen());
  const refreshWaiting = () => { const open = openPending(); setWaiting(open.length ? (open.some((p) => p.voice_confirm) ? "voice" : "tap") : null); };

  const listen = React.useCallback(() => {
    const C = recognizer(); if (!C) { setSupported(false); return; }
    window.clearTimeout(again.current); rec.current?.abort(); window.speechSynthesis?.cancel();
    const r = new C(); r.lang = st.current.lang; r.continuous = false; r.interimResults = true; let final = ""; let fatal = false;
    r.onresult = (e) => { let now = ""; for (let i = e.resultIndex; i < e.results.length; i++) { const t = e.results[i][0].transcript; if (e.results[i].isFinal) final += t + " "; else now += t; } setInterim((final + now).trim()); };
    r.onerror = (e) => {
      if (e.error === "aborted" || e.error === "no-speech") return;
      fatal = true; active.current = false;
      setError(e.error === "not-allowed" || e.error === "service-not-allowed" ? "Allow the microphone for this site to talk to the assistant, or type instead." : e.error === "network" ? "Voice needs an internet connection. Try again, or type instead." : "I couldn't hear that. Tap the sphere and try again.");
    };
    r.onend = () => {
      if (rec.current !== r) return; rec.current = null; const said = final.trim(); setInterim("");
      if (said && active.current) { void handle(said); return; }
      setPhase("idle");
      // Nobody spoke: keep waiting for them for as long as the view is open, without any button.
      if (active.current && !fatal && !document.hidden) again.current = window.setTimeout(() => { if (active.current) listen(); }, 350); else active.current = false;
    };
    rec.current = r; setError(null); setInterim(""); refreshWaiting();
    try { r.start(); setPhase("listening"); } catch { active.current = false; setPhase("idle"); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const speak = React.useCallback((text: string) => {
    const synth = typeof window !== "undefined" ? window.speechSynthesis : undefined;
    const next = () => { if (active.current) listen(); else setPhase("idle"); };
    if (!synth || st.current.muted || !text.trim()) { next(); return; }
    const want = scriptLang(text, st.current.lang); const voices = synth.getVoices();
    const voice = voices.find((v) => v.lang === want) ?? voices.find((v) => v.lang.slice(0, 2) === want.slice(0, 2));
    // Chrome stops reading a long passage part-way, so read it a sentence or two at a time.
    const parts = (text.match(/[^.!?।]+[.!?।]*/g) ?? [text]).reduce<string[]>((a, s) => { const last = a[a.length - 1]; if (last !== undefined && (last + s).length < 180) a[a.length - 1] = last + s; else a.push(s); return a; }, []).map((s) => s.trim()).filter(Boolean);
    synth.cancel(); setPhase("speaking"); let left = parts.length; let ended = false;
    const finish = () => { if (ended) return; ended = true; next(); };
    for (const part of parts) { const u = new SpeechSynthesisUtterance(part); u.lang = voice?.lang ?? want; if (voice) u.voice = voice; u.rate = 1.03; u.onend = () => { if (--left <= 0) finish(); }; u.onerror = () => finish(); synth.speak(u); }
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
    const r = await st.current.chat.send(said, st.current.page(), { voice: true });
    if (!r) { setPhase("idle"); setError("I couldn't get an answer just now. Say it again, or type instead."); if (active.current) again.current = window.setTimeout(() => { if (active.current) listen(); }, 1500); return; }
    const proposals = r.proposals ?? [];
    const failed = await saveNow(proposals.filter((p) => p.auto));
    pending.current = proposals.filter((p) => p.kind !== "navigate" && !p.auto);
    setResult({ said, answer: failed ? `${words.failed} ${failed}` : r.speech ?? plain(r.answer), views: r.views ?? [], charts: r.charts ?? [], proposals });
    setWaiting(pending.current.length ? (pending.current.some((p) => p.voice_confirm) ? "voice" : "tap") : null);
    speak(failed ? `${words.failed} ${failed}` : r.speech ?? r.answer);
  };

  const stop = React.useCallback(() => { active.current = false; window.clearTimeout(again.current); rec.current?.abort(); rec.current = null; if (typeof window !== "undefined") window.speechSynthesis?.cancel(); setInterim(""); setPhase("idle"); }, []);
  /** Starts listening. Phones only let a page talk after a tap, so the tap that opened the view claims that right here. */
  const start = React.useCallback(() => {
    try { if (!st.current.muted) window.speechSynthesis?.speak(new SpeechSynthesisUtterance("")); } catch { /* no speech on this device */ }
    active.current = true; listen();
  }, [listen]);
  /** The sphere itself is the only button: tap to cut in while it talks, or to wake it after an error. */
  const tap = () => { if (phase === "thinking") return; start(); };
  const setLang = (l: VoiceLang) => { setLangState(l); store.set("crm-voice-lang", l); st.current.lang = l; if (active.current && phase === "listening") listen(); };
  const clear = () => { pending.current = []; setWaiting(null); setResult(null); setError(null); };
  React.useEffect(() => { if (live) start(); else stop(); }, [live, start, stop]);
  React.useEffect(() => stop, [stop]);
  return { phase, interim, error, supported, muted, setMuted, lang, setLang, tap, stop, clear, waiting, result };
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

const pretty = (v: unknown) => String(v).replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
function cell(v: unknown, format?: AiViewColumn["format"]): string {
  if (v === null || v === undefined || v === "") return "—";
  if (format === "money") return formatMoneyCompact(Number(v));
  if (format === "percent") return `${Math.round(Number(v) * 10) / 10}%`;
  if (format === "date") return formatDate(String(v));
  if (format === "datetime") return formatDate(String(v), "datetime");
  if (format === "label") return pretty(v);
  return typeof v === "number" ? v.toLocaleString("en-IN") : String(v);
}
const PANEL = "glass rounded-2xl border border-border shadow-sm";

function TableView({ v, onGo }: { v: Extract<AiView, { type: "table" }>; onGo: () => void }) {
  return (
    <section className={cn(PANEL, "overflow-hidden")}>
      <header className="flex items-baseline justify-between gap-3 px-4 py-3"><h3 className="text-sm font-semibold">{v.title}</h3><span className="text-xs text-fg-muted">{v.total > v.rows.length ? `Showing ${v.rows.length} of ${v.total}` : `${v.rows.length} in all`}</span></header>
      <div className="overflow-x-auto"><table className="w-full min-w-max text-left text-[0.8125rem]">
        <thead><tr className="border-y border-border text-xs text-fg-muted">{v.columns.map((c) => <th key={c.key} scope="col" className={cn("whitespace-nowrap px-4 py-2 font-medium", (c.format === "money" || c.format === "percent") && "text-right")}>{c.label}</th>)}</tr></thead>
        <tbody>{v.rows.map((r, i) => <tr key={i} className="border-b border-border last:border-0 hover:bg-surface-hover">{v.columns.map((c, k) => (
          <td key={c.key} className={cn("max-w-[22rem] truncate px-4 py-2.5", k === 0 && "font-medium", (c.format === "money" || c.format === "percent") && "tabular text-right")}>
            {k === 0 && r.url ? <Link href={r.url} onClick={onGo} className="hover:text-primary hover:underline">{cell(r[c.key], c.format)}</Link> : cell(r[c.key], c.format)}</td>))}</tr>)}</tbody>
      </table></div>
    </section>
  );
}
function DetailView({ v, onGo }: { v: Extract<AiView, { type: "detail" }>; onGo: () => void }) {
  return (
    <section className={cn(PANEL, "p-4 sm:p-5")}>
      <header className="flex flex-wrap items-center gap-2"><h3 className="text-lg font-semibold tracking-tight">{v.title}</h3>{v.entity && <Badge>{pretty(v.entity)}</Badge>}
        {v.url && <Link href={v.url} onClick={onGo} className="ml-auto inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline">Open in CRM <ArrowUpRight className="size-3.5" /></Link>}</header>
      <dl className="mt-3 grid gap-x-6 gap-y-2.5 text-[0.8125rem] sm:grid-cols-2 lg:grid-cols-3">{v.fields.map((f) => <div key={f.label} className={cn("min-w-0", f.label === "Notes" && "sm:col-span-2 lg:col-span-3")}><dt className="text-xs text-fg-muted">{f.label}</dt><dd className="break-words font-medium">{cell(f.value, f.format)}</dd></div>)}</dl>
      {(v.activity.length > 0 || v.notes.length > 0) && <div className="mt-4 grid gap-4 border-t border-border pt-3 sm:grid-cols-2">
        {v.activity.length > 0 && <div><p className="mb-1.5 text-xs font-semibold text-fg-muted">Latest activity</p><ul className="space-y-1.5 text-[0.8125rem]">{v.activity.map((a, i) => <li key={i} className="flex justify-between gap-3"><span className="min-w-0 truncate">{a.title}</span><span className="shrink-0 text-xs text-fg-subtle">{formatDate(a.when)}</span></li>)}</ul></div>}
        {v.notes.length > 0 && <div><p className="mb-1.5 text-xs font-semibold text-fg-muted">Notes</p><ul className="space-y-1.5 text-[0.8125rem]">{v.notes.map((n, i) => <li key={i} className="line-clamp-3 whitespace-pre-wrap">{n}</li>)}</ul></div>}</div>}
    </section>
  );
}
function StatsView({ v }: { v: Extract<AiView, { type: "stats" }> }) {
  return (
    <section><h3 className="mb-2 text-xs font-semibold text-fg-muted">{v.title}</h3>
      <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3">{v.items.map((s) => <div key={s.label} className={cn(PANEL, "px-4 py-3")}><p className="text-xs text-fg-muted">{s.label}</p><p className="tabular mt-0.5 text-xl font-semibold tracking-tight">{cell(s.value, s.format)}</p></div>)}</div>
    </section>
  );
}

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
              <NativeSelect aria-label="Language you speak" value={voice.lang} onChange={(e) => voice.setLang(e.target.value as VoiceLang)} className="h-8 w-[6.25rem] text-xs">{LANGS.map((l) => <option key={l.value} value={l.value}>{l.label}</option>)}</NativeSelect>
              <Button type="button" size="icon-sm" variant="ghost" aria-pressed={voice.muted} aria-label={voice.muted ? "Read answers aloud" : "Stop reading answers aloud"} title={voice.muted ? "Answers are silent. Tap to hear them." : "Answers are read aloud. Tap to silence."} onClick={() => voice.setMuted(!voice.muted)}>{voice.muted ? <VolumeX /> : <Volume2 />}</Button>
            </div>
            <div className="pointer-events-auto flex items-center gap-1 opacity-60 transition-opacity focus-within:opacity-100 hover:opacity-100">
              <Button type="button" size="icon-sm" variant="ghost" aria-label="Type instead" title="Type instead" onClick={onText}><Keyboard /></Button>
              <Button type="button" size="icon-sm" variant="ghost" aria-label="Close voice assistant" title="Close (Esc)" onClick={onClose}><X /></Button>
            </div>
          </div>
          <div className={cn("mx-auto flex w-full max-w-4xl flex-1 flex-col items-center px-4 pb-10", !has && "justify-center")}>
            <motion.button layout type="button" onClick={voice.tap} disabled={phase === "thinking"} transition={{ type: "spring", stiffness: 210, damping: 26 }}
              aria-label={phase === "speaking" ? "Interrupt and talk" : phase === "listening" ? "Listening" : phase === "thinking" ? "Thinking" : "Talk to the assistant"}
              className={cn("shrink-0 rounded-full outline-none focus-visible:ring-4 focus-visible:ring-[var(--ring)]", has ? "w-[8.5rem] sm:w-40" : "w-[min(74vw,58vh,27rem)]")}>
              <DotSphere phase={phase} className="w-full" />
            </motion.button>
            <div aria-live="polite" className={cn("w-full text-center", has ? "mt-1" : "mt-2 min-h-14")}>
              {voice.supported ? <>
                {line && <p className="mx-auto max-w-2xl text-lg font-medium leading-snug text-fg sm:text-xl">{line}</p>}
                {!voice.interim && result && <><p className="mx-auto max-w-2xl text-xs text-fg-subtle">“{result.said}”</p><p className="mx-auto mt-1.5 max-w-2xl whitespace-pre-wrap text-base leading-relaxed text-fg sm:text-lg">{result.answer}</p></>}
                {voice.error ? <p role="alert" className="mx-auto mt-2 max-w-md text-sm text-danger">{voice.error}</p>
                  : waiting === "voice" ? <p className="mt-2 text-sm text-fg-muted">Say <b className="font-semibold text-fg">yes</b> to go ahead or <b className="font-semibold text-fg">no</b> to cancel.</p>
                  : waiting === "tap" ? <p className="mt-2 text-sm text-warning">This change needs a tap: check the card and press Approve.</p> : null}
              </> : <div className="mx-auto max-w-sm space-y-3"><p className="text-sm text-fg-muted">This browser can&apos;t listen. Voice works in Chrome, Edge and Safari.</p><Button variant="secondary" onClick={onText}><Keyboard /> Type instead</Button></div>}
            </div>
            {result && <motion.div key={result.said + result.answer} initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.25 }} className="mt-5 w-full"><Results r={result} onGo={onClose} /></motion.div>}
          </div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
/** The answer as words on the screen: the lists and links are shown properly underneath, so the markdown marks go. */
function plain(s: string) { return s.replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1").replace(/^\s*[-*•]\s.*$/gm, "").replace(/^\s*\d+[.)]\s.*$/gm, "").replace(/[*_`#|]+/g, "").replace(/\n{2,}/g, "\n").trim(); }
