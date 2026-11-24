"use client";
import { focusManager } from "@tanstack/react-query";
import * as React from "react";

/** Admin panel > Platform settings > "Let the server sleep". When on, open tabs stop refreshing in the background
 *  (hidden tab, or no mouse/keyboard for IDLE_MS) so a free host such as Render can go to sleep. */
const IDLE_MS = 10 * 60_000;
let allowSleep = false;
const subs = new Set<() => void>();
const set = (v: boolean) => { if (v !== allowSleep) { allowSleep = v; subs.forEach((f) => f()); } };

/** True while background refreshing is allowed (the default). Use as `refetchIntervalInBackground`. */
export function useBackgroundPoll(): boolean {
  return !React.useSyncExternalStore((f) => { subs.add(f); return () => { subs.delete(f); }; }, () => allowSleep, () => false);
}

/** Mounted once: reads the setting on load, then pauses polling while the person is away. */
export function SleepWatcher() {
  React.useEffect(() => {
    let off = false, last = Date.now(), paused = false;
    fetch("/api/v1/public/server-mode", { cache: "no-store" }).then((r) => r.json()).then((j) => { if (!off) set(Boolean(j?.data?.allow_sleep)); }).catch(() => {});
    const touch = () => { last = Date.now(); if (paused) { paused = false; focusManager.setFocused(undefined); } };
    const events = ["pointerdown", "pointermove", "keydown", "scroll", "touchstart"] as const;
    events.forEach((e) => window.addEventListener(e, touch, { passive: true }));
    const id = window.setInterval(() => {
      if (allowSleep && !paused && Date.now() - last > IDLE_MS) { paused = true; focusManager.setFocused(false); }
    }, 30_000);
    return () => { off = true; window.clearInterval(id); events.forEach((e) => window.removeEventListener(e, touch)); };
  }, []);
  return null;
}
