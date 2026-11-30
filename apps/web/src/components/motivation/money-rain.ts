import { currencySymbol } from "@crm/ui";
/* Money rain for a won deal: a handful of coins jump up from the bottom and rupee notes flutter down from the top.
   One canvas, pre-drawn sprites and a fixed number of pieces scaled to the screen, so it stays smooth on cheap phones.
   It runs about three seconds and then removes itself. */

type Piece = { coin: boolean; s: HTMLCanvasElement; x: number; y: number; vx: number; vy: number; rot: number; vr: number; ph: number; fq: number; sway: number; delay: number };

const NOTE_W = 74, NOTE_H = 34, COIN = 26;
let sprites: { notes: HTMLCanvasElement[]; coin: HTMLCanvasElement; dpr: number; sym: string } | null = null;
let run: { canvas: HTMLCanvasElement; pieces: Piece[]; started: number; raf: number } | null = null;

function lowEnd() {
  const n = navigator as Navigator & { deviceMemory?: number };
  return (n.hardwareConcurrency ?? 8) <= 4 || (n.deviceMemory ?? 8) <= 4;
}

function sprite(w: number, h: number, dpr: number, draw: (c: CanvasRenderingContext2D) => void) {
  const c = document.createElement("canvas"); c.width = Math.ceil(w * dpr); c.height = Math.ceil(h * dpr);
  const g = c.getContext("2d")!; g.scale(dpr, dpr); draw(g); return c;
}

/** The workspace currency sign, smaller when it is letters (AED) so it still fits a coin. */
const glyphSize = (px: number) => { const n = currencySymbol().length; return n <= 1 ? px : n === 2 ? Math.round(px * 0.75) : Math.round(px * 0.55); };

function note(dpr: number, body: string, edge: string, ink: string, label: string) {
  return sprite(NOTE_W, NOTE_H, dpr, (g) => {
    const r = 4;
    g.fillStyle = body; g.beginPath(); g.roundRect(0.5, 0.5, NOTE_W - 1, NOTE_H - 1, r); g.fill();
    g.strokeStyle = edge; g.lineWidth = 1.5; g.beginPath(); g.roundRect(3, 3, NOTE_W - 6, NOTE_H - 6, r - 1); g.stroke();
    g.fillStyle = edge; g.globalAlpha = 0.55; g.beginPath(); g.ellipse(NOTE_W / 2, NOTE_H / 2, 10, 10, 0, 0, Math.PI * 2); g.fill(); g.globalAlpha = 1;
    g.fillStyle = ink; g.font = `700 ${glyphSize(15)}px system-ui, sans-serif`; g.textAlign = "center"; g.textBaseline = "middle"; g.fillText(currencySymbol(), NOTE_W / 2, NOTE_H / 2 + 1);
    g.font = "700 8px system-ui, sans-serif"; g.textAlign = "left"; g.fillText(label, 7, 10); g.textAlign = "right"; g.fillText(label, NOTE_W - 7, NOTE_H - 9);
  });
}

function makeSprites(dpr: number) {
  if (sprites?.dpr === dpr && sprites.sym === currencySymbol()) return sprites;
  const coin = sprite(COIN, COIN, dpr, (g) => {
    const m = COIN / 2;
    const grad = g.createRadialGradient(m - 4, m - 5, 2, m, m, m); grad.addColorStop(0, "#fff1b8"); grad.addColorStop(0.55, "#f2c94c"); grad.addColorStop(1, "#b7861f");
    g.fillStyle = grad; g.beginPath(); g.arc(m, m, m - 0.5, 0, Math.PI * 2); g.fill();
    g.strokeStyle = "#9a6d12"; g.lineWidth = 1.2; g.beginPath(); g.arc(m, m, m - 3.5, 0, Math.PI * 2); g.stroke();
    g.fillStyle = "#8a5f0c"; g.font = `800 ${glyphSize(13)}px system-ui, sans-serif`; g.textAlign = "center"; g.textBaseline = "middle"; g.fillText(currencySymbol(), m, m + 1);
  });
  sprites = { dpr, sym: currencySymbol(), coin, notes: [note(dpr, "#7cc49a", "#2f7d52", "#1d5236", "500"), note(dpr, "#c9c3a8", "#7a7357", "#4d4733", "500"), note(dpr, "#e7a9c4", "#a54c77", "#6e2a4d", "2000")] };
  return sprites;
}

function add(pieces: Piece[], w: number, h: number, sp: NonNullable<typeof sprites>, scale: number) {
  const notes = Math.round(Math.min(46, Math.max(14, (w * h) / 26000)) * scale);
  const coins = Math.round(Math.min(26, Math.max(10, w / 45)) * scale);
  for (let i = 0; i < coins; i++) {
    pieces.push({ coin: true, s: sp.coin, x: w / 2 + (Math.random() - 0.5) * Math.min(w * 0.5, 260), y: h + 20,
      vx: (Math.random() - 0.5) * Math.min(w, 900) * 0.9, vy: -(h * 1.15 + Math.random() * h * 0.55), rot: 0, vr: 0,
      ph: Math.random() * 6.28, fq: 9 + Math.random() * 8, sway: 0, delay: Math.random() * 0.35 });
  }
  for (let i = 0; i < notes; i++) {
    pieces.push({ coin: false, s: sp.notes[i % 3 === 2 && Math.random() < 0.5 ? 2 : i % 2]!, x: Math.random() * w, y: -NOTE_H - Math.random() * h * 0.25,
      vx: (Math.random() - 0.5) * 40, vy: 140 + Math.random() * 160, rot: Math.random() * 6.28, vr: (Math.random() - 0.5) * 3,
      ph: Math.random() * 6.28, fq: 2 + Math.random() * 3, sway: 24 + Math.random() * 40, delay: 0.1 + Math.random() * 0.9 });
  }
}

/** Starts the money rain, or adds to the one already falling. Does nothing without a canvas (old browsers, server). */
export function moneyRain() {
  if (typeof window === "undefined" || typeof document === "undefined") return;
  const low = lowEnd();
  const dpr = Math.min(window.devicePixelRatio || 1, low ? 1.5 : 2);
  const w = window.innerWidth, h = window.innerHeight;
  const sp = makeSprites(dpr);
  if (run) { add(run.pieces, w, h, sp, low ? 0.4 : 0.6); run.started = performance.now() - 200; return; }
  const canvas = document.createElement("canvas");
  canvas.setAttribute("aria-hidden", "true"); canvas.className = "money-rain";
  canvas.style.cssText = "position:fixed;inset:0;width:100vw;height:100dvh;pointer-events:none;z-index:85";
  canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr);
  const g = canvas.getContext("2d");
  if (!g) return;
  document.body.appendChild(canvas);
  const pieces: Piece[] = []; add(pieces, w, h, sp, low ? 0.6 : 1);
  run = { canvas, pieces, started: performance.now(), raf: 0 };
  let last = performance.now();
  const LIFE = 3.4, FADE = 0.5;
  const frame = (now: number) => {
    if (!run) return;
    const dt = Math.min(0.05, (now - last) / 1000); last = now;
    const age = (now - run.started) / 1000;
    g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, canvas.width, canvas.height);
    g.globalAlpha = age > LIFE - FADE ? Math.max(0, (LIFE - age) / FADE) : 1;
    let alive = 0;
    for (const p of run.pieces) {
      if (p.delay > 0) { p.delay -= dt; alive++; continue; }
      if (p.coin) { p.vy += 2100 * dt; p.x += p.vx * dt; p.y += p.vy * dt; p.ph += p.fq * dt; }
      else { p.vy = Math.min(p.vy + 90 * dt, 330); p.ph += p.fq * dt; p.x += (p.vx + Math.cos(p.ph) * p.sway) * dt; p.y += p.vy * dt; p.rot += p.vr * dt; }
      if (p.y > h + 60 || (p.coin && p.vy > 0 && p.y > h + 30)) continue;
      alive++;
      const sw = p.s.width / dpr, sh = p.s.height / dpr;
      // coins spin (squash sideways); notes tip over as they flutter (squash lengthways)
      const flip = p.coin ? Math.cos(p.ph) : 0.35 + 0.65 * Math.abs(Math.cos(p.ph * 0.8));
      const c = Math.cos(p.rot), s = Math.sin(p.rot);
      g.setTransform(dpr * c * (p.coin ? flip : 1), dpr * s * (p.coin ? flip : 1), -dpr * s * (p.coin ? 1 : flip), dpr * c * (p.coin ? 1 : flip), p.x * dpr, p.y * dpr);
      g.drawImage(p.s, -sw / 2, -sh / 2, sw, sh);
    }
    if (age > LIFE || alive === 0) { stop(); return; }
    run.raf = requestAnimationFrame(frame);
  };
  run.raf = requestAnimationFrame(frame);
}

export function stopMoneyRain() { stop(); }
function stop() {
  if (!run) return;
  cancelAnimationFrame(run.raf); run.canvas.remove(); run = null;
}
