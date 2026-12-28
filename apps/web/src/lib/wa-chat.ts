"use client";
import { useRouter } from "next/navigation";
import * as React from "react";
import { navigate } from "@/components/shell/pending-nav";

export type WaChatTarget = { entity: "lead" | "contact"; id: string; text?: string };

/** Event the record page listens for, so "Send on WhatsApp" next to a lead that is already open just switches tab. */
export const WA_CHAT_EVENT = "crm:wa-chat";

/** A number the way wa.me links want it: digits only, with India's code when none was typed. */
export const waNumber = (p: string | null | undefined) => { const d = (p ?? "").replace(/\D/g, ""); return d.length === 10 ? `91${d}` : d; };

/** The lead's (or client's) page opened on its WhatsApp chat, with an optional message ready in the box. No phone number in the link. */
export const waChatHref = ({ entity, id, text }: WaChatTarget) =>
  `/app/${entity === "contact" ? "contacts" : "leads"}/${id}?tab=whatsapp${text ? `&text=${encodeURIComponent(text)}` : ""}`;

/** Opens the integrated WhatsApp chat of a lead or client instead of the WhatsApp app. */
export function useOpenWaChat() {
  const router = useRouter();
  return React.useCallback((t: WaChatTarget) => {
    if (typeof window !== "undefined" && window.location.pathname.replace(/\/$/, "").endsWith(`/${t.id}`)) window.dispatchEvent(new CustomEvent(WA_CHAT_EVENT, { detail: t }));
    else navigate(router, waChatHref(t));
  }, [router]);
}

export type WaChatRef = { entity: "lead" | "contact"; id: string };

/** The chat an alert or push notification points at ("/app/leads/<id>?tab=whatsapp"), or null for any other link. */
export function waChatFromLink(link: string | null | undefined): WaChatRef | null {
  if (!link) return null;
  try {
    const u = new URL(link, "http://x");
    const [app, kind, id, ...rest] = u.pathname.split("/").filter(Boolean);
    if (app !== "app" || (kind !== "leads" && kind !== "contacts") || !id || rest.length || u.searchParams.get("tab") !== "whatsapp") return null;
    return { entity: kind === "contacts" ? "contact" : "lead", id };
  } catch { return null; }
}
