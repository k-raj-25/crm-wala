"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Copy, GitBranch, MoreHorizontal, Plus, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import * as React from "react";
import {
  Badge, Button, Card, ConfirmDialog, Dialog, DialogContent, DialogFooter, DropdownContent, DropdownItem, DropdownMenu, DropdownTrigger, EmptyState, ErrorState, Field, Input, Skeleton, formatDate, useToast,
} from "@crm/ui";
import { PageContainer, PageHeader } from "@/components/shell/page";
import { api } from "@/lib/api";

export type FlowOption = { id: string; label: string; next: string | null };
export type FlowAction = { type: "notify" | "handover" | "tag" | "status"; tag?: string; status?: string };
export type FlowFollowup = { after_hours: number; text: string };
export type FlowStep = { id: string; name: string; text: string; options: FlowOption[]; actions: FlowAction[]; followup?: FlowFollowup | null };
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
    catch (e) { toast.error("Couldn't create the flow", (e as Error).message); setBusy(false); }
  };
  const copy = async (f: Flow) => {
    try { const n = await api.post<Flow>(`/api/v1/wa-flows/${f.id}/copy`); qc.invalidateQueries({ queryKey: FLOWS_KEY }); toast.success("Copied", n.name); }
    catch (e) { toast.error("Couldn't copy", (e as Error).message); }
  };
  return (
    <PageContainer>
      <PageHeader title="Reply flows" description="A chat where people tap an answer and get the next message automatically. Run one by attaching it to a campaign."
        back={<Button variant="link" asChild className="mb-2 text-fg-muted"><Link href="/app/campaigns"><ArrowLeft /> Campaigns</Link></Button>}
        actions={<Button onClick={() => { setName(""); setNaming(true); }}><Plus /> New flow</Button>} />
      {q.isError ? <ErrorState onRetry={() => q.refetch()} description={(q.error as Error).message} /> : !q.data ? <Skeleton className="h-52 rounded-2xl" /> : !q.data.length ? (
        <Card><EmptyState icon={<GitBranch />} title="No flows yet" description="Start with a question like “Still looking for a home?” with two answers, and decide what each answer sends next. A ready example opens when you create one."
          action={<Button onClick={() => setNaming(true)}><Plus /> New flow</Button>} /></Card>
      ) : (
        <ul className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,22rem),1fr))] gap-4" data-testid="flow-cards">
          {q.data.map((f) => (
            <li key={f.id} className="min-w-0">
              <Card className="flex h-full flex-col p-4">
                <div className="flex items-start gap-2">
                  <Link href={`/app/campaigns/flows/${f.id}`} className="min-w-0 flex-1"><p translate="no" className="truncate font-medium hover:underline">{f.name}</p>
                    <p className="text-xs text-fg-muted">{f.step_count} {f.step_count === 1 ? "step" : "steps"}{f.updated_at ? ` · edited ${formatDate(f.updated_at)}` : ""}</p></Link>
                  <DropdownMenu><DropdownTrigger asChild><Button variant="ghost" size="icon" aria-label="More"><MoreHorizontal /></Button></DropdownTrigger><DropdownContent>
                    <DropdownItem icon={<Copy />} onSelect={() => copy(f)}>Copy</DropdownItem>
                    <DropdownItem icon={<Trash2 />} danger onSelect={() => setDel(f)}>Delete</DropdownItem>
                  </DropdownContent></DropdownMenu>
                </div>
                <p className="mt-3 line-clamp-2 flex-1 text-sm text-fg-muted">{f.steps[0]?.options.length ? `First answers: ${f.steps[0].options.map((o) => o.label).join(", ")}` : "The first step has no answers yet."}</p>
                <div className="mt-3 flex flex-wrap gap-1.5">
                  <Badge tone={f.used_by ? "success" : "neutral"}>{f.used_by ? `Used in ${f.used_by} ${f.used_by === 1 ? "campaign" : "campaigns"}` : "Not used yet"}</Badge>
                  {f.unreachable.length > 0 && <Badge tone="warning">{f.unreachable.length} unused {f.unreachable.length === 1 ? "step" : "steps"}</Badge>}
                </div>
              </Card>
            </li>))}
        </ul>
      )}
      <Dialog open={naming} onOpenChange={setNaming}><DialogContent title="New flow" description="Give it a name only you see. You can change everything afterwards.">
        <Field label="Name"><Input autoFocus value={name} maxLength={120} placeholder="e.g. Diwali offer replies" onChange={(e) => setName(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && name.trim()) create(); }} /></Field>
        <DialogFooter><Button variant="ghost" onClick={() => setNaming(false)}>Cancel</Button><Button loading={busy} disabled={!name.trim()} onClick={create}>Create</Button></DialogFooter>
      </DialogContent></Dialog>
      <ConfirmDialog open={!!del} onOpenChange={(o) => !o && setDel(null)} title={`Delete “${del?.name ?? ""}”?`} confirmLabel="Delete"
        description="Campaigns that already used it keep working. A campaign that hasn't started yet must have it removed first."
        onConfirm={async () => { try { await api.delete(`/api/v1/wa-flows/${del!.id}`); qc.invalidateQueries({ queryKey: FLOWS_KEY }); setDel(null); } catch (e) { toast.error("Couldn't delete", (e as Error).message); throw e; } }} />
    </PageContainer>
  );
}
