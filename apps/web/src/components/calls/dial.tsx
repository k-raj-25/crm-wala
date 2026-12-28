"use client";
import { useQueryClient } from "@tanstack/react-query";
import { Phone } from "lucide-react";
import * as React from "react";
import { Button, Dialog, DialogContent, DialogFooter } from "@crm/ui";
import { api } from "@/lib/api";
import { useAccess } from "@/lib/queries";
import type { Call } from "@/lib/types";
import { isMasked } from "../records/phone-field";
import { useUI } from "../shell/ui-context";

type Who = { entity: "lead" | "contact"; id: string; name: string };
/** `call` is the call the server kept for this press: its id, null when it wasn't the first one, undefined until the server answers. */
type Dialled = Who & { at: string; call?: string | null };

// kept in the browser's storage: a phone may close the page while the person is talking
const KEY = "crm-dialled"; const EVENT = "crm-dialled"; const FOR = 6 * 3600e3;
const read = (): Dialled | null => { try { const d = JSON.parse(localStorage.getItem(KEY) ?? "null"); return d && Date.now() - +new Date(d.at) < FOR ? d : null; } catch { return null; } };
const write = (d: Dialled | null) => { try { if (d) localStorage.setItem(KEY, JSON.stringify(d)); else localStorage.removeItem(KEY); } catch { /* private mode */ } };

export const telHref = (phone: string) => `tel:${phone.replace(/[^\d+]/g, "")}`;

/** Tells the server Call was pressed. Safe to repeat: the same press is only kept once. */
function useRegister() {
  const qc = useQueryClient();
  return React.useCallback(async (d: Dialled) => {
    const c = await api.post<Call | null>("/api/v1/calls/dialled", { [`${d.entity}_id`]: d.id, at: d.at });
    if (read()?.at === d.at) write({ ...d, call: c?.id ?? null });
    if (c) for (const k of ["record", "timeline", "calls", "leads", "contacts", "next-action", "next-actions", "first-call-waiting", "my-day", "dashboard"]) qc.invalidateQueries({ queryKey: [k] });
    return c?.id ?? null;
  }, [qc]);
}

/** For the onClick of a tel: link: notes the press, and asks how the call went when the person is back (see DialPrompt). */
export function useDial() {
  const { can } = useAccess(); const register = useRegister(); const ok = can("meetings.create");
  return React.useCallback((who: Who) => {
    if (!ok) return;
    const d: Dialled = { ...who, at: new Date().toISOString() };
    write(d); window.dispatchEvent(new Event(EVENT));
    register(d).catch(() => undefined); // tried again when they come back
  }, [ok, register]);
}

/** Call from the person's own phone. A missing or hidden number can't be dialled, so then it only offers to log a call. */
export function DialButton({ entity, id, name, phone, label = "Call", short, ...btn }: Who & { phone?: string | null; label?: string; /** only the icon on a phone screen */ short?: boolean } & Pick<React.ComponentProps<typeof Button>, "variant" | "size" | "className" | "disabled">) {
  const dial = useDial(); const ui = useUI(); const text = (t: string) => <span className={short ? "hidden sm:inline" : undefined}>{t}</span>;
  if (!phone || isMasked(phone)) return <Button variant="secondary" {...btn} aria-label="Log a call" onClick={() => ui.openCreate("call", { [`${entity}_id`]: id })}><Phone /> {text("Log a call")}</Button>;
  return <Button variant="secondary" {...btn} asChild><a href={telHref(phone)} aria-label={`Call ${name}`} onClick={() => dial({ entity, id, name })}><Phone /> {text(label)}</a></Button>;
}

/** Once the person is back from their phone app: "Log this call?", which they can skip. */
export function DialPrompt() {
  const ui = useUI(); const register = useRegister();
  const [d, setD] = React.useState<Dialled | null>(null); const [busy, setBusy] = React.useState(false);
  React.useEffect(() => {
    let timer = 0;
    const back = () => {
      const p = read(); if (!p || document.visibilityState !== "visible") return;
      setD(p); if (p.call === undefined) register(p).catch(() => undefined);
    };
    // a computer with no phone app never leaves the page, so ask after a moment there too
    const pressed = () => { clearTimeout(timer); timer = window.setTimeout(() => { if (document.hasFocus()) back(); }, 4000); };
    back(); // the phone closed the page during the call
    document.addEventListener("visibilitychange", back); window.addEventListener("focus", back); window.addEventListener(EVENT, pressed);
    return () => { clearTimeout(timer); document.removeEventListener("visibilitychange", back); window.removeEventListener("focus", back); window.removeEventListener(EVENT, pressed); };
  }, [register]);
  const close = () => { write(null); setD(null); };
  const log = async () => {
    if (!d) return;
    setBusy(true);
    const saved = read(); const call = saved?.at === d.at && saved.call !== undefined ? saved.call : await register(d).catch(() => null);
    setBusy(false); close();
    ui.openCreate("call", { ...(call ? { id: call } : {}), [`${d.entity}_id`]: d.id, when: d.at, status: "completed", direction: "outbound" });
  };
  return (
    <Dialog open={!!d} onOpenChange={(o) => !o && close()}>
      {d && <DialogContent title="Log this call?" description={`You called ${d.name}. Note how it went, or skip it.`}>
        <DialogFooter><Button variant="secondary" onClick={close}>Skip</Button><Button onClick={log} loading={busy}>Log call</Button></DialogFooter>
      </DialogContent>}
    </Dialog>
  );
}
