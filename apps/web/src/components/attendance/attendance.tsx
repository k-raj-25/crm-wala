"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Building2, Home, LogIn, LogOut, MapPin, MapPinOff, Navigation } from "lucide-react";
import * as React from "react";
import { Button, Dialog, DialogContent, DialogFooter, Field, Segmented, Spinner, Textarea, cn, formatDate, useToast } from "@crm/ui";
import { api } from "@/lib/api";

export type Mode = "office" | "field" | "remote";
export type DayStatus = "present" | "late" | "half_day" | "absent" | "leave" | "half_leave" | "holiday" | "off" | "not_in" | "upcoming" | "before_join";
export type Loc = { lat: number; lng: number; accuracy: number | null };
export type Edit = { by: string | null; at: string; reason: string };
export type Day = {
  date: string; status: DayStatus; code: string; late: boolean; holiday: string | null;
  /** One of the team's weekly offs. Drawn the same way whatever happened that day (a check-in, leave, a manager's change). */
  weekly_off: boolean; check_in_at: string | null; check_out_at: string | null;
  check_in_loc: Loc | null; check_out_loc: Loc | null; mode: Mode | null; note: string | null; hours: number | null; missed_check_out: boolean;
  corrected: boolean; edits: Edit[]; leave: { id: string; kind: string; label: string; half_day: boolean } | null; site_visits: number;
  portal_opened_at: string | null;
};
/** 99acres time: the CRM stays closed for a few minutes after the day's first check-in while a rep works 99acres. */
export type Portal = { minutes: number; url: string; until: string; locked: boolean; seconds_left: number; opened_at: string | null };
export type Today = { enabled: boolean; timezone: string; location: "off" | "ask" | "require"; start_time: string; end_time: string; today: Day; can_view_team: boolean; portal: Portal | null };

type Tone = "neutral" | "success" | "warning" | "danger" | "info";
export const STATUS: Record<DayStatus, { label: string; tone: Tone }> = {
  present: { label: "Present", tone: "success" }, late: { label: "Late", tone: "warning" }, half_day: { label: "Half day", tone: "warning" },
  absent: { label: "Absent", tone: "danger" }, leave: { label: "On leave", tone: "info" }, half_leave: { label: "Half-day leave", tone: "info" },
  holiday: { label: "Holiday", tone: "neutral" }, off: { label: "Weekly off", tone: "neutral" }, not_in: { label: "Not in yet", tone: "neutral" },
  upcoming: { label: "", tone: "neutral" }, before_join: { label: "Not joined yet", tone: "neutral" },
};
/** Soft fills for calendar and register cells; the theme's own status colours, so they work in light and dark. */
export const CELL: Record<Tone, string> = {
  success: "bg-success-soft text-success", warning: "bg-warning-soft text-warning", danger: "bg-danger-soft text-danger",
  info: "bg-info-soft text-info", neutral: "bg-bg-subtle text-fg-subtle",
};
/** Solid swatches for legends, where the soft cell fill would be too faint to read. */
export const DOT: Record<Tone, string> = { success: "bg-success", warning: "bg-warning", danger: "bg-danger", info: "bg-info", neutral: "bg-fg-subtle" };
export const MODES: { value: Mode; label: string; icon: React.ReactNode }[] = [
  { value: "office", label: "Office", icon: <Building2 /> }, { value: "field", label: "Site", icon: <Navigation /> }, { value: "remote", label: "Home", icon: <Home /> },
];
export const MODE_LABEL: Record<Mode, string> = { office: "At the office", field: "At a site / in the field", remote: "Working from home" };

export const TODAY_KEY = ["attendance-today"];
/** Times are shown in the workspace's time zone, so a manager abroad sees the same 9:40 as the office. */
export const useTz = () => useToday().data?.timezone;
export const mapLink = (l: Loc) => `https://www.google.com/maps?q=${l.lat},${l.lng}`;

export function hoursLabel(h: number | null | undefined) {
  if (h == null) return "—";
  const m = Math.round(h * 60);
  return m < 60 ? `${m}m` : `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, "0")}m`;
}

/** Hours since check-in, ticking once a minute while someone is in. */
export function useLiveHours(d: Day | undefined) {
  const [now, setNow] = React.useState(() => Date.now());
  const live = !!d?.check_in_at && !d.check_out_at;
  React.useEffect(() => { if (!live) return; const t = setInterval(() => setNow(Date.now()), 30_000); return () => clearInterval(t); }, [live]);
  if (!d?.check_in_at) return null;
  if (!live) return d.hours;
  return Math.max(0, (now - new Date(d.check_in_at).getTime()) / 3_600_000);
}

export function useToday() {
  return useQuery({ queryKey: TODAY_KEY, queryFn: () => api.get<Today>("/api/v1/attendance/today"), refetchInterval: 120_000, staleTime: 30_000 });
}

/** The browser's location, or null if they said no, it timed out, or the device has none. */
function locate(): Promise<{ loc: Loc | null; error?: string }> {
  return new Promise((resolve) => {
    if (typeof navigator === "undefined" || !navigator.geolocation) return resolve({ loc: null, error: "This device can't share its location." });
    navigator.geolocation.getCurrentPosition(
      (p) => resolve({ loc: { lat: p.coords.latitude, lng: p.coords.longitude, accuracy: Math.round(p.coords.accuracy) } }),
      (e) => resolve({ loc: null, error: e.code === e.PERMISSION_DENIED ? "Location is blocked for this site in your browser." : "Couldn't get your location." }),
      { enableHighAccuracy: true, timeout: 10_000, maximumAge: 60_000 },
    );
  });
}

/** Check in or out: where they are working from, an optional note, and their location when the company asks for it. */
export function CheckDialog({ open, onOpenChange, today }: { open: boolean; onOpenChange: (o: boolean) => void; today: Today }) {
  const qc = useQueryClient(); const toast = useToast();
  const d = today.today; const out = !!d.check_in_at && !d.check_out_at;
  const [mode, setMode] = React.useState<Mode>(d.mode ?? "office"); const [note, setNote] = React.useState("");
  const [loc, setLoc] = React.useState<{ state: "idle" | "busy" | "done"; loc: Loc | null; error?: string }>({ state: "idle", loc: null });
  const [busy, setBusy] = React.useState(false);
  const want = today.location !== "off";
  React.useEffect(() => {
    if (!open) return;
    setNote(""); setMode(d.mode ?? "office");
    if (!want) return;
    setLoc({ state: "busy", loc: null });
    locate().then((r) => setLoc({ state: "done", ...r }));
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const blocked = today.location === "require" && !loc.loc;
  const submit = async () => {
    setBusy(true);
    try {
      const body = { location: loc.loc ?? undefined, note: note.trim() || undefined, ...(out ? {} : { mode }) };
      const day = await api.post<Day>(`/api/v1/attendance/${out ? "check-out" : "check-in"}`, body);
      qc.setQueryData<Today>(TODAY_KEY, (p) => p && { ...p, today: day });
      qc.invalidateQueries({ queryKey: ["attendance"] });
      if (!out) qc.invalidateQueries({ queryKey: TODAY_KEY });  // picks up 99acres time, when the company has it on
      toast.success(out ? `Checked out at ${formatDate(day.check_out_at, "time", today.timezone)}` : `Checked in at ${formatDate(day.check_in_at, "time", today.timezone)}`,
        out ? `${hoursLabel(day.hours)} today` : day.late ? "That's after office time, so it counts as late." : undefined);
      onOpenChange(false);
    } catch (e) { toast.error(out ? "Couldn't check out" : "Couldn't check in", (e as Error).message); }
    finally { setBusy(false); }
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent size="sm" title={out ? "Check out" : d.check_out_at ? "Back at work" : "Check in"}
        description={out ? `You checked in at ${formatDate(d.check_in_at, "time", today.timezone)}.` : `Office hours ${today.start_time} – ${today.end_time}.`}>
        <div className="space-y-4">
          {!out && <Field label="Working from"><Segmented value={mode} onChange={setMode} options={MODES} className="w-full [&>button]:flex-1 [&>button]:justify-center" /></Field>}
          {want && <div className={cn("flex items-start gap-2.5 rounded-xl border border-border px-3 py-2.5 text-[0.8125rem]", loc.state === "done" && !loc.loc ? "text-warning" : "text-fg-muted")}>
            {loc.state === "busy" ? <Spinner className="mt-0.5 size-4" /> : loc.loc ? <MapPin className="mt-0.5 size-4 shrink-0 text-success" /> : <MapPinOff className="mt-0.5 size-4 shrink-0" />}
            <span className="min-w-0 flex-1">{loc.state === "busy" ? "Getting your location…" : loc.loc
              ? <>Location found{loc.loc.accuracy != null && <> (within {loc.loc.accuracy} m)</>}. It's saved with your {out ? "check-out" : "check-in"} so your manager can see where you were.</>
              : <>{loc.error} {today.location === "require" ? "Your company needs it to check you in." : "You can still go ahead without it."}</>}</span>
            {loc.state === "done" && !loc.loc && <button className="shrink-0 font-medium text-primary hover:underline" onClick={() => { setLoc({ state: "busy", loc: null }); locate().then((r) => setLoc({ state: "done", ...r })); }}>Try again</button>}
          </div>}
          <Field label="Note" hint={out ? "Optional. What got done today, or why you're leaving early." : "Optional. e.g. “At Skyline site with the Mehtas”."}>
            <Textarea rows={2} value={note} maxLength={300} onChange={(e) => setNote(e.target.value)} />
          </Field>
        </div>
        <DialogFooter>
          <Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button onClick={submit} loading={busy} disabled={blocked || loc.state === "busy"} variant={out ? "secondary" : "primary"}>{out ? <><LogOut /> Check out</> : <><LogIn /> Check in</>}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** The pill in the top bar: “Check in” before the day starts, then a green dot and the hours so far. */
export function AttendanceChip() {
  const q = useToday(); const [open, setOpen] = React.useState(false);
  const d = q.data?.today; const hours = useLiveHours(d);
  if (!q.data?.enabled || !d) return null;
  const inNow = !!d.check_in_at && !d.check_out_at;
  return (
    <>
      <button data-tour="check-in" onClick={() => setOpen(true)} aria-label={inNow ? "Checked in. Check out" : "Check in"}
        className={cn("flex h-9 shrink-0 items-center gap-2 rounded-full border px-3 text-[0.8125rem] font-medium transition-colors",
          inNow ? "border-border bg-bg-subtle text-fg hover:border-border-strong" : "border-transparent bg-primary-soft text-primary hover:brightness-105")}>
        {inNow ? <span className="relative flex size-2"><span className="absolute inline-flex size-full animate-ping rounded-full bg-success opacity-60 motion-reduce:animate-none" /><span className="relative inline-flex size-2 rounded-full bg-success" /></span> : <LogIn className="size-4" />}
        <span className={cn(inNow ? "tabular" : "hidden sm:inline")}>{inNow ? hoursLabel(hours) : d.check_out_at ? "Back in" : "Check in"}</span>
      </button>
      <CheckDialog open={open} onOpenChange={setOpen} today={q.data} />
    </>
  );
}
