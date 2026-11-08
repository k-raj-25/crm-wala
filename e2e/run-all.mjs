// One command for every automated check:  npm run test:all   (from the repo root)
//   1. backend API tests (pytest, in its own throwaway crm_test database)
//   2. browser tests (Playwright, in its own throwaway crm_e2e database)
// Add --e2e-only or --api-only to run half. Anything after `--` goes to Playwright, e.g.  npm run test:all -- -- --project=scale
import { spawnSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const win = process.platform === "win32";
const args = process.argv.slice(2);
const sep = args.indexOf("--");
const own = sep === -1 ? args : args.slice(0, sep);
const pw = sep === -1 ? [] : args.slice(sep + 1);
const run = (label, cmd, a, cwd) => {
  console.log(`\n=== ${label} ===`);
  const r = spawnSync(cmd, a, { cwd, stdio: "inherit", shell: win, env: process.env });
  return r.status ?? 1;
};
let failed = [];
if (!own.includes("--e2e-only")) {
  const py = path.join(root, "backend", ".venv", win ? "Scripts" : "bin", win ? "python.exe" : "python");
  if (run("Backend API tests", py, ["-m", "pytest", "-q"], path.join(root, "backend")) !== 0) failed.push("backend API tests");
}
if (!own.includes("--api-only")) {
  if (run("Browser tests (Playwright)", "npx", ["playwright", "test", ...pw], path.join(root, "e2e")) !== 0) failed.push("browser tests");
}
console.log(failed.length ? `\nFAILED: ${failed.join(", ")}` : "\nAll checks passed.");
process.exit(failed.length ? 1 : 0);
