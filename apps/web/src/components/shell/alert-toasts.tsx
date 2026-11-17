"use client";
import { useRouter } from "next/navigation";
import * as React from "react";
import { useToast } from "@crm/ui";
import { useNotifications } from "@/lib/queries";
import type { NotificationItem } from "@/lib/types";
import { useOpenNotification } from "./notifications";

/* Meeting reminders already have their own pop-up (with the chime), so they are not shown twice. */
const SKIP = new Set(["meeting_reminder"]);

/** Shows every new alert (the bell's notifications) as a toast at the bottom right, and as a browser notification when the
    tab is out of sight and the person has allowed them (Settings, Notifications). Alerts already there when the page opens
    are not replayed. The bell polls every 30 seconds, so a new alert shows up within that. */
export function AlertToasts() {
  const q = useNotifications();
  const toast = useToast();
  const open = useOpenNotification();
  const router = useRouter();
  const seen = React.useRef<Set<string> | null>(null);
  const openRef = React.useRef(open); openRef.current = open;

  React.useEffect(() => {
    const items = q.data?.data; if (!items) return;
    if (seen.current === null) { seen.current = new Set(items.map((n) => n.id)); return; }
    const fresh: NotificationItem[] = items.filter((n) => !seen.current!.has(n.id) && !n.read_at && !SKIP.has(n.type));
    items.forEach((n) => seen.current!.add(n.id));
    if (!fresh.length) return;
    const hidden = document.visibilityState === "hidden";
    const canPush = typeof Notification !== "undefined" && Notification.permission === "granted";
    if (hidden && canPush) {
      for (const n of fresh.slice(0, 3)) {
        try {
          const p = new Notification(n.title, { body: n.body ?? undefined, tag: `crm-${n.id}`, icon: "/icons/icon-192.png" });
          p.onclick = () => { window.focus(); p.close(); void openRef.current(n); };
        } catch { /* some phones only allow notifications from a service worker; the toast below still shows */ }
      }
    }
    if (fresh.length > 3) {
      toast.toast({ tone: "info", title: `${fresh.length} new alerts`, action: { label: "View all", onClick: () => router.push("/app/notifications") }, duration: 8000 });
    } else {
      for (const n of fresh) toast.toast({ tone: n.type === "payment_issue" ? "warning" : "info", title: n.title, description: n.body ?? undefined, action: n.link ? { label: "Open", onClick: () => void openRef.current(n) } : undefined, duration: 8000 });
    }
  }, [q.data, toast, router]);
  return null;
}
