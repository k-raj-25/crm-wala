"use client";
import { useQueryClient } from "@tanstack/react-query";
import { motion } from "framer-motion";
import { ExternalLink, LogOut, Timer } from "lucide-react";
import * as React from "react";
import { Button, formatDate, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { useMe } from "@/lib/queries";
import { TODAY_KEY, useToday, type Day, type Today } from "./attendance";

const clock = (s: number) => `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;

/** Seconds left, counted from what the server said when the day was last fetched, so a wrong clock on the phone can't shorten it. */
function useSecondsLeft(left: number | undefined, fetchedAt: number) {
  const [now, setNow] = React.useState(() => Date.now());
  const live = !!left && left > 0;
  React.useEffect(() => { if (!live) return; const t = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(t); }, [live, fetchedAt]);
  if (!left) return 0;
  return Math.max(0, Math.ceil(left - (now - fetchedAt) / 1000));
}

/** 99acres time: after the day's first check-in, a rep's CRM stays behind this screen for the minutes the owner set in
    Settings → Attendance: a stopwatch counting up to that time and a button that opens 99acres on the left, the steps to do
    there on the right. When the time is up the CRM opens by itself. */
export function PortalTime() {
  const q = useToday(); const qc = useQueryClient(); const toast = useToast(); const { data: me } = useMe();
  const p = q.data?.portal; const tz = q.data?.timezone;
  const left = useSecondsLeft(p?.locked ? p.seconds_left : 0, q.dataUpdatedAt);
  const was = React.useRef(false);
  React.useEffect(() => {
    if (left > 0) { was.current = true; return; }
    if (!was.current) return;
    was.current = false;
    qc.invalidateQueries({ queryKey: TODAY_KEY });
    toast.success("The CRM is open", "Your 99acres time is done. Have a good day!");
  }, [left > 0]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!p || left <= 0) return null;
  const opened = () => {
    if (p.opened_at) return;
    api.post<Day>("/api/v1/attendance/portal-opened").then((day) => qc.setQueryData<Today>(TODAY_KEY, (t) => t && { ...t, today: day, portal: t.portal && { ...t.portal, opened_at: day.portal_opened_at } })).catch(() => {});
  };
  const logout = async () => { try { await api.post("/api/v1/auth/logout"); } finally { window.location.href = "/login"; } };
  const total = p.minutes * 60;
  const done = Math.min(total, total - left);
  return (
    <div className="fixed inset-0 z-[45] overflow-y-auto bg-[var(--overlay)] backdrop-blur-md" role="dialog" aria-modal="true" aria-labelledby="portal-time-title">
      <div className="flex min-h-full items-center justify-center p-4">
        <motion.div initial={{ opacity: 0, scale: 0.97 }} animate={{ opacity: 1, scale: 1 }} transition={{ duration: 0.2, ease: "easeOut" }}
          className="glass-pop grid w-full max-w-md overflow-hidden rounded-3xl border border-border shadow-lg md:max-w-3xl md:grid-cols-[minmax(0,19rem)_minmax(0,1fr)]">
          <section className="flex flex-col items-center p-6 text-center sm:p-8">
            <h1 id="portal-time-title" className="text-2xl font-semibold tracking-tight">99acres time</h1>
            <p className="mt-1.5 text-[0.875rem] text-fg-muted">{`Your company asks for ${p.minutes} minutes on 99acres after you check in.`}</p>
            <Stopwatch done={done} total={total} />
            <Button size="lg" className="mt-6 w-full" asChild>
              <a href={p.url} target="_blank" rel="noreferrer" onClick={opened}><ExternalLink /> Open 99acres</a>
            </Button>
            {p.opened_at && <p className="mt-2 text-[0.8125rem] text-fg-subtle">{`Opened at ${formatDate(p.opened_at, "time", tz)}. Keep this tab open; it unlocks on its own.`}</p>}
            <div className="mt-5 flex max-w-full items-center justify-center gap-3 text-[0.8125rem] text-fg-subtle">
              <span className="truncate" translate="no">{me?.user.name}</span><span aria-hidden>·</span>
              <button onClick={logout} className="inline-flex shrink-0 items-center gap-1 hover:text-fg"><LogOut className="size-3.5" />Sign out</button>
            </div>
          </section>
          <section className="border-t border-border bg-bg-subtle/60 p-6 sm:p-8 md:border-l md:border-t-0" aria-labelledby="portal-steps-title">
            <h2 id="portal-steps-title" className="text-lg font-semibold tracking-tight">Steps to do on 99acres</h2>
            <ol className="mt-4 space-y-3.5">
              {steps(p.minutes).map((t, i) => (
                <li key={i} className="flex gap-3 text-[0.9375rem] text-fg-muted">
                  <span className="tabular flex size-7 shrink-0 items-center justify-center rounded-full bg-primary-soft text-[0.8125rem] font-semibold text-primary" aria-hidden>{i + 1}</span>
                  <span className="pt-0.5">{t}</span>
                </li>
              ))}
            </ol>
          </section>
        </motion.div>
      </div>
    </div>
  );
}

const steps = (minutes: number) => [
  "Press Open 99acres and sign in to your 99acres account.",
  "Reply to new enquiries and responses on your listings.",
  "Refresh your listings so they stay near the top.",
  "Check the price, photos and availability on each listing are still right.",
  `Come back to this tab. The CRM opens by itself when the stopwatch reaches ${clock(minutes * 60)}.`,
];

/** A stopwatch that counts up from 00:00 to the minutes the owner set; the ring fills as it goes. */
function Stopwatch({ done, total }: { done: number; total: number }) {
  const r = 52; const c = 2 * Math.PI * r;
  return (
    <div className="relative mt-6 size-40 sm:size-48" role="timer" aria-label={`Stopwatch ${clock(done)} of ${clock(total)}`}>
      <svg viewBox="0 0 120 120" className="size-full -rotate-90" aria-hidden>
        <circle cx="60" cy="60" r={r} fill="none" strokeWidth="7" className="stroke-[var(--border-strong)]" />
        <circle cx="60" cy="60" r={r} fill="none" strokeWidth="7" strokeLinecap="round" className="stroke-primary transition-[stroke-dashoffset] duration-1000 ease-linear"
          strokeDasharray={c} strokeDashoffset={c * (1 - (total ? done / total : 0))} />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        <Timer className="mb-1 size-5 text-primary" aria-hidden />
        <span className="tabular text-[2rem] font-semibold tracking-tight sm:text-[2.5rem]" aria-live="off">{clock(done)}</span>
        <span className="tabular mt-0.5 text-[0.8125rem] text-fg-subtle">{`of ${clock(total)}`}</span>
      </div>
    </div>
  );
}
