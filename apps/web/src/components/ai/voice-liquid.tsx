"use client";
import * as React from "react";
import type { VoicePhase } from "./voice";

/* The voice assistant's background: a soft, grainy liquid that rises from the bottom edge in the theme's own colour, flows
   slowly, swells toward the pointer, and moves a little more while the assistant listens and talks.

   It is drawn small (about 1/5 of the screen) and scaled up with a light blur, so it costs very little. The colour is read
   from `text-primary`, so it follows whichever theme colour is selected, light or dark. "Less motion" shows one still frame. */

const SCALE = 5; // one drawn pixel = this many screen pixels
const MOOD: Record<VoicePhase, number> = { idle: 1, listening: 1.35, thinking: 1.1, speaking: 1.9 }; // how lively the surface is

export function VoiceLiquid({ phase }: { phase: VoicePhase }) {
  const ref = React.useRef<HTMLCanvasElement>(null); const mood = React.useRef(phase); mood.current = phase;
  React.useEffect(() => {
    const cv = ref.current; const ctx = cv?.getContext("2d", { willReadFrequently: true }); if (!cv || !ctx) return;
    const root = document.documentElement;
    let raf = 0; let last = performance.now(); let t = 0; let amp = 1; let w = 0; let h = 0; let img: ImageData | null = null; let colour: [number, number, number] = [37, 99, 235]; let lastDraw = 0; let lastColour = 0;
    // the pointer, eased so the swell follows it like something heavy; `pull` fades in when it is moving and out when it rests
    const ptr = { x: 0.5, y: 0.85, tx: 0.5, ty: 0.85, pull: 0 };
    const onMove = (e: PointerEvent) => { ptr.tx = e.clientX / Math.max(1, window.innerWidth); ptr.ty = e.clientY / Math.max(1, window.innerHeight); ptr.pull = 1; };
    window.addEventListener("pointermove", onMove, { passive: true });
    const readColour = () => { const m = getComputedStyle(cv).color.match(/[\d.]+/g); if (m && m.length >= 3) colour = [Math.round(+m[0]), Math.round(+m[1]), Math.round(+m[2])]; };
    readColour();
    const themeWatch = new MutationObserver(readColour); themeWatch.observe(root, { attributes: true, attributeFilter: ["class", "data-theme", "data-accent", "data-color", "style"] });
    const fit = () => {
      const nw = Math.max(40, Math.ceil(window.innerWidth / SCALE)); const nh = Math.max(40, Math.ceil(window.innerHeight / SCALE));
      if (nw !== w || nh !== h) { w = cv.width = nw; h = cv.height = nh; img = ctx.createImageData(w, h); }
    };
    const draw = () => {
      fit(); if (!img) return; const d = img.data; const [cr, cg, cb] = colour;
      const aspect = w / h; const px = ptr.x; const py = ptr.y; const bulge = ptr.pull * 0.9;
      for (let y = 0; y < h; y++) {
        const yy = y / h;
        for (let x = 0; x < w; x++) {
          const xx = x / w;
          // the surface: a few slow waves crossing each other, sitting near the bottom edge
          const surf = 0.8 - amp * (0.05 * Math.sin(xx * 5.2 + t * 0.55) + 0.04 * Math.sin(xx * 9.7 - t * 0.8 + 1.3) + 0.025 * Math.sin(xx * 15 + t * 1.1)) - 0.035 * Math.sin(t * 0.3 + xx * 2);
          let v = (yy - surf) * 4.5; // below the surface it is liquid, fading out softly above it
          // the swell toward the pointer: a round blob, bigger the more the pointer moves
          const dx = (xx - px) * aspect; const dy = yy - py; const near = Math.exp(-(dx * dx + dy * dy) / 0.045);
          v += near * bulge * 1.6;
          v = Math.max(0, Math.min(1, v));
          // grain on the soft edge, so it dissolves into dots rather than a smooth blur
          const a = v >= 1 ? 1 : v <= 0 ? 0 : v * (0.65 + Math.random() * 0.7);
          const i = (y * w + x) * 4; d[i] = cr; d[i + 1] = cg; d[i + 2] = cb; d[i + 3] = Math.max(0, Math.min(255, Math.round(a * 255 * (0.55 + 0.45 * yy))));
        }
      }
      ctx.putImageData(img, 0, 0);
    };
    const frame = (now: number) => {
      raf = requestAnimationFrame(frame);
      const dt = Math.min(0.06, (now - last) / 1000); last = now;
      if (root.hasAttribute("data-away") || document.hidden) return; // nobody is looking
      if (now - lastColour > 1500) { lastColour = now; readColour(); } // follows a theme colour change
      amp += (MOOD[mood.current] - amp) * Math.min(1, dt * 2.5); t += dt;
      ptr.x += (ptr.tx - ptr.x) * Math.min(1, dt * 3); ptr.y += (ptr.ty - ptr.y) * Math.min(1, dt * 3); ptr.pull = Math.max(0, ptr.pull - dt * 0.35);
      if (now - lastDraw < 33) return; lastDraw = now; draw(); // about 30 frames a second is plenty for something this slow
    };
    window.addEventListener("resize", draw);
    if (root.getAttribute("data-motion") === "reduced") draw(); else raf = requestAnimationFrame(frame);
    return () => { cancelAnimationFrame(raf); window.removeEventListener("pointermove", onMove); window.removeEventListener("resize", draw); themeWatch.disconnect(); };
  }, []);
  return <canvas ref={ref} aria-hidden className="pointer-events-none fixed inset-0 h-full w-full text-primary blur-[5px]" style={{ imageRendering: "auto" }} />;
}
