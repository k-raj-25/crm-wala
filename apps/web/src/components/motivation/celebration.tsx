"use client";
import { useQuery } from "@tanstack/react-query";
import { Award, Banknote, X } from "lucide-react";
import * as React from "react";
import { formatMoney, formatMoneyCompact, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { useMe } from "@/lib/queries";
import { playCashRegister, useUnlockAudio } from "@/lib/sound";
import { moneyRain } from "./money-rain";

export type MotivationPrefs = { celebrate: boolean; sound: boolean; team_wins: boolean };
/** What the server sends back with a deal that was just won (null when it had been won before and was reopened). */
export type Celebration = {
  deal_id: string; name: string; value: number; currency: string; owner: { id: string; name: string }; mine: boolean;
  lines: string[]; badges: { key: string; title: string }[];
};
type Moment = { key: number; title: string; value: number | null; currency: string; name: string; lines: string[]; badges: { key: string; title: string }[] };
type TeamWin = { id: string; deal_id: string; name: string; value: number; currency: string; owner: { id: string; name: string }; at: string };

const EVENT = "crm:celebrate";
const ON: MotivationPrefs = { celebrate: true, sound: true, team_wins: true };
type Toaster = ReturnType<typeof useToast>;

export function reducedMotion() {
  if (typeof window === "undefined") return true;
  return document.documentElement.dataset.motion === "reduced" || window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/** Money rain, the cash-register sound and a card with the amount. Each part follows the person's switches; the rain is
    left out under Less motion (the card and sound still come). */
export function celebrate(m: Omit<Moment, "key">, prefs: MotivationPrefs = ON) {
  if (typeof window === "undefined" || !prefs.celebrate) return;
  if (!reducedMotion()) moneyRain();
  if (prefs.sound) playCashRegister(60);
  window.dispatchEvent(new CustomEvent<Omit<Moment, "key">>(EVENT, { detail: m }));
}

/** Call after a deal move comes back won. Falls back to the old plain toast when celebrations are off for this person. */
export function celebrateDeal(deal: { name: string; value: number; currency: string; celebration?: Celebration | null }, prefs: MotivationPrefs | undefined, toast: Toaster) {
  const p = prefs ?? ON; const c = deal.celebration;
  if (!c || !p.celebrate) { toast.success(c === null ? "Deal won again" : "Deal won 🎉", `${deal.name} — ${formatMoney(deal.value, deal.currency)}`); return; }
  celebrate({ title: c.mine ? "Deal won" : `Deal won for ${c.owner.name.split(" ")[0]}`, value: c.value, currency: c.currency, name: c.name, lines: c.lines, badges: c.badges }, p);
}

export function useMotivationPrefs(): MotivationPrefs {
  const { data: me } = useMe();
  return me?.workspace?.motivation ?? ON;
}

/** Counts the amount up from zero, quickly, once. Shows it straight away under Less motion. */
function useCountUp(target: number, key: number) {
  const [v, setV] = React.useState(() => (reducedMotion() ? target : 0));
  React.useEffect(() => {
    if (reducedMotion()) { setV(target); return; }
    let raf = 0; const t0 = performance.now(); const D = 900;
    const step = (now: number) => { const k = Math.min(1, (now - t0) / D); setV(target * (1 - Math.pow(1 - k, 3))); if (k < 1) raf = requestAnimationFrame(step); };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [target, key]);
  return v;
}

function MomentCard({ m, onClose }: { m: Moment; onClose: () => void }) {
  const v = useCountUp(m.value ?? 0, m.key);
  return (
    <div className="money-card glass-pop pointer-events-auto relative w-full max-w-sm overflow-hidden rounded-3xl border border-border p-4 shadow-lg sm:p-5">
      <button onClick={onClose} aria-label="Close" className="absolute right-2.5 top-2.5 rounded-full p-1.5 text-fg-subtle hover:bg-surface-hover hover:text-fg"><X className="size-4" /></button>
      <div className="flex items-center gap-3 pr-6">
        <span className="money-coin grid size-12 shrink-0 place-items-center rounded-2xl"><Banknote className="size-6" /></span>
        <div className="min-w-0">
          <p className="text-[0.8125rem] font-semibold text-success">{m.title}</p>
          {m.value != null && m.value > 0 && <p className="tabular text-[1.75rem] font-bold leading-tight tracking-tight" aria-label={formatMoney(m.value, m.currency)}>{formatMoney(Math.round(v), m.currency)}</p>}
          <p className="truncate text-sm text-fg-muted" translate="no">{m.name}</p>
        </div>
      </div>
      {(m.lines.length > 0 || m.badges.length > 0) && (
        <ul className="mt-3 space-y-1.5 border-t border-border pt-3 text-[0.84375rem]">
          {m.lines.map((l) => <li key={l} className="flex gap-2"><span aria-hidden className="text-success">•</span><span>{l}</span></li>)}
          {m.badges.map((b) => <li key={b.key} className="flex items-center gap-2 font-medium"><Award className="size-4 shrink-0 text-[#b7861f]" />New badge: {b.title}</li>)}
        </ul>
      )}
    </div>
  );
}

/** Mounted once in the app shell: shows the celebration card and pops up teammates' fresh wins. */
export function Celebrations() {
  const [m, setM] = React.useState<Moment | null>(null);
  const prefs = useMotivationPrefs();
  useUnlockAudio();
  React.useEffect(() => {
    let n = 0;
    const on = (e: Event) => setM({ ...(e as CustomEvent<Omit<Moment, "key">>).detail, key: ++n });
    window.addEventListener(EVENT, on);
    return () => window.removeEventListener(EVENT, on);
  }, []);
  React.useEffect(() => {
    if (!m) return;
    const id = window.setTimeout(() => setM(null), 6000 + m.lines.length * 800);
    return () => window.clearTimeout(id);
  }, [m]);
  return (
    <>
      <div role="status" aria-live="polite" className="pointer-events-none fixed inset-x-0 top-[max(4.5rem,env(safe-area-inset-top))] z-[86] flex justify-center px-3">
        {m && <MomentCard key={m.key} m={m} onClose={() => setM(null)} />}
      </div>
      {prefs.team_wins && <TeamWins />}
    </>
  );
}

/** Asks every minute (only while the tab is open in front) for deals teammates have just won. It starts from the moment the
    CRM was opened, so a refresh never replays old wins. */
function TeamWins() {
  const toast = useToast();
  const since = React.useRef(new Date().toISOString());
  const seen = React.useRef(new Set<string>());
  const q = useQuery({
    queryKey: ["team-wins"], refetchInterval: 60_000, refetchIntervalInBackground: false, staleTime: 50_000, retry: false,
    queryFn: () => api.get<{ items: TeamWin[]; enabled: boolean }>("/api/v1/motivation/team-wins", { since: since.current }),
  });
  React.useEffect(() => {
    const items = q.data?.items ?? [];
    for (const w of items) {
      if (seen.current.has(w.id)) continue;
      seen.current.add(w.id);
      toast.toast({ tone: "success", title: `${w.owner.name.split(" ")[0]} just won a deal 🎉`, description: `${w.name} — ${formatMoneyCompact(w.value, w.currency)}`, duration: 5500 });
    }
    if (items.length) since.current = items[items.length - 1]!.at;
  }, [q.data, toast]);
  return null;
}
