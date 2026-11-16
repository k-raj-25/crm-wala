"use client";
import * as React from "react";
import type { VoicePhase } from "./voice";

/* The voice assistant's background: a soft, grainy liquid in the theme colour that rolls along the bottom of the screen.
   Bring the pointer down near it and the liquid rises into a round swell beside the pointer and follows it; move the pointer
   away and the swell falls back and sloshes out into the waves.

   How it works: the liquid's level is a row of columns (a 1-D water surface). Each column is pulled toward a slowly rolling
   target level, and neighbours pull on each other, so a swell spreads out as waves and leans as it moves. A WebGL shader paints
   it: full colour at the bottom, a long soft fade upward with a cloudy edge, and fine grain, mixed over the page background.
   The colour comes from `text-primary`, so it follows the selected theme colour, light or dark. "Less motion" shows one still
   frame. Without WebGL a simpler gradient version is drawn. */

const N = 128; // columns across the screen
const MOOD: Record<VoicePhase, number> = { idle: 1, listening: 1.12, thinking: 1.05, speaking: 1.4 }; // a little livelier while it talks

const VERT = "attribute vec2 p; void main(){ gl_Position = vec4(p, 0.0, 1.0); }";
const FRAG = `precision highp float;
uniform vec2 uRes; uniform float uTime; uniform vec3 uCol; uniform sampler2D uH;
float hash(vec2 p){ p = fract(p * vec2(123.34, 456.21)); p += dot(p, p + 45.32); return fract(p.x * p.y); }
float noise(vec2 p){ vec2 i = floor(p); vec2 f = fract(p); f = f * f * (3.0 - 2.0 * f);
  return mix(mix(hash(i), hash(i + vec2(1.0, 0.0)), f.x), mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), f.x), f.y); }
float fbm(vec2 p){ float v = 0.0; float a = 0.5; for (int i = 0; i < 4; i++) { v += a * noise(p); p *= 2.03; a *= 0.5; } return v; }
float level(float i){ vec4 t = texture2D(uH, vec2((clamp(i, 0.0, ${N - 1}.0) + 0.5) / ${N}.0, 0.5)); return (t.r * 65280.0 + t.g * 255.0) / 65535.0; }
void main(){
  vec2 uv = gl_FragCoord.xy / uRes; // y = 0 at the bottom
  // a cloudy, slowly drifting edge instead of a clean line
  float n = fbm(vec2(uv.x * 4.0 * uRes.x / uRes.y * 0.6, uv.y * 3.0) + vec2(uTime * 0.035, -uTime * 0.05));
  float y = uv.y - (n - 0.5) * 0.14;
  // a long soft fade from nothing to full colour, averaged across nearby columns so steep sides are soft too
  float d = 0.0;
  for (int k = -3; k <= 3; k++) {
    float fx = clamp(uv.x + float(k) * 0.014, 0.0, 1.0) * ${N - 1}.0; float i = floor(fx);
    float h = mix(level(i), level(i + 1.0), fx - i);
    d += smoothstep(0.0, 0.28, h - y) * (4.0 - abs(float(k))) / 16.0;
  }
  // fine film grain, strongest in the soft middle of the fade
  float g = hash(floor(gl_FragCoord.xy) + 0.37) - 0.5;
  d *= 0.82 + 0.18 * smoothstep(0.5, 0.05, uv.y); // deepest near the bottom of the screen
  float a = clamp(d + g * 0.16 * sqrt(max(d * (1.0 - d), 0.0)), 0.0, 1.0);
  gl_FragColor = vec4(uCol * a, a);
}`;

export function VoiceLiquid({ phase }: { phase: VoicePhase }) {
  const ref = React.useRef<HTMLCanvasElement>(null); const mood = React.useRef(phase); mood.current = phase;
  React.useEffect(() => {
    const cv = ref.current; if (!cv) return;
    const root = document.documentElement; const still = root.getAttribute("data-motion") === "reduced";
    const h = new Float32Array(N); const v = new Float32Array(N); const target = new Float32Array(N); const bump = new Float32Array(N); const shown = new Float32Array(N);
    let t = 0; let amp = 1; let colour: [number, number, number] = [0, 70, 255]; let lastColour = 0; let raf = 0; let last = performance.now(); let acc = 0;
    // the pointer, in screen fractions with y = 0 at the bottom; `near` eases in while it is close to the liquid and out when it leaves
    const ptr = { x: 0.5, y: 1, sx: 0.5, sy: 1, near: 0, inside: false };
    const onMove = (e: PointerEvent) => { ptr.x = e.clientX / Math.max(1, window.innerWidth); ptr.y = 1 - e.clientY / Math.max(1, window.innerHeight); ptr.inside = true; };
    const onLeave = () => { ptr.inside = false; };
    window.addEventListener("pointermove", onMove, { passive: true }); document.addEventListener("pointerleave", onLeave); window.addEventListener("blur", onLeave);
    const readColour = () => { const m = getComputedStyle(cv).color.match(/[\d.]+/g); if (m && m.length >= 3) colour = [+m[0] / 255, +m[1] / 255, +m[2] / 255]; };
    readColour();

    /** The level the liquid rests at: slow rolling waves that drift sideways. */
    const aim = () => {
      const k = amp;
      for (let i = 0; i < N; i++) {
        const x = i / (N - 1);
        target[i] = 0.26 + k * (0.085 * Math.sin(6.283 * (1.05 * x - 0.055 * t)) + 0.055 * Math.sin(6.283 * (2.2 * x + 0.04 * t) + 1.7) + 0.025 * Math.sin(6.283 * (3.6 * x - 0.1 * t) + 0.4))
          + 0.025 * Math.sin(t * 0.37 + x * 2.1);
      }
    };
    /** Where the pointer pushes the liquid: it piles up into a round swell just beyond the pointer (steep on the pointer's side,
        sloping away on the other) and is pushed out of a dip on the pointer's own side. Returns how high the swell's top is. */
    const push = (x: number, base: number) => {
      const u = x - ptr.sx; const top = Math.min(0.85, ptr.sy + 0.26);
      const o = u - 0.12; const q = o / (o < 0 ? 0.11 : 0.2); const g = Math.sqrt(Math.max(0, 1 - q * q)); // a round dome
      const dip = Math.exp(-(((u + 0.08) / 0.14) ** 2));
      return (Math.max(base, top) - base) * g - base * 0.95 * dip * (1 - g);
    };
    /** One small step of the water: each column springs toward its rest level and pulls on its neighbours, so swells spread as
        waves. The pointer's swell is kept apart (`bump`) so it holds its shape while the pointer stays; when it shrinks, that
        liquid drops back into the water and sloshes out. */
    const step = (dt: number) => {
      t += dt;
      amp += (MOOD[mood.current] - amp) * Math.min(1, dt * 1.5);
      ptr.sx += (ptr.x - ptr.sx) * Math.min(1, dt * 1.8); ptr.sy += (ptr.y - ptr.sy) * Math.min(1, dt * 3);
      const close = ptr.inside && ptr.y < 0.5; ptr.near += ((close ? 1 : 0) - ptr.near) * Math.min(1, dt * (close ? 3 : 4));
      aim();
      for (let i = 0; i < N; i++) {
        const want = ptr.near > 0.001 ? push(i / (N - 1), target[i]) * ptr.near : 0;
        const before = bump[i]; bump[i] += (want - bump[i]) * Math.min(1, dt * (want > bump[i] ? 3.5 : 4));
        if (bump[i] < before && before > 0) { const fell = before - bump[i]; h[i] += fell * 0.3; } // the swell falls back into the water
      }
      for (let i = 0; i < N; i++) {
        const l = h[i > 0 ? i - 1 : i]; const r = h[i < N - 1 ? i + 1 : i];
        v[i] += ((target[i] - h[i]) * 4 + (l + r - 2 * h[i]) * 650) * dt;
        v[i] *= 1 - dt * 1.4;
      }
      for (let i = 0; i < N; i++) { h[i] = Math.max(0, Math.min(0.95, h[i] + v[i] * dt)); shown[i] = Math.max(0, Math.min(0.95, h[i] + bump[i])); }
    };
    // start already settled, so it doesn't rise from nothing every time it opens
    aim(); h.set(target); shown.set(target);

    const gl = cv.getContext("webgl", { premultipliedAlpha: true, alpha: true, antialias: false }) as WebGLRenderingContext | null;
    let paint: () => void;
    let fit = () => { /* set below */ };
    if (gl) {
      const sh = (type: number, src: string) => { const s = gl.createShader(type)!; gl.shaderSource(s, src); gl.compileShader(s); return s; };
      const prog = gl.createProgram()!; gl.attachShader(prog, sh(gl.VERTEX_SHADER, VERT)); gl.attachShader(prog, sh(gl.FRAGMENT_SHADER, FRAG)); gl.linkProgram(prog); gl.useProgram(prog);
      const buf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, buf); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
      const loc = gl.getAttribLocation(prog, "p"); gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
      const tex = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, tex);
      for (const [k, val] of [[gl.TEXTURE_MIN_FILTER, gl.NEAREST], [gl.TEXTURE_MAG_FILTER, gl.NEAREST], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, val);
      const bytes = new Uint8Array(N * 4);
      const uRes = gl.getUniformLocation(prog, "uRes"); const uTime = gl.getUniformLocation(prog, "uTime"); const uCol = gl.getUniformLocation(prog, "uCol");
      gl.uniform1i(gl.getUniformLocation(prog, "uH"), 0);
      fit = () => {
        const dpr = Math.min(2, window.devicePixelRatio || 1); const w = Math.round(cv.clientWidth * dpr); const hh = Math.round(cv.clientHeight * dpr);
        if (w && hh && (cv.width !== w || cv.height !== hh)) { cv.width = w; cv.height = hh; }
        gl.viewport(0, 0, cv.width, cv.height);
      };
      paint = () => {
        fit();
        for (let i = 0; i < N; i++) { const q = Math.round(Math.max(0, Math.min(1, shown[i])) * 65535); bytes[i * 4] = q >> 8; bytes[i * 4 + 1] = q & 255; bytes[i * 4 + 3] = 255; }
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, N, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, bytes);
        gl.uniform2f(uRes, cv.width, cv.height); gl.uniform1f(uTime, t); gl.uniform3f(uCol, colour[0], colour[1], colour[2]);
        gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT); gl.drawArrays(gl.TRIANGLES, 0, 3);
      };
    } else {
      // no WebGL: the same water, drawn as a soft gradient shape
      const ctx = cv.getContext("2d"); if (!ctx) return;
      paint = () => {
        const w = cv.width = Math.max(1, Math.round(cv.clientWidth / 4)); const hh = cv.height = Math.max(1, Math.round(cv.clientHeight / 4));
        const [r, g, b] = colour.map((c) => Math.round(c * 255)); ctx.clearRect(0, 0, w, hh);
        ctx.beginPath(); ctx.moveTo(0, hh);
        for (let i = 0; i < N; i++) ctx.lineTo((i / (N - 1)) * w, hh * (1 - shown[i]));
        ctx.lineTo(w, hh); ctx.closePath();
        const top = hh * (1 - Math.max(...shown)); const grad = ctx.createLinearGradient(0, top, 0, hh);
        grad.addColorStop(0, `rgba(${r},${g},${b},0)`); grad.addColorStop(0.5, `rgba(${r},${g},${b},0.55)`); grad.addColorStop(1, `rgba(${r},${g},${b},1)`);
        ctx.fillStyle = grad; ctx.filter = "blur(6px)"; ctx.fill();
      };
    }

    const frame = (now: number) => {
      raf = requestAnimationFrame(frame);
      const dt = Math.min(0.1, (now - last) / 1000); last = now;
      if (root.hasAttribute("data-away") || document.hidden) return; // nobody is looking
      if (now - lastColour > 1500) { lastColour = now; readColour(); } // follows a theme colour change
      acc += dt; while (acc > 1 / 120) { step(1 / 120); acc -= 1 / 120; } // small fixed steps keep the water steady at any frame rate
      paint();
    };
    const onResize = () => paint();
    window.addEventListener("resize", onResize);
    if (still) paint(); else raf = requestAnimationFrame(frame);
    return () => {
      cancelAnimationFrame(raf); window.removeEventListener("resize", onResize); window.removeEventListener("pointermove", onMove);
      document.removeEventListener("pointerleave", onLeave); window.removeEventListener("blur", onLeave);
    };
  }, []);
  return <canvas ref={ref} aria-hidden className="pointer-events-none fixed inset-0 h-full w-full text-primary" />;
}
