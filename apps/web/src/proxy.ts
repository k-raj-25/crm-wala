import { NextResponse, type NextRequest } from "next/server";
import { homeFor } from "@/lib/home";

// Same API address as next.config.ts (a full URL or Render's bare host:port).
const RAW_API = process.env.API_URL ?? "http://localhost:5000";
const API = /^https?:\/\//.test(RAW_API) ? RAW_API : `http://${RAW_API}`;

/**
 * Someone already signed in who opens Sign in, Sign up or Forgot password goes straight to their dashboard, before the form
 * is drawn. The session is checked with the API, not guessed from the cookie, so a stale or revoked cookie just shows the
 * form (no redirect loop with /app, which sends signed-out people here). Sign-out lands on /login?signed_out=1, which is
 * never redirected. When only the long-lived refresh cookie is left (the short access cookie lapsed), the page itself
 * finishes the check in the browser (useRedirectIfSignedIn).
 */
export async function proxy(req: NextRequest) {
  const { pathname, searchParams } = req.nextUrl;
  if (searchParams.has("signed_out") || !req.cookies.has("crm_access")) return NextResponse.next();
  try {
    const r = await fetch(`${API}/api/v1/auth/me`, {
      headers: { cookie: req.headers.get("cookie") ?? "", accept: "application/json" },
      cache: "no-store",
      signal: AbortSignal.timeout(3000),
    });
    if (!r.ok) return NextResponse.next();
    const me = (await r.json())?.data;
    if (!me?.user) return NextResponse.next();
    return NextResponse.redirect(new URL(homeFor(me, pathname === "/login" ? searchParams.get("next") : null), req.url));
  } catch {
    return NextResponse.next(); // API slow or down: show the form as before
  }
}

export const config = { matcher: ["/login", "/signup", "/forgot-password"] };
