// Builds (unless told to skip) and starts the customer website for the tests, pointing it at the test API.
import { spawnSync, spawn } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const web = path.join(root, "apps", "web");
const port = process.env.E2E_WEB_PORT ?? "3055";
const bin = path.join(root, "node_modules", ".bin", process.platform === "win32" ? "next.cmd" : "next");
const shell = process.platform === "win32";

if (process.env.E2E_SKIP_BUILD === "1" && existsSync(path.join(web, ".next", "BUILD_ID"))) {
  console.log("E2E_SKIP_BUILD=1: reusing the existing build. (It must have been built with API_URL=" + process.env.API_URL + ")");
} else {
  console.log("Building the website (takes a few minutes the first time)...");
  const b = spawnSync(bin, ["build"], { cwd: web, stdio: "inherit", env: process.env, shell });
  if (b.status !== 0) process.exit(b.status ?? 1);
}
const s = spawn(bin, ["start", "-p", port], { cwd: web, stdio: "inherit", env: process.env, shell });
s.on("exit", (c) => process.exit(c ?? 0));
process.on("SIGTERM", () => s.kill("SIGTERM"));
process.on("SIGINT", () => s.kill("SIGINT"));
