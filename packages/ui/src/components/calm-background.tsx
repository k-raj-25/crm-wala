"use client";
import * as React from "react";

/* Keeps the CRM light on the computer, so it never slows down a video or another app (Kamal, 2026-11-15).

   1. The drifting glow (`body::after`, keyframes `glow-drift` in styles.css) sits under every frosted panel. While it moves,
      the browser has to blur every panel again on every screen refresh (60 to 144 times a second), which kept a full CPU
      core / GPU busy on every page. The CSS animation is now paused, and this ticker moves it on 8 times a second instead; the drift runs over 64s so each step moves about 1px and reads as smooth.
      The lights are so soft and slow that a few pixels per step can't be seen, but the blur work drops by roughly 8 to 18 times.
   2. While the tab is hidden or the window is not the one in use (another tab, another app, a video on a second screen),
      `data-away` on <html> pauses every CSS animation (tower scenery, pulsing tiles, shines) and the ticker stops. They
      carry on where they were the moment the person comes back. */

const STEP_MS = 125; // 8 steps a second, each under about 1.2px (the drift is slow), too small to see as a jump
const DRIFT = "glow-drift";

export function CalmBackground() {
  React.useEffect(() => {
    const root = document.documentElement;
    let timer = 0; let drift: CSSAnimation | null = null;
    // where the glow has got to; kept here so it carries on from the same spot after a pause
    let at = 0; let last = performance.now();
    const find = () => {
      if (drift && drift.playState !== "idle" && drift.effect) return drift;
      drift = (document.getAnimations().find((a) => (a as CSSAnimation).animationName === DRIFT) as CSSAnimation | undefined) ?? null;
      return drift;
    };
    const step = () => {
      const now = performance.now(); at += now - last; last = now;
      const a = find(); // none under Less motion, Simple look or the device's reduce-motion setting (CSS removes it)
      if (a) a.currentTime = at;
    };
    const away = () => document.visibilityState !== "visible" || !document.hasFocus();
    const sync = () => {
      const off = away();
      if (off) root.setAttribute("data-away", ""); else root.removeAttribute("data-away");
      if (off && timer) { window.clearInterval(timer); timer = 0; }
      else if (!off && !timer) { last = performance.now(); step(); timer = window.setInterval(step, STEP_MS); }
    };
    sync();
    document.addEventListener("visibilitychange", sync);
    window.addEventListener("focus", sync); window.addEventListener("blur", sync);
    return () => {
      window.clearInterval(timer); root.removeAttribute("data-away");
      document.removeEventListener("visibilitychange", sync);
      window.removeEventListener("focus", sync); window.removeEventListener("blur", sync);
    };
  }, []);
  return null;
}
