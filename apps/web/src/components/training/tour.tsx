"use client";
import { ArrowLeft, ArrowRight, Hand, X } from "lucide-react";
import { usePathname, useRouter } from "next/navigation";
import * as React from "react";
import { createPortal } from "react-dom";
import { Button, cn, useToast } from "@crm/ui";
import { useAccess } from "@/lib/queries";
import { useUI } from "../shell/ui-context";
import { type Flow, getFlow } from "./flows";

type Running = { flow: Flow; i: number; returnTo?: string; onEnd?: (finished: boolean) => void };
type Ctx = { running: boolean; start: (key: string, opts?: { returnTo?: string; onEnd?: (finished: boolean) => void }) => boolean };
const TourCtx = React.createContext<Ctx>({ running: false, start: () => false });
export const useTour = () => React.useContext(TourCtx);

const PAD = 6;
const WAIT_MS = 4000; // how long a step looks for its thing (the next page may still be loading)

function visible(el: Element) {
  const r = el.getBoundingClientRect();
  if (!r.width || !r.height) return false;
  const st = getComputedStyle(el);
  return st.visibility !== "hidden" && st.display !== "none" && Number(st.opacity) > 0.05;
}
function find(target?: string): HTMLElement | null {
  if (!target) return null;
  for (const t of target.split(",").map((x) => x.trim())) {
    const sel = t === "dialog" ? '[role="dialog"][data-state="open"]' : `[data-tour="${t}"]`;
    const el = Array.from(document.querySelectorAll<HTMLElement>(sel)).find(visible);
    if (el) return el;
  }
  return null;
}

/** Runs one flow at a time over the real screens: dims everything but the highlighted thing and shows a card beside it. */
export function TourProvider({ children }: { children: React.ReactNode }) {
  const { me, can } = useAccess(); const role = me?.role?.key ?? "sales_rep";
  const router = useRouter(); const ui = useUI(); const toast = useToast();
  const [run, setRunState] = React.useState<Running | null>(null);
  const ref = React.useRef<Running | null>(null);
  // counts as still running until the page it goes back to has opened, so nothing else sends the person away meanwhile
  const [returning, setReturning] = React.useState<string | null>(null);
  const path = usePathname();
  React.useEffect(() => { if (returning && path === returning) setReturning(null); }, [path, returning]);
  const setRun = (r: Running | null) => { ref.current = r; setRunState(r); };

  const end = React.useCallback((finished: boolean) => {
    const r = ref.current;
    if (!r) return;
    setRun(null);
    if (r.flow.practice) ui.closeCreate();
    r.onEnd?.(finished);
    if (r.returnTo) { setReturning(r.returnTo.split("?")[0]); router.push(r.returnTo); }
  }, [router, ui]); // eslint-disable-line react-hooks/exhaustive-deps
  const start = React.useCallback<Ctx["start"]>((key, opts) => {
    const flow = getFlow(key, { role, can });
    if (!flow || !flow.steps.length) return false;
    setRun({ flow, i: 0, ...opts });
    return true;
  }, [role, can]); // eslint-disable-line react-hooks/exhaustive-deps
  const go = React.useCallback((d: number) => {
    const r = ref.current;
    if (!r) return;
    const i = r.i + d;
    if (i >= r.flow.steps.length) end(true);
    else setRun({ ...r, i: Math.max(0, i) });
  }, [end]); // eslint-disable-line react-hooks/exhaustive-deps

  // Practice: a form saved during a walkthrough is caught here, before the page sees it, so nothing is sent.
  React.useEffect(() => {
    if (!run?.flow.practice) return;
    const onSubmit = (e: Event) => {
      e.preventDefault(); e.stopImmediatePropagation();
      toast.success("Well done", "That was practice, so nothing was saved.");
      end(true);
    };
    document.addEventListener("submit", onSubmit, true);
    return () => document.removeEventListener("submit", onSubmit, true);
  }, [run?.flow.practice, toast, end]);

  const value = React.useMemo(() => ({ running: !!run || !!returning, start }), [run, returning, start]);
  return (
    <TourCtx.Provider value={value}>
      {children}
      {run && <Spotlight key={`${run.flow.key}-${run.i}`} run={run} onNext={() => go(1)} onBack={() => go(-1)} onClose={() => end(false)} />}
    </TourCtx.Provider>
  );
}

type Box = { top: number; left: number; width: number; height: number };

function Spotlight({ run, onNext, onBack, onClose }: { run: Running; onNext: () => void; onBack: () => void; onClose: () => void }) {
  const step = run.flow.steps[run.i]; const n = run.flow.steps.length;
  const isTour = run.flow.key === "tour";
  const [el, setEl] = React.useState<HTMLElement | null>(null);
  const [missing, setMissing] = React.useState(false);
  const [box, setBox] = React.useState<Box | null>(null);
  const [vw, setVw] = React.useState({ w: 1024, h: 768 });
  const card = React.useRef<HTMLDivElement>(null);
  const [cardH, setCardH] = React.useState(180);

  const router = useRouter();
  React.useEffect(() => { if (step.route && window.location.pathname !== step.route) router.push(step.route); }, [step.route, router]);

  // Look for the step's thing until it shows up; an optional step that never shows is skipped.
  React.useEffect(() => {
    if (!step.target) return;
    const t0 = Date.now(); let scrolled = false;
    const id = window.setInterval(() => {
      const found = find(step.target);
      if (found) {
        if (!scrolled) { scrolled = true; const r = found.getBoundingClientRect(); if (r.top < 80 || r.bottom > window.innerHeight - 120) found.scrollIntoView({ block: "center", behavior: "smooth" }); }
        setEl((cur) => (cur === found ? cur : found)); setMissing(false);
      } else if (Date.now() - t0 > WAIT_MS) {
        window.clearInterval(id);
        if (step.optional) onNext(); else { setEl(null); setMissing(true); }
      }
    }, 120);
    return () => window.clearInterval(id);
  }, [step.target]); // eslint-disable-line react-hooks/exhaustive-deps

  // Follow the thing as the page scrolls, resizes or animates.
  React.useEffect(() => {
    let raf = 0;
    const tick = () => {
      setVw((v) => (v.w === window.innerWidth && v.h === window.innerHeight ? v : { w: window.innerWidth, h: window.innerHeight }));
      if (el && el.isConnected) {
        const r = el.getBoundingClientRect();
        setBox((b) => (b && b.top === r.top && b.left === r.left && b.width === r.width && b.height === r.height ? b : { top: r.top, left: r.left, width: r.width, height: r.height }));
      } else setBox(null);
      if (card.current) setCardH(card.current.offsetHeight);
      raf = requestAnimationFrame(tick);
    };
    tick();
    return () => cancelAnimationFrame(raf);
  }, [el]);

  // A click step moves on when the person presses the highlighted thing (the click itself still goes through).
  React.useEffect(() => {
    if (!step.click || !el) return;
    // pointerdown too: menus open on it and then switch pointer events off, so their click never reaches the button
    let moved = false;
    const onPress = (e: Event) => { if (!moved && el.contains(e.target as Node)) { moved = true; window.setTimeout(onNext, 60); } };
    document.addEventListener("pointerdown", onPress, true);
    document.addEventListener("click", onPress, true);
    return () => { document.removeEventListener("pointerdown", onPress, true); document.removeEventListener("click", onPress, true); };
  }, [step.click, el, onNext]);

  React.useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") { e.stopPropagation(); onClose(); }
      else if (e.key === "ArrowRight" && !step.click && !step.practice) onNext();
      else if (e.key === "ArrowLeft" && run.i > 0) onBack();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [step, run.i, onNext, onBack, onClose]);

  const waiting = !!step.target && !box && !missing;
  const hole = box && { top: box.top - PAD, left: box.left - PAD, width: box.width + PAD * 2, height: box.height + PAD * 2 };
  const open = !!hole && (step.click || step.practice); // only these let the highlighted thing be pressed

  // Where the card goes: beside the thing on a computer; on a phone, at the bottom (or the top, when the thing is low down).
  const W = Math.min(360, vw.w - 32); const phone = vw.w < 640;
  let pos: React.CSSProperties;
  if (!hole || step.practice && phone) pos = phone ? { left: 16, right: 16, bottom: `calc(16px + env(safe-area-inset-bottom))` } : { left: (vw.w - W) / 2, top: Math.max(24, (vw.h - cardH) / 2), width: W };
  else if (phone) pos = hole.top + hole.height / 2 > vw.h / 2 ? { left: 16, right: 16, top: `calc(16px + env(safe-area-inset-top))` } : { left: 16, right: 16, bottom: `calc(16px + env(safe-area-inset-bottom))` };
  else {
    const below = hole.top + hole.height + 12; const above = hole.top - 12 - cardH;
    const right = hole.left + hole.width + 12;
    const left = Math.min(Math.max(16, hole.left + hole.width / 2 - W / 2), vw.w - W - 16);
    if (step.practice) pos = { left: Math.max(16, hole.left - W - 16), top: Math.max(16, Math.min(hole.top + 24, vw.h - cardH - 16)), width: W }; // beside the form, never over it
    else if (hole.height > vw.h * 0.5 && right + W < vw.w - 16) pos = { left: right, top: Math.max(16, Math.min(hole.top, vw.h - cardH - 16)), width: W };
    else if (below + cardH < vw.h - 16) pos = { left, top: below, width: W };
    else if (above > 16) pos = { left, top: above, width: W };
    else pos = { left: Math.min(right, vw.w - W - 16), top: Math.max(16, Math.min(hole.top, vw.h - cardH - 16)), width: W };
  }

  const dim = "fixed bg-black/55 dark:bg-black/65";
  // The overlay must stay clickable even while a menu or a panel has switched pointer events off for the rest of the page.
  return createPortal(
    <div className="fixed inset-0 z-[150]" style={{ pointerEvents: "none" }} data-tour-overlay>
      {hole ? (
        <>
          <div className={dim} style={{ pointerEvents: "auto", top: 0, left: 0, right: 0, height: Math.max(0, hole.top) }} onClick={(e) => e.stopPropagation()} />
          <div className={dim} style={{ pointerEvents: "auto", top: hole.top + hole.height, left: 0, right: 0, bottom: 0 }} />
          <div className={dim} style={{ pointerEvents: "auto", top: hole.top, left: 0, width: Math.max(0, hole.left), height: hole.height }} />
          <div className={dim} style={{ pointerEvents: "auto", top: hole.top, left: hole.left + hole.width, right: 0, height: hole.height }} />
          <div aria-hidden className={cn("fixed rounded-xl ring-2 ring-primary ring-offset-2 ring-offset-transparent transition-all duration-200", step.click && "animate-[pulse_1.6s_ease-in-out_infinite] motion-reduce:animate-none")}
            style={{ ...hole, pointerEvents: open ? "none" : "auto" }} />
        </>
      ) : <div className={dim} style={{ pointerEvents: "auto", inset: 0 }} />}

      <div ref={card} role="dialog" aria-modal="false" aria-labelledby="tour-title" aria-describedby="tour-body"
        className="glass-pop fixed rounded-2xl border border-border p-4 shadow-lg transition-[top,left] duration-200" style={{ ...pos, pointerEvents: "auto", maxWidth: phone ? undefined : W }}>
        <div className="flex items-start justify-between gap-3">
          <p className="text-xs font-medium text-fg-subtle tabular">{run.flow.title} · {run.i + 1} of {n}</p>
          <button type="button" onClick={onClose} aria-label={isTour ? "Skip tour" : "Stop"} className="-m-1 rounded-full p-1 text-fg-subtle hover:text-fg"><X className="size-4" /></button>
        </div>
        <h2 id="tour-title" className="mt-1 text-base font-semibold">{step.title}</h2>
        <p id="tour-body" className="mt-1 text-sm text-fg-muted">{missing ? "This isn't on your screen right now. Press Next to carry on." : waiting ? "One moment…" : step.body}</p>
        {(step.click || step.practice) && !missing && !waiting && <p className="mt-2 flex items-center gap-1.5 text-[0.8125rem] font-medium text-primary"><Hand className="size-4" />{step.practice ? "Your turn. Nothing will be saved." : "Your turn: press the highlighted button."}</p>}
        <div className="mt-3 flex items-center gap-2">
          <div className="mr-auto flex gap-1" aria-hidden>{run.flow.steps.map((_, i) => <span key={i} className={cn("h-1.5 rounded-full transition-all", i === run.i ? "w-4 bg-primary" : "w-1.5 bg-border-strong")} />)}</div>
          {run.i > 0 && !step.practice && <Button size="sm" variant="ghost" onClick={onBack} aria-label="Back"><ArrowLeft /></Button>}
          {step.practice ? <Button size="sm" variant="secondary" onClick={onNext}>Finish</Button>
            : step.click && !missing ? <Button size="sm" variant="ghost" onClick={onNext}>Skip step</Button>
            : <Button size="sm" onClick={onNext} autoFocus>{run.i === n - 1 ? "Done" : <>Next <ArrowRight /></>}</Button>}
        </div>
        {isTour && run.i < n - 1 && <button type="button" onClick={onClose} className="mt-2 text-xs font-medium text-fg-subtle hover:text-fg">Skip tour</button>}
      </div>
    </div>,
    document.body,
  );
}
