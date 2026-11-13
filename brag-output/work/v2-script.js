// ---------- helpers ----------
const $ = (s) => document.querySelector(s);
const el = (tag, cls, html, parent) => { const e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; if (parent) parent.appendChild(e); return e; };
const icon = (n) => `<svg class="i" viewBox="0 0 24 24">${ICONS[n]}</svg>`;
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const seg = (t, a, b) => clamp((t - a) / (b - a));
const eo = (x) => 1 - Math.pow(1 - x, 3);
const eio = (x) => x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2;
const lerp = (a, b, x) => a + (b - a) * x;
// in at [a, a+d], out at [b, b+d]: 0..1 visibility
const vis = (t, a, b, d = 0.3, dOut = 0.22) => Math.min(eo(seg(t, a, a + d)), 1 - eio(seg(t, b, b + dOut)));
const show = (e, v, dy = 24) => { e.style.opacity = v; e.style.transform = `translateY(${(1 - v) * dy}px)`; e.style.visibility = v <= 0.001 ? "hidden" : "visible"; };

// ---------- timeline (seconds; 120 BPM, every cut on a beat) ----------
const APP_IN = 7.0, APP_OUT = 21.0, LOCK = 22.0;

// ---------- status palette (apps/web/src/lib/realestate.ts, night colours) ----------
const ST = {
  vacant: { label: "Vacant", bg: "#2b3140", ink: "#b4bccd", icon: "door-open" },
  for_sale: { label: "For sale", bg: "#dc2626", ink: "#fff", icon: "tag" },
  for_rent: { label: "For rent", bg: "#0e7490", ink: "#fff", icon: "key-round" },
  on_hold: { label: "On hold", bg: "#7c3aed", ink: "#fff", icon: "hourglass" },
  booked: { label: "Booked", bg: "#2563eb", ink: "#fff", icon: "bookmark-check" },
  sold: { label: "Sold", bg: "#475569", ink: "#fff", icon: "badge-check" },
  rented: { label: "Rented", bg: "#15803d", ink: "#fff", icon: "key-round" },
  self_occupied: { label: "Self occupied", bg: "#f59e0b", ink: "#3a2100", icon: "house" },
};
const CODE = { v: "vacant", s: "for_sale", k: "for_rent", h: "on_hold", b: "booked", d: "sold", r: "rented", o: "self_occupied" };
const FLOORS = 8, PER = 4;
const ROWS = ["sbrv", "oshv", "rskv", "hbso", "vkrs", "dvsh", "rokb", "sdvr"].join("").split("").map((c) => CODE[c]);
const num = (i) => `${FLOORS - Math.floor(i / PER)}0${(i % PER) + 1}`;
const idx = (n) => ROWS.findIndex((_, i) => num(i) === n);
const FEED = [[21.125, "702", "booked", "Unit 702 booked by the Mehta family"], [21.375, "603", "rented", "Unit 603 rented to Mr. Kapoor"], [21.625, "801", "sold", "Unit 801 sold to Dr. Rao"]];
const EVENTS = FEED.map(([t, n, s]) => ({ t, i: idx(n), s }));
const statusAt = (i, t) => { let s = ROWS[i], et = -1; for (const e of EVENTS) if (e.i === i && e.t <= t) { s = e.s; et = e.t; } return [s, et]; };

// ---------- build the tower ----------
const TILE_W = 126, TILE_H = 66, GAP = 10, PITCH = 84, LBL = 52;
const FW = LBL + PER * TILE_W + (PER - 1) * GAP + 24;
const FH = FLOORS * PITCH + 16;
const FX = Math.round((800 - FW) / 2) + 8, FY = 920 - 44 - FH;
const tower = $("#tower");
const roof = el("div", "abs", null, tower); roof.id = "roof"; Object.assign(roof.style, { left: `${FX + FW / 2 - 90}px`, top: `${FY - 36}px`, width: "180px", height: "36px" });
const frame = el("div", "abs", null, tower); frame.id = "frame"; Object.assign(frame.style, { left: `${FX}px`, top: `${FY}px`, width: `${FW}px`, height: `${FH}px` });
const ground = el("div", "abs", null, tower); ground.id = "ground"; Object.assign(ground.style, { left: `${FX - 30}px`, top: `${FY + FH}px`, width: `${FW + 60}px`, height: "16px" });
const tiles = [];
for (let r = 0; r < FLOORS; r++) {
  const y = FY + 8 + r * PITCH;
  const lb = el("div", "flabel tab", String(FLOORS - r).padStart(2, "0"), tower); lb.style.left = `${FX + 4}px`; lb.style.top = `${y + 22}px`;
  if (r < FLOORS - 1) { const s = el("div", "slab", null, tower); Object.assign(s.style, { left: `${FX}px`, width: `${FW}px`, top: `${y + TILE_H + 9}px` }); }
  for (let c = 0; c < PER; c++) {
    const x = FX + LBL + 4 + c * (TILE_W + GAP);
    const t = el("div", "tile tab", null, tower); t.style.left = `${x}px`; t.style.top = `${y + 4}px`; tiles.push(t);
  }
}
const stars = $("#stars");
const STARS = Array.from({ length: 40 }, (_, i) => { const r = (n) => { const x = Math.sin(i * 91.7 + n * 12.3) * 10000; return x - Math.floor(x); }; return { x: r(1) * 100, y: r(2) * 28, s: 1.2 + r(3) * 2.2, d: r(4) * 6 }; });
const starEls = STARS.map((s) => { const e = el("span", "star", null, stars); Object.assign(e.style, { left: `${s.x}%`, top: `${s.y}%`, width: `${s.s}px`, height: `${s.s}px` }); return e; });

// ---------- hook spreadsheet ----------
const sheet = $("#sheet");
el("div", "hdr", ["Unit", "Project", "Floor", "BHK", "Status", "Client", "Updated"].map((h) => `<span>${h}</span>`).join(""), sheet);
const SHEET_ROWS = [];
const CL = ["", "Priya S.", "", "Mr. Kapoor", "", "Anita & Raj", "the Mehta family", "", "Dr. Rao", "Sana K."];
const STX = ["Vacant", "For sale", "SOLD??", "On hold", "Booked", "rented (check)", "For sale", "Vacant", "hold - ask Rohit", "Sold"];
for (let k = 0; k < 40; k++) {
  const f = 1 + (k * 7) % 14, u = `${String.fromCharCode(65 + (k % 4))}-${f}0${1 + (k % 4)}`;
  SHEET_ROWS.push(el("div", "row tab", [u, ["Sunrise Heights", "Palm Grove", "Sunrise Heights", "Lake View"][k % 4], f, ["2 BHK", "3 BHK", "3 BHK", "4 BHK"][k % 4], STX[(k * 3) % 10], CL[(k * 7) % 10], ["12 Mar", "2 Jan", "??", "last week", "15 Feb", "—"][k % 6]].map((v) => `<span>${v}</span>`).join(""), sheet));
}
const sel = el("div", null, null, sheet); sel.id = "sheetSel";
el("div", "abs", null, sheet).id = "sheetShade";
const hookText = el("div", "abs", `<span class="w">Still</span> <span class="w">selling</span> <span class="w">flats</span><br><span class="w">from</span> <span class="w">a</span> <span class="w grad">spreadsheet?</span>`, sheet); hookText.id = "hookText";
const hookWords = [...hookText.querySelectorAll(".w")];

// ---------- right side: reveal headline, outro feed + lockup ----------
const right = $("#right");
const capReveal = el("div", "abs cap", `<span style="font-size:76px;display:block;line-height:1.04">See every flat<br>you sell.</span><span class="grad" style="font-size:76px;display:block;line-height:1.1">In one glance.</span>`, right);
capReveal.style.top = "330px";
const revealSub = el("div", "abs", "The CRM for realtors who are tired of complicated CRMs.", right);
Object.assign(revealSub.style, { left: "990px", top: "620px", width: "760px", fontSize: "30px", color: "#9ea5bf", lineHeight: "1.4" });
const feedEls = FEED.map(([, , s, txt], k) => { const f = el("div", "abs feed", `<span class="ic" style="background:${ST[s].bg};color:${ST[s].ink}">${icon(ST[s].icon)}</span>${txt}`, right); f.style.top = `${330 + k * 100}px`; return f; });
const feedHead = el("div", "abs eyebrow", "Just now", right); Object.assign(feedHead.style, { left: "990px", top: "280px" });
const lock = el("div", "abs", `
  <div style="display:flex;align-items:center;gap:22px">
    <svg width="92" height="92" viewBox="0 0 32 32"><defs><linearGradient id="lg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#7c74ff"/><stop offset="1" stop-color="#4f46e5"/></linearGradient></defs><rect width="32" height="32" rx="9" fill="url(#lg)"/><path d="M10 21.5c0-3.6 2.6-5.6 6-5.6 2.2 0 3.8.8 4.8 2" stroke="#fff" stroke-width="2.6" stroke-linecap="round" fill="none"/><circle cx="21.5" cy="11" r="2.4" fill="#fff"/><path d="M11 11.2h5" stroke="#fff" stroke-width="2.6" stroke-linecap="round" opacity=".55"/></svg>
    <span style="font-size:96px;font-weight:700;letter-spacing:-.045em">CRM Wala</span>
  </div>
  <div style="font-size:36px;line-height:1.3;color:#c9cee0;margin-top:30px;max-width:760px">The CRM for realtors who are tired of <span class="grad" style="font-weight:650">complicated CRMs.</span></div>
  <div style="display:flex;align-items:center;gap:24px;margin-top:44px"><span class="btn">Start Free Trial ${icon("arrow-right")}</span><span style="font-size:24px;color:#9ea5bf">3-day free trial</span></div>`, right);
Object.assign(lock.style, { left: "990px", top: "330px", width: "830px" });
const lockParts = [...lock.children];

// ---------- the real app, screen by screen ----------
// Screenshots are 1920×1080 captures of the running app (names, phones and brands swapped for stand-ins).
// Points are in screenshot pixels; `focus` is where the slow zoom leans.
const SC = [
  { t: 7, img: "login", path: "login", cap: `Log in to <span class="grad">your workspace.</span>`, focus: [470, 600], z: [1.0, 1.07],
    cur: [[7.1, [700, 900]], [7.85, [468, 708]], [8.6, [468, 708]], [9.0, [380, 300]]], clicks: [8.0] },
  { t: 9, img: "leads", path: "app/leads", cap: `Every lead, <span class="grad">with the next step.</span>`, focus: [800, 520], z: [1.0, 1.08],
    cur: [[9.0, [380, 300]], [9.6, [660, 450]], [10.1, [660, 590]], [10.65, [96, 132]], [11.0, [96, 132]]], clicks: [10.75] },
  { t: 11, img: "projects", path: "app/projects", cap: `Every project <span class="grad">at a glance.</span>`, focus: [1090, 450], z: [1.0, 1.08],
    cur: [[11.0, [96, 132]], [11.6, [1280, 500]], [12.1, [1300, 520]], [12.65, [108, 360]], [13.0, [108, 360]]], clicks: [12.75] },
  { t: 13, img: "attendance", path: "app/attendance", cap: `Check in. <span class="grad">See who's in.</span>`, focus: [1000, 340], z: [1.0, 1.08],
    cur: [[13.0, [108, 360]], [13.6, [1700, 330]], [14.1, [1720, 340]], [14.65, [96, 757]], [15.0, [96, 757]]], clicks: [14.75] },
  { t: 15, img: "settings", path: "app/settings/profile", cap: `Set it up <span class="grad">your way.</span>`, focus: [600, 560], z: [1.0, 1.08],
    cur: [[15.0, [96, 757]], [15.5, [570, 420]], [16.0, [575, 502]], [16.6, [592, 582]], [17.0, [592, 582]]], clicks: [16.75] },
  { t: 17, img: "welcome", path: "app/settings/welcome", cap: `Auto WhatsApp <span class="grad">to every new lead.</span>`, focus: [1200, 300], z: [1.0, 1.1],
    cur: [[17.0, [592, 582]], [17.6, [1658, 223]], [18.1, [1640, 240]], [18.65, [110, 666]], [19.0, [110, 666]]], clicks: [18.75] },
  { t: 19, img: "ai", path: "app/ai", cap: `Ask in English <span class="grad">or Hindi.</span>`, focus: [1230, 760], z: [1.0, 1.08],
    cur: [[19.0, [110, 666]], [19.4, [1000, 1050]], [21.0, [1000, 1050]]], clicks: [19.5] },
];
const TYPED = "Hold flat 704 for Tara Menon for 2 days", TYPE_AT = 19.5625, TYPE_END = 20.5;
const WIN = { x: 288, y: 236, s: 0.7, bar: 40 };
const win = el("div", "abs appwin", `<div class="bar"><span class="dots"><i></i><i></i><i></i></span><span class="url"></span></div><div class="vp"></div>`, $("#stage"));
Object.assign(win.style, { left: `${WIN.x}px`, top: `${WIN.y}px`, width: `${1920 * WIN.s}px`, height: `${1080 * WIN.s + WIN.bar}px` });
const vp = win.querySelector(".vp"), urlEl = win.querySelector(".url");
const pages = SC.map((s) => { const p = el("div", "page", `<img src="shots/${s.img}.png">`, vp); return p; });
// AI input: typed question over the placeholder
const typeBox = el("div", "typebox", "", pages[6]);
// login button pressed state
const pressed = el("div", "pressed", "", pages[0]);
const appCaps = SC.map((s) => { const c = el("div", "abs appcap", s.cap, $("#stage")); return c; });
const sceneAt = (t) => { let k = -1; SC.forEach((s, i) => { if (t >= s.t) k = i; }); return k; };
const zoomOf = (s, t) => lerp(s.z[0], s.z[1], eio(seg(t, s.t, s.t + 2)));
const toScreen = (s, t, [px, py]) => { const z = zoomOf(s, t), [fx, fy] = s.focus; return [WIN.x + (fx + (px - fx) * z) * WIN.s, WIN.y + WIN.bar + (fy + (py - fy) * z) * WIN.s]; };

// ---------- render(t) ----------
function render(t) {
  // hook
  const sheetV = 1 - eio(seg(t, 2.7, 3.0));
  sheet.style.opacity = sheetV; sheet.style.visibility = sheetV > 0 ? "visible" : "hidden";
  const scroll = t * 150 + 30 * t * t;
  SHEET_ROWS.forEach((r, k) => { r.style.top = `${94 + k * 54 - (scroll % (54 * 20))}px`; });
  const selRow = Math.floor(t * 5) % 9 + 3, selCol = [4, 5, 4, 2][Math.floor(t * 5) % 4];
  const sr = SHEET_ROWS[selRow].children[selCol].getBoundingClientRect();
  Object.assign(sel.style, { left: `${sr.left}px`, top: `${sr.top}px`, width: `${sr.width}px`, height: `${sr.height}px` });
  hookWords.forEach((w, k) => { const v = eo(seg(t, 0.15 + k * 0.09, 0.45 + k * 0.09)); w.style.opacity = v; w.style.transform = `translateY(${(1 - v) * 40}px)`; w.style.filter = `blur(${(1 - v) * 8}px)`; });
  hookText.style.transform = `scale(${1 + 0.03 * seg(t, 0.4, 3)})`;
  $("#black").style.opacity = Math.max(0, Math.min(seg(t, 2.75, 3.0), 1 - seg(t, 3.0, 3.35)));

  // sky + tower: on for the reveal, away for the app tour, back for the outro
  const skyV = Math.min(eo(seg(t, 3.0, 3.5)), 1 - eio(seg(t, 6.75, 7.0))) + eo(seg(t, APP_OUT, APP_OUT + 0.4));
  const sky = $("#sky"), glow = $("#skyGlow");
  sky.style.opacity = skyV; glow.style.opacity = skyV * (0.8 + 0.2 * Math.sin(t * 1.3));
  sky.style.visibility = skyV > 0 ? "visible" : "hidden";
  sky.style.transform = `translateY(${(1 - skyV) * 40}px) scale(${0.97 + 0.03 * skyV})`;
  starEls.forEach((e, k) => { e.style.opacity = 0.25 + 0.75 * (0.5 + 0.5 * Math.sin(t * 2 + STARS[k].d)); });
  $("#moon").style.transform = `translate(${Math.sin(t * 0.3) * 4}px, ${Math.cos(t * 0.35) * 3}px)`;
  tiles.forEach((tile, i) => {
    const [s, et] = statusAt(i, t), m = ST[s];
    const r = Math.floor(i / PER), c = i % PER, order = (FLOORS - 1 - r) * PER + c;
    const on = eo(seg(t, 3.45 + order * 0.017, 3.6 + order * 0.017));
    if (tile.dataset.s !== s) { tile.dataset.s = s; tile.innerHTML = `<span>${num(i)}</span>${icon(m.icon)}<span class="gloss"></span>`; }
    tile.style.background = on < 1 ? mix("#1a2034", m.bg, on) : m.bg;
    tile.style.color = m.ink;
    tile.querySelectorAll("span, svg").forEach((x) => (x.style.opacity = on));
    let sc = 1 + 0.12 * Math.sin(Math.PI * seg(t, 3.45 + order * 0.017, 3.75 + order * 0.017));
    let shadow = "inset 0 -5px 0 rgba(0,0,0,.18)";
    if (et > 0) { const d = t - et; sc *= 1 + 0.2 * Math.exp(-d * 7) * Math.cos(d * 22); const g = Math.exp(-d * 3); shadow += `, 0 0 0 ${3 * g}px rgba(255,255,255,${g}), 0 0 ${28 * g}px ${6 * g}px ${m.bg}`; }
    tile.style.boxShadow = shadow; tile.style.transform = `scale(${sc})`;
  });

  // reveal headline
  show(capReveal, vis(t, 4.0, 6.75, 0.45), 30);
  show(revealSub, vis(t, 4.3, 6.75, 0.45), 20);

  // the app tour
  const winV = Math.min(eo(seg(t, APP_IN, APP_IN + 0.4)), 1 - eio(seg(t, APP_OUT - 0.25, APP_OUT)));
  win.style.opacity = winV; win.style.visibility = winV > 0 ? "visible" : "hidden";
  win.style.transform = `translateY(${(1 - winV) * 70}px) scale(${0.96 + 0.04 * winV})`;
  const k = sceneAt(t);
  pages.forEach((p, i) => {
    const s = SC[i];
    // a page appears on its cut with a short fade, like a navigation
    const v = i === k ? (i === 0 ? 1 : eo(seg(t, s.t, s.t + 0.12))) : i === k - 1 ? 1 : 0;
    p.style.opacity = v; p.style.zIndex = i === k ? 2 : 1; p.style.visibility = v > 0 ? "visible" : "hidden";
    if (v > 0) { const z = zoomOf(s, Math.min(t, s.t + 2)); p.style.transformOrigin = `${s.focus[0]}px ${s.focus[1]}px`; p.style.transform = `scale(${WIN.s}) translate(0,0)`; p.firstChild.style.transformOrigin = `${s.focus[0]}px ${s.focus[1]}px`; p.firstChild.style.transform = `scale(${z})`; }
  });
  if (k >= 0) urlEl.textContent = `app.crmwala.com/${SC[k].path}`;
  appCaps.forEach((c, i) => { const s = SC[i]; show(c, vis(t, s.t + 0.05, s.t + 1.82, 0.28, 0.16), 18); });
  // the typed question rides inside the AI page so it zooms with it
  const n = Math.round(clamp((t - TYPE_AT) / (TYPE_END - TYPE_AT)) * TYPED.length);
  const caretOn = n < TYPED.length || Math.floor(t * 3) % 2 === 0;
  typeBox.innerHTML = t < 19.5 ? "" : `${TYPED.slice(0, n)}<span class="caret" style="opacity:${caretOn ? 1 : 0}"></span>`;
  typeBox.style.visibility = t >= 19.5 ? "visible" : "hidden";
  pressed.style.opacity = t >= 8.0 && t < 9.0 ? 1 : 0;

  // outro
  show(feedHead, vis(t, 21.05, 22.0, 0.25), 10);
  feedEls.forEach((f, i) => { const v = vis(t, FEED[i][0], 22.0, 0.3, 0.2); f.style.opacity = v; f.style.transform = `translateX(${(1 - eo(clamp(v))) * 60}px)`; f.style.visibility = v > 0 ? "visible" : "hidden"; });
  lockParts.forEach((p, i) => { const v = eo(seg(t, LOCK + 0.15 + i * 0.12, LOCK + 0.6 + i * 0.12)); p.style.opacity = v; p.style.transform = `translateY(${(1 - v) * 30}px)`; });
  lock.style.visibility = t >= LOCK + 0.1 ? "visible" : "hidden";

  // cursor
  const cur = $("#cursor"), rip = $("#ripple");
  if (k >= 0 && t < APP_OUT - 0.2) {
    const s = SC[k]; let j = 0; while (j < s.cur.length - 1 && s.cur[j + 1][0] < t) j++;
    const [t0, a] = s.cur[j], [t1, b] = s.cur[Math.min(j + 1, s.cur.length - 1)];
    const x = t1 > t0 ? eio(seg(t, t0, t1)) : 1;
    const p = toScreen(s, t, [lerp(a[0], b[0], x), lerp(a[1], b[1], x)]);
    const cv = Math.min(eo(seg(t, APP_IN + 0.1, APP_IN + 0.35)), 1 - seg(t, APP_OUT - 0.45, APP_OUT - 0.2));
    const press = s.clicks.some((c) => t >= c - 0.03 && t < c + 0.1);
    cur.style.display = "block"; cur.style.opacity = cv; cur.style.transform = `translate(${p[0] - 8}px, ${p[1] - 6}px) scale(${press ? 0.85 : 1})`;
    const lc = s.clicks.filter((c) => c <= t).pop();
    if (lc != null && t - lc < 0.45) { const d = (t - lc) / 0.45; rip.style.display = "block"; rip.style.opacity = 1 - d; rip.style.transform = `translate(${p[0] - 35}px, ${p[1] - 35}px) scale(${0.3 + d})`; } else rip.style.display = "none";
  } else { cur.style.display = "none"; rip.style.display = "none"; }
}
function mix(a, b, x) {
  const h = (s) => [1, 3, 5].map((k) => parseInt(s.slice(k, k + 2), 16));
  const A = h(a), B = h(b); return `rgb(${A.map((v, k) => Math.round(lerp(v, B[k], x))).join(",")})`;
}
window.render = render;
window.ready = Promise.all([document.fonts.ready, ...[...document.images].map((im) => im.decode().catch(() => {}))]).then(() => { render(0); return true; });
