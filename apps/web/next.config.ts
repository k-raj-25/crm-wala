import { execSync } from "node:child_process";
import type { NextConfig } from "next";

// Accepts a full URL or a bare host:port (what Render's private-network `hostport` gives us).
const RAW_API = process.env.API_URL ?? "http://localhost:5000";
const API = /^https?:\/\//.test(RAW_API) ? RAW_API : `http://${RAW_API}`;

// One stamp per build. The service worker carries it, so installed phones spot a new deploy and offer "Refresh".
// Docker builds have no .git, so the build time is the stamp there.
function buildVersion() {
  if (process.env.APP_VERSION) return process.env.APP_VERSION;
  const t = new Date().toISOString().slice(0, 16).replace(/[-:]/g, "").replace("T", "-");
  try { return `${t}-${execSync("git rev-parse --short HEAD", { stdio: ["ignore", "pipe", "ignore"] }).toString().trim()}`; } catch { return t; }
}
// Next loads this file in the main build process and again in each worker that prerenders pages. Worker processes
// would otherwise stamp a different build time (a new minute) than the browser bundle, so the first one to run saves the
// stamp in the environment, which the workers it starts inherit: one build, one version.
const VERSION = (process.env.APP_VERSION ||= buildVersion());

const config: NextConfig = {
  transpilePackages: ["@crm/ui"],
  poweredByHeader: false,
  reactStrictMode: true,
  devIndicators: false,
  env: { NEXT_PUBLIC_APP_VERSION: VERSION },
  // Next.js only nudges us (in builds and dev) about upgrades that fix a security advisory.
  experimental: { agentUpgrade: "security" },
  // Memory-constrained hosts (Render free tier) set SKIP_TYPECHECK=1; types are checked in development / CI with `npm run typecheck`.
  typescript: { ignoreBuildErrors: process.env.SKIP_TYPECHECK === "1" },
  // The browser only ever talks to this origin; /api/* is proxied to Flask so auth cookies are same-site and
  // the admin API (/admin-api) is deliberately NOT exposed through the customer app.
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API}/api/:path*` }];
  },
  async headers() {
    return [{
      source: "/:path*",
      headers: [
        { key: "X-Frame-Options", value: "DENY" },
        { key: "X-Content-Type-Options", value: "nosniff" },
        { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
        { key: "Permissions-Policy", value: "camera=(self), microphone=(self), geolocation=(self)" },
        { key: "Strict-Transport-Security", value: "max-age=63072000; includeSubDomains; preload" },
        { key: "Content-Security-Policy", value: "frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'" },
      ],
    }, {
      // the installed app must always fetch the newest service worker and manifest, never a cached copy
      source: "/sw.js",
      headers: [{ key: "Cache-Control", value: "no-cache, no-store, must-revalidate" }, { key: "Service-Worker-Allowed", value: "/" }],
    }, {
      source: "/manifest.webmanifest",
      headers: [{ key: "Cache-Control", value: "no-cache" }],
    }];
  },
};
export default config;
