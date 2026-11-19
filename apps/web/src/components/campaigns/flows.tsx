"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Copy, GitBranch, MoreHorizontal, Plus, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import * as React from "react";
import {
  Badge, Button, Card, ConfirmDialog, Dialog, DialogContent, DialogFooter, DropdownContent, DropdownItem, DropdownMenu, DropdownTrigger, EmptyState, ErrorState, Field, Input, Skeleton, cn, formatDate, useToast,
} from "@crm/ui";
import { PageContainer, PageHeader } from "@/components/shell/page";
import { api } from "@/lib/api";

export type FlowOption = { id: string; label: string; next: string | null };
export type FlowAction = { type: "notify" | "handover" | "tag" | "status"; tag?: string; status?: string };
export type FlowFollowup = { after_hours: number; text: string };
export type FlowStep = { id: string; name: string; text: string; options: FlowOption[]; actions: FlowAction[]; followup?: FlowFollowup | null; pos?: { x: number; y: number } };
export type Flow = { id: string; name: string; steps: FlowStep[]; step_count: number; used_by: number; unreachable: string[]; updated_at: string | null; lead_statuses?: { key: string; label: string }[] };

export const FLOWS_KEY = ["wa-flows"];
export const useFlows = () => useQuery({ queryKey: [...FLOWS_KEY, "list"], queryFn: () => api.get<Flow[]>("/api/v1/wa-flows"), retry: false });

export function FlowsPage() {
  const q = useFlows(); const router = useRouter(); const qc = useQueryClient(); const toast = useToast();
  const [naming, setNaming] = React.useState(false); const [name, setName] = React.useState(""); const [busy, setBusy] = React.useState(false);
  const [del, setDel] = React.useState<Flow | null>(null);
  const create = async () => {
    setBusy(true);
    try { const f = await api.post<Flow>("/api/v1/wa-flows", { name: name.trim() }); router.push(`/app/campaigns/flows/${f.id}`); }
    catch (e) { toast.error("Couldn't create the automation", (e as Error).message); setBusy(false); }
  };
  const copy = async (f: Flow) => {
    try { const n = await api.post<Flow>(`/api/v1/wa-flows/${f.id}/copy`); qc.invalidateQueries({ queryKey: FLOWS_KEY }); toast.success("Copied", n.name); }
    catch (e) { toast.error("Couldn't copy", (e as Error).message); }
  };
  return (
    <PageContainer>
      <PageHeader title="WhatsApp Automation" description="Draw a chat where people tap an answer and get the next message automatically. Run one by attaching it to a campaign."
        back={<Button variant="link" asChild className="mb-2 text-fg-muted"><Link href="/app/campaigns"><ArrowLeft /> Campaigns</Link></Button>}
        actions={<Button onClick={() => { setName(""); setNaming(true); }}><Plus /> New automation</Button>} />
      {q.isError ? <ErrorState onRetry={() => q.refetch()} description={(q.error as Error).message} /> : !q.data ? <div className="grid gap-4 grid-cols-[repeat(auto-fill,minmax(min(100%,24rem),1fr))]">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-44 rounded-2xl" />)}</div> : !q.data.length ? (
        <Card><EmptyState icon={<GitBranch />} title="No automations yet" description="Start with a question like “Still looking for a home?” with two answers, and draw what each answer sends next. A ready example opens when you create one."
          action={<Button onClick={() => setNaming(true)}><Plus /> New automation</Button>} /></Card>
      ) : (
        <ul className="grid gap-4 grid-cols-[repeat(auto-fill,minmax(min(100%,24rem),1fr))]" data-testid="flow-cards">
          {q.data.map((f) => {
            const answers = f.steps.reduce((a, x) => a + x.options.length, 0);
            return (
              <li key={f.id} className="relative min-w-0">
                <Link href={`/app/campaigns/flows/${f.id}`} className="glass flex h-full flex-col rounded-lg border border-border bg-surface p-4 shadow-sm transition-colors hover:border-border-strong hover:bg-surface-hover sm:p-5">
                  <div className="flex items-start justify-between gap-3 pr-9">
                    <p translate="no" className="min-w-0 truncate font-semibold">{f.name}</p>
                    <Badge tone={f.used_by ? "success" : "neutral"}>{f.used_by ? `Used in ${f.used_by}` : "Not used yet"}</Badge>
                  </div>
                  <p className="mt-0.5 truncate text-xs text-fg-muted">{f.step_count} {f.step_count === 1 ? "message" : "messages"}{f.updated_at ? ` · edited ${formatDate(f.updated_at)}` : ""}</p>
                  <p className="mt-4 line-clamp-2 flex-1 text-sm text-fg-muted">{f.steps[0]?.options.length ? `First answers: ${f.steps[0].options.map((o) => o.label).join(", ")}` : "The first message has no answers yet."}</p>
                  <dl className="mt-4 grid grid-cols-3 gap-2 text-xs">
                    <div className="min-w-0"><dt className="truncate text-fg-subtle">Messages</dt><dd className="text-base font-semibold tabular text-fg">{f.step_count}</dd></div>
                    <div className="min-w-0"><dt className="truncate text-fg-subtle">Answers</dt><dd className="text-base font-semibold tabular text-fg">{answers}</dd></div>
                    <div className="min-w-0"><dt className="truncate text-fg-subtle">Campaigns</dt><dd className={cn("text-base font-semibold tabular text-fg", f.used_by > 0 && "text-success")}>{f.used_by}</dd></div>
                  </dl>
                  {f.unreachable.length > 0 && <p className="mt-3 text-xs text-warning">{f.unreachable.length} unused {f.unreachable.length === 1 ? "message" : "messages"}: no answer leads there</p>}
                </Link>
                <div className="absolute right-3 top-3 sm:right-4 sm:top-4">
                  <DropdownMenu><DropdownTrigger asChild><Button variant="ghost" size="icon-sm" aria-label="More"><MoreHorizontal /></Button></DropdownTrigger><DropdownContent>
                    <DropdownItem icon={<Copy />} onSelect={() => copy(f)}>Copy</DropdownItem>
                    <DropdownItem icon={<Trash2 />} danger onSelect={() => setDel(f)}>Delete</DropdownItem>
                  </DropdownContent></DropdownMenu>
                </div>
              </li>);
          })}
        </ul>
      )}
      <Dialog open={naming} onOpenChange={setNaming}><DialogContent title="New automation" description="Give it a name only you see. You can change everything afterwards.">
        <Field label="Name"><Input autoFocus value={name} maxLength={120} placeholder="e.g. Diwali offer replies" onChange={(e) => setName(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && name.trim()) create(); }} /></Field>
        <DialogFooter><Button variant="ghost" onClick={() => setNaming(false)}>Cancel</Button><Button loading={busy} disabled={!name.trim()} onClick={create}>Create</Button></DialogFooter>
      </DialogContent></Dialog>
      <ConfirmDialog open={!!del} onOpenChange={(o) => !o && setDel(null)} title={`Delete “${del?.name ?? ""}”?`} confirmLabel="Delete"
        description="Campaigns that already used it keep working. A campaign that hasn't started yet must have it removed first."
        onConfirm={async () => { try { await api.delete(`/api/v1/wa-flows/${del!.id}`); qc.invalidateQueries({ queryKey: FLOWS_KEY }); setDel(null); } catch (e) { toast.error("Couldn't delete", (e as Error).message); throw e; } }} />
    </PageContainer>
  );
}
