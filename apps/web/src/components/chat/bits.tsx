"use client";
import { CheckSquare, Lightbulb, ListChecks, Loader2, Sparkles, TriangleAlert } from "lucide-react";
import * as React from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Avatar, Badge, Button, DropdownContent, DropdownItem, DropdownMenu, DropdownTrigger, cn, formatDate, useToast } from "@crm/ui";
import { useUI } from "@/components/shell/ui-context";
import { api } from "@/lib/api";
import { useAccess, useMe } from "@/lib/queries";
import { PRESENCE_NAME, PRESENCE_TONE, chatKeys, useChatPulse, type AiNotes, type ChatPerson, type MyStatus, type Presence } from "@/lib/team-chat";

export function PresenceDot({ p, className }: { p?: Presence | null; className?: string }) {
  if (!p) return null;
  return <span title={p.label} aria-label={p.label} className={cn("block size-2.5 rounded-full ring-2 ring-surface", PRESENCE_TONE[p.state], className)} />;
}

export function PersonAvatar({ person, size = 36, presence }: { person?: Pick<ChatPerson, "name" | "avatar_url"> | null; size?: number; presence?: Presence | null }) {
  return (
    <span className="relative inline-flex shrink-0">
      <Avatar name={person?.name} src={person?.avatar_url} size={size} />
      {presence && <PresenceDot p={presence} className="absolute -bottom-0.5 -right-0.5" />}
    </span>
  );
}

/** "2m ago", "1h ago", "2d ago", "1w ago", "3mo ago", "2y ago". */
export function shortAgo(iso: string) {
  const s = Math.max(0, (Date.now() - Date.parse(iso)) / 1000);
  if (s < 60) return "just now";
  const steps: [number, string][] = [[60, "m"], [3600, "h"], [86400, "d"], [604800, "w"], [2629800, "mo"], [31557600, "y"]];
  let unit = steps[0];
  for (const st of steps) if (s >= st[0]) unit = st;
  return `${Math.floor(s / unit[0])}${unit[1]} ago`;
}

const at = (iso: string) => new Date(iso).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });

export function presenceLine(p?: Presence | null) {
  if (!p) return "";
  if (p.state === "busy" && p.until) return `${p.label} until ${at(p.until)}`;
  // "Appear offline" and leave keep their own words; otherwise a person who's gone shows when they were last here
  if ((p.state === "offline" && p.label === "Offline") || (p.state === "away" && p.label === "Away" && !p.until)) {
    if (p.last_seen_at && Date.now() - Date.parse(p.last_seen_at) > 120_000) return `${p.state === "away" ? "Away" : "Offline"} · last seen ${shortAgo(p.last_seen_at)}`;
  }
  return p.label;
}

const STATUS_CHOICES: { key: string; label: string; hint: string; status: "auto" | "busy" | "away" | "offline"; minutes?: number; tone: string }[] = [
  { key: "auto", label: "Automatic", hint: "Online while you use the CRM, Away when you step off", status: "auto", tone: "bg-success" },
  { key: "busy1", label: "Busy for 1 hour", hint: "No chat pop-ups. @mentions and calls still come", status: "busy", minutes: 60, tone: "bg-danger" },
  { key: "busy", label: "Busy until I change it", hint: "No chat pop-ups. @mentions and calls still come", status: "busy", tone: "bg-danger" },
  { key: "away", label: "Away", hint: "Shows you're not at your desk", status: "away", tone: "bg-warning" },
  { key: "offline", label: "Appear offline", hint: "You can still chat; others see you as offline", status: "offline", tone: "bg-fg-subtle/60" },
];

/** Your own status in the chat (top of the chat list): pick Busy, Away or Appear offline, or leave it automatic. */
export function MyStatusMenu() {
  const qc = useQueryClient(); const toast = useToast();
  const me = useMe().data?.user;
  const pulse = useChatPulse(!!me);
  const [mine, setMine] = React.useState<Presence | null>(null);
  const chosen = pulse.data?.me_status ?? null;
  const shown: Presence = mine ?? (chosen ? { state: chosen.status, label: PRESENCE_NAME[chosen.status], last_seen_at: null, until: chosen.until }
    : { state: "online", label: "Automatic", last_seen_at: null });
  const pick = async (c: (typeof STATUS_CHOICES)[number]) => {
    try {
      const r = await api.put<{ me_status: MyStatus; presence: Presence }>("/api/v1/chat/status", { status: c.status, minutes: c.minutes });
      setMine(r.me_status ? { ...r.presence, state: r.me_status.status, label: PRESENCE_NAME[r.me_status.status], until: r.me_status.until } : null);
      void qc.invalidateQueries({ queryKey: chatKeys.pulse }); void qc.invalidateQueries({ queryKey: chatKeys.people });
    } catch (e) { toast.error("Couldn't change your status", (e as Error).message); }
  };
  React.useEffect(() => { setMine(null); }, [chosen?.status, chosen?.until]);
  return (
    <DropdownMenu>
      <DropdownTrigger asChild>
        <button type="button" title={`Your status: ${shown.label}${shown.until ? ` until ${at(shown.until)}` : ""}`} aria-label={`Your status: ${shown.label}${shown.until ? ` until ${at(shown.until)}` : ""}. Change it`}
          className="flex h-8 shrink-0 cursor-pointer items-center gap-1.5 rounded-full px-2 text-xs font-medium text-fg-muted hover:bg-surface-hover hover:text-fg">
          <span className={cn("size-2.5 shrink-0 rounded-full ring-2 ring-surface", PRESENCE_TONE[shown.state])} />
          {/* just the dot next to the switch; the word shows where there is room, the time in the tooltip and the menu */}
          <span className="hidden whitespace-nowrap min-[400px]:inline md:hidden xl:inline">{shown.state === "online" && !chosen ? "Auto" : PRESENCE_NAME[shown.state]}</span>
        </button>
      </DropdownTrigger>
      <DropdownContent align="end" className="w-72">
        <p className="px-2.5 pb-1 pt-1.5 text-xs text-fg-subtle">Your status: <span className="font-medium text-fg">{shown.label}{shown.until ? ` until ${at(shown.until)}` : ""}</span></p>
        {STATUS_CHOICES.map((c) => (
          <DropdownItem key={c.key} onSelect={() => void pick(c)}>
            <span className={cn("mt-1 size-2.5 shrink-0 self-start rounded-full", c.tone)} />
            <span className="min-w-0"><span className="block font-medium">{c.label}</span><span className="block text-xs text-fg-subtle">{c.hint}</span></span>
          </DropdownItem>
        ))}
      </DropdownContent>
    </DropdownMenu>
  );
}

/** AI notes from a recording (team call, client call or meeting): summary, key points, action items (each can become a
 *  to-do), decisions and the next step. `working` and `failed` show their own line. */
export function AiNotesCard({ ai, compact, taskDefaults, onRetry, retrying }: { ai: AiNotes | null | undefined; compact?: boolean; taskDefaults?: Record<string, unknown>; onRetry?: () => void; retrying?: boolean }) {
  const ui = useUI(); const { can } = useAccess();
  if (!ai) return null;
  if (ai.status === "working") return <p className="flex items-center gap-2 text-[0.8125rem] text-fg-muted"><Loader2 className="size-4 animate-spin" /> AI is listening to the recording and writing notes… this takes about a minute.</p>;
  if (ai.status === "failed") {
    return <p className="flex flex-wrap items-center gap-2 text-[0.8125rem] text-danger"><TriangleAlert className="size-4" /> {ai.error || "AI notes failed."}
      {onRetry && <Button size="xs" variant="secondary" loading={retrying} onClick={onRetry}>Try again</Button>}</p>;
  }
  const tone = ai.sentiment === "positive" ? "success" : ai.sentiment === "negative" ? "danger" : "neutral";
  return (
    <div className={cn("space-y-2.5 rounded-xl border border-primary/20 bg-primary-soft/40 p-3 text-[0.8125rem]", compact && "p-2.5")}>
      <p className="flex flex-wrap items-center gap-2 text-xs font-semibold text-primary"><Sparkles className="size-3.5" /> AI notes
        {ai.sentiment && ai.sentiment !== "neutral" && <Badge tone={tone}>{ai.sentiment === "positive" ? "Sounded positive" : "Sounded unhappy"}</Badge>}</p>
      {ai.summary && <p className="whitespace-pre-line text-fg">{ai.summary}</p>}
      {!compact && !!ai.key_points?.length && <ul className="list-disc space-y-0.5 pl-5 text-fg-muted">{ai.key_points.map((k, i) => <li key={i}>{k}</li>)}</ul>}
      {!!ai.decisions?.length && <div><p className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-fg-muted"><Lightbulb className="size-3.5" /> Decided</p>
        <ul className="list-disc space-y-0.5 pl-5">{ai.decisions.map((d, i) => <li key={i}>{d}</li>)}</ul></div>}
      {!!ai.action_items?.length && (
        <div><p className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-fg-muted"><ListChecks className="size-3.5" /> To do</p>
          <ul className="space-y-1">{ai.action_items.map((a, i) => (
            <li key={i} className="flex items-start gap-2">
              <span className="min-w-0 flex-1">{a.text}{a.owner && <span className="text-fg-muted"> · {a.owner}</span>}{a.due && <span className="text-fg-muted"> · by {formatDate(a.due)}</span>}</span>
              {can("tasks.create") && <Button size="xs" variant="ghost" className="shrink-0" onClick={() => ui.openCreate("task", { ...taskDefaults, title: a.text.slice(0, 240), ...(a.due ? { due_at: a.due } : {}) })}><CheckSquare /> Add to-do</Button>}
            </li>))}</ul></div>
      )}
      {ai.next_step && <p><span className="font-semibold">Next step:</span> {ai.next_step}{ai.follow_up_at && <span className="text-fg-muted"> · {formatDate(ai.follow_up_at, "datetime")}</span>}</p>}
    </div>
  );
}
