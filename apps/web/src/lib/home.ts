import type { Me } from "./types";

/** Pages a signed-in person never needs to see again; a ?next= pointing at one of them is ignored. */
const SIGNED_OUT_PAGES = ["/login", "/signup", "/forgot-password"];

/** A ?next= is only followed when it stays on this site ("/app/leads"), never "//other.site" or "/\other.site". */
export function safeNext(next: string | null | undefined): string | null {
  if (!next || !next.startsWith("/") || next.startsWith("//") || next.startsWith("/\\")) return null;
  const path = next.split(/[?#]/)[0];
  return SIGNED_OUT_PAGES.includes(path) ? null : next;
}

/** Where someone lands once signed in: their ?next= if safe, the setup wizard for an owner who hasn't finished it, else the dashboard. */
export function homeFor(me: Pick<Me, "workspace" | "role">, next?: string | null): string {
  return safeNext(next) ?? (me.workspace && !me.workspace.onboarding_completed_at && me.role?.key === "owner" ? "/onboarding" : "/app");
}
