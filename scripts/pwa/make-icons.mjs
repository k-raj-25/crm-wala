// Draws the app icons (home screen, splash, Apple touch icon) from the CRM Wala logo mark.
// Run from the repo root after changing the logo:  node scripts/pwa/make-icons.mjs
// Needs Playwright (preinstalled in cloud sessions; elsewhere `npx playwright install chromium`).
import { createRequire } from "node:module";
import path from "node:path";
const require = createRequire(import.meta.url);
let pw; try { pw = require("playwright"); } catch { pw = require("/opt/node-tools/node_modules/playwright"); }

const OUT = path.resolve("apps/web/public/icons");
// Same drawing as LogoMark in packages/ui/src/components/logo.tsx.
const GLYPH = `<path d="M10 21.5c0-3.6 2.6-5.6 6-5.6 2.2 0 3.8.8 4.8 2" stroke="#fff" stroke-width="2.6" stroke-linecap="round" fill="none"/>
  <circle cx="21.5" cy="11" r="2.4" fill="#fff"/><path d="M11 11.2h5" stroke="#fff" stroke-width="2.6" stroke-linecap="round" opacity=".55"/>`;
const GRAD = `<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#7c74ff"/><stop offset="1" stop-color="#4f46e5"/></linearGradient></defs>`;
// "any": the rounded tile itself. "full": edge-to-edge square, mark shrunk into the middle so Android's circle/squircle masks
// (and iOS's rounded corners) never cut it.
const svg = (kind) => kind === "any"
  ? `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">${GRAD}<rect width="32" height="32" rx="9" fill="url(#g)"/>${GLYPH}</svg>`
  : `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">${GRAD}<rect width="32" height="32" fill="url(#g)"/><g transform="translate(16 16) scale(${kind === "maskable" ? 1.15 : 1.3}) translate(-16 -16.2)">${GLYPH}</g></svg>`;

const ICONS = [
  ["icon-192.png", 192, "any"], ["icon-512.png", 512, "any"],
  ["maskable-192.png", 192, "maskable"], ["maskable-512.png", 512, "maskable"],
  ["apple-touch-icon.png", 180, "apple"],
];

const browser = await pw.chromium.launch();
const page = await browser.newPage();
for (const [name, size, kind] of ICONS) {
  await page.setViewportSize({ width: size, height: size });
  await page.setContent(`<html><body style="margin:0;background:transparent">${svg(kind).replace("<svg ", `<svg width="${size}" height="${size}" `)}</body></html>`);
  await page.screenshot({ path: path.join(OUT, name), omitBackground: kind === "any", clip: { x: 0, y: 0, width: size, height: size } });
  console.log("wrote", name);
}
await browser.close();
