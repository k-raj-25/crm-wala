// Draws the app icons (home screen, splash, Apple touch icon, favicon.ico) from the RealtyXpo square mark.
// Run from the repo root after changing the logo:  node scripts/pwa/make-icons.mjs
// Needs Playwright (preinstalled in cloud sessions; elsewhere `npx playwright install chromium`).
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";
const require = createRequire(import.meta.url);
let pw; try { pw = require("playwright"); } catch { pw = require("/opt/node-tools/node_modules/playwright"); }

const OUT = path.resolve("apps/web/public/icons");
// The same file LogoMark (packages/ui/src/components/logo.tsx) and the favicon (apps/web/src/app/icon.svg) use.
const MARK = fs.readFileSync(path.resolve("apps/web/public/brand/realtyxpo-mark.svg"), "utf8");
const TILE = "#000000"; // the mark's own black tile
// "any": the rounded tile itself, transparent corners. "maskable"/"apple": edge-to-edge black square with the mark shrunk
// into the middle, so Android's circle/squircle masks (and iOS's rounded corners) never cut the arrow.
const SCALE = { any: 1, maskable: 0.78, apple: 0.9 };

const ICONS = [
  ["icon-192.png", 192, "any"], ["icon-512.png", 512, "any"],
  ["maskable-192.png", 192, "maskable"], ["maskable-512.png", 512, "maskable"],
  ["apple-touch-icon.png", 180, "apple"],
  ["favicon-16.png", 16, "any"], ["favicon-32.png", 32, "any"], ["favicon-48.png", 48, "any"],
];

const browser = await pw.chromium.launch();
const page = await browser.newPage();
for (const [name, size, kind] of ICONS) {
  await page.setViewportSize({ width: size, height: size });
  const s = Math.round(size * SCALE[kind]);
  const svg = MARK.replace(/<svg([^>]*?) width="[^"]*" height="[^"]*"/, `<svg$1 width="${s}" height="${s}"`);
  await page.setContent(`<html><body style="margin:0;width:${size}px;height:${size}px;display:grid;place-items:center;background:${kind === "any" ? "transparent" : TILE}">${svg}</body></html>`);
  await page.screenshot({ path: path.join(OUT, name), omitBackground: kind === "any", clip: { x: 0, y: 0, width: size, height: size } });
  console.log("wrote", name);
}
await browser.close();

// favicon.ico (16/32/48 PNGs inside one .ico) for browsers that don't read the SVG favicon.
const sizes = [16, 32, 48];
const pngs = sizes.map((n) => fs.readFileSync(path.join(OUT, `favicon-${n}.png`)));
const head = Buffer.alloc(6 + 16 * pngs.length);
head.writeUInt16LE(0, 0); head.writeUInt16LE(1, 2); head.writeUInt16LE(pngs.length, 4);
let offset = head.length;
pngs.forEach((png, i) => {
  const e = 6 + 16 * i;
  head.writeUInt8(sizes[i], e); head.writeUInt8(sizes[i], e + 1); head.writeUInt16LE(1, e + 4); head.writeUInt16LE(32, e + 6);
  head.writeUInt32LE(png.length, e + 8); head.writeUInt32LE(offset, e + 12); offset += png.length;
});
fs.writeFileSync(path.resolve("apps/web/src/app/favicon.ico"), Buffer.concat([head, ...pngs]));
sizes.forEach((n) => fs.unlinkSync(path.join(OUT, `favicon-${n}.png`)));
console.log("wrote apps/web/src/app/favicon.ico");
