// Synthesizes the soundtrack + SFX as one mix. 120 BPM, D major, I–V–vi–IV. Writes audio.wav (48 kHz stereo, 16-bit).
import { writeFileSync } from "node:fs";
const SR = 48000, DUR = 25, N = SR * DUR, BEAT = 0.5;
const L = new Float32Array(N), R = new Float32Array(N);          // dry master
const RL = new Float32Array(N), RR = new Float32Array(N);        // reverb send
const PAD = [new Float32Array(N), new Float32Array(N)];          // ducked buses
const BASS = new Float32Array(N);
const mtof = (m) => 440 * Math.pow(2, (m - 69) / 12);
let seed = 12345; const rnd = () => { seed = (seed * 1103515245 + 12345) & 0x7fffffff; return seed / 0x7fffffff * 2 - 1; };
const lpA = (fc) => 1 - Math.exp(-2 * Math.PI * fc / SR);
function blepSaw() { let ph = Math.random(); return (f) => { const dt = f / SR; ph += dt; if (ph >= 1) ph -= 1; let v = 2 * ph - 1;
  if (ph < dt) { const x = ph / dt; v -= x + x - x * x - 1; } else if (ph > 1 - dt) { const x = (ph - 1) / dt; v -= x * x + x + x + 1; } return v; }; }
const put = (bufL, bufR, i, v, pan = 0, send = 0) => { if (i < 0 || i >= N) return; const gl = Math.cos((pan + 1) * Math.PI / 4), gr = Math.sin((pan + 1) * Math.PI / 4);
  bufL[i] += v * gl; bufR[i] += v * gr; if (send) { RL[i] += v * gl * send; RR[i] += v * gr * send; } };

// ---------- harmony ----------
const CHORDS = [[50, 54, 57], [45, 49, 52], [47, 50, 54], [43, 47, 50]]; // D A Bm G (root octave 3/2)
const chordAt = (t) => CHORDS[Math.floor(t / 2) % 4];
const GROOVE_ON = 4.0, GROOVE_OFF = 22.0;

// pad: detuned saws through a 2-pole low-pass that opens across the hook
for (let bar = 0; bar < 13; bar++) {
  const t0 = bar * 2, notes = CHORDS[bar % 4].map((m) => m + 12).concat([CHORDS[bar % 4][0] + 24]);
  for (const m of notes) for (const det of [-0.08, 0, 0.08]) {
    const osc = blepSaw(); let y1 = 0, y2 = 0; const f = mtof(m + det); const pan = det * 6;
    const s0 = Math.floor(t0 * SR), s1 = Math.min(N, Math.floor((t0 + 2.6) * SR));
    for (let i = s0; i < s1; i++) {
      const t = i / SR, lt = t - t0;
      const env = Math.min(1, lt / 0.35) * Math.min(1, Math.max(0, (2.6 - lt) / 0.6));
      const fc = t < GROOVE_ON ? 350 + 1500 * Math.pow(t / GROOVE_ON, 2) : t < GROOVE_OFF ? 1900 : 1900 - 600 * Math.min(1, (t - GROOVE_OFF) / 3);
      const a = lpA(fc); y1 += a * (osc(f) - y1); y2 += a * (y1 - y2);
      const v = y2 * env * 0.035 * (t < GROOVE_ON ? 1.9 : 1); const gl = Math.cos((pan + 1) * Math.PI / 4), gr = Math.sin((pan + 1) * Math.PI / 4);
      PAD[0][i] += v * gl; PAD[1][i] += v * gr; RL[i] += v * gl * 0.5; RR[i] += v * gr * 0.5;
    }
  }
}

// ---------- voices ----------
function pluck(t0, m, gain, pan = 0, send = 0.35, decay = 0.28) {
  const osc = blepSaw(), osc2 = blepSaw(); let y1 = 0, y2 = 0; const f = mtof(m);
  const s0 = Math.floor(t0 * SR), len = Math.floor((decay * 4) * SR);
  for (let k = 0; k < len; k++) { const lt = k / SR; const env = Math.min(1, lt / 0.003) * Math.exp(-lt / decay);
    const a = lpA(500 + 4500 * Math.exp(-lt / 0.07)); y1 += a * ((osc(f) + 0.5 * osc2(f * 1.003)) - y1); y2 += a * (y1 - y2);
    put(L, R, s0 + k, y2 * env * gain, pan, send); }
}
function bell(t0, m, gain, pan = 0, send = 0.6, decay = 1.2) {
  const f = mtof(m), parts = [[1, 1, 1], [2.0, 0.45, 0.6], [3.01, 0.22, 0.35], [4.2, 0.12, 0.2]];
  const s0 = Math.floor(t0 * SR), len = Math.floor(decay * 3.5 * SR);
  for (let k = 0; k < len; k++) { const lt = k / SR; let v = 0;
    for (const [r, a, d] of parts) v += a * Math.sin(2 * Math.PI * f * r * lt) * Math.exp(-lt / (decay * d));
    put(L, R, s0 + k, v * Math.min(1, lt / 0.002) * gain, pan, send); }
}
function kick(t0, gain) {
  const s0 = Math.floor(t0 * SR), len = Math.floor(0.45 * SR); let ph = 0;
  for (let k = 0; k < len; k++) { const lt = k / SR; const f = 45 + 85 * Math.exp(-lt / 0.03); ph += 2 * Math.PI * f / SR;
    const v = Math.sin(ph) * Math.exp(-lt / 0.16) * Math.min(1, lt / 0.002); put(L, R, s0 + k, v * gain); }
}
function noiseHit(t0, gain, { hp = 0, lp = 8000, decay = 0.05, pan = 0, send = 0, bursts = 1 } = {}) {
  const s0 = Math.floor(t0 * SR), len = Math.floor(decay * 6 * SR); let y = 0, x1 = 0, h = 0; const a = lpA(lp), b = lpA(hp || 1);
  for (let k = 0; k < len; k++) { const lt = k / SR; const n = rnd(); y += a * (n - y); h += b * (y - h); const v = hp ? y - h : y;
    let env = Math.exp(-lt / decay); if (bursts > 1) { const bt = lt % 0.011, bi = Math.floor(lt / 0.011); env = bi < bursts - 1 ? Math.exp(-bt / 0.004) : Math.exp(-(lt - 0.011 * (bursts - 1)) / decay); }
    put(L, R, s0 + k, v * env * gain, pan, send); }
}
function whoosh(tc, gain, pre = 0.45, post = 0.35) { // swells into the cut at tc
  const s0 = Math.floor((tc - pre) * SR), len = Math.floor((pre + post) * SR); let y1 = 0, y2 = 0;
  for (let k = 0; k < len; k++) { const lt = k / SR - pre; const x = lt < 0 ? Math.pow(1 + lt / pre, 2.5) : Math.exp(-lt / (post / 3));
    const a = lpA(400 + 3200 * x); const n = rnd(); y1 += a * (n - y1); y2 += a * (y1 - y2);
    put(L, R, s0 + k, y2 * x * gain, Math.sin(lt * 6) * 0.5, 0.5); }
}

// ---------- arrangement ----------
// hook: soft clock-like hats, a riser into the drop
for (let t = 0; t < GROOVE_ON; t += BEAT / 2) noiseHit(t, t % BEAT === 0 ? 0.08 : 0.05, { hp: 6000, lp: 14000, decay: 0.018, pan: 0.3 });
for (let t = 0; t < GROOVE_ON; t += BEAT) pluck(t, chordAt(t)[2] + 24, 0.08, -0.3, 0.5, 0.2); // ticking motif
whoosh(4.0, 0.22, 1.2, 0.6);
whoosh(3.0, 0.1, 0.35, 0.3);
// window light-ups: rising D-major pentatonic, on the 32nd-note grid
const PENTA = [62, 64, 66, 69, 71, 74, 76, 78, 81];
PENTA.forEach((m, k) => pluck(3.5 + k * 0.0625, m + 12, 0.07, -0.6 + k * 0.15, 0.5, 0.18));
// drop
bell(4.0, 74, 0.16, 0, 0.7, 1.4); bell(4.0, 81, 0.08, 0.3, 0.7, 1.4);
const kicks = [];
for (let t = GROOVE_ON; t < GROOVE_OFF; t += BEAT) { kick(t, 0.36); kicks.push(t); }
for (let t = GROOVE_ON + BEAT; t < GROOVE_OFF; t += BEAT * 2) noiseHit(t, 0.16, { hp: 900, lp: 5000, decay: 0.07, send: 0.35, bursts: 3 });
for (let t = GROOVE_ON; t < GROOVE_OFF; t += BEAT / 2) { const off = (t / (BEAT / 2)) % 2 === 1; noiseHit(t, off ? 0.1 : 0.045, { hp: 7000, lp: 15000, decay: off ? 0.05 : 0.02, pan: 0.35 }); }
// bass: root on eighths
for (let t = GROOVE_ON; t < GROOVE_OFF; t += BEAT / 2) {
  const m = chordAt(t)[0] - 12 + ((t / (BEAT / 2)) % 4 === 3 ? 12 : 0); const f = mtof(m); const s0 = Math.floor(t * SR), len = Math.floor(0.24 * SR); const osc = blepSaw(); let y = 0;
  for (let k = 0; k < len; k++) { const lt = k / SR; const env = Math.min(1, lt / 0.004) * Math.exp(-lt / 0.16); y += lpA(420) * (osc(f) - y); BASS[s0 + k] += (Math.sin(2 * Math.PI * f * lt) * 0.7 + y * 0.6) * env * 0.1; }
}
// arp: chord tones on sixteenths, two octaves up
const ARP = [0, 1, 2, 1, 3, 2, 1, 2];
for (let t = GROOVE_ON, k = 0; t < GROOVE_OFF + 2; t += BEAT / 4, k++) {
  const c = chordAt(t), notes = [c[0] + 24, c[1] + 24, c[2] + 24, c[0] + 36]; const fade = t < GROOVE_OFF ? 1 : Math.max(0, 1 - (t - GROOVE_OFF) / 2);
  pluck(t, notes[ARP[k % 8]], 0.065 * fade * (k % 2 ? 0.75 : 1), (k % 2 ? 0.4 : -0.4), 0.4, 0.12);
}
// topline bell melody across the highlights (sparse, on beats)
const MEL = [[7.0, 78], [7.5, 76], [8.0, 74], [9.0, 73], [9.5, 69], [11.0, 74], [11.5, 76], [12.0, 78], [13.0, 81], [14.0, 78], [15.0, 79], [15.5, 78], [16.0, 74], [17.0, 78], [17.5, 76], [18.0, 73], [19.0, 74], [19.5, 76], [20.0, 78], [20.5, 81]];
for (const [t, m] of MEL) bell(t, m, 0.07, 0.2, 0.5, 0.6);
// UI sfx, in key
for (const t of [8.0, 10.75, 12.75, 14.75, 16.75, 18.75, 19.5]) { bell(t, 86, 0.05, 0.25, 0.15, 0.05); noiseHit(t, 0.05, { hp: 3000, lp: 9000, decay: 0.008, pan: 0.25 }); }
for (let k = 0; k < 15; k++) noiseHit(19.5625 + k * 0.0625, 0.035, { hp: 2500, lp: 7000, decay: 0.01, pan: 0.3 }); // typing
for (const [t, m] of [[21.125, 78], [21.375, 81], [21.625, 86]]) bell(t, m, 0.07, 0.3, 0.5, 0.5);           // feed flips
for (const t of [7.0, 21.0]) whoosh(t, 0.1, 0.4, 0.3);
for (const t of [9.0, 11.0, 13.0, 15.0, 17.0, 19.0]) whoosh(t, 0.045, 0.25, 0.2);
// outro: lockup chord rings out
for (const [m, g, p] of [[62, 0.12, -0.3], [66, 0.09, 0.3], [69, 0.1, -0.1], [74, 0.1, 0.2], [76, 0.05, 0]]) bell(22.0, m, g, p, 0.8, 2.2);
kick(22.0, 0.5); bass19(); function bass19() { const f = mtof(38); const s0 = 22 * SR; for (let k = 0; k < 2.8 * SR; k++) { const lt = k / SR; BASS[s0 + k] += Math.sin(2 * Math.PI * f * lt) * Math.exp(-lt / 1.0) * 0.2; } }

// ---------- sidechain, reverb, master ----------
const duck = new Float32Array(N).fill(1);
for (const t of kicks) { const s0 = Math.floor(t * SR); for (let k = 0; k < 0.4 * SR && s0 + k < N; k++) duck[s0 + k] = Math.min(duck[s0 + k], 1 - 0.55 * Math.exp(-(k / SR) / 0.09)); }
for (let i = 0; i < N; i++) { L[i] += (PAD[0][i] + BASS[i]) * duck[i]; R[i] += (PAD[1][i] + BASS[i]) * duck[i]; }
function reverb(inp, delays, aps) {
  const out = new Float32Array(N);
  for (const d of delays) { const buf = new Float32Array(d); let p = 0, lp = 0; for (let i = 0; i < N; i++) { const y = buf[p]; lp += 0.35 * (y - lp); buf[p] = inp[i] * 0.2 + lp * 0.84; p = (p + 1) % d; out[i] += y; } }
  for (const d of aps) { const buf = new Float32Array(d); let p = 0; for (let i = 0; i < N; i++) { const b = buf[p], x = out[i]; const y = -x * 0.5 + b; buf[p] = x + b * 0.5; p = (p + 1) % d; out[i] = y; } }
  return out;
}
const sc = SR / 44100;
const wl = reverb(RL, [1557, 1617, 1491, 1422, 1277, 1356].map((d) => Math.round(d * sc * 1.3)), [556, 441].map((d) => Math.round(d * sc)));
const wr = reverb(RR, [1580, 1640, 1514, 1445, 1300, 1379].map((d) => Math.round(d * sc * 1.3)), [579, 464].map((d) => Math.round(d * sc)));
let peak = 0; const outL = new Float32Array(N), outR = new Float32Array(N);
for (let i = 0; i < N; i++) {
  // gentle high-pass on the wet signal is implicit in the comb damping; fade the last 0.6s
  const fade = Math.min(1, (N - i) / (0.6 * SR)), fin = Math.min(1, i / (0.01 * SR));
  outL[i] = Math.tanh((L[i] + wl[i] * 0.35) * 1.1) * fade * fin; outR[i] = Math.tanh((R[i] + wr[i] * 0.35) * 1.1) * fade * fin;
  peak = Math.max(peak, Math.abs(outL[i]), Math.abs(outR[i]));
}
const g = 0.89 / peak; const buf = Buffer.alloc(44 + N * 4);
buf.write("RIFF", 0); buf.writeUInt32LE(36 + N * 4, 4); buf.write("WAVE", 8); buf.write("fmt ", 12); buf.writeUInt32LE(16, 16); buf.writeUInt16LE(1, 20); buf.writeUInt16LE(2, 22);
buf.writeUInt32LE(SR, 24); buf.writeUInt32LE(SR * 4, 28); buf.writeUInt16LE(4, 32); buf.writeUInt16LE(16, 34); buf.write("data", 36); buf.writeUInt32LE(N * 4, 40);
for (let i = 0; i < N; i++) { buf.writeInt16LE(Math.round(Math.max(-1, Math.min(1, outL[i] * g)) * 32767), 44 + i * 4); buf.writeInt16LE(Math.round(Math.max(-1, Math.min(1, outR[i] * g)) * 32767), 46 + i * 4); }
writeFileSync(new URL("./audio.wav", import.meta.url), buf);
console.log("peak before gain", peak.toFixed(3));
