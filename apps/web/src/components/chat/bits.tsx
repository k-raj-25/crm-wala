"use client";
import { CheckSquare, Lightbulb, ListChecks, Loader2, Sparkles, TriangleAlert } from "lucide-react";
import * as React from "react";
import { Avatar, Badge, Button, cn, formatDate } from "@crm/ui";
import { useUI } from "@/components/shell/ui-context";
import { useAccess } from "@/lib/queries";
import { PRESENCE_TONE, type AiNotes, type ChatPerson, type Presence } from "@/lib/team-chat";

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

export function presenceLine(p?: Presence | null) {
  if (!p) return "";
  if (p.state === "away" && p.last_seen_at) return `Last seen ${formatDate(p.last_seen_at, "datetime")}`;
  return p.label;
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
