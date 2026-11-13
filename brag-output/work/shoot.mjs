// Logs into the local app as the demo owner and screenshots pages.
//   node shoot.mjs <out-dir> <name=url-or-js> ...   (a value starting with "js:" is evaluated instead of navigated)
import { spawn } from "node:child_process";
import { mkdirSync, writeFileSync, readFileSync } from "node:fs";
import { resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const out = resolve(process.argv[2]); mkdirSync(out, { recursive: true });
const steps = process.argv.slice(3).map((s) => { const k = s.indexOf("="); return [s.slice(0, k), s.slice(k + 1)]; });
const W = +(process.env.W || 1920), H = +(process.env.H || 1080), DSF = +(process.env.DSF || 1);
const port = 9334;
const proc = spawn("C:/Program Files/Google/Chrome/Application/chrome.exe", ["--headless=new", `--remote-debugging-port=${port}`, `--window-size=${W},${H}`, "--hide-scrollbars",
  `--user-data-dir=${resolve(here, "chrome-app-profile")}`, "--no-first-run", "about:blank"], { stdio: "ignore" });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let targets;
for (let k = 0; k < 50; k++) { try { targets = await (await fetch(`http://127.0.0.1:${port}/json`)).json(); if (targets.some((t) => t.type === "page")) break; } catch {} await sleep(200); }
const ws = new WebSocket(targets.find((t) => t.type === "page").webSocketDebuggerUrl);
await new Promise((r) => ws.addEventListener("open", r));
let id = 0; const pending = new Map();
ws.addEventListener("message", (e) => { const m = JSON.parse(e.data); if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); } });
const send = (method, params = {}) => new Promise((res, rej) => { const i = ++id; pending.set(i, (m) => (m.error ? rej(new Error(JSON.stringify(m.error))) : res(m.result))); ws.send(JSON.stringify({ id: i, method, params })); });
const ev = async (expression) => { const r = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true }); return r.exceptionDetails ? `ERR ${r.exceptionDetails.exception?.description}` : r.result.value; };
await send("Page.enable"); await send("Runtime.enable");
const SCRUB = readFileSync(resolve(here, "scrub.js"), "utf8");
const shot = async (name) => { await ev(SCRUB); await sleep(500); await ev(SCRUB); const { data } = await send("Page.captureScreenshot", { format: "png" }); writeFileSync(resolve(out, `${name}.png`), Buffer.from(data, "base64")); console.log("shot", name, await ev("location.pathname")); };
await send("Emulation.setDeviceMetricsOverride", { width: W, height: H, deviceScaleFactor: DSF, mobile: false });
await send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: "dark" }, { name: "prefers-reduced-motion", value: "reduce" }] });
const go = async (url) => { await send("Page.navigate", { url }); await sleep(600); for (let k = 0; k < 40; k++) { if ((await ev("document.readyState")) === "complete") break; await sleep(150); } await sleep(2200); };

await go("http://localhost:3000/login");
if (!(await ev("location.pathname")).startsWith("/app")) {
  await ev(`localStorage.setItem('theme','dark'); true`);
  const fill = (sel, v) => ev(`(() => { const el = document.querySelector('${sel}'); const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set; el.focus(); set.call(el, '${v}'); el.dispatchEvent(new Event('input', { bubbles: true })); return true; })()`);
  await fill('input[type=email]', "demo@demo.crmwala.dev"); await fill('input[autocomplete=current-password]', "Demo@12345");
  await sleep(400); await shot("login");
  await ev(`document.querySelector('button[type=submit]').click()`); await sleep(4000);
  console.log("after login:", await ev("location.pathname"));
}
for (const [name, v] of steps) {
  if (v.startsWith("js:")) { console.log(name, await ev(v.slice(3))); await sleep(1500); }
  else if (v.startsWith("text:")) { await send("Input.insertText", { text: v.slice(5) }); await sleep(300); }
  else if (v.startsWith("key:")) { for (const type of ["keyDown", "keyUp"]) await send("Input.dispatchKeyEvent", { type, key: "Enter", code: "Enter", windowsVirtualKeyCode: 13, text: type === "keyDown" ? String.fromCharCode(13) : undefined }); await sleep(+v.slice(4) || 4000); }
  else await go(v.startsWith("http") ? v : `http://localhost:3000${v}`);
  if (!name.startsWith("_")) await shot(name);
}
ws.close(); proc.kill();
