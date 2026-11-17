"use client";
import { AlertTriangle, Info, X } from "lucide-react";
import { AnimatePresence, motion } from "framer-motion";
import * as React from "react";
import { cn } from "../lib/cn";

type Tone = "success" | "error" | "info" | "warning";
type Toast = { id: number; tone: Tone; icon?: React.ReactNode; title: string; description?: string; action?: { label: string; onClick: () => void } };
type Ctx = { toast: (t: Omit<Toast, "id"> & { duration?: number }) => void; success: (title: string, description?: string) => void; error: (title: string, description?: string) => void };
const ToastCtx = React.createContext<Ctx | null>(null);

export const useToast = () => {
  const c = React.useContext(ToastCtx);
  if (!c) throw new Error("useToast must be used inside <ToastProvider>");
  return c;
};

function SuccessCheck() {
  return (
    <svg viewBox="0 0 24 24" className="size-5" fill="none" aria-hidden>
      <circle cx="12" cy="12" r="10" className="fill-success" />
      <path d="M7.5 12.5l3 3 6-6.5" stroke="white" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" strokeDasharray="24" style={{ animation: "check-draw 380ms 80ms ease-out both" }} />
    </svg>
  );
}

/** The WhatsApp logo (brand green; the same in every appearance). */
export function WhatsAppIcon({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} aria-hidden>
      <path fill="#25D366" d="M12.04 2C6.58 2 2.13 6.45 2.13 11.91c0 1.75.46 3.45 1.32 4.95L2.05 22l5.25-1.38a9.9 9.9 0 0 0 4.74 1.21h.01c5.46 0 9.91-4.45 9.91-9.91 0-2.65-1.03-5.14-2.9-7.01A9.84 9.84 0 0 0 12.04 2z" />
      <path fill="#fff" d="M17.47 14.38c-.3-.15-1.76-.87-2.03-.97-.27-.1-.47-.15-.67.15-.2.3-.77.97-.94 1.17-.17.2-.35.22-.65.07-.3-.15-1.26-.46-2.4-1.48-.89-.79-1.49-1.77-1.66-2.07-.17-.3-.02-.46.13-.61.14-.13.3-.35.45-.52.15-.17.2-.3.3-.5.1-.2.05-.37-.02-.52-.08-.15-.67-1.62-.92-2.22-.24-.58-.49-.5-.67-.51h-.57c-.2 0-.52.07-.8.37-.27.3-1.04 1.02-1.04 2.48 0 1.46 1.07 2.88 1.21 3.08.15.2 2.1 3.2 5.08 4.49.71.31 1.26.49 1.69.63.71.23 1.36.2 1.87.12.57-.09 1.76-.72 2.01-1.41.25-.69.25-1.29.17-1.41-.07-.12-.27-.2-.57-.35z" />
    </svg>
  );
}

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [items, setItems] = React.useState<Toast[]>([]);
  const id = React.useRef(0);
  const dismiss = (i: number) => setItems((p) => p.filter((t) => t.id !== i));
  const toast = React.useCallback((t: Omit<Toast, "id"> & { duration?: number }) => {
    const n = ++id.current;
    setItems((p) => [...p.slice(-3), { ...t, id: n }]);
    setTimeout(() => dismiss(n), t.duration ?? (t.tone === "error" ? 6500 : 3800));
  }, []);
  const ctx = React.useMemo<Ctx>(() => ({ toast, success: (title, description) => toast({ tone: "success", title, description }), error: (title, description) => toast({ tone: "error", title, description }) }), [toast]);
  return (
    <ToastCtx.Provider value={ctx}>
      {children}
      <div className="pointer-events-none fixed inset-x-0 bottom-[calc(9.25rem+env(safe-area-inset-bottom))] z-[200] flex flex-col items-center gap-2 px-4 md:bottom-[5.5rem] md:items-end md:px-6" role="region" aria-label="Notifications" aria-live="polite">
        <AnimatePresence initial={false}>
          {items.map((t) => (
            <motion.div key={t.id} layout initial={{ y: 16, scale: 0.96 }} animate={{ y: 0, scale: 1 }} exit={{ opacity: 0, transition: { duration: 0 } }} transition={{ type: "spring", stiffness: 500, damping: 36 }}
              className="pointer-events-auto flex w-full max-w-sm items-start gap-3 glass-pop rounded-lg border border-border p-3.5 shadow-lg">
              <span className={cn("mt-0.5 shrink-0", t.tone === "error" && "text-danger", t.tone === "info" && !t.icon && "text-info", t.tone === "warning" && "text-warning")}>
                {t.icon ? t.icon : t.tone === "success" ? <SuccessCheck /> : t.tone === "info" ? <Info className="size-5" /> : <AlertTriangle className="size-5" />}
              </span>
              <div className="min-w-0 flex-1">
                <p className="text-sm font-medium">{t.title}</p>
                {t.description && <p className="mt-0.5 text-[0.8125rem] text-fg-muted">{t.description}</p>}
                {t.action && <button className="mt-1.5 text-[0.8125rem] font-medium text-primary hover:underline" onClick={() => { t.action!.onClick(); dismiss(t.id); }}>{t.action.label}</button>}
              </div>
              <button aria-label="Dismiss" onClick={() => dismiss(t.id)} className="-mr-1 rounded-[2px] p-1 text-fg-subtle hover:bg-surface-hover hover:text-fg"><X className="size-4" /></button>
            </motion.div>
          ))}
        </AnimatePresence>
      </div>
    </ToastCtx.Provider>
  );
}
