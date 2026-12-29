"use client";
import { X } from "lucide-react";
import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { Dialog as D } from "radix-ui";
import * as React from "react";
import { Button } from "@crm/ui";
import { leadReturn } from "@/lib/lead-return";
import { RecordPage } from "./record-page";

/** Wraps a page of leads: a lead pressed there opens in a large window over the page, kept in the address as ?lead=<id>, so the
 *  list behind keeps its filters and place, Back closes the window and a refresh reopens it. New-tab clicks and links from other
 *  screens still go to the full page. */
export function LeadWindow({ children }: { children: React.ReactNode }) {
  const path = usePathname(); const sp = useSearchParams(); const id = sp.get("lead");
  const opener = React.useRef<HTMLElement | null>(null);
  const href = (lead: string | null) => { const n = new URLSearchParams(sp.toString()); if (lead) n.set("lead", lead); else n.delete("lead"); return `${path}${n.size ? `?${n}` : ""}`; };
  const open = (e: React.MouseEvent) => {
    if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    const a = (e.target as Element).closest<HTMLAnchorElement>("a[href^='/app/leads/']"); const lead = a?.pathname.split("/")[3];
    if (!lead || a!.search || !e.currentTarget.contains(a)) return; // a link to one tab (?tab=whatsapp), and pop-ups drawn elsewhere on the screen, keep going to the full page
    e.preventDefault(); e.stopPropagation(); // so neither the link nor the shell's page skeleton starts
    opener.current = a; window.history.pushState(null, "", href(lead));
  };
  const close = () => { if (opener.current) window.history.back(); else window.history.replaceState(null, "", href(null)); };
  React.useEffect(() => {
    if (!id) return leadReturn.clear(); // closed: opening the lead again starts fresh
    const s = document.documentElement.style; s.overflow = "hidden"; s.scrollbarGutter = "stable"; // the page behind stays still, and keeps its width
    return () => { s.overflow = ""; s.scrollbarGutter = ""; };
  }, [id]);
  return (
    <>
      <div onClickCapture={open}>{children}</div>
      {/* Not modal: call cards, chats, reminders and the guided tour must stay usable over an open lead. */}
      <D.Root open={!!id} onOpenChange={(o) => !o && close()} modal={false}>
        <D.Portal>
          <div aria-hidden onClick={close} className="fixed inset-0 z-[44] bg-[var(--overlay)]" />
          <D.Content data-lead-window aria-describedby={undefined} onInteractOutside={(e) => e.preventDefault()}
            onEscapeKeyDown={(e) => { if ((e.target as Element).closest("input,textarea,[contenteditable=true]")) e.preventDefault(); }} // never drop a half-written note
            onOpenAutoFocus={(e) => { e.preventDefault(); (e.currentTarget as HTMLElement).focus(); }}
            onCloseAutoFocus={(e) => { e.preventDefault(); opener.current?.focus({ preventScroll: true }); opener.current = null; }}
            className="anim-pop fixed inset-0 z-[44] flex flex-col overflow-hidden border-border bg-bg shadow-lg focus:outline-none md:inset-x-10 md:inset-y-6 md:rounded-2xl md:border">
            <div className="flex shrink-0 items-center justify-between gap-3 border-b border-border px-4 py-2 pt-[calc(0.5rem+env(safe-area-inset-top))] sm:px-8">
              <D.Title className="text-[0.8125rem] font-medium text-fg-muted">Lead details</D.Title>
              <div className="flex items-center gap-1">
                <Button variant="ghost" size="sm" asChild><Link href={`/app/leads/${id}`}>Open full page</Link></Button>
                <D.Close asChild><Button variant="ghost" size="icon-sm" aria-label="Close" data-tour="lead-close"><X /></Button></D.Close>
              </div>
            </div>
            <div data-lead-scroll className="min-h-0 flex-1 overflow-y-auto overscroll-contain">{id && <RecordPage key={id} entity="lead" id={id} onClose={close} />}</div>
          </D.Content>
        </D.Portal>
      </D.Root>
    </>
  );
}
