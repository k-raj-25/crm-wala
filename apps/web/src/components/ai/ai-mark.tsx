"use client";
import { Sparkles } from "lucide-react";
import { cn, formatDate } from "@crm/ui";
import type { AiMark } from "@/lib/ai";

/** A small "AI" mark on anything the assistant created or changed, so people know to double-check it. */
export function AiMarkBadge({ ai, compact, className }: { ai?: AiMark | null; compact?: boolean; className?: string }) {
  if (!ai || (!ai.created && !ai.updated)) return null;
  const what = ai.created ? (ai.updated ? "Created and later changed by AI" : "Created by AI") : "Changed by AI";
  const tip = `${what}${ai.by ? ` for ${ai.by}` : ""}${ai.at ? `, ${formatDate(ai.at, "datetime")}` : ""}. The AI assistant can make mistakes, so check the details.`;
  return (
    <span title={tip} data-chip="ai-mark" className={cn("inline-flex shrink-0 items-center gap-1 rounded-full border border-primary/30 bg-primary-soft font-medium text-primary", compact ? "px-1.5 py-px text-[0.6875rem]" : "px-2.5 py-1 text-xs", className)}>
      <Sparkles className={compact ? "size-3" : "size-3.5"} aria-hidden /><span>{compact ? "AI" : what}</span><span className="sr-only">{compact ? `. ${tip}` : ". The AI assistant can make mistakes, so check the details."}</span>
    </span>
  );
}
