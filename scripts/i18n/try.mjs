// Shows how the web app will translate some text, using the real language file and the real matching rules.
// Usage: node scripts/i18n/try.mjs hi "Thursday, 29 October — here's what needs your attention." "12 leads"
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
const ts = require("typescript");

const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname), "../..");
const [lang, ...texts] = process.argv.slice(2);
if (!lang || !texts.length) { console.error('Usage: node scripts/i18n/try.mjs <hi|hi-Latn|pa> "text" ["more text"…]'); process.exit(1); }
const src = fs.readFileSync(path.join(ROOT, "apps/web/src/lib/i18n/runtime.ts"), "utf8");
const out = path.join(os.tmpdir(), `crm-i18n-runtime-${process.pid}.mjs`);
fs.writeFileSync(out, ts.transpileModule(src, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText);
const { compile, translateWith } = await import(out);
fs.rmSync(out);
const c = compile(lang, JSON.parse(fs.readFileSync(path.join(ROOT, `apps/web/src/lib/i18n/locales/${lang}.json`), "utf8")));
for (const t of texts) console.log(`${t}\n  → ${translateWith(c, t)}`);
