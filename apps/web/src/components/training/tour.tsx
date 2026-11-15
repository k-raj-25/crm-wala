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
const WAIT_MS = 8000; // how long a step looks for its thing (the next page may still be loading)

function visible(el: Element) {
  const r = el.getBoundingClientRect();
  if (!r.width || !r.height) return false;
  const st = getComputedStyle(el);
  return st.visibility !== "hidden" && st.display !== "none" && Number(st.opacity) > 0.05;
}
function find(target?: string): HTMLElement | null {
  if (!target) return null;
  for (const t of target.split(",").map((x) => x.trim())) {
    if (t.startsWith("nav-")) window.dispatchEvent(new CustomEvent("crm:reveal-nav", { detail: t })); // opens its folded menu section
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
      {run && <Spotlight key={run.flow.key} run={run} onNext={() => go(1)} onBack={() => go(-1)} onClose={() => end(false)} />}
    </TourCtx.Provider>
  );
}

type Box = { top: number; left: number; width: number; height: number };
type Anchor = "bottom" | "top" | "left" | "right";

const PAD_ = PAD;
const CARD_W = 384;
const GAP = 16;

/** Where the card sits. Only a few fixed spots, so it never wanders: bottom centre normally; the top when the highlighted
 *  thing is down there; and on a wide screen, the bottom corner beside a tall panel (like the add-lead form) that fills both. */
function placeCard(hole: Box | null, vw: { w: number; h: number }, cardH: number, phone: boolean): { anchor: Anchor; style: React.CSSProperties } {
  const w = phone ? vw.w - GAP * 2 : Math.min(CARD_W, vw.w - GAP * 2);
  const centre = (vw.w - w) / 2;
  const spots: Record<Anchor, Box> = {
    bottom: { left: centre, top: vw.h - cardH - (phone ? 24 : GAP * 2), width: w, height: cardH },
    top: { left: centre, top: phone ? 24 : GAP * 2, width: w, height: cardH },
    left: { left: GAP * 2, top: vw.h - cardH - GAP * 2, width: w, height: cardH },
    right: { left: vw.w - w - GAP * 2, top: vw.h - cardH - GAP * 2, width: w, height: cardH },
  };
  const covers = (a: Box) => {
    if (!hole) return 0;
    const x = Math.max(0, Math.min(a.left + a.width, hole.left + hole.width + 8) - Math.max(a.left, hole.left - 8));
    const y = Math.max(0, Math.min(a.top + a.height, hole.top + hole.height + 8) - Math.max(a.top, hole.top - 8));
    return x * y;
  };
  const order: Anchor[] = phone ? ["bottom", "top"] : ["bottom", "top", ...(hole && hole.left + hole.width / 2 > vw.w / 2 ? ["left", "right"] as Anchor[] : ["right", "left"] as Anchor[])];
  const anchor = order.find((a) => covers(spots[a]) === 0) ?? order.slice(0, 2).sort((a, b) => covers(spots[a]) - covers(spots[b]))[0];
  const b = spots[anchor];
  return { anchor, style: { left: b.left, top: Math.max(GAP, b.top), width: b.width } };
}

/** The part of `el` you can actually see: cut to any scrolling box around it (a wide table) and to the window. */
function seen(el: HTMLElement, clips: HTMLElement[]): Box {
  const r = el.getBoundingClientRect();
  let l = r.left, t = r.top, rt = r.right, b = r.bottom;
  for (const c of clips) { const k = c.getBoundingClientRect(); l = Math.max(l, k.left); t = Math.max(t, k.top); rt = Math.min(rt, k.right); b = Math.min(b, k.bottom); }
  const m = 10; l = Math.max(l, m); t = Math.max(t, m); rt = Math.min(rt, window.innerWidth - m); b = Math.min(b, window.innerHeight - m);
  return { left: l, top: t, width: Math.max(0, rt - l), height: Math.max(0, b - t) };
}
function clipsOf(el: HTMLElement) {
  const out: HTMLElement[] = [];
  for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
    const st = getComputedStyle(p);
    if (/(auto|scroll|hidden|clip)/.test(st.overflowX + st.overflowY)) out.push(p);
  }
  return out;
}

function Spotlight({ run, onNext, onBack, onClose }: { run: Running; onNext: () => void; onBack: () => void; onClose: () => void }) {
  const step = run.flow.steps[run.i]; const n = run.flow.steps.length; const last = run.i === n - 1;
  const isTour = run.flow.key === "tour";
  // No going back to a step the person has already pressed through (its button is usually on the page they just left).
  const canBack = run.i > 0 && !step.practice && !run.flow.steps[run.i - 1].click;
  // The highlight stays mounted from step to step and moves from the last thing to the next one. `found` is the last thing
  // found, and for which step; it stays lit until the next step's thing turns up.
  const [found, setFound] = React.useState<{ el: HTMLElement; i: number } | null>(null);
  const el = found?.i === run.i ? found.el : null;
  const [missing, setMissing] = React.useState(false);
  const [box, setBox] = React.useState<Box | null>(null);
  const [moving, setMoving] = React.useState(false); // animate only when going to a new thing, not while following a scroll
  const [vw, setVw] = React.useState(() => ({ w: typeof window === "undefined" ? 1024 : window.innerWidth, h: typeof window === "undefined" ? 768 : window.innerHeight }));
  const card = React.useRef<HTMLDivElement>(null);
  const [cardH, setCardH] = React.useState(190);
  const phone = vw.w < 640;

  const router = useRouter();
  React.useEffect(() => { if (step.route && window.location.pathname !== step.route) router.push(step.route); }, [step.route, router]);

  // Look for the step's thing until it shows up; an optional step that never shows is skipped.
  React.useEffect(() => {
    setMissing(false);
    if (!step.target) { setFound(null); return; }
    const t0 = Date.now(); let scrolled = false; let gone = 0;
    // An item in a menu the person opened: if the menu closes (they clicked elsewhere), go back a step to open it again.
    const reopen = step.click && run.i > 0 && run.flow.steps[run.i - 1].click;
    const id = window.setInterval(() => {
      const f = find(step.target);
      if (!f && scrolled && reopen) {
        if (!gone) gone = Date.now();
        else if (Date.now() - gone > 400) { window.clearInterval(id); onBack(); }
        return;
      }
      gone = 0;
      if (f) {
        if (!scrolled) {
          scrolled = true;
          const r = f.getBoundingClientRect();
          // jump (not smooth-scroll) so the highlight makes one clean move to where the thing ends up
          if (r.top < 90 || r.bottom > window.innerHeight - 220) f.scrollIntoView({ block: "center", behavior: "auto" });
        }
        setFound((cur) => (cur?.el === f && cur.i === run.i ? cur : { el: f, i: run.i }));
      } else if (Date.now() - t0 > WAIT_MS) {
        window.clearInterval(id);
        if (step.optional) onNext(); else { setFound(null); setMissing(true); }
      }
    }, 100);
    return () => window.clearInterval(id);
  }, [run.i]); // eslint-disable-line react-hooks/exhaustive-deps

  // Glide for a moment whenever the step or its thing changes (a page can take a while to open).
  React.useEffect(() => {
    setMoving(true);
    const t = window.setTimeout(() => setMoving(false), 600);
    return () => window.clearTimeout(t);
  }, [run.i, found?.el, missing]);

  // Follow the thing as the page scrolls, resizes or animates.
  React.useEffect(() => {
    let raf = 0;
    const clips = found?.el ? clipsOf(found.el) : [];
    const tick = () => {
      setVw((v) => (v.w === window.innerWidth && v.h === window.innerHeight ? v : { w: window.innerWidth, h: window.innerHeight }));
      const t = found?.el;
      if (t && t.isConnected) {
        const r = seen(t, clips);
        setBox((b) => (b && b.top === r.top && b.left === r.left && b.width === r.width && b.height === r.height ? b : { top: r.top, left: r.left, width: r.width, height: r.height }));
      } else setBox(null);
      if (card.current) { const h = card.current.offsetHeight; setCardH((c) => (Math.abs(c - h) > 2 ? h : c)); }
      raf = requestAnimationFrame(tick);
    };
    tick();
    return () => cancelAnimationFrame(raf);
  }, [found?.el]);

  // A click step moves on when the person presses the highlighted thing (the click itself still goes through).
  React.useEffect(() => {
    if (!step.click || !el) return;
    // Move on at the click, so a link still gets it and opens its page. A menu button is the exception: menus open on
    // pointerdown and then switch pointer events off, so their click never arrives.
    let moved = false;
    const menu = !!el.closest("[aria-haspopup]");
    const onPress = (e: Event) => {
      if (moved || !el.contains(e.target as Node) || (e.type === "pointerdown" && !menu)) return;
      moved = true; window.setTimeout(onNext, 60);
    };
    document.addEventListener("pointerdown", onPress, true);
    document.addEventListener("click", onPress, true);
    return () => { document.removeEventListener("pointerdown", onPress, true); document.removeEventListener("click", onPress, true); };
  }, [step.click, el, onNext]);

  React.useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") { e.stopPropagation(); onClose(); }
      else if (e.key === "ArrowRight" && !step.click && !step.practice) onNext();
      else if (e.key === "ArrowLeft" && canBack) onBack();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [step, canBack, onNext, onBack, onClose]);

  const waiting = !!step.target && !el && !missing;
  const hole = el && box ? { top: box.top - PAD_, left: box.left - PAD_, width: box.width + PAD_ * 2, height: box.height + PAD_ * 2 } : null;
  const lit = hole ?? (box && waiting ? { top: box.top - PAD_, left: box.left - PAD_, width: box.width + PAD_ * 2, height: box.height + PAD_ * 2 } : null);
  // With nothing to light (a page still opening, or a step with no target) the window closes up where it last was, so the
  // next one opens from there instead of jumping in from the middle of the screen.
  const last_ = React.useRef<Box | null>(null);
  if (lit) last_.current = lit;
  const from = last_.current;
  const shape = lit ?? (from ? { top: from.top + from.height / 2, left: from.left + from.width / 2, width: 0, height: 0 } : { top: vw.h / 2, left: vw.w / 2, width: 0, height: 0 });
  const ring = !!lit && lit.width * lit.height < vw.w * vw.h * 0.35; // a big panel (the add-lead form) is just left undimmed
  const radius = lit ? Math.min(8, Math.max(5, Math.min(lit.width, lit.height) / 8)) : 8;
  const pass = !!hole && (step.click || step.practice); // only these let the highlighted thing be pressed

  // The card's spot is worked out once the highlight has settled, so it doesn't flip about while the page scrolls.
  const compact = phone && !!step.practice && !missing;
  const [place, setPlace] = React.useState(() => placeCard(null, vw, cardH, phone));
  const want = placeCard(lit, vw, cardH, phone);
  const wantKey = `${want.anchor}|${Math.round(Number(want.style.top))}|${Math.round(Number(want.style.left))}|${Math.round(Number(want.style.width))}`;
  React.useEffect(() => { const t = window.setTimeout(() => setPlace(want), moving ? 120 : 60); return () => window.clearTimeout(t); }, [wantKey]); // eslint-disable-line react-hooks/exhaustive-deps

  const ease = "cubic-bezier(.22,.8,.24,1)";
  // Clicks: four invisible panes around the hole stop clicks on the rest of the page; the hole itself is covered too unless
  // this step wants the person to press the highlighted thing.
  const block = (st: React.CSSProperties) => <div className="fixed" style={{ pointerEvents: "auto", ...st }} />;
  const g = hole ?? shape;
  return createPortal(
    <div className="fixed inset-0 z-[150]" style={{ pointerEvents: "none" }} data-tour-overlay>
      {block({ top: 0, left: 0, width: vw.w, height: Math.max(0, g.top) })}
      {block({ top: g.top + g.height, left: 0, width: vw.w, height: Math.max(0, vw.h - g.top - g.height) })}
      {block({ top: g.top, left: 0, width: Math.max(0, g.left), height: g.height })}
      {block({ top: g.top, left: g.left + g.width, width: Math.max(0, vw.w - g.left - g.width), height: g.height })}
      {!pass && hole && block({ ...hole })}

      {/* One soft cut-out: a rounded-[2px] window in the dimmed page, with a thin ring and a faint glow. */}
      <div aria-hidden className="fixed" style={{
        ...shape, borderRadius: radius, pointerEvents: "none",
        boxShadow: `0 0 0 200vmax var(--tour-dim)${ring ? ", 0 0 0 2px var(--tour-ring), 0 0 0 7px var(--tour-glow)" : ""}`,
        transition: moving ? `top .45s ${ease}, left .45s ${ease}, width .45s ${ease}, height .45s ${ease}, border-radius .45s ${ease}, box-shadow .3s ease` : "box-shadow .3s ease",
      }} />

      {compact ? (
        // On a phone the practice form fills the screen, so the card shrinks to a slim bar above it.
        <div ref={card} key="compact" role="dialog" aria-modal="false" aria-labelledby="tour-title"
          className="tour-card glass-pop fixed flex items-center gap-2.5 rounded-full border border-border py-1.5 pl-4 pr-1.5 shadow-lg" style={{ left: GAP, right: GAP, top: 8, pointerEvents: "auto" }}>
          <Hand className="size-4 shrink-0 text-primary" />
          <p id="tour-title" className="min-w-0 flex-1 truncate text-sm font-medium">Practise · nothing is saved</p>
          <Button size="sm" variant="secondary" onClick={onNext}>Finish</Button>
          <button type="button" onClick={onClose} aria-label="Stop" className="shrink-0 rounded-full p-1.5 text-fg-subtle hover:bg-surface-hover hover:text-fg"><X className="size-4" /></button>
        </div>
      ) : <div ref={card} key={place.anchor} role="dialog" aria-modal="false" aria-labelledby="tour-title" aria-describedby="tour-body"
        className="tour-card glass-pop fixed rounded-2xl border border-border p-4 shadow-lg sm:p-5" style={{ ...place.style, pointerEvents: "auto", ["--glass-blur" as string]: "28px" }}>
        <div className="flex items-center justify-between gap-3">
          <p className="truncate text-xs font-medium text-fg-subtle tabular">{run.flow.title} · {run.i + 1} of {n}</p>
          <button type="button" onClick={onClose} aria-label={isTour ? "Skip tour" : "Stop"} className="-m-1.5 shrink-0 rounded-full p-1.5 text-fg-subtle transition-colors hover:bg-surface-hover hover:text-fg"><X className="size-4" /></button>
        </div>
        <div key={run.i} className="tour-step">
          <h2 id="tour-title" className="mt-1.5 text-base font-semibold">{step.title}</h2>
          <p id="tour-body" className="mt-1 text-sm text-fg-muted">{missing ? "This isn't on your screen right now. Press Next to carry on." : step.body}</p>
          {(step.click || step.practice) && !missing && <p className="mt-2.5 flex items-center gap-1.5 text-[0.8125rem] font-medium text-primary"><Hand className="size-4" />{step.practice ? "Your turn. Nothing will be saved." : waiting ? "One moment…" : "Your turn: press the highlighted button."}</p>}
        </div>
        <div className="mt-4 flex items-center gap-2">
          <div className="mr-auto flex items-center gap-1" aria-hidden>{run.flow.steps.map((_, i) => <span key={i} className={cn("h-1.5 rounded-full transition-all duration-300", i === run.i ? "w-5 bg-primary" : i < run.i ? "w-1.5 bg-primary/40" : "w-1.5 bg-border-strong")} />)}</div>
          {isTour && !last && <Button size="sm" variant="ghost" onClick={onClose}>Skip</Button>}
          {canBack && !isTour && <Button size="sm" variant="ghost" onClick={onBack}><ArrowLeft />Back</Button>}
          {canBack && isTour && <Button size="sm" variant="ghost" onClick={onBack} aria-label="Back"><ArrowLeft /></Button>}
          {step.practice ? <Button size="sm" variant="secondary" onClick={onNext}>Finish</Button>
            : step.click && !missing ? <Button size="sm" variant="ghost" onClick={onNext}>Skip step</Button>
            : <Button size="sm" onClick={onNext} autoFocus>{last ? "Done" : <>Next <ArrowRight /></>}</Button>}
        </div>
      </div>}
      <style>{`
        :root { --tour-dim: rgba(15, 23, 42, 0.52); --tour-ring: var(--primary); --tour-glow: color-mix(in srgb, var(--primary) 20%, transparent); }
        :root.dark { --tour-dim: rgba(2, 6, 23, 0.68); --tour-ring: rgba(255, 255, 255, 0.85); --tour-glow: rgba(255, 255, 255, 0.12); }
        .tour-card { animation: pop-in-glass .24s ${ease} both; } /* frosted, so it moves in without fading */
        .tour-step { animation: fade-in .2s ease both; }
      `}</style>
    </div>,
    document.body,
  );
}
