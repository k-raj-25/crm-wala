"use client";
import { Info } from "lucide-react";
import { Popover as P, Tooltip as T } from "radix-ui";
import * as React from "react";
import { cn } from "../lib/cn";
import { Kbd } from "./kbd";

export const TooltipProvider = ({ children }: { children: React.ReactNode }) => <T.Provider delayDuration={250} skipDelayDuration={150}>{children}</T.Provider>;

export function Tooltip({ content, shortcut, children, side = "top" }: { content: React.ReactNode; shortcut?: string; children: React.ReactElement; side?: "top" | "right" | "bottom" | "left" }) {
  if (!content) return children;
  return (
    <T.Root>
      <T.Trigger asChild>{children}</T.Trigger>
      <T.Portal>
        <T.Content side={side} sideOffset={6} className={cn("anim-pop z-[100] flex items-center gap-2 rounded-md bg-fg px-2.5 py-1.5 text-xs font-medium text-bg shadow-md")}>
          {content}{shortcut && <Kbd className="border-white/20 bg-white/10 text-inherit">{shortcut}</Kbd>}
        </T.Content>
      </T.Portal>
    </T.Root>
  );
}

/** Small "i" button: opens on hover, keyboard focus and tap, so the help also works on phones. */
export function InfoTip({ children, label = "More info", className }: { children: React.ReactNode; label?: string; className?: string }) {
  const [open, setOpen] = React.useState(false);
  const hover = React.useRef(false);
  const enter = (e: React.PointerEvent) => { if (e.pointerType === "mouse") { hover.current = true; setOpen(true); } };
  const leave = (e: React.PointerEvent) => { if (e.pointerType === "mouse") { hover.current = false; setTimeout(() => { if (!hover.current) setOpen(false); }, 120); } };
  return (
    <P.Root open={open} onOpenChange={setOpen}>
      <P.Trigger asChild>
        <button type="button" aria-label={label} onPointerEnter={enter} onPointerLeave={leave}
          className={cn("inline-flex size-5 shrink-0 items-center justify-center rounded-full text-fg-subtle outline-none transition-colors hover:text-fg focus-visible:ring-2 focus-visible:ring-ring", className)}>
          <Info className="size-3.5" aria-hidden />
        </button>
      </P.Trigger>
      <P.Portal>
        <P.Content side="top" sideOffset={6} collisionPadding={12} onOpenAutoFocus={(e) => e.preventDefault()} onPointerEnter={enter} onPointerLeave={leave}
          className={cn("anim-pop z-[100] max-w-[min(20rem,calc(100vw-1.5rem))] rounded-md bg-fg px-3 py-2 text-xs font-medium leading-relaxed text-bg shadow-md")}>
          {children}
          <P.Arrow className="fill-fg" />
        </P.Content>
      </P.Portal>
    </P.Root>
  );
}
