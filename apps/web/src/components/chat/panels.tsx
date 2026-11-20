"use client";
import { useQueryClient } from "@tanstack/react-query";
import { Bell, BellOff, Check, Crown, LogOut, MessageSquare, Pencil, Search, Star, UserMinus, UserPlus, Users } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { Badge, Button, ConfirmDialog, Dialog, DialogContent, DialogFooter, Drawer, DropdownContent, DropdownItem, DropdownMenu, DropdownSeparator, DropdownTrigger, Field, Input, Segmented, Textarea, cn, formatDate, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { useMe } from "@/lib/queries";
import { chatKeys, openDirectChat, useChatPeople, type ChatDetail, type ChatPerson } from "@/lib/team-chat";
import { PersonAvatar, presenceLine } from "./bits";

function PeoplePicker({ people, selected, onToggle, single, exclude }: { people: ChatPerson[]; selected: Set<string>; onToggle: (p: ChatPerson) => void; single?: boolean; exclude?: Set<string> }) {
  const [q, setQ] = React.useState("");
  const s = q.trim().toLowerCase();
  const list = people.filter((p) => !exclude?.has(p.id) && (!s || p.name.toLowerCase().includes(s) || (p.job_role ?? "").toLowerCase().includes(s)));
  return (
    <div>
      <Input icon={<Search />} placeholder="Search colleagues" value={q} onChange={(e) => setQ(e.target.value)} autoFocus aria-label="Search colleagues" />
      <ul className="mt-2 max-h-72 space-y-0.5 overflow-y-auto">
        {list.map((p) => {
          const on = selected.has(p.id);
          return (
            <li key={p.id}><button type="button" onClick={() => onToggle(p)} aria-pressed={on}
              className={cn("flex w-full cursor-pointer items-center gap-3 rounded-lg px-2.5 py-2 text-left transition-colors hover:bg-surface-hover", on && "bg-primary-soft")}>
              <PersonAvatar person={p} size={34} presence={p.presence} />
              <span className="min-w-0 flex-1"><span className="block truncate text-sm font-medium">{p.name}</span><span className="block truncate text-xs text-fg-subtle">{presenceLine(p.presence) || p.job_role || p.role}</span></span>
              {!single && <span className={cn("grid size-5 place-items-center rounded-md border", on ? "border-primary bg-primary text-primary-fg" : "border-border-strong")}>{on && <Check className="size-3.5" />}</span>}
            </button></li>
          );
        })}
        {!list.length && <li className="px-2 py-6 text-center text-sm text-fg-muted">{people.length ? `Nobody matches “${q}”.` : "No colleagues yet. Invite your team from Settings → Team."}</li>}
      </ul>
    </div>
  );
}

/** Start a one-on-one chat or make a group. */
export function NewChatDialog({ open, onOpenChange, onOpened }: { open: boolean; onOpenChange: (o: boolean) => void; onOpened: (id: string) => void }) {
  const people = useChatPeople(open); const toast = useToast(); const qc = useQueryClient();
  const [mode, setMode] = React.useState<"direct" | "group">("direct");
  const [sel, setSel] = React.useState<Set<string>>(new Set()); const [title, setTitle] = React.useState(""); const [busy, setBusy] = React.useState(false);
  React.useEffect(() => { if (open) { setMode("direct"); setSel(new Set()); setTitle(""); } }, [open]);
  const go = async (fn: () => Promise<string>) => {
    setBusy(true);
    try { const id = await fn(); void qc.invalidateQueries({ queryKey: chatKeys.list }); onOpenChange(false); onOpened(id); }
    catch (e) { toast.error("Couldn't open the chat", (e as Error).message); } finally { setBusy(false); }
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title="New chat" description="Message one colleague, or make a group for a team, a project or a site visit.">
        <Segmented value={mode} onChange={setMode} options={[{ value: "direct", label: "One person", icon: <MessageSquare className="size-3.5" /> }, { value: "group", label: "Group", icon: <Users className="size-3.5" /> }]} />
        <div className="mt-3 space-y-3">
          {mode === "group" && <Field label="Group name"><Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. Sector 150 site team" maxLength={120} /></Field>}
          <PeoplePicker people={people.data ?? []} selected={sel} single={mode === "direct"}
            onToggle={(p) => mode === "direct" ? void go(() => openDirectChat(p.id)) : setSel((s) => { const n = new Set(s); if (n.has(p.id)) n.delete(p.id); else n.add(p.id); return n; })} />
        </div>
        {mode === "group" && (
          <DialogFooter>
            <span className="mr-auto text-xs text-fg-muted">{sel.size ? `${sel.size} selected, plus you` : "Pick who's in the group"}</span>
            <Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button>
            <Button disabled={!sel.size || !title.trim()} loading={busy} onClick={() => void go(async () => (await api.post<ChatDetail>("/api/v1/chat/conversations", { kind: "group", title: title.trim(), member_ids: [...sel] })).id)}>Create group</Button>
          </DialogFooter>
        )}
      </DialogContent>
    </Dialog>
  );
}

const MUTE = [{ label: "For 1 hour", minutes: 60 }, { label: "For 8 hours", minutes: 480 }, { label: "For a week", minutes: 7 * 24 * 60 }, { label: "Until I turn it back on", minutes: 5 * 365 * 24 * 60 }];

/** Who's in the chat, and its settings: name, mute, star, add or remove people, leave. */
export function ChatInfo({ open, onOpenChange, chat, onLeft, onOpenChat }: { open: boolean; onOpenChange: (o: boolean) => void; chat: ChatDetail | undefined; onLeft: () => void; onOpenChat: (id: string) => void }) {
  const me = useMe().data?.user?.id; const qc = useQueryClient(); const toast = useToast();
  const people = useChatPeople(open);
  const [adding, setAdding] = React.useState(false); const [sel, setSel] = React.useState<Set<string>>(new Set());
  const [rename, setRename] = React.useState<{ title: string; description: string } | null>(null);
  const [leaving, setLeaving] = React.useState(false);
  if (!chat) return null;
  const refresh = (d?: ChatDetail) => { if (d) qc.setQueryData(chatKeys.detail(chat.id), d); else void qc.invalidateQueries({ queryKey: chatKeys.detail(chat.id) }); void qc.invalidateQueries({ queryKey: chatKeys.list }); };
  const run = async (f: () => Promise<ChatDetail | void | unknown>, ok?: string) => {
    try { const r = await f(); refresh(r && typeof r === "object" && "members" in (r as object) ? (r as ChatDetail) : undefined); if (ok) toast.success(ok); } catch (e) { toast.error("Couldn't do that", (e as Error).message); }
  };
  const admin = chat.me.admin; const group = chat.kind !== "direct";
  const memberIds = new Set(chat.members.map((m) => m.id));
  return (
    <>
      <Drawer open={open} onOpenChange={onOpenChange} title={chat.title} description={chat.kind === "direct" ? "One-on-one chat" : chat.kind === "record" ? "Team discussion about a record" : `Group · ${chat.members.length} people`} width={420}>
        <div className="space-y-5">
          {chat.description && <p className="text-sm text-fg-muted">{chat.description}</p>}
          <div className="flex flex-wrap gap-2">
            {chat.kind === "group" && admin && <Button size="sm" variant="secondary" onClick={() => setRename({ title: chat.title, description: chat.description ?? "" })}><Pencil /> Rename</Button>}
            <DropdownMenu>
              <DropdownTrigger asChild><Button size="sm" variant="secondary">{chat.me.muted ? <BellOff /> : <Bell />}{chat.me.muted ? "Muted" : "Mute"}</Button></DropdownTrigger>
              <DropdownContent align="start" className="w-56">
                {MUTE.map((m) => <DropdownItem key={m.minutes} onSelect={() => void run(() => api.post(`/api/v1/chat/conversations/${chat.id}/mute`, { minutes: m.minutes }), "Muted. You won't get alerts from this chat, except when someone @mentions you.")}>{m.label}</DropdownItem>)}
                {chat.me.muted && <><DropdownSeparator /><DropdownItem icon={<Bell />} onSelect={() => void run(() => api.post(`/api/v1/chat/conversations/${chat.id}/mute`, { minutes: 0 }), "Alerts are back on.")}>Turn alerts back on</DropdownItem></>}
              </DropdownContent>
            </DropdownMenu>
            <Button size="sm" variant="secondary" onClick={() => void run(() => api.post(`/api/v1/chat/conversations/${chat.id}/star`, { starred: !chat.me.starred }))}><Star className={cn(chat.me.starred && "fill-warning text-warning")} />{chat.me.starred ? "Starred" : "Star"}</Button>
            {chat.record_url && <Button size="sm" variant="secondary" asChild><Link href={chat.record_url}>Open record</Link></Button>}
          </div>
          {chat.me.muted && chat.me.muted_until && <p className="text-xs text-fg-muted">Muted until {formatDate(chat.me.muted_until, "datetime")}. @mentions still reach you.</p>}

          <section>
            <div className="mb-2 flex items-center justify-between"><h3 className="text-sm font-semibold">People</h3>
              {group && (chat.kind === "record" || admin) && <Button size="xs" variant="ghost" onClick={() => { setSel(new Set()); setAdding(true); }}><UserPlus /> Add</Button>}</div>
            <ul className="space-y-0.5">
              {chat.members.map((m) => (
                <li key={m.id} className="flex items-center gap-3 rounded-lg px-1.5 py-1.5">
                  <PersonAvatar person={m} size={34} presence={m.presence} />
                  <span className="min-w-0 flex-1"><span className="flex items-center gap-1.5 truncate text-sm font-medium">{m.id === me ? "You" : m.name}{m.role === "admin" && group && <Badge tone="neutral">Admin</Badge>}</span>
                    <span className="block truncate text-xs text-fg-subtle">{presenceLine(m.presence) || m.job_role}</span></span>
                  {m.id !== me && (
                    <DropdownMenu>
                      <DropdownTrigger asChild><Button size="xs" variant="ghost" aria-label={`Options for ${m.name}`}>•••</Button></DropdownTrigger>
                      <DropdownContent className="w-56">
                        {chat.kind !== "direct" && <DropdownItem icon={<MessageSquare />} onSelect={() => void openDirectChat(m.id).then((id) => { onOpenChange(false); onOpenChat(id); })}>Message {m.name.split(" ")[0]}</DropdownItem>}
                        {group && admin && <DropdownItem icon={<Crown />} onSelect={() => void run(() => api.post(`/api/v1/chat/conversations/${chat.id}/members/${m.id}/role`, { role: m.role === "admin" ? "member" : "admin" }))}>{m.role === "admin" ? "Remove as admin" : "Make admin"}</DropdownItem>}
                        {group && admin && <DropdownItem icon={<UserMinus />} danger onSelect={() => void run(() => api.delete(`/api/v1/chat/conversations/${chat.id}/members/${m.id}`), `${m.name} was removed.`)}>Remove from chat</DropdownItem>}
                        {chat.kind === "direct" && <DropdownItem disabled>Only you two see this chat</DropdownItem>}
                      </DropdownContent>
                    </DropdownMenu>
                  )}
                </li>
              ))}
            </ul>
          </section>

          {group && <Button variant="danger-soft" size="sm" onClick={() => setLeaving(true)}><LogOut /> Leave {chat.kind === "record" ? "discussion" : "group"}</Button>}
        </div>
      </Drawer>

      <Dialog open={adding} onOpenChange={setAdding}>
        <DialogContent title="Add people">
          <PeoplePicker people={people.data ?? []} exclude={memberIds} selected={sel} onToggle={(p) => setSel((s) => { const n = new Set(s); if (n.has(p.id)) n.delete(p.id); else n.add(p.id); return n; })} />
          <DialogFooter><Button variant="secondary" onClick={() => setAdding(false)}>Cancel</Button>
            <Button disabled={!sel.size} onClick={() => void run(() => api.post(`/api/v1/chat/conversations/${chat.id}/members`, { user_ids: [...sel] })).then(() => setAdding(false))}><UserPlus /> Add {sel.size || ""}</Button></DialogFooter>
        </DialogContent>
      </Dialog>
      <Dialog open={!!rename} onOpenChange={(o) => !o && setRename(null)}>
        <DialogContent title="Rename group">
          {rename && <div className="space-y-3">
            <Field label="Name"><Input value={rename.title} onChange={(e) => setRename({ ...rename, title: e.target.value })} maxLength={120} autoFocus /></Field>
            <Field label="What it's for" hint="Optional"><Textarea rows={2} value={rename.description} onChange={(e) => setRename({ ...rename, description: e.target.value })} maxLength={300} /></Field>
          </div>}
          <DialogFooter><Button variant="secondary" onClick={() => setRename(null)}>Cancel</Button>
            <Button disabled={!rename?.title.trim()} onClick={() => void run(() => api.patch(`/api/v1/chat/conversations/${chat.id}`, { title: rename!.title.trim(), description: rename!.description.trim() || null })).then(() => setRename(null))}>Save</Button></DialogFooter>
        </DialogContent>
      </Dialog>
      <ConfirmDialog open={leaving} onOpenChange={setLeaving} title={`Leave ${chat.title}?`} description="You stop getting its messages. Someone in it can add you back." confirmLabel="Leave"
        onConfirm={async () => { await api.delete(`/api/v1/chat/conversations/${chat.id}/members/${me}`); void qc.invalidateQueries({ queryKey: chatKeys.list }); onOpenChange(false); onLeft(); }} />
    </>
  );
}
