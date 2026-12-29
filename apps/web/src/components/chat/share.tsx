"use client";
import { MessagesSquare, Search, Send, Users } from "lucide-react";
import { useRouter } from "next/navigation";
import * as React from "react";
import { useAccess } from "@/lib/queries";
import { Button, Dialog, DialogContent, DialogFooter, DropdownContent, DropdownItem, DropdownMenu, DropdownTrigger, Input, Textarea, cn, useDebounce, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { chatLink, openRecordRoom, useChatList, useChatPeople, type ChatCard } from "@/lib/team-chat";
import { PersonAvatar, presenceLine } from "./bits";

export type RecordRef = { type: ChatCard["type"]; id: string; name: string };

/** Send a lead, client, deal, project or flat to a colleague or a chat, as a card they can open (no phone numbers in it). */
export function ShareToChatDialog({ open, onOpenChange, record, body: initial }: { open: boolean; onOpenChange: (o: boolean) => void; record?: RecordRef | null; body?: string }) {
  const people = useChatPeople(open); const chats = useChatList(); const toast = useToast();
  const [q, setQ] = React.useState(""); const [to, setTo] = React.useState<{ kind: "user" | "chat"; id: string; name: string } | null>(null);
  const [body, setBody] = React.useState(initial ?? ""); const [busy, setBusy] = React.useState(false);
  React.useEffect(() => { if (open) { setQ(""); setTo(null); setBody(initial ?? ""); } }, [open, initial]);
  const s = q.trim().toLowerCase();
  const groups = (chats.data ?? []).filter((c) => c.kind !== "direct" && (!s || c.title.toLowerCase().includes(s))).slice(0, 6);
  const ppl = (people.data ?? []).filter((p) => !s || p.name.toLowerCase().includes(s)).slice(0, 30);
  const send = async () => {
    if (!to) return;
    setBusy(true);
    try {
      await api.post("/api/v1/chat/send", { [to.kind === "user" ? "user_id" : "conversation_id"]: to.id, body: body.trim() || undefined,
        card: record ? { type: record.type, id: record.id } : undefined });
      toast.success("Sent", `${record ? record.name : "Message"} sent to ${to.name}.`);
      onOpenChange(false);
    } catch (e) { toast.error("Couldn't send", (e as Error).message); } finally { setBusy(false); }
  };
  const row = (key: string, active: boolean, onClick: () => void, children: React.ReactNode) => (
    <li key={key}><button type="button" onClick={onClick} aria-pressed={active}
      className={cn("flex w-full cursor-pointer items-center gap-3 rounded-lg px-2.5 py-2 text-left transition-colors hover:bg-surface-hover", active && "bg-primary-soft text-primary")}>{children}</button></li>
  );
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title={record ? `Send ${record.name} in team chat` : "Send in team chat"} description="Your colleague gets it as a card they can open. Phone numbers are never included.">
        <Input icon={<Search />} placeholder="Search people or groups" value={q} onChange={(e) => setQ(e.target.value)} autoFocus aria-label="Search people or groups" />
        <ul className="mt-2 max-h-64 space-y-0.5 overflow-y-auto">
          {groups.map((c) => row(c.id, to?.id === c.id, () => setTo({ kind: "chat", id: c.id, name: c.title }),
            <><span className="grid size-8 shrink-0 place-items-center rounded-full bg-primary-soft text-primary"><Users className="size-4" /></span><span className="min-w-0 flex-1 truncate text-sm font-medium">{c.title}</span><span className="text-xs text-fg-subtle">{c.member_count} people</span></>))}
          {ppl.map((p) => row(p.id, to?.id === p.id, () => setTo({ kind: "user", id: p.id, name: p.name }),
            <><PersonAvatar person={p} size={32} presence={p.presence} /><span className="min-w-0 flex-1"><span className="block truncate text-sm font-medium">{p.name}</span><span className="block truncate text-xs text-fg-subtle">{presenceLine(p.presence) || p.role}</span></span></>))}
          {!groups.length && !ppl.length && <li className="px-2 py-6 text-center text-sm text-fg-muted">Nobody matches “{q}”.</li>}
        </ul>
        <Textarea className="mt-3" rows={2} placeholder="Add a message (optional)" value={body} onChange={(e) => setBody(e.target.value)} aria-label="Message" />
        <DialogFooter><Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button><Button disabled={!to} loading={busy} onClick={send}><Send /> Send{to ? ` to ${to.name.split(" ")[0]}` : ""}</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** The Team chat button on a lead, client, deal, project or flat: open its team discussion, or send it to a colleague. */
export function TeamChatButton({ record, size = "md", iconOnly }: { record: RecordRef; size?: "sm" | "md"; iconOnly?: boolean }) {
  const router = useRouter(); const toast = useToast(); const [share, setShare] = React.useState(false); const [busy, setBusy] = React.useState(false);
  const { has } = useAccess();
  const discuss = async () => {
    setBusy(true);
    try { router.push(chatLink(await openRecordRoom(record.type, record.id))); } catch (e) { toast.error("Couldn't open the discussion", (e as Error).message); } finally { setBusy(false); }
  };
  if (!has("team_chat")) return null; // Starter mode: team chat is an add-on
  return (
    <>
      <DropdownMenu>
        <DropdownTrigger asChild>
          <Button variant="secondary" size={iconOnly ? (size === "sm" ? "icon-sm" : "icon") : size} loading={busy} aria-label="Team chat" data-action="team-chat"><MessagesSquare />{!iconOnly && "Team chat"}</Button>
        </DropdownTrigger>
        <DropdownContent align="end" className="w-64">
          <DropdownItem icon={<Users />} onSelect={discuss}>Discuss with team</DropdownItem>
          <DropdownItem icon={<Send />} onSelect={() => setTimeout(() => setShare(true), 0)}>Send to a colleague…</DropdownItem>
        </DropdownContent>
      </DropdownMenu>
      <ShareToChatDialog open={share} onOpenChange={setShare} record={record} />
    </>
  );
}

/** Pick a lead, client, deal, project or flat to attach in the chat, using the CRM's search. */
export function RecordPicker({ open, onOpenChange, onPick }: { open: boolean; onOpenChange: (o: boolean) => void; onPick: (r: RecordRef) => void }) {
  const [q, setQ] = React.useState(""); const dq = useDebounce(q, 250);
  const [res, setRes] = React.useState<Record<string, { id: string; title: string; subtitle: string }[]>>({}); const [busy, setBusy] = React.useState(false);
  React.useEffect(() => { if (open) { setQ(""); setRes({}); } }, [open]);
  React.useEffect(() => {
    if (!dq.trim()) { setRes({}); return; }
    let live = true; setBusy(true);
    api.get<Record<string, { id: string; title: string; subtitle: string }[]>>("/api/v1/search", { q: dq.trim(), limit: 6 }).then((r) => { if (live) setRes(r); }).catch(() => undefined).finally(() => live && setBusy(false));
    return () => { live = false; };
  }, [dq]);
  const groups: [string, RecordRef["type"], string][] = [["leads", "lead", "Leads"], ["contacts", "contact", "Flat owners"], ["deals", "deal", "Deals"], ["projects", "project", "Projects"], ["units", "unit", "Flats"]];
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title="Share a record" description="Search for a lead, flat owner, deal, project or flat.">
        <Input icon={<Search />} placeholder="Type a name or flat number" value={q} onChange={(e) => setQ(e.target.value)} autoFocus aria-label="Search records" />
        <div className="mt-3 max-h-80 space-y-3 overflow-y-auto">
          {groups.filter(([k]) => res[k]?.length).map(([k, type, label]) => (
            <section key={k}><h4 className="px-1 pb-1 text-[0.6875rem] font-semibold uppercase tracking-wider text-fg-subtle">{label}</h4>
              <ul>{res[k].map((r) => <li key={r.id}><button type="button" className="w-full cursor-pointer rounded-lg px-2.5 py-2 text-left hover:bg-surface-hover"
                onClick={() => { onPick({ type, id: r.id, name: r.title }); onOpenChange(false); }}><span className="block truncate text-sm font-medium">{r.title}</span>
                {r.subtitle && <span className="block truncate text-xs text-fg-subtle">{r.subtitle.replace(/[\w.+-]+@[\w-]+\.[\w.]+/g, "").replace(/ · $/, "")}</span>}</button></li>)}</ul></section>
          ))}
          {dq.trim() && !busy && !groups.some(([k]) => res[k]?.length) && <p className="py-6 text-center text-sm text-fg-muted">Nothing found.</p>}
        </div>
      </DialogContent>
    </Dialog>
  );
}
