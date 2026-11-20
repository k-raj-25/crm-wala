"use client";
import { Mail, MessagesSquare } from "lucide-react";
import Link from "next/link";
import { cn } from "@crm/ui";
import { useAccess, useMe } from "@/lib/queries";
import { useChatPulse } from "@/lib/team-chat";

/** The switch at the top of Chats: team Chats or Email (the old Inbox), one page in the menu. Email shows only for people
 *  who may read emails. */
export function ChatsTabs({ active, className }: { active: "chats" | "email"; className?: string }) {
  const { can, restricted } = useAccess(); const me = useMe().data?.user?.id;
  const unread = useChatPulse(!!me && !restricted).data?.unread_total ?? 0;
  const email = can("emails.read");
  const tab = (key: "chats" | "email", href: string, label: string, icon: React.ReactNode, count = 0) => (
    <Link href={href} aria-current={active === key ? "page" : undefined}
      className={cn("inline-flex h-8 items-center gap-1.5 rounded-full px-3 text-sm font-semibold transition-colors [&_svg]:size-4",
        active === key ? "bg-surface text-fg shadow-xs" : "text-fg-muted hover:text-fg")}>
      {icon}{label}
      {count > 0 && <span className="min-w-5 rounded-full bg-primary px-1.5 text-center text-[0.6875rem] leading-5 text-primary-fg">{count > 99 ? "99+" : count}</span>}
    </Link>
  );
  if (!email) return <h1 className={cn("flex items-center gap-2 text-lg font-semibold tracking-tight", className)}>Chats</h1>;
  return (
    <nav aria-label="Chats or email" className={cn("inline-flex shrink-0 items-center gap-0.5 rounded-full bg-bg-subtle p-0.5", className)}>
      {tab("chats", "/app/chat", "Chats", <MessagesSquare />, active === "email" ? unread : 0)}
      {tab("email", "/app/inbox", "Email", <Mail />)}
    </nav>
  );
}
