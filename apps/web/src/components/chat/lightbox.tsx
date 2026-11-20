"use client";
import { ChevronLeft, ChevronRight, Download, X } from "lucide-react";
import { Dialog as D } from "radix-ui";
import * as React from "react";
import { formatDate } from "@crm/ui";

export type LightboxImage = { key: string; url: string; name: string; by: string; at: string };

/** Photos sent in a chat, opened large on the same page. Left and right arrow keys (or a swipe on a phone) step through
 *  the chat's photos; Esc or the cross closes it. */
export function Lightbox({ images, index, onIndex, onClose }: { images: LightboxImage[]; index: number | null; onIndex: (i: number) => void; onClose: () => void }) {
  const img = index === null ? null : images[index];
  const go = React.useCallback((step: number) => { if (index === null) return; const n = index + step; if (n >= 0 && n < images.length) onIndex(n); }, [index, images.length, onIndex]);
  const swipe = React.useRef<number | null>(null);
  React.useEffect(() => {
    if (index === null) return;
    const k = (e: KeyboardEvent) => { if (e.key === "ArrowLeft") { e.preventDefault(); go(-1); } if (e.key === "ArrowRight") { e.preventDefault(); go(1); } };
    window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k);
  }, [index, go]);
  // the next and previous photos load in the background, so stepping is instant
  React.useEffect(() => { if (index === null) return; [index - 1, index + 1].forEach((i) => { const u = images[i]?.url; if (u) { const p = new Image(); p.src = u; } }); }, [index, images]);
  const nav = "absolute top-1/2 grid size-11 -translate-y-1/2 cursor-pointer place-items-center rounded-full bg-black/45 text-white backdrop-blur hover:bg-black/65 disabled:pointer-events-none disabled:opacity-0 [&_svg]:size-6";
  return (
    <D.Root open={!!img} onOpenChange={(o) => !o && onClose()}>
      <D.Portal>
        <D.Overlay className="anim-overlay fixed inset-0 z-[80] bg-black/85" />
        <D.Content aria-describedby={undefined} className="fixed inset-0 z-[80] flex flex-col text-white focus:outline-none"
          onPointerDown={(e) => { swipe.current = e.clientX; }} onPointerUp={(e) => { if (swipe.current !== null && Math.abs(e.clientX - swipe.current) > 60) go(e.clientX < swipe.current ? 1 : -1); swipe.current = null; }}>
          {img && <>
            <div className="flex items-center gap-3 px-4 pb-2 pt-[calc(0.75rem+env(safe-area-inset-top))]">
              <div className="min-w-0 flex-1">
                <D.Title className="truncate text-sm font-semibold">{img.by}</D.Title>
                <p className="truncate text-xs text-white/70">{formatDate(img.at, "datetime")} · {index! + 1} of {images.length}</p>
              </div>
              <a href={`${img.url}?download=1`} aria-label="Download" className="grid size-10 place-items-center rounded-full hover:bg-white/10"><Download className="size-5" /></a>
              <D.Close aria-label="Close" className="grid size-10 cursor-pointer place-items-center rounded-full hover:bg-white/10"><X className="size-5" /></D.Close>
            </div>
            <div className="relative flex min-h-0 flex-1 items-center justify-center px-2 pb-[calc(1rem+env(safe-area-inset-bottom))] sm:px-16" onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}>
              <img key={img.key} src={img.url} alt={img.name} className="max-h-full max-w-full select-none rounded-lg object-contain shadow-2xl" draggable={false} />
              <button type="button" aria-label="Previous photo" className={`${nav} left-2 sm:left-4`} disabled={index === 0} onClick={() => go(-1)}><ChevronLeft /></button>
              <button type="button" aria-label="Next photo" className={`${nav} right-2 sm:right-4`} disabled={index === images.length - 1} onClick={() => go(1)}><ChevronRight /></button>
            </div>
          </>}
        </D.Content>
      </D.Portal>
    </D.Root>
  );
}
