"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { MapPin, MapPinOff } from "lucide-react";
import * as React from "react";
import { Button, formatDate } from "@crm/ui";
import { api } from "@/lib/api";

export type TrackStatus = {
  on: boolean; reason: "off" | "owner" | "not_checked_in" | null; every_minutes: number; when: "always" | "checked_in";
  last_at: string | null; last_found_at: string | null; next_at: string | null; due: boolean; can_view_team?: boolean; saved?: boolean;
};
type Fix = { lat: number; lng: number; accuracy: number } | null;
type Result = { loc: Fix; status: "ok" | "denied" | "unavailable" | "declined" };

export const TRACK_KEY = ["location-status"];
const LOCK = "crm.location.lock"; // one tab pings at a time
const EARLY = 3 * 60_000; // the server accepts a ping up to 3 minutes before it's due

export function useTrackStatus() {
  return useQuery({ queryKey: TRACK_KEY, queryFn: () => api.get<TrackStatus>("/api/v1/locations/status"), refetchInterval: 5 * 60_000, staleTime: 60_000 });
}

function locate(): Promise<Result> {
  return new Promise((resolve) => {
    if (typeof navigator === "undefined" || !navigator.geolocation) return resolve({ loc: null, status: "unavailable" });
    navigator.geolocation.getCurrentPosition(
      (p) => resolve({ loc: { lat: p.coords.latitude, lng: p.coords.longitude, accuracy: Math.round(p.coords.accuracy) }, status: "ok" }),
      (e) => resolve({ loc: null, status: e.code === e.PERMISSION_DENIED ? "denied" : "unavailable" }),
      { enableHighAccuracy: true, timeout: 20_000, maximumAge: 5 * 60_000 },
    );
  });
}

async function permission(): Promise<PermissionState | "unknown"> {
  try { return (await navigator.permissions.query({ name: "geolocation" })).state; } catch { return "unknown"; }
}

function takeLock(): boolean {
  try {
    const held = Number(localStorage.getItem(LOCK) || 0);
    if (Date.now() - held < 60_000) return false;
    localStorage.setItem(LOCK, String(Date.now()));
  } catch { /* no storage: this tab just goes ahead, and the server drops a duplicate */ }
  return true;
}

/**
 * Notes where this person is about every 30 minutes while the CRM is open (the owner sees it under Attendance → Locations).
 * Browsers only share a location from an open page, so this runs in the app shell. The first time the browser would ask,
 * a small card says why before the browser's own prompt shows.
 */
export function LocationTracker() {
  const qc = useQueryClient(); const q = useTrackStatus();
  const [explain, setExplain] = React.useState(false);
  const busy = React.useRef(false);
  const s = q.data;

  const send = React.useCallback(async (r?: Result) => {
    if (busy.current || !takeLock()) return;
    busy.current = true;
    try {
      const res = r ?? await locate();
      const out = await api.post<TrackStatus>("/api/v1/locations/ping", res.loc ? { ...res.loc, status: "ok" } : { status: res.status });
      qc.setQueryData<TrackStatus>(TRACK_KEY, (p) => ({ ...p, ...out }));
    } catch { /* offline, or tracking was just turned off: the next status check sorts it out */ }
    finally { busy.current = false; }
  }, [qc]);

  React.useEffect(() => {
    if (!s?.on || !s.next_at) return;
    const tick = async () => {
      if (busy.current || explain || Date.now() < Date.parse(s.next_at!) - EARLY) return;
      if (await permission() === "prompt") setExplain(true);
      else send();
    };
    tick();
    const t = setInterval(tick, 60_000);
    const vis = () => document.visibilityState === "visible" && tick();
    document.addEventListener("visibilitychange", vis);
    return () => { clearInterval(t); document.removeEventListener("visibilitychange", vis); };
  }, [s?.on, s?.next_at, explain, send]);

  if (!explain) return null;
  return (
    <div role="dialog" aria-label="Share your location" className="anim-pop glass-pop fixed bottom-36 left-3 right-3 z-[60] rounded-2xl border border-border p-4 shadow-lg sm:left-auto sm:right-5 sm:w-[360px] md:bottom-24">
      <div className="flex gap-3">
        <span className="grid size-9 shrink-0 place-items-center rounded-full bg-primary-soft text-primary"><MapPin className="size-4" /></span>
        <div className="min-w-0">
          <p className="text-sm font-medium">Share your location</p>
          <p className="mt-0.5 text-[0.8125rem] text-fg-muted">Your company notes where you are every {s?.every_minutes ?? 30} minutes while the CRM is open{s?.when === "checked_in" ? " and you're checked in" : ""}. Only the owner sees it.</p>
        </div>
      </div>
      <div className="mt-3 flex justify-end gap-2">
        <Button size="sm" variant="ghost" onClick={() => { setExplain(false); send({ loc: null, status: "declined" }); }}>Not now</Button>
        <Button size="sm" onClick={() => { setExplain(false); send(); }}><MapPin /> Allow location</Button>
      </div>
    </div>
  );
}

/** A line on the person's own attendance page, so nobody is tracked without knowing. */
export function TrackingNote({ tz }: { tz?: string }) {
  const q = useTrackStatus(); const s = q.data;
  if (!s || s.reason === "owner" || s.reason === "off") return null;
  return (
    <p className="flex items-center gap-2 text-[0.8125rem] text-fg-muted">
      {s.on ? <MapPin className="size-3.5 shrink-0" /> : <MapPinOff className="size-3.5 shrink-0" />}
      <span>{s.on ? <>Your location is noted every {s.every_minutes} minutes while the CRM is open{s.when === "checked_in" ? " and you're checked in" : ""}. Only the owner sees it.</>
        : <>Your location is noted every {s.every_minutes} minutes once you check in.</>}
        {s.last_found_at && <> Last noted {formatDate(s.last_found_at, "datetime", tz)}.</>}</span>
    </p>
  );
}
