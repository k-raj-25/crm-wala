"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BellRing, Check, ExternalLink, MapPin, PhoneCall, Timer, Users } from "lucide-react";
import { useRouter } from "next/navigation";
import { Dialog as D } from "radix-ui";
import * as React from "react";
import { Button, cn, formatDate, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { useAccess } from "@/lib/queries";
import { startNavigation } from "../shell/pending-nav";

export type ReminderKind = "site_visit" | "meeting" | "follow_up" | "task" | "call";
export type ReminderSettings = {
  enabled: boolean; lead_minutes: number; dismiss_after_seconds: number; snooze_minutes: number;
  sound: boolean; sound_name: "chime" | "bell" | "soft"; volume: number; kinds: Record<ReminderKind, boolean>;
};
export type Reminder = {
  key: string; type: ReminderKind; id: string; title: string; at: string; missed: boolean; where: string | null; notes: string | null;
  record: { type: string; id: string; label: string } | null; link: string;
};
type Action = "dismissed" | "snoozed" | "opened" | "done";

const KIND: Record<ReminderKind, { label: string; icon: React.ElementType; tone: string }> = {
  site_visit: { label: "Site visit", icon: MapPin, tone: "bg-success-soft text-success" },
  meeting: { label: "Meeting", icon: Users, tone: "bg-primary-soft text-primary" },
  follow_up: { label: "Follow-up", icon: PhoneCall, tone: "bg-warning-soft text-warning" },
  task: { label: "Task", icon: Check, tone: "bg-info-soft text-info" },
  call: { label: "Scheduled call", icon: PhoneCall, tone: "bg-warning-soft text-warning" },
};
const RECORD: Record<string, string> = { lead: "lead", contact: "client", company: "company", deal: "deal" };

/* ---------- the chime: made with Web Audio, so there is no sound file to load ---------- */

let ctx: AudioContext | null = null;
function audio(): AudioContext | null {
  if (typeof window === "undefined") return null;
  const AC = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (!AC) return null;
  ctx ??= new AC();
  return ctx;
}
/** Browsers only allow sound after the person has clicked or typed on the page once, so wake the audio on the first one. */
export function useUnlockAudio() {
  React.useEffect(() => {
    const unlock = () => { void audio()?.resume().catch(() => {}); };
    window.addEventListener("pointerdown", unlock, { once: true }); window.addEventListener("keydown", unlock, { once: true });
    return () => { window.removeEventListener("pointerdown", unlock); window.removeEventListener("keydown", unlock); };
  }, []);
}

function tone(ac: AudioContext, out: AudioNode, freq: number, start: number, length: number, peak: number, type: OscillatorType = "sine", attack = 0.012) {
  const o = ac.createOscillator(); const g = ac.createGain();
  o.type = type; o.frequency.value = freq;
  g.gain.setValueAtTime(0.0001, start);
  g.gain.exponentialRampToValueAtTime(peak, start + attack);
  g.gain.exponentialRampToValueAtTime(0.0001, start + length);
  o.connect(g).connect(out); o.start(start); o.stop(start + length + 0.05);
}

export function playReminderSound(name: ReminderSettings["sound_name"], volume: number) {
  const ac = audio(); if (!ac) return;
  void ac.resume().catch(() => {});
  const out = ac.createGain(); out.gain.value = Math.max(0.05, Math.min(1, volume / 100)) * 0.22; out.connect(ac.destination);
  const t = ac.currentTime + 0.02;
  if (name === "bell") { // one soft bell strike with two quiet overtones
    tone(ac, out, 784, t, 1.9, 1); tone(ac, out, 1568, t, 1.1, 0.25); tone(ac, out, 2352, t, 0.6, 0.1);
  } else if (name === "soft") { // a single low, rounded note
    tone(ac, out, 523, t, 1.1, 0.9, "triangle", 0.06);
  } else { // chime: two rising notes
    tone(ac, out, 659, t, 1.2, 0.9); tone(ac, out, 880, t + 0.18, 1.5, 0.8);
  }
}

/* ---------- the pop-up ---------- */

function when(r: Reminder, now: number) {
  const mins = Math.round((new Date(r.at).getTime() - now) / 60_000);
  if (mins <= -1) return `${-mins} min ago`;
  if (mins < 1) return "now";
  if (mins < 60) return `in ${mins} min`;
  return `in ${Math.floor(mins / 60)} h ${mins % 60 ? `${mins % 60} min` : ""}`.trim();
}

/** Counts only while the tab is in front, so the lock can't be waited out in another tab. */
function useLock(key: string, seconds: number) {
  const [left, setLeft] = React.useState(seconds);
  React.useEffect(() => {
    setLeft(seconds);
    if (seconds <= 0) return;
    let rest = seconds * 1000, last = Date.now();
    const id = window.setInterval(() => {
      const now = Date.now();
      if (document.visibilityState === "visible") rest -= now - last;
      last = now;
      setLeft(Math.max(0, Math.ceil(rest / 1000)));
      if (rest <= 0) window.clearInterval(id);
    }, 200);
    return () => window.clearInterval(id);
  }, [key, seconds]);
  return left;
}

function LockRing({ left, total }: { left: number; total: number }) {
  const r = 10.5, c = 2 * Math.PI * r, frac = total ? left / total : 0;
  return (
    <span className="relative grid size-6 shrink-0 place-items-center" aria-hidden>
      {/* !size-full: buttons shrink every svg inside them to 16px */}
      <svg viewBox="0 0 24 24" className="absolute inset-0 !size-full -rotate-90"><circle cx="12" cy="12" r={r} fill="none" stroke="currentColor" strokeOpacity={0.25} strokeWidth="2" />
        <circle cx="12" cy="12" r={r} fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeDasharray={c} strokeDashoffset={c * (1 - frac)} className="transition-[stroke-dashoffset] duration-200 ease-linear" /></svg>
      <span className="tabular text-[0.6875rem] font-semibold leading-none">{left}</span>
    </span>
  );
}

export function ReminderDialog({ r, settings, index, count, onAction, busy }: {
  r: Reminder; settings: ReminderSettings; index: number; count: number; onAction: (a: Action) => void; busy?: Action | null;
}) {
  const k = KIND[r.type]; const Icon = k.icon;
  const left = useLock(r.key, settings.dismiss_after_seconds); const locked = left > 0;
  const [now, setNow] = React.useState(() => Date.now());
  React.useEffect(() => { const id = window.setInterval(() => setNow(Date.now()), 15_000); return () => window.clearInterval(id); }, []);
  const isTask = r.type === "task" || r.type === "follow_up";
  return (
    <D.Root open>
      <D.Portal>
        <D.Overlay className="anim-overlay fixed inset-0 z-[70] bg-[var(--overlay)] backdrop-blur-[3px]" />
        <D.Content aria-describedby="reminder-when" onOpenAutoFocus={(e) => { e.preventDefault(); (e.currentTarget as HTMLElement).focus(); }} onEscapeKeyDown={(e) => e.preventDefault()} onPointerDownOutside={(e) => e.preventDefault()} onInteractOutside={(e) => e.preventDefault()}
          className="anim-dialog glass-pop fixed left-1/2 top-1/2 z-[70] w-[calc(100vw-24px)] max-w-md -translate-x-1/2 -translate-y-1/2 rounded-3xl border border-border p-5 shadow-lg focus:outline-none sm:p-6">
          <div className="flex items-center gap-3">
            <span className={cn("grid size-11 shrink-0 place-items-center rounded-2xl", k.tone)}><BellRing className="reminder-bell size-5" /></span>
            <div className="min-w-0 flex-1">
              <p id="reminder-when" className={cn("text-[0.8125rem] font-semibold", r.missed ? "text-danger" : "text-fg-muted")}>
                <Icon className="mr-1 inline size-3.5 -translate-y-px" />{k.label} {when(r, now)}
              </p>
              <p className="tabular text-xs text-fg-subtle">{formatDate(r.at, "datetime")}</p>
            </div>
            {count > 1 && <span className="tabular shrink-0 rounded-full bg-bg-subtle px-2.5 py-1 text-xs font-medium text-fg-muted">{index + 1} of {count}</span>}
          </div>
          <D.Title className="mt-4 text-xl font-semibold leading-snug tracking-tight">{r.title}</D.Title>
          <div className="mt-2 space-y-1.5 text-sm text-fg-muted">
            {r.record && <p>With <span className="font-medium text-fg">{r.record.label}</span> <span className="text-fg-subtle">({RECORD[r.record.type] ?? r.record.type})</span></p>}
            {r.where && <p className="flex items-start gap-1.5"><MapPin className="mt-0.5 size-3.5 shrink-0" />{r.where}</p>}
            {r.notes && <p className="line-clamp-3 whitespace-pre-line rounded-xl bg-bg-subtle px-3 py-2 text-[0.8125rem]">{r.notes}</p>}
          </div>
          <div className="mt-6 grid grid-cols-2 gap-2">
            <Button onClick={() => onAction("opened")} loading={busy === "opened"} className="col-span-2 sm:col-span-1"><ExternalLink /> Open {r.record ? RECORD[r.record.type] ?? "record" : isTask ? "tasks" : "calendar"}</Button>
            {isTask ? <Button variant="soft" onClick={() => onAction("done")} loading={busy === "done"} className="col-span-2 sm:col-span-1"><Check /> Mark done</Button>
              : <Button variant="secondary" disabled={locked} onClick={() => onAction("snoozed")} loading={busy === "snoozed"} className="col-span-2 sm:col-span-1"><Timer /> Snooze {settings.snooze_minutes} min</Button>}
            {isTask && <Button variant="secondary" disabled={locked} onClick={() => onAction("snoozed")} loading={busy === "snoozed"}><Timer /> Snooze {settings.snooze_minutes} min</Button>}
            <Button variant="ghost" disabled={locked} onClick={() => onAction("dismissed")} loading={busy === "dismissed"} aria-label={locked ? `Dismiss, available in ${left} seconds` : "Dismiss"}
              className={cn("border border-border", !isTask && "col-span-2")}>
              {locked ? <><LockRing left={left} total={settings.dismiss_after_seconds} /> Dismiss in {left}s</> : "Dismiss"}
            </Button>
          </div>
        </D.Content>
      </D.Portal>
    </D.Root>
  );
}

/* ---------- what is due, shown one at a time ---------- */

const CHANNEL = "crm-reminders";

export function ReminderPopups() {
  const { me, restricted } = useAccess(); const router = useRouter(); const qc = useQueryClient(); const toast = useToast();
  useUnlockAudio();
  const q = useQuery({
    queryKey: ["reminders-due"], enabled: !!me?.workspace && !restricted, refetchInterval: 30_000, refetchIntervalInBackground: true,
    queryFn: () => api.get<{ settings: ReminderSettings; items: Reminder[] }>("/api/v1/reminders/due"),
  });
  const [handled, setHandled] = React.useState<string[]>([]);
  const [busy, setBusy] = React.useState<Action | null>(null);
  const shownAt = React.useRef<Record<string, number>>({});
  const chimed = React.useRef<Set<string>>(new Set());
  const channel = React.useRef<BroadcastChannel | null>(null);

  // another tab of the same person pressed a button: drop it here too
  React.useEffect(() => {
    if (typeof BroadcastChannel === "undefined") return;
    const ch = new BroadcastChannel(CHANNEL); channel.current = ch;
    ch.onmessage = (e) => { if (e.data?.handled) setHandled((h) => [...h, e.data.handled]); if (e.data?.chimed) chimed.current.add(e.data.chimed); };
    return () => ch.close();
  }, []);

  const settings = q.data?.settings; const items = (q.data?.items ?? []).filter((r) => !handled.includes(r.key));
  const cur = items[0];

  // log it once as shown, and chime for anything new (once across tabs)
  React.useEffect(() => {
    if (!cur || !settings) return;
    if (!shownAt.current[cur.key]) {
      shownAt.current[cur.key] = Date.now();
      void api.post("/api/v1/reminders/log", { type: cur.type, id: cur.id, action: "shown" }).catch(() => {});
    }
    const fresh = items.filter((r) => !chimed.current.has(r.key));
    if (fresh.length) {
      fresh.forEach((r) => chimed.current.add(r.key));
      fresh.forEach((r) => channel.current?.postMessage({ chimed: r.key }));
      if (settings.sound) playReminderSound(settings.sound_name, settings.volume);
    }
  }, [cur?.key, items.length, settings]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!cur || !settings) return null;
  const act = async (a: Action) => {
    setBusy(a);
    const seconds_open = Math.round((Date.now() - (shownAt.current[cur.key] ?? Date.now())) / 1000);
    try {
      if (a === "done") {
        await api.patch(`/api/v1/tasks/${cur.id}`, { status: "completed" });
        qc.invalidateQueries({ queryKey: ["tasks"] }); qc.invalidateQueries({ queryKey: ["tasks-summary-badge"] });
      }
      await api.post("/api/v1/reminders/log", { type: cur.type, id: cur.id, action: a, seconds_open }).catch(() => {});
      setHandled((h) => [...h, cur.key]); channel.current?.postMessage({ handled: cur.key });
      if (a === "opened") { startNavigation(cur.link); router.push(cur.link); }
      if (a === "snoozed") toast.success(`Snoozed for ${settings.snooze_minutes} minutes`);
      if (a === "done") toast.success("Marked done");
    } catch (e) {
      toast.error("Couldn't do that", (e as Error).message);
    } finally { setBusy(null); }
  };
  return <ReminderDialog key={cur.key} r={cur} settings={settings} index={0} count={items.length} onAction={act} busy={busy} />;
}
