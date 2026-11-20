"use client";
import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import * as React from "react";
import { useToast, WhatsAppIcon } from "@crm/ui";
import { api } from "@/lib/api";
import { pushActive, syncPush } from "@/lib/push";
import { useNotifications } from "@/lib/queries";
import type { NotificationItem } from "@/lib/types";
import { waChatFromLink } from "@/lib/wa-chat";
import { useWaPopup } from "@/lib/wa-popup";
import { alertTitle, useOpenNotification } from "./notifications";

/* Meeting reminders already have their own pop-up (with the chime), so they are not shown twice. */
const SKIP = new Set(["meeting_reminder"]);
/* An @mention in team chat already pops up from the chat itself (components/chat/chat-agent.tsx). */

/** Shows every new alert (the bell's notifications) as a toast at the top right. Alerts already there when the page
    opens are not replayed.
    How fast: where this device allowed alerts (Settings, Notifications), the server pushes each one the moment it is saved
    (lib/push.ts, /sw.js), the worker tells this page, and the bell refreshes at once. The worker also shows it as a
    phone or computer notification when the CRM isn't in front, or is closed. Otherwise the bell's 30-second check
    finds it, and with the tab in the background the page shows the browser notification itself. */
export function AlertToasts() {
  const q = useNotifications();
  const toast = useToast();
  const open = useOpenNotification();
  const router = useRouter();
  const seen = React.useRef<Set<string> | null>(null);
  const openRef = React.useRef(open); openRef.current = open;
  const qc = useQueryClient();
  const pop = useWaPopup(); const popRef = React.useRef(pop); popRef.current = pop;

  // instant alerts from the server, through the service worker
  React.useEffect(() => {
    void syncPush();
    if (typeof navigator === "undefined" || !("serviceWorker" in navigator)) return;
    const onMsg = (e: MessageEvent) => {
      const d = e.data as { type?: string; link?: string; id?: string | null } | null;
      if (d?.type === "crm-alert") void qc.invalidateQueries({ queryKey: ["notifications"] });
      else if (d?.type === "crm-open" && d.link) {
        void openRef.current({ id: d.id ?? "", link: d.link, read_at: d.id ? null : "read", type: "system", title: "", body: null, created_at: "" });
      }
    };
    navigator.serviceWorker.addEventListener("message", onMsg);
    return () => navigator.serviceWorker.removeEventListener("message", onMsg);
  }, [qc]);

  React.useEffect(() => {
    const items = q.data?.data; if (!items) return;
    if (seen.current === null) { seen.current = new Set(items.map((n) => n.id)); return; }
    let fresh: NotificationItem[] = items.filter((n) => !seen.current!.has(n.id) && !n.read_at && !SKIP.has(n.type) && !(n.type === "mention" && n.link?.startsWith("/app/chat/")));
    items.forEach((n) => seen.current!.add(n.id));
    // A reply in a chat that's open in the WhatsApp window: you're reading it (or its tab gets an unread count). If it's
    // showing right now, no alert is needed and it counts as read.
    fresh = fresh.filter((n) => {
      const chat = n.type === "whatsapp_reply" ? waChatFromLink(n.link) : null;
      if (!chat || !popRef.current?.noteIncoming(chat)) return true;
      api.post(`/api/v1/notifications/${n.id}/read`).then(() => qc.invalidateQueries({ queryKey: ["notifications"] })).catch(() => {});
      return false;
    });
    if (!fresh.length) return;
    const hidden = document.visibilityState === "hidden";
    // with web push on, the service worker has already shown it on the phone or computer
    const canNotify = !pushActive && typeof Notification !== "undefined" && Notification.permission === "granted";
    if (hidden && canNotify) {
      for (const n of fresh.slice(0, 3)) {
        try {
          const p = new Notification(alertTitle(n), { body: n.body ?? undefined, tag: `crm-${n.id}`, icon: n.type === "whatsapp_reply" ? "/icons/whatsapp-192.png" : "/icons/icon-192.png" });
          p.onclick = () => { window.focus(); p.close(); void openRef.current(n); };
        } catch { /* some phones only allow notifications from a service worker; the toast below still shows */ }
      }
    }
    if (fresh.length > 3) {
      toast.toast({ tone: "info", title: `${fresh.length} new alerts`, action: { label: "View all", onClick: () => router.push("/app/notifications") }, duration: 8000 });
    } else {
      for (const n of fresh) toast.toast({ tone: n.type === "payment_issue" ? "warning" : "info", icon: n.type === "whatsapp_reply" ? <WhatsAppIcon className="size-5" /> : undefined, title: alertTitle(n), description: n.body ?? undefined, action: n.link ? { label: "Open", onClick: () => void openRef.current(n) } : undefined, duration: 8000 });
    }
  }, [q.data, toast, router, qc]);
  return null;
}
