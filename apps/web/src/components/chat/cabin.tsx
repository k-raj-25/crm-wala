"use client";
import { DoorOpen, Footprints, Hourglass, MessageSquare, X } from "lucide-react";
import { useRouter } from "next/navigation";
import { Dialog as D } from "radix-ui";
import * as React from "react";
import { Avatar, Button, Dialog, DialogContent, DialogFooter, Input, useToast } from "@crm/ui";
import { playReminderSound } from "@/components/reminders/reminders";
import { api } from "@/lib/api";
import { firstRing } from "@/lib/sound";
import { chatLink, type CabinCall } from "@/lib/team-chat";

const ago = (iso: string) => { const m = Math.round((Date.now() - Date.parse(iso)) / 60_000); return m < 1 ? "just now" : `${m} min ago`; };

/** "Rohit is calling you to their cabin": a pop-up over any page, with the reminder chime, until it's answered. */
export function CabinPopup({ calls, onAnswered }: { calls: CabinCall[]; onAnswered: () => void }) {
  const toast = useToast(); const router = useRouter();
  const [busy, setBusy] = React.useState<string | null>(null);
  const [gone, setGone] = React.useState<string[]>([]);
  const chimed = React.useRef(new Set<string>());
  const list = calls.filter((c) => !gone.includes(c.id)); const c = list[0];
  React.useEffect(() => {
    if (!c || chimed.current.has(c.id)) return;
    chimed.current.add(c.id);
    if (!firstRing(`cabin:${c.id}`)) return; // already rang before a reload
    playReminderSound("bell", 80);
    try { navigator.vibrate?.([200, 120, 200]); } catch { /* not on this device */ }
  }, [c?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!c) return null;
  const answer = async (a: "coming" | "soon" | "busy") => {
    setBusy(a);
    try { await api.post(`/api/v1/chat/cabin/${c.id}/answer`, { answer: a }); setGone((g) => [...g, c.id]); onAnswered(); }
    catch (e) { toast.error("Couldn't send your answer", (e as Error).message); } finally { setBusy(null); }
  };
  const who = c.from?.name ?? "Your manager";
  return (
    <D.Root open>
      <D.Portal>
        <D.Overlay className="anim-overlay fixed inset-0 z-[72] bg-[var(--overlay)] backdrop-blur-[3px]" />
        <D.Content aria-describedby="cabin-when" onOpenAutoFocus={(e) => { e.preventDefault(); (e.currentTarget as HTMLElement).focus(); }} onEscapeKeyDown={(e) => e.preventDefault()} onPointerDownOutside={(e) => e.preventDefault()} onInteractOutside={(e) => e.preventDefault()}
          className="anim-dialog glass-pop fixed left-1/2 top-1/2 z-[72] w-[calc(100vw-24px)] max-w-md -translate-x-1/2 -translate-y-1/2 rounded-3xl border border-border p-5 shadow-lg focus:outline-none sm:p-6">
          <div className="flex items-center gap-3">
            <span className="grid size-11 shrink-0 place-items-center rounded-2xl bg-primary-soft text-primary"><DoorOpen className="reminder-bell size-5" /></span>
            <div className="min-w-0 flex-1">
              <p id="cabin-when" className="text-[0.8125rem] font-semibold text-fg-muted">Call to cabin · {ago(c.at)}</p>
              <p className="text-xs text-fg-subtle">{new Date(c.at).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}</p>
            </div>
            {list.length > 1 && <span className="shrink-0 rounded-full bg-bg-subtle px-2.5 py-1 text-xs font-medium text-fg-muted">1 of {list.length}</span>}
          </div>
          <div className="mt-4 flex items-center gap-3">
            <Avatar name={who} src={c.from?.avatar_url} size={44} />
            <D.Title className="min-w-0 flex-1 text-xl font-semibold leading-snug tracking-tight">{who} is calling you to their cabin</D.Title>
          </div>
          {c.note && <p className="mt-3 line-clamp-3 whitespace-pre-line rounded-xl bg-bg-subtle px-3 py-2 text-[0.8125rem] text-fg-muted">{c.note}</p>}
          <div className="mt-6 grid grid-cols-2 gap-2">
            <Button className="col-span-2" onClick={() => void answer("coming")} loading={busy === "coming"}><Footprints /> On my way</Button>
            <Button variant="secondary" onClick={() => void answer("soon")} loading={busy === "soon"}><Hourglass /> In 5 minutes</Button>
            <Button variant="secondary" onClick={() => void answer("busy")} loading={busy === "busy"}><X /> Busy right now</Button>
            <Button variant="ghost" className="col-span-2 border border-border" onClick={() => { setGone((g) => [...g, c.id]); router.push(chatLink(c.conversation_id)); }}><MessageSquare /> Reply in chat</Button>
          </div>
        </D.Content>
      </D.Portal>
    </D.Root>
  );
}

/** Owner or manager: ask a colleague to come over, with an optional line ("bring the Sharma file"). */
export function CallToCabinDialog({ user, open, onOpenChange, onSent }: { user: { id: string; name: string } | null; open: boolean; onOpenChange: (o: boolean) => void; onSent?: () => void }) {
  const toast = useToast(); const [note, setNote] = React.useState(""); const [busy, setBusy] = React.useState(false);
  React.useEffect(() => { if (open) setNote(""); }, [open]);
  const send = async () => {
    if (!user) return;
    setBusy(true);
    try {
      await api.post("/api/v1/chat/cabin", { user_id: user.id, note: note.trim() || undefined });
      toast.success(`${user.name.split(" ")[0]} has been called`, "They get a pop-up with a sound, and you'll see their answer in this chat.");
      onOpenChange(false); onSent?.();
    } catch (e) { toast.error("Couldn't call them", (e as Error).message); } finally { setBusy(false); }
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent size="sm" title={`Call ${user?.name.split(" ")[0] ?? ""} to your cabin`} description="They get a pop-up with a sound on any screen (and on their phone), and can answer On my way, In 5 minutes or Busy.">
        <Input value={note} onChange={(e) => setNote(e.target.value)} maxLength={200} placeholder="Add a line (optional), e.g. bring the Sharma file" aria-label="Note" onKeyDown={(e) => { if (e.key === "Enter") void send(); }} />
        <DialogFooter><Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button><Button loading={busy} onClick={() => void send()}><DoorOpen /> Call to cabin</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
