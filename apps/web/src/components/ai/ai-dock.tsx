"use client";
import { AnimatePresence, motion } from "framer-motion";
import { Maximize2, Plus, Sparkles, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import * as React from "react";
import { Badge, Button, Tooltip, useHotkey, useModKey } from "@crm/ui";
import { MODE_LABEL, useAiFeature, useAiStatus } from "@/lib/ai";
import { Composer, Messages, pageContext, useAiChat } from "./chat";
import { ModeSwitch, VoiceOverlay, onOpenVoiceAssistant, useAssistantMode, useVoice } from "./voice";

export function ModeBadge({ className }: { className?: string }) {
  const s = useAiStatus().data;
  if (!s) return null;
  return <Badge tone={s.mode === "basic" ? "warning" : "primary"} className={className} title={s.model ? `${s.provider_label} · ${s.model}` : s.provider_label}>{MODE_LABEL[s.mode]}</Badge>;
}

const LEAD = ["Log a call: interested, call back Sunday", "Remind me to follow up tomorrow 11am", "Suggest flats for this lead"];
const PROJECT = ["Which flats here are still available?", "Who might want the flats in this project?", "How do I add a tower?"];
const GENERIC = ["What should I do first today?", "Show leads not called in 3 days", "Which source brought the most site visits this month?"];
const chips = (path: string) => /^\/app\/leads\/[0-9a-f-]{36}/.test(path) ? LEAD : /^\/app\/projects\/[0-9a-f-]{36}/.test(path) ? PROJECT : GENERIC;

/* The top bar's Mira button and the assistant talk through this tiny store: the button asks to toggle, the assistant says
   whether it is open (so the button can look pressed). */
const toggleListeners = new Set<() => void>();
let openNow = false; const openListeners = new Set<() => void>();
function setOpenNow(v: boolean) { if (openNow === v) return; openNow = v; openListeners.forEach((f) => f()); }
const useAssistantOpen = () => React.useSyncExternalStore((f) => { openListeners.add(f); return () => { openListeners.delete(f); }; }, () => openNow, () => false);

/** "Mira", the AI assistant's button in the top bar (between Check in and Create). A pill in the theme colour with a light
    running round its edge. Opens the assistant, like ⌘J / Ctrl+J. */
export function MiraButton() {
  const on = useAiFeature("chat"); const mod = useModKey(); const open = useAssistantOpen(); const path = usePathname();
  const { mode } = useAssistantMode();
  if (!on || (path.startsWith("/app/ai") && mode !== "voice")) return null; // the AI page is the assistant itself
  return (
    <Tooltip content="Ask Mira, your AI assistant" shortcut={`${mod} J`} side="bottom">
      <button type="button" className="mira-btn" aria-expanded={open} aria-label={open ? "Close Mira, the AI assistant" : "Open Mira, the AI assistant"} onClick={() => toggleListeners.forEach((f) => f())}>
        <span className="mira-dots" aria-hidden /><Sparkles aria-hidden /><span translate="no" className="max-[400px]:hidden">Mira</span>
      </button>
    </Tooltip>
  );
}

/** The assistant itself (⌘J / Ctrl+J, or the Mira button in the top bar). In Voice, the default, it opens the centre-screen voice view: a sphere of
    dots that listens straight away. In Text it opens the small chat that knows the page you're on. */
export function AiDock() {
  const on = useAiFeature("chat"); const path = usePathname(); const s = useAiStatus().data;
  const [open, setOpen] = React.useState(false); const chat = useAiChat();
  const { mode, setMode } = useAssistantMode(); const isVoice = mode === "voice";
  // Voice has its own conversation, separate from the typed chat. Every time it opens it starts a new one; the old ones are in History.
  const voiceChat = useAiChat(); const voice = useVoice(voiceChat, () => pageContext(path), on && open && isVoice);
  const clearVoice = voice.clear; const wasOpen = React.useRef(false);
  React.useEffect(() => { if (open && isVoice && !wasOpen.current) clearVoice(); wasOpen.current = open && isVoice; }, [open, isVoice, clearVoice]);
  const onAiPage = path.startsWith("/app/ai"); const hidden = !on || (onAiPage && !(open && isVoice)); // the AI page has its own text chat, but Voice opens over it too
  React.useEffect(() => onOpenVoiceAssistant(() => { setMode("voice"); setOpen(true); }), [setMode]);
  const close = React.useCallback(() => setOpen(false), []);
  useHotkey("mod+j", (e) => { if (!on || (onAiPage && !isVoice)) return; e.preventDefault(); setOpen((o) => !o); }, [on, onAiPage, isVoice]);
  React.useEffect(() => { if (!open || isVoice) return; const f = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false); window.addEventListener("keydown", f); return () => window.removeEventListener("keydown", f); }, [open, isVoice]);
  React.useEffect(() => { if (onAiPage && !isVoice) setOpen(false); }, [onAiPage, isVoice]);
  React.useEffect(() => { const f = () => setOpen((o) => !o); toggleListeners.add(f); return () => { toggleListeners.delete(f); }; }, []);
  React.useEffect(() => { setOpenNow(open && !hidden); }, [open, hidden]);
  if (hidden) return null;
  const send = (m: string) => chat.send(m, pageContext(path));
  const panel = open && !isVoice;
  return (
    <>
      <VoiceOverlay open={open && isVoice} voice={voice} onClose={close} onText={() => { setMode("text"); if (onAiPage) setOpen(false); }} />
      <AnimatePresence>
        {panel && (
          <motion.section initial={{ y: 16, scale: 0.98 }} animate={{ y: 0, scale: 1 }} exit={{ opacity: 0, transition: { duration: 0 } }} transition={{ duration: 0.16 }} role="dialog" aria-label="Assistant"
            className="fixed inset-x-3 bottom-[calc(6rem+env(safe-area-inset-bottom))] top-20 z-50 flex flex-col overflow-hidden glass-pop rounded-2xl border border-border shadow-lg md:inset-x-auto md:bottom-auto md:right-6 md:top-[5.25rem] md:h-[min(640px,calc(100dvh-7rem))] md:w-[400px]">
            <header className="flex items-center gap-2 border-b border-border px-4 py-3">
              <Sparkles className="size-4 text-primary" /><h2 className="text-sm font-semibold">Assistant</h2>
              <div className="ml-auto flex items-center gap-0.5">
                <ModeSwitch mode={mode} onChange={setMode} className="mr-1" />
                <Button size="icon-sm" variant="ghost" aria-label="New chat" title="New chat" onClick={chat.reset} disabled={!chat.msgs.length}><Plus /></Button>
                <Button size="icon-sm" variant="ghost" asChild><Link href="/app/ai" aria-label="Open full page" title="Open full page" onClick={() => setOpen(false)}><Maximize2 /></Link></Button>
                <Button size="icon-sm" variant="ghost" aria-label="Close" onClick={() => setOpen(false)}><X /></Button>
              </div>
            </header>
            {s?.mode === "basic" && <p className="border-b border-border bg-warning-soft px-4 py-1.5 text-xs text-warning">Basic mode.{s.can_manage && <> <Link href="/app/settings/ai" className="font-semibold underline" onClick={() => setOpen(false)}>Connect your AI key</Link> for full answers.</>}</p>}
            <div className="min-h-0 flex-1 overflow-y-auto px-4 py-4" aria-live="polite">
              {chat.msgs.length === 0 ? (
                <div className="flex h-full flex-col justify-end gap-2">
                  <p className="mb-1 text-sm text-fg-muted">Ask anything or tell me what to do. I show every change before it happens.</p>
                  {chips(path).map((c) => <button key={c} onClick={() => send(c)} className="rounded-xl border border-border bg-surface px-3 py-2 text-left text-[0.8125rem] hover:border-primary/40 hover:bg-primary-soft/40">{c}</button>)}
                </div>
              ) : <Messages msgs={chat.msgs} busy={chat.busy} compact />}
            </div>
            <div className="border-t border-border bg-surface-2 p-2.5"><Composer onSend={send} busy={chat.busy} autoFocus placeholder="Ask or tell me what to do…" /></div>
          </motion.section>
        )}
      </AnimatePresence>
    </>
  );
}
