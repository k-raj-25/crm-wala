// Drives headless Chrome over CDP (Node's built-in WebSocket) and writes one JPEG per frame.
//   node capture.mjs <out-dir> [fps=30] [duration=22] [only=t1,t2,...]
import { spawn } from "node:child_process";
import { mkdirSync, writeFileSync } from "node:fs";
import { resolve, dirname } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const out = resolve(process.argv[2] || "frames");
const fps = +(process.argv[3] || 30), dur = +(process.argv[4] || 22);
const only = process.argv[5] ? process.argv[5].split(",").map(Number) : null;
mkdirSync(out, { recursive: true });

const chrome = "C:/Program Files/Google/Chrome/Application/chrome.exe";
const port = 9333;
const proc = spawn(chrome, ["--headless=new", `--remote-debugging-port=${port}`, "--window-size=1920,1080", "--force-device-scale-factor=1", "--hide-scrollbars",
  "--allow-file-access-from-files", `--user-data-dir=${resolve(here, "chrome-profile")}`, "--no-first-run", "about:blank"], { stdio: "ignore" });

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let targets;
for (let k = 0; k < 50; k++) { try { targets = await (await fetch(`http://127.0.0.1:${port}/json`)).json(); if (targets.some((t) => t.type === "page")) break; } catch {} await sleep(200); }
const page = targets.find((t) => t.type === "page");
const ws = new WebSocket(page.webSocketDebuggerUrl);
await new Promise((r) => ws.addEventListener("open", r));
let id = 0; const pending = new Map();
ws.addEventListener("message", (e) => { const m = JSON.parse(e.data); if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); } });
const send = (method, params = {}) => new Promise((res, rej) => { const i = ++id; pending.set(i, (m) => (m.error ? rej(new Error(JSON.stringify(m.error))) : res(m.result))); ws.send(JSON.stringify({ id: i, method, params })); });
const evalJs = async (expression) => { const r = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true }); if (r.exceptionDetails) throw new Error(JSON.stringify(r.exceptionDetails)); return r.result.value; };

await send("Page.enable");
await send("Emulation.setDeviceMetricsOverride", { width: 1920, height: 1080, deviceScaleFactor: 1, mobile: false });
await send("Page.navigate", { url: pathToFileURL(resolve(here, "video.html")).href });
for (let k = 0; k < 100; k++) { try { if (await evalJs("!!window.ready")) break; } catch {} await sleep(100); }
await evalJs("window.ready");

const times = only ?? Array.from({ length: Math.round(fps * dur) }, (_, f) => f / fps);
for (let f = 0; f < times.length; f++) {
  const t = times[f];
  await evalJs(`render(${t}); document.body.offsetHeight; true`);
  const { data } = await send("Page.captureScreenshot", { format: "jpeg", quality: 94, captureBeyondViewport: false });
  const name = only ? `t${t.toFixed(2)}.jpg` : `f${String(f).padStart(4, "0")}.jpg`;
  writeFileSync(resolve(out, name), Buffer.from(data, "base64"));
  if (f % 60 === 0) process.stdout.write(`${f}/${times.length}\n`);
}
ws.close(); proc.kill();
console.log("done");
