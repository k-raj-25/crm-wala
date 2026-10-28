"use client";
import { useQueryClient } from "@tanstack/react-query";
import { motion } from "framer-motion";
import { ExternalLink, LogOut, MessageSquareReply, RefreshCw, Timer } from "lucide-react";
import * as React from "react";
import { Button, Progress, formatDate, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { useMe } from "@/lib/queries";
import { TODAY_KEY, useToday, type Day, type Today } from "./attendance";

const clock = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;

/** Seconds left, counted from what the server said when the day was last fetched, so a wrong clock on the phone can't shorten it. */
function useSecondsLeft(left: number | undefined, fetchedAt: number) {
  const [now, setNow] = React.useState(() => Date.now());
  const live = !!left && left > 0;
  React.useEffect(() => { if (!live) return; const t = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(t); }, [live, fetchedAt]);
  if (!left) return 0;
  return Math.max(0, Math.ceil(left - (now - fetchedAt) / 1000));
}

/** 99acres time: after the day's first check-in, a rep's CRM stays behind this screen for the minutes the owner set in
    Settings → Attendance, with a button that opens 99acres. When the time is up the CRM opens by itself. */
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
  return (
    <div className="fixed inset-0 z-[45] flex items-center justify-center overflow-y-auto bg-[var(--overlay)] p-4 backdrop-blur-md" role="dialog" aria-modal="true" aria-labelledby="portal-time-title">
      <motion.div initial={{ opacity: 0, scale: 0.97 }} animate={{ opacity: 1, scale: 1 }} transition={{ duration: 0.2, ease: "easeOut" }}
        className="glass-pop w-full max-w-md rounded-3xl border border-border p-6 text-center shadow-lg sm:p-8">
        <div className="mx-auto mb-5 flex size-14 items-center justify-center rounded-2xl bg-primary-soft text-primary"><Timer className="size-7" /></div>
        <h1 id="portal-time-title" className="text-2xl font-semibold tracking-tight">99acres time</h1>
        <p className="mt-2 text-[0.9375rem] text-fg-muted">Start your day on 99acres. Your company asks for {p.minutes} minutes there after you check in. The CRM opens in</p>
        <p className="tabular mt-4 text-5xl font-semibold tracking-tight" aria-live="off">{clock(left)}</p>
        <Progress value={total - left} max={total} className="mx-auto mt-4 max-w-xs" label="99acres time done" />
        <Button size="lg" className="mt-6 w-full" asChild>
          <a href={p.url} target="_blank" rel="noreferrer" onClick={opened}><ExternalLink /> Open 99acres</a>
        </Button>
        {p.opened_at && <p className="mt-2 text-[0.8125rem] text-fg-subtle">Opened at {formatDate(p.opened_at, "time", tz)}. Keep this tab open; it unlocks on its own.</p>}
        <ul className="mt-6 space-y-2.5 rounded-2xl bg-bg-subtle p-4 text-left text-[0.8125rem] text-fg-muted">
          <li className="flex gap-2.5"><MessageSquareReply className="mt-0.5 size-4 shrink-0 text-primary" />Reply to new enquiries and responses on your listings.</li>
          <li className="flex gap-2.5"><RefreshCw className="mt-0.5 size-4 shrink-0 text-primary" />Refresh your listings so they stay near the top.</li>
        </ul>
        <div className="mt-5 flex items-center justify-center gap-3 text-[0.8125rem] text-fg-subtle">
          <span className="truncate">{me?.user.name}</span><span aria-hidden>·</span>
          <button onClick={logout} className="inline-flex items-center gap-1 hover:text-fg"><LogOut className="size-3.5" />Sign out</button>
        </div>
      </motion.div>
    </div>
  );
}
