// Public, no-auth, no-API-call "I'm awake" answer for uptime monitors (keeps a free Render instance from sleeping).
export const dynamic = "force-dynamic";

export function GET() {
  return new Response("ok", { headers: { "content-type": "text/plain", "cache-control": "no-store" } });
}

export const HEAD = GET;
