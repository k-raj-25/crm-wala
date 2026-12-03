"use client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, ListChecks, MapPin, MessageSquareHeart, Plus, Star, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import * as React from "react";
import { Button, Card, Drawer, EmptyState, Input, Segmented, SkeletonRows, formatDate, timeAgo, useToast } from "@crm/ui";
import { PageContainer, PageHeader } from "@/components/shell/page";
import { api } from "@/lib/api";
import { useAccess } from "@/lib/queries";
import type { FeedbackStage, VisitFeedback } from "@/lib/types";
import { FeedbackBadge, FeedbackForm, useFeedbackOptions } from "./feedback-form";

type View = "all" | FeedbackStage;
const PATHS = { lead: "leads", contact: "contacts", company: "companies", deal: "deals" } as const;

function Row({ fb, onOpen, labels }: { fb: VisitFeedback; onOpen: () => void; labels: { interest: Record<string, string>; next: Record<string, string> } }) {
  const rec = fb.related?.find((r) => r.type === "lead") ?? fb.related?.[0];
  return (
    <li className="px-4 py-3.5">
      <div className="flex flex-wrap items-start gap-3">
        <div className="min-w-0 flex-1">
          <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
            {rec ? <Link className="hover:underline" href={`/app/${PATHS[rec.type]}/${rec.id}`}>{rec.label}</Link> : "Client"}
            <FeedbackBadge stage={fb.stage} label={fb.stage_label} />
            {fb.rating && <span className="inline-flex items-center gap-0.5 text-xs text-fg-muted"><Star className="size-3.5 fill-warning text-warning" />{fb.rating}/5</span>}
          </p>
          <p className="mt-0.5 flex flex-wrap items-center gap-x-2 text-xs text-fg-muted">
            <span className="inline-flex items-center gap-1"><MapPin className="size-3" />{fb.unit?.label ?? fb.project?.name ?? fb.visit?.title ?? "Site visit"}</span>
            {fb.visit && <span>· Visited {formatDate(fb.visit.starts_at, "datetime")}</span>}
            {fb.rep && <span>· {fb.rep.name}</span>}
          </p>
          {fb.status === "completed" && (
            <p className="mt-1.5 text-[0.8125rem] text-fg-muted">
              {[fb.interest && labels.interest[fb.interest], fb.next_action && labels.next[fb.next_action], fb.liked && `Liked: ${fb.liked}`, fb.concerns && `Concerns: ${fb.concerns}`].filter(Boolean).join(" · ")}
            </p>)}
          <p className="mt-1 flex flex-wrap gap-x-3 text-xs text-fg-subtle">
            {fb.follow_up_at && <span>Next follow-up {formatDate(fb.follow_up_at, "datetime")}</span>}
            {fb.completed_at && <span>Filled in {timeAgo(fb.completed_at)}</span>}
            {!!fb.reminders?.length && <span className="inline-flex items-center gap-1" title={fb.reminders.map((r) => formatDate(r.at, "datetime")).join("\n")}><Bell className="size-3" />{fb.reminders.length} reminder{fb.reminders.length > 1 ? "s" : ""} sent, last {timeAgo(fb.reminders[fb.reminders.length - 1].at)}</span>}
          </p>
        </div>
        <Button size="sm" variant={fb.status === "pending" ? "primary" : "secondary"} onClick={onOpen}>{fb.status === "pending" ? "Give feedback" : "View / edit"}</Button>
      </div>
    </li>
  );
}

function Questions({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const opts = useFeedbackOptions().data; const qc = useQueryClient(); const toast = useToast();
  const [items, setItems] = React.useState<string[]>([]);
  React.useEffect(() => { if (open && opts) setItems(opts.questions); }, [open, opts]);
  const save = useMutation({ mutationFn: () => api.put("/api/v1/visit-feedback/questions", { questions: items }),
    onSuccess: () => { toast.success("Questions saved"); void qc.invalidateQueries({ queryKey: ["visit-feedback", "options"] }); onOpenChange(false); },
    onError: (e) => toast.error("Couldn't save", (e as Error).message) });
  return (
    <Drawer open={open} onOpenChange={onOpenChange} title="Suggested questions" description="Your team sees these in every site-visit feedback form."
      footer={<Button className="ml-auto" loading={save.isPending} onClick={() => save.mutate()}>Save questions</Button>}>
      <ol className="space-y-2">{items.map((q, i) => (
        <li key={i} className="flex items-center gap-2"><span className="w-5 text-right text-xs text-fg-subtle">{i + 1}.</span>
          <Input value={q} onChange={(e) => setItems((s) => s.map((x, j) => (j === i ? e.target.value : x)))} aria-label={`Question ${i + 1}`} />
          <Button variant="ghost" size="icon-sm" aria-label="Remove question" onClick={() => setItems((s) => s.filter((_, j) => j !== i))}><Trash2 /></Button></li>))}</ol>
      <Button className="mt-3" variant="secondary" size="sm" disabled={items.length >= 30} onClick={() => setItems((s) => [...s, ""])}><Plus /> Add a question</Button>
    </Drawer>
  );
}

/** Visit feedback: every completed site visit's feedback, pending first, with reminders sent and the next follow-up. */
export function VisitFeedbackPage() {
  const { can } = useAccess(); const opts = useFeedbackOptions().data; const params = useSearchParams(); const router = useRouter();
  const [view, setView] = React.useState<View>("feedback_pending"); const [mine, setMine] = React.useState(false);
  const [editing, setEditing] = React.useState(false); const [openFb, setOpenFb] = React.useState<VisitFeedback | null>(null);
  const q = useQuery({ queryKey: ["visit-feedback", "list", mine], queryFn: () => api.page<VisitFeedback>("/api/v1/visit-feedback", mine ? { mine: 1 } : {}) });
  const all = q.data?.data ?? []; const counts = (q.data?.meta.counts ?? {}) as Record<FeedbackStage, number>;
  const rows = view === "all" ? all : all.filter((f) => f.stage === view);
  const openId = params.get("open");
  React.useEffect(() => { if (openId && all.length) { const f = all.find((x) => x.id === openId); if (f) setOpenFb(f); } }, [openId, all]);
  const close = (o: boolean) => { if (!o) { setOpenFb(null); if (openId) router.replace("/app/visit-feedback", { scroll: false }); } };
  const labels = { interest: opts?.interest ?? {}, next: opts?.next_actions ?? {} };
  const n = (k: FeedbackStage) => (counts[k] ? <span className="tabular text-fg-subtle">{counts[k]}</span> : null);
  return (
    <PageContainer>
      <PageHeader title="Visit feedback" description="After every site visit: what the client thought, and what happens next."
        actions={can("settings.manage") ? <Button variant="secondary" onClick={() => setEditing(true)}><ListChecks /> Suggested questions</Button> : undefined} />
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <div className="-mx-1 max-w-full overflow-x-auto px-1"><Segmented value={view} onChange={setView} options={[
          { value: "feedback_pending", label: <>Feedback Pending{n("feedback_pending")}</> },
          { value: "follow_up_required", label: <>Follow-up Required{n("follow_up_required")}</> },
          { value: "feedback_completed", label: <>Completed{n("feedback_completed")}</> }, { value: "all", label: "All" }]} /></div>
        <Segmented size="sm" className="sm:ml-auto" value={mine ? "mine" : "all"} onChange={(v) => setMine(v === "mine")} options={[{ value: "all", label: "Everyone" }, { value: "mine", label: "Mine" }]} />
      </div>
      <Card>
        {q.isLoading ? <div className="p-4"><SkeletonRows rows={4} /></div> : !rows.length ? (
          <EmptyState icon={<MessageSquareHeart />} title={view === "feedback_pending" ? "No feedback waiting" : "Nothing here yet"}
            description="When a site visit is marked done, its feedback shows up here until it's filled in." />
        ) : <ul className="divide-y divide-border">{rows.map((f) => <Row key={f.id} fb={f} labels={labels} onOpen={() => setOpenFb(f)} />)}</ul>}
      </Card>
      <FeedbackForm feedback={openFb} open={!!openFb} onOpenChange={close} />
      <Questions open={editing} onOpenChange={setEditing} />
    </PageContainer>
  );
}
