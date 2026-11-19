"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowLeft, Plus, Save, Trash2, X } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import * as React from "react";
import { Badge, Button, Card, CardBody, ErrorState, Field, Input, NativeSelect, Skeleton, Textarea, cn, useToast } from "@crm/ui";
import { PageContainer, PageHeader } from "@/components/shell/page";
import { api } from "@/lib/api";
import { FLOWS_KEY, type Flow, type FlowAction, type FlowOption, type FlowStep } from "./flows";

const LABEL_MAX = 20; const MAX_OPTIONS = 10; const MAX_STEPS = 25;
const uid = (used: string[], prefix: string) => { let n = 1; while (used.includes(`${prefix}${n}`)) n++; return `${prefix}${n}`; };
const FIELDS = "{{first_name}}, {{name}}, {{project}}, {{area}}, {{rep_name}}, {{company}}";
const sample = (t: string) => t.replace(/\{\{\s*first_name\s*\}\}/g, "Priya").replace(/\{\{\s*name\s*\}\}/g, "Priya Mehta").replace(/\{\{\s*project\s*\}\}/g, "our new project")
  .replace(/\{\{\s*area\s*\}\}/g, "your area").replace(/\{\{\s*rep_name\s*\}\}/g, "Rohit").replace(/\{\{\s*company\s*\}\}/g, "your company");

export function FlowEditorPage() {
  const { id } = useParams<{ id: string }>();
  const q = useQuery({ queryKey: [...FLOWS_KEY, id], queryFn: () => api.get<Flow>(`/api/v1/wa-flows/${id}`), refetchOnWindowFocus: false });
  if (q.isError) return <PageContainer><ErrorState onRetry={() => q.refetch()} description={(q.error as Error).message} /></PageContainer>;
  if (!q.data) return <PageContainer><Skeleton className="mb-6 h-12 w-72" /><Skeleton className="h-96 rounded-2xl" /></PageContainer>;
  return <Editor key={q.data.id} flow={q.data} />;
}

function Editor({ flow }: { flow: Flow }) {
  const qc = useQueryClient(); const toast = useToast();
  const [name, setName] = React.useState(flow.name);
  const [steps, setSteps] = React.useState<FlowStep[]>(flow.steps);
  const [saved, setSaved] = React.useState(JSON.stringify({ n: flow.name, s: flow.steps }));
  const [busy, setBusy] = React.useState(false);
  const dirty = JSON.stringify({ n: name, s: steps }) !== saved;
  React.useEffect(() => {
    const h = (e: BeforeUnloadEvent) => { if (dirty) { e.preventDefault(); e.returnValue = ""; } };
    window.addEventListener("beforeunload", h); return () => window.removeEventListener("beforeunload", h);
  }, [dirty]);
  const upd = (i: number, ch: Partial<FlowStep>) => setSteps((s) => s.map((x, j) => (j === i ? { ...x, ...ch } : x)));
  const addStep = () => { const sid = uid(steps.map((s) => s.id), "s"); setSteps([...steps, { id: sid, name: `Step ${steps.length + 1}`, text: "", options: [], actions: [] }]); };
  const removeStep = (i: number) => {
    const gone = steps[i].id;
    setSteps(steps.filter((_, j) => j !== i).map((s) => ({ ...s, options: s.options.map((o) => (o.next === gone ? { ...o, next: null } : o)) })));
  };
  const save = async () => {
    setBusy(true);
    try {
      const r = await api.put<Flow>(`/api/v1/wa-flows/${flow.id}`, { name, steps });
      setName(r.name); setSteps(r.steps); setSaved(JSON.stringify({ n: r.name, s: r.steps }));
      qc.invalidateQueries({ queryKey: FLOWS_KEY }); toast.success("Flow saved", flow.used_by ? "Campaigns already launched keep the version they started with." : undefined);
    } catch (e) { toast.error("Couldn't save", (e as Error).message); } finally { setBusy(false); }
  };
  const names = new Map(steps.map((s) => [s.id, s.name]));
  const orphans = (() => {
    const seen = new Set([steps[0]?.id]); const todo: (FlowStep | undefined)[] = [steps[0]];
    while (todo.length) { const s = todo.pop(); for (const o of s?.options ?? []) { if (o.next && !seen.has(o.next)) { seen.add(o.next); todo.push(steps.find((x) => x.id === o.next)); } } }
    return steps.filter((s) => !seen.has(s.id)).map((s) => s.name);
  })();
  return (
    <PageContainer>
      <PageHeader title={name || "Reply flow"} back={<Button variant="link" asChild className="mb-2 text-fg-muted"><Link href="/app/campaigns/flows"><ArrowLeft /> Reply flows</Link></Button>}
        description={dirty ? "You have changes that aren't saved yet." : "Saved."}
        actions={<Button onClick={save} loading={busy} disabled={!dirty || !name.trim()}><Save /> Save flow</Button>} />
      <div className="grid gap-5 lg:grid-cols-[1fr_300px]">
        <div className="min-w-0 space-y-4">
          <Card><CardBody><Field label="Flow name" hint="Only you see this."><Input value={name} maxLength={120} onChange={(e) => setName(e.target.value)} /></Field></CardBody></Card>
          {steps.map((s, i) => (
            <StepCard key={s.id} s={s} i={i} steps={steps} names={names} statuses={flow.lead_statuses ?? []} onChange={(ch) => upd(i, ch)} onRemove={() => removeStep(i)} />))}
          <Button variant="secondary" onClick={addStep} disabled={steps.length >= MAX_STEPS}><Plus /> Add a step</Button>
          {steps.length >= MAX_STEPS && <p className="text-xs text-fg-muted">A flow can have up to {MAX_STEPS} steps.</p>}
        </div>
        <aside className="min-w-0 space-y-4 lg:sticky lg:top-4 lg:self-start">
          <Card><CardBody className="space-y-2 text-sm text-fg-muted">
            <p className="font-medium text-fg">How a flow runs</p>
            <p>1. Your campaign sends its approved template. Its reply buttons are the first answers.</p>
            <p>2. When someone taps one, the step it leads to is sent straight away, with its own answers.</p>
            <p>3. A step can also tag the person, set their status, tell you, or hand the chat to the rep.</p>
            <p>Up to 3 answers show as buttons, 4 to 10 as a list. Answers are at most {LABEL_MAX} letters. Use {FIELDS} in messages.</p>
            <p>A step can send one follow-up if nobody taps in time (not on the opening message: WhatsApp only allows a template there).</p>
            <p>If someone types instead of tapping, they're shown the options once more, then the chat goes to the rep.</p>
          </CardBody></Card>
          {orphans.length > 0 && <p className="rounded-xl bg-warning-soft/60 px-3 py-2.5 text-xs text-warning">No answer leads to: {orphans.join(", ")}. Nobody will see {orphans.length === 1 ? "it" : "them"} until an answer points there.</p>}
        </aside>
      </div>
    </PageContainer>
  );
}

function StepCard({ s, i, steps, names, statuses, onChange, onRemove }: {
  s: FlowStep; i: number; steps: FlowStep[]; names: Map<string, string>; statuses: { key: string; label: string }[]; onChange: (ch: Partial<FlowStep>) => void; onRemove: () => void;
}) {
  const opening = i === 0;
  const setOpt = (k: number, ch: Partial<FlowOption>) => onChange({ options: s.options.map((o, j) => (j === k ? { ...o, ...ch } : o)) });
  const addOpt = () => onChange({ options: [...s.options, { id: uid(s.options.map((o) => o.id), "o"), label: "", next: null }] });
  const has = (t: FlowAction["type"]) => s.actions.find((a) => a.type === t);
  const toggle = (t: FlowAction["type"], on: boolean, extra: Partial<FlowAction> = {}) => onChange({ actions: on ? [...s.actions.filter((a) => a.type !== t), { type: t, ...extra }] : s.actions.filter((a) => a.type !== t) });
  const setAct = (t: FlowAction["type"], ch: Partial<FlowAction>) => onChange({ actions: s.actions.map((a) => (a.type === t ? { ...a, ...ch } : a)) });
  return (
    <Card data-testid="flow-step">
      <CardBody className="space-y-4">
        <div className="flex items-center gap-2">
          <Badge tone={opening ? "primary" : "neutral"}>{opening ? "Opening message" : `Step ${i + 1}`}</Badge>
          <Input className="h-8 min-w-0 flex-1" value={s.name} maxLength={60} aria-label="Step name" onChange={(e) => onChange({ name: e.target.value })} />
          {!opening && <Button variant="ghost" size="icon" aria-label="Delete step" onClick={onRemove}><Trash2 /></Button>}
        </div>
        {opening ? <p className="rounded-lg bg-bg-subtle px-3 py-2 text-xs text-fg-muted">This is the template you pick in the campaign. Add the same reply buttons to that template, then list their names below as the first answers.</p> : (
          <Field label="Message" hint={`${s.text.length}/1024`}>
            <Textarea rows={3} maxLength={1024} value={s.text} placeholder="What do you want to say?" onChange={(e) => onChange({ text: e.target.value })} />
          </Field>)}
        <div className="space-y-2">
          <p className="text-sm font-medium">Answers people can tap {s.options.length > 3 && <span className="text-xs font-normal text-fg-muted">· shown as a list</span>}</p>
          {!s.options.length && <p className="text-xs text-fg-muted">{opening ? "Add at least one answer." : "No answers: the chat ends after this message."}</p>}
          {s.options.map((o, k) => (
            <div key={o.id} className="flex flex-wrap items-center gap-2 sm:flex-nowrap">
              <Input className="min-w-0 flex-1" value={o.label} maxLength={LABEL_MAX} placeholder="Answer" aria-label={`Answer ${k + 1}`} onChange={(e) => setOpt(k, { label: e.target.value })} />
              <ArrowDown className="hidden size-4 shrink-0 -rotate-90 text-fg-subtle sm:block" aria-hidden />
              <NativeSelect className="min-w-0 flex-1" value={o.next ?? ""} aria-label={`Where “${o.label || "answer"}” goes`} onChange={(e) => setOpt(k, { next: e.target.value || null })}>
                <option value="">End of chat</option>
                {steps.filter((x) => x.id !== s.id).map((x) => <option key={x.id} value={x.id}>Go to: {names.get(x.id)}</option>)}
                <option value={s.id}>Ask this again</option>
              </NativeSelect>
              <Button variant="ghost" size="icon" aria-label="Remove answer" onClick={() => onChange({ options: s.options.filter((_, j) => j !== k) })}><X /></Button>
            </div>))}
          <Button size="sm" variant="secondary" onClick={addOpt} disabled={s.options.length >= MAX_OPTIONS}><Plus /> Add an answer</Button>
        </div>
        {!opening && <div className="space-y-2 border-t border-border pt-3">
          <p className="text-sm font-medium">When someone reaches this step <span className="text-xs font-normal text-fg-muted">(optional)</span></p>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!has("notify")} onChange={(e) => toggle("notify", e.target.checked)} /> Tell their rep</label>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!has("handover")} onChange={(e) => toggle("handover", e.target.checked)} /> Hand the chat to their rep <span className="text-xs text-fg-muted">(the flow stops replying)</span></label>
          <div className="flex flex-wrap items-center gap-2 text-sm"><label className="flex items-center gap-2"><input type="checkbox" checked={!!has("tag")} onChange={(e) => toggle("tag", e.target.checked, { tag: "" })} /> Add the tag</label>
            {has("tag") && <Input className="h-8 w-44" maxLength={40} value={has("tag")?.tag ?? ""} placeholder="e.g. hot-lead" aria-label="Tag" onChange={(e) => setAct("tag", { tag: e.target.value })} />}</div>
          <div className="flex flex-wrap items-center gap-2 text-sm"><label className="flex items-center gap-2"><input type="checkbox" checked={!!has("status")} onChange={(e) => toggle("status", e.target.checked, { status: statuses[0]?.key })} /> Set the lead's status to</label>
            {has("status") && <NativeSelect className="w-auto" value={has("status")?.status ?? ""} aria-label="Status" onChange={(e) => setAct("status", { status: e.target.value })}>{statuses.map((x) => <option key={x.key} value={x.key}>{x.label}</option>)}</NativeSelect>}</div>
        </div>}
        {!opening && s.options.length > 0 && <div className="space-y-2 border-t border-border pt-3">
          <label className="flex items-center gap-2 text-sm font-medium"><input type="checkbox" checked={!!s.followup} onChange={(e) => onChange({ followup: e.target.checked ? { after_hours: 3, text: "" } : null })} /> Follow up if they don't answer</label>
          {s.followup && <>
            <div className="flex flex-wrap items-center gap-2 text-sm">After
              <NativeSelect className="w-auto" value={String(s.followup.after_hours)} aria-label="Follow up after" onChange={(e) => onChange({ followup: { ...s.followup!, after_hours: Number(e.target.value) } })}>
                {[1, 2, 3, 6, 12, 22].map((h) => <option key={h} value={h}>{h} {h === 1 ? "hour" : "hours"}</option>)}
              </NativeSelect> without a tap, send this once, with the same answers:</div>
            <Textarea rows={2} maxLength={1024} value={s.followup.text} placeholder="e.g. Still interested, {{first_name}}? Tap an option below." aria-label="Follow-up message" onChange={(e) => onChange({ followup: { ...s.followup!, text: e.target.value } })} />
            <p className="text-xs text-fg-muted">Sent at most once, only inside WhatsApp's 24-hour window, so 22 hours is the longest wait. An empty message means no follow-up.</p>
          </>}
        </div>}
        {!opening && s.text && <div className="rounded-xl bg-bg-subtle p-3" aria-label="How it looks in WhatsApp">
          <div className="max-w-[18rem] rounded-lg bg-surface px-3 py-2 text-sm shadow-sm"><p className="whitespace-pre-wrap">{sample(s.text)}</p></div>
          <div className={cn("mt-1.5 flex max-w-[18rem] flex-col gap-1", !s.options.length && "hidden")}>
            {(s.options.length > 3 ? [{ id: "l", label: "☰ Choose" }] : s.options).map((o) => <span key={o.id} className="rounded-lg bg-surface px-3 py-1.5 text-center text-sm text-primary shadow-sm">{o.label || "…"}</span>)}
          </div>
        </div>}
      </CardBody>
    </Card>
  );
}
