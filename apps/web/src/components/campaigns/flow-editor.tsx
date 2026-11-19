"use client";
import { Background, BackgroundVariant, Controls, Handle, MarkerType, Panel, Position, ReactFlow, ReactFlowProvider, applyNodeChanges, useReactFlow, useUpdateNodeInternals, type Connection, type Edge, type EdgeChange, type Node, type NodeChange, type NodeProps, type OnConnectEnd } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Bell, Clock, Flag, HandHelping, Hash, LayoutGrid, MessageCircle, MousePointerClick, Plus, Save, Tag, Trash2, Unlink, UserCheck, X } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import * as React from "react";
import { Badge, Button, Drawer, ErrorState, Field, Input, NativeSelect, Skeleton, Textarea, cn, useMediaQuery, useTheme, useToast } from "@crm/ui";
import { PageContainer } from "@/components/shell/page";
import { api } from "@/lib/api";
import { FLOWS_KEY, type Flow, type FlowAction, type FlowOption, type FlowStep } from "./flows";

const LABEL_MAX = 20; const MAX_OPTIONS = 10; const MAX_STEPS = 25;
const NODE_W = 272;
const FIT = { padding: 0.15, maxZoom: 1, minZoom: 0.55 };
const uid = (used: string[], prefix: string) => { let n = 1; while (used.includes(`${prefix}${n}`)) n++; return `${prefix}${n}`; };
const FIELDS = "{{first_name}}, {{name}}, {{project}}, {{area}}, {{rep_name}}, {{company}}";
const sample = (t: string) => t.replace(/\{\{\s*first_name\s*\}\}/g, "Priya").replace(/\{\{\s*name\s*\}\}/g, "Priya Mehta").replace(/\{\{\s*project\s*\}\}/g, "our new project")
  .replace(/\{\{\s*area\s*\}\}/g, "your area").replace(/\{\{\s*rep_name\s*\}\}/g, "Rohit").replace(/\{\{\s*company\s*\}\}/g, "your company");

/* ---- where cards sit -------------------------------------------------------------------------------------------- */

const estH = (s: FlowStep) => 84 + (s.text ? 58 : 36) + (s.actions.length || s.followup ? 30 : 0) + (s.options.length ? s.options.length * 36 + 8 : 38);
/** Left to right by how many taps it takes to get there; steps nobody reaches go in the last column. */
function autoLayout(steps: FlowStep[]): Record<string, { x: number; y: number }> {
  const depth = new Map<string, number>(); const order: string[] = [];
  if (steps[0]) { depth.set(steps[0].id, 0); order.push(steps[0].id); }
  for (let i = 0; i < order.length; i++) {
    const s = steps.find((x) => x.id === order[i]);
    for (const o of s?.options ?? []) if (o.next && !depth.has(o.next) && steps.some((x) => x.id === o.next)) { depth.set(o.next, depth.get(s!.id)! + 1); order.push(o.next); }
  }
  const last = Math.max(0, ...depth.values()) + 1;
  for (const s of steps) if (!depth.has(s.id)) { depth.set(s.id, last); order.push(s.id); }
  const cols = new Map<number, FlowStep[]>();
  for (const id of order) { const s = steps.find((x) => x.id === id)!; const d = depth.get(id)!; cols.set(d, [...(cols.get(d) ?? []), s]); }
  const heights = [...cols.values()].map((c) => c.reduce((a, s) => a + estH(s) + 40, -40));
  const tallest = Math.max(0, ...heights);
  const out: Record<string, { x: number; y: number }> = {};
  for (const [d, col] of cols) {
    let y = (tallest - col.reduce((a, s) => a + estH(s) + 40, -40)) / 2;
    for (const s of col) { out[s.id] = { x: d * (NODE_W + 120), y }; y += estH(s) + 40; }
  }
  return out;
}

/* ---- the card on the canvas ------------------------------------------------------------------------------------- */

type NodeData = { step: FlowStep; opening: boolean; orphan: boolean; names: Map<string, string> };
type StepNode = Node<NodeData, "step">;

function StepCardNode({ id, data, selected }: NodeProps<StepNode>) {
  const { step: s, opening, orphan, names } = data;
  const update = useUpdateNodeInternals();
  React.useEffect(() => { update(id); }, [id, update, s]);
  const has = (t: FlowAction["type"]) => s.actions.some((a) => a.type === t);
  const chips = [
    has("notify") && { icon: Bell, label: "Tells rep" }, has("handover") && { icon: HandHelping, label: "Hands to rep" },
    s.actions.find((a) => a.type === "tag" && a.tag) && { icon: Tag, label: s.actions.find((a) => a.type === "tag")!.tag! }, has("status") && { icon: Hash, label: "Sets status" },
    s.followup && { icon: Clock, label: `Nudge after ${s.followup.after_hours}h` },
  ].filter(Boolean) as { icon: React.ElementType; label: string }[];
  return (
    <div data-testid="flow-node" style={{ width: NODE_W, background: "var(--surface-solid)" }}
      className={cn("rounded-2xl border shadow-md transition-shadow", selected ? "border-primary ring-2 ring-primary/30" : orphan ? "border-warning/60" : "border-border hover:border-border-strong")}>
      <div className="relative flex items-center gap-2.5 px-3.5 pb-2 pt-3">
        <Handle type="target" position={Position.Left} isConnectable={!opening} className={cn("!size-4 !border-2 !bg-fg-subtle", opening && "!hidden")} style={{ borderColor: "var(--surface-solid)" }} aria-label="Connect an answer here" />
        <span className={cn("flex size-8 shrink-0 items-center justify-center rounded-lg", opening ? "bg-primary text-primary-fg" : "bg-primary-soft text-primary")}><MessageCircle className="size-4" /></span>
        <div className="min-w-0 flex-1">
          <p className="text-[0.625rem] font-semibold uppercase tracking-wider text-fg-subtle">{opening ? "Opening message" : "Reply"}</p>
          <p translate="no" className="truncate text-sm font-semibold">{s.name || "Untitled"}</p>
        </div>
      </div>
      {orphan && <p className="mx-3.5 mb-1.5 rounded-md bg-warning-soft/70 px-2 py-1 text-[0.6875rem] text-warning">No answer leads here yet</p>}
      <p className={cn("mx-3.5 mb-2 line-clamp-3 whitespace-pre-wrap rounded-lg bg-bg-subtle px-2.5 py-2 text-xs", s.text || opening ? "text-fg-muted" : "italic text-warning")}>
        {opening ? "Your approved template, picked in the campaign" : s.text ? sample(s.text) : "Write the message…"}</p>
      {chips.length > 0 && <div className="mx-3.5 mb-2 flex flex-wrap gap-1">{chips.map((c, i) => <span key={i} className="inline-flex max-w-full items-center gap-1 rounded-full bg-primary-soft px-2 py-0.5 text-[0.6875rem] font-medium text-primary"><c.icon className="size-3 shrink-0" /><span className="truncate">{c.label}</span></span>)}</div>}
      {s.options.length > 0 ? (
        <ul className="space-y-1.5 border-t border-border px-0 py-2.5">
          {s.options.map((o) => (
            <li key={o.id} className="relative px-3.5">
              <div className="flex items-center justify-between gap-2 rounded-lg border border-border bg-surface px-2.5 py-1.5 pr-4 text-xs">
                <span translate="no" className="min-w-0 truncate font-medium">{o.label || "…"}</span>
                <span className={cn("max-w-[45%] shrink-0 truncate text-[0.6875rem]", o.next ? "text-fg-muted" : "text-fg-subtle")}>{o.next ? `→ ${names.get(o.next) ?? "?"}` : "ends chat"}</span>
              </div>
              <Handle type="source" id={o.id} position={Position.Right} className="!size-4 !border-2 !bg-primary" style={{ borderColor: "var(--surface-solid)" }} aria-label={`Connect “${o.label}” to a step`} />
            </li>))}
        </ul>
      ) : <p className="flex items-center gap-1.5 border-t border-border px-3.5 py-2.5 text-xs text-fg-muted"><Flag className="size-3.5" />{has("handover") ? "Chat goes to the rep" : "Chat ends here"}</p>}
    </div>
  );
}
const nodeTypes = { step: StepCardNode };

/* ---- the page --------------------------------------------------------------------------------------------------- */

export function FlowEditorPage() {
  const { id } = useParams<{ id: string }>();
  const q = useQuery({ queryKey: [...FLOWS_KEY, id], queryFn: () => api.get<Flow>(`/api/v1/wa-flows/${id}`), refetchOnWindowFocus: false });
  if (q.isError) return <PageContainer><ErrorState onRetry={() => q.refetch()} description={(q.error as Error).message} /></PageContainer>;
  if (!q.data) return <PageContainer><Skeleton className="mb-6 h-12 w-72" /><Skeleton className="h-[28rem] rounded-2xl" /></PageContainer>;
  return <Editor key={q.data.id} flow={q.data} />;
}

function Editor({ flow }: { flow: Flow }) {
  return <ReactFlowProvider><Canvas flow={flow} /></ReactFlowProvider>;
}

function Canvas({ flow }: { flow: Flow }) {
  const qc = useQueryClient(); const toast = useToast(); const { resolved } = useTheme(); const rf = useReactFlow();
  const small = useMediaQuery("(max-width: 1023px)");
  const wrap = React.useRef<HTMLDivElement>(null);
  const [name, setName] = React.useState(flow.name);
  const [steps, setSteps] = React.useState<FlowStep[]>(flow.steps);
  const [saved, setSaved] = React.useState(JSON.stringify({ n: flow.name, s: flow.steps }));
  const [busy, setBusy] = React.useState(false);
  const [sel, setSel] = React.useState<string | null>(null);
  const [selEdge, setSelEdge] = React.useState<string | null>(null);
  const dirty = JSON.stringify({ n: name, s: steps }) !== saved;
  React.useEffect(() => {
    const h = (e: BeforeUnloadEvent) => { if (dirty) { e.preventDefault(); e.returnValue = ""; } };
    window.addEventListener("beforeunload", h); return () => window.removeEventListener("beforeunload", h);
  }, [dirty]);

  const names = React.useMemo(() => new Map(steps.map((s) => [s.id, s.name])), [steps]);
  const orphans = React.useMemo(() => {
    const seen = new Set([steps[0]?.id]); const todo: (FlowStep | undefined)[] = [steps[0]];
    while (todo.length) { const s = todo.pop(); for (const o of s?.options ?? []) { if (o.next && !seen.has(o.next)) { seen.add(o.next); todo.push(steps.find((x) => x.id === o.next)); } } }
    return new Set(steps.filter((s) => !seen.has(s.id)).map((s) => s.id));
  }, [steps]);

  // the cards: where they sit is their own (dragging moves them), what they show comes from the steps
  const layout = React.useRef<Record<string, { x: number; y: number }> | null>(null);
  const buildNodes = (prev: StepNode[]): StepNode[] => {
    layout.current ??= autoLayout(steps);
    return steps.map((s, i) => {
      const old = prev.find((n) => n.id === s.id);
      return { ...(old ?? {}), id: s.id, type: "step" as const, position: old?.position ?? s.pos ?? layout.current![s.id] ?? { x: 0, y: 0 }, selected: sel === s.id, deletable: i !== 0,
        data: { step: s, opening: i === 0, orphan: orphans.has(s.id), names } };
    });
  };
  const [nodes, setNodes] = React.useState<StepNode[]>(() => buildNodes([]));
  const first = React.useRef(true);
  React.useEffect(() => { if (first.current) { first.current = false; return; } setNodes(buildNodes);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [steps, sel, orphans, names]);

  const edges: Edge[] = React.useMemo(() => steps.flatMap((s) => s.options.filter((o) => o.next && names.has(o.next)).map((o) => {
    const on = selEdge === `${s.id}:${o.id}` || sel === s.id; const color = on ? "var(--primary)" : "var(--fg-subtle)";
    return { id: `${s.id}:${o.id}`, source: s.id, sourceHandle: o.id, target: o.next!, selected: selEdge === `${s.id}:${o.id}`, animated: on, interactionWidth: 28,
      style: { stroke: color, strokeWidth: on ? 2.4 : 1.6 }, markerEnd: { type: MarkerType.ArrowClosed, color, width: 18, height: 18 } } satisfies Edge;
  })), [steps, names, sel, selEdge]);

  const upd = (sid: string, ch: Partial<FlowStep>) => setSteps((p) => p.map((x) => (x.id === sid ? { ...x, ...ch } : x)));
  const setNext = (sid: string, oid: string, next: string | null) => setSteps((p) => p.map((x) => (x.id === sid ? { ...x, options: x.options.map((o) => (o.id === oid ? { ...o, next } : o)) } : x)));
  const removeSteps = (ids: string[]) => {
    const gone = ids.filter((i) => i !== steps[0]?.id); if (!gone.length) return;
    setSteps((p) => p.filter((x) => !gone.includes(x.id)).map((s) => ({ ...s, options: s.options.map((o) => (o.next && gone.includes(o.next) ? { ...o, next: null } : o)) })));
    setSel(null);
  };
  const addStep = (at?: { x: number; y: number }, from?: { step: string; option: string }) => {
    if (steps.length >= MAX_STEPS) { toast.error(`Up to ${MAX_STEPS} steps`, "Delete a step you don't need first."); return; }
    const sid = uid(steps.map((s) => s.id), "s");
    let pos = at;
    if (!pos) {
      const r = wrap.current?.getBoundingClientRect();
      const c = rf.screenToFlowPosition({ x: (r?.left ?? 0) + (r?.width ?? 600) / 2, y: (r?.top ?? 0) + (r?.height ?? 400) / 2 });
      pos = { x: c.x - NODE_W / 2 + (steps.length % 4) * 24, y: c.y - 120 + (steps.length % 4) * 24 };
    }
    setNodes((p) => [...p, { id: sid, type: "step", position: pos!, data: { step: { id: sid, name: "", text: "", options: [], actions: [] }, opening: false, orphan: true, names } } as StepNode]);
    setSteps((p) => [...p.map((s) => (from && s.id === from.step ? { ...s, options: s.options.map((o) => (o.id === from.option ? { ...o, next: sid } : o)) } : s)),
      { id: sid, name: `Step ${p.length + 1}`, text: "", options: [], actions: [] }]);
    setSel(sid); setSelEdge(null);
  };
  const tidy = () => {
    const l = autoLayout(steps); layout.current = l;
    setNodes((p) => p.map((n) => ({ ...n, position: l[n.id] ?? n.position })));
    setTimeout(() => rf.fitView({ ...FIT, duration: 300 }), 30);
  };

  const onNodesChange = (ch: NodeChange<StepNode>[]) => setNodes((p) => applyNodeChanges(ch.filter((c) => c.type !== "remove" && c.type !== "select"), p));
  const onEdgesChange = (ch: EdgeChange[]) => {
    for (const c of ch) {
      if (c.type === "select") { if (c.selected) { setSelEdge(c.id); setSel(null); } else setSelEdge((e) => (e === c.id ? null : e)); }
      if (c.type === "remove") { const [sid, oid] = c.id.split(":"); setNext(sid, oid, null); setSelEdge(null); }
    }
  };
  const onConnect = (c: Connection) => { if (c.source && c.sourceHandle && c.target) setNext(c.source, c.sourceHandle, c.target); };
  const onReconnect = (old: Edge, c: Connection) => { if (c.source === old.source && c.sourceHandle === old.sourceHandle && c.target) setNext(old.source, old.sourceHandle!, c.target); };
  const onConnectEnd: OnConnectEnd = (ev, st) => {
    if (st.isValid || st.toNode || !st.fromHandle || !st.fromNode || st.fromHandle.type !== "source") return;
    const pt = "changedTouches" in ev ? ev.changedTouches[0] : ev;
    const p = rf.screenToFlowPosition({ x: pt.clientX, y: pt.clientY });
    addStep({ x: p.x, y: p.y - 40 }, { step: st.fromNode.id, option: st.fromHandle.id! });
  };

  const save = async () => {
    setBusy(true);
    try {
      const withPos = steps.map((s) => { const n = nodes.find((x) => x.id === s.id); return n ? { ...s, pos: { x: Math.round(n.position.x), y: Math.round(n.position.y) } } : s; });
      const r = await api.put<Flow>(`/api/v1/wa-flows/${flow.id}`, { name, steps: withPos });
      setName(r.name); setSteps(r.steps); setSaved(JSON.stringify({ n: r.name, s: r.steps }));
      qc.invalidateQueries({ queryKey: FLOWS_KEY }); toast.success("Automation saved", flow.used_by ? "Campaigns already launched keep the version they started with." : undefined);
    } catch (e) { toast.error("Couldn't save", (e as Error).message); } finally { setBusy(false); }
  };

  const step = steps.find((s) => s.id === sel); const edge = selEdge ? edges.find((e) => e.id === selEdge) : undefined;
  const panel = step ? (
    <StepForm key={step.id} s={step} opening={step.id === steps[0].id} steps={steps} statuses={flow.lead_statuses ?? []} onChange={(ch) => upd(step.id, ch)} onRemove={() => removeSteps([step.id])} />
  ) : edge ? (
    <div className="space-y-4">
      <p className="text-sm font-medium">Connection</p>
      <p className="text-sm text-fg-muted">When someone taps <b className="text-fg">“{steps.find((s) => s.id === edge.source)?.options.find((o) => o.id === edge.sourceHandle)?.label}”</b> on <b className="text-fg">{names.get(edge.source)}</b>, they get <b className="text-fg">{names.get(edge.target)}</b>.</p>
      <Button variant="secondary" onClick={() => { setNext(edge.source, edge.sourceHandle!, null); setSelEdge(null); }}><Unlink /> Disconnect (chat ends)</Button>
    </div>
  ) : <Help count={steps.length} orphans={[...orphans].map((i) => names.get(i)!)} />;

  return (
    <PageContainer>
      <div className="mb-3 flex flex-wrap items-center gap-x-3 gap-y-2">
        <Button variant="ghost" size="icon-sm" asChild aria-label="Back to WhatsApp Automation"><Link href="/app/campaigns/flows"><ArrowLeft /></Link></Button>
        <div className="min-w-0 flex-1 sm:max-w-md"><Input className="h-10 text-base font-semibold" value={name} maxLength={120} aria-label="Automation name" placeholder="Name this automation" onChange={(e) => setName(e.target.value)} /></div>
        <p className="hidden text-sm text-fg-muted sm:block">{dirty ? "Not saved yet" : "Saved"}</p>
        <Button className="ml-auto" onClick={save} loading={busy} disabled={!dirty || !name.trim()}><Save /> Save</Button>
      </div>
      <div className="grid overflow-hidden rounded-2xl border border-border lg:grid-cols-[1fr_360px]" data-testid="flow-canvas">
        <div ref={wrap} className="relative h-[calc(100dvh-26rem)] min-h-[380px] bg-bg-subtle/50 lg:h-[calc(100dvh-18rem)]">
          <ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} onNodesChange={onNodesChange} onEdgesChange={onEdgesChange} onConnect={onConnect} onReconnect={onReconnect} onConnectEnd={onConnectEnd}
            onNodeClick={(_, n) => { setSel(n.id); setSelEdge(null); }} onPaneClick={() => { setSel(null); setSelEdge(null); }}
            onNodesDelete={(ns) => removeSteps(ns.map((n) => n.id))} deleteKeyCode={["Backspace", "Delete"]}
            fitView fitViewOptions={FIT} onInit={() => { setTimeout(() => rf.fitView(FIT), 80); }} minZoom={0.25} maxZoom={1.6} connectionRadius={36} nodesFocusable={false} edgesFocusable
            colorMode={resolved} proOptions={{ hideAttribution: true }}>
            <Background variant={BackgroundVariant.Dots} gap={22} size={1.3} />
            <Controls showInteractive={false} position="bottom-right" />
            <Panel position="top-left" className="flex flex-wrap items-center gap-2">
              <Button size="sm" onClick={() => addStep()} disabled={steps.length >= MAX_STEPS}><Plus /> Add a message</Button>
              <Button size="sm" variant="secondary" onClick={tidy}><LayoutGrid /> Tidy up</Button>
            </Panel>
            <Panel position="bottom-left" className="!m-2 max-w-[calc(100%-5rem)]">
              <p className="flex items-start gap-1.5 rounded-xl border border-border bg-surface px-3 py-2 text-xs text-fg-muted shadow-sm" style={{ background: "var(--surface-solid)" }}>
                <MousePointerClick className="mt-0.5 size-3.5 shrink-0 text-primary" /><span>Drag from the dot next to an answer to a message to connect them. Let go on empty space to start a new message.</span>
              </p>
            </Panel>
          </ReactFlow>
        </div>
        {!small && <aside className="min-h-0 overflow-y-auto border-l border-border bg-surface p-5 lg:max-h-[calc(100dvh-18rem)]" aria-label="Message settings">{panel}</aside>}
      </div>
      {small && <Drawer open={!!step || !!edge} onOpenChange={(o) => { if (!o) { setSel(null); setSelEdge(null); } }} title={step ? (step.id === steps[0].id ? "Opening message" : "Message") : "Connection"}>{panel}</Drawer>}
    </PageContainer>
  );
}

function Help({ count, orphans }: { count: number; orphans: string[] }) {
  return (
    <div className="space-y-3 text-sm text-fg-muted">
      <p className="font-medium text-fg">How it runs</p>
      <p>1. Your campaign sends its approved template. Its reply buttons are the first answers.</p>
      <p>2. When someone taps an answer, the message it is connected to is sent straight away.</p>
      <p>3. A message can also tag the person, set their status, tell you, or hand the chat to the rep.</p>
      <p>Up to 3 answers show as buttons, 4 to 10 as a list. Answers are at most {LABEL_MAX} letters. Use {FIELDS} in messages.</p>
      <p>A message can send one follow-up if nobody taps in time (not the opening one: WhatsApp only allows a template there).</p>
      <p>If someone types instead of tapping, they're shown the options once more, then the chat goes to the rep.</p>
      <p className="border-t border-border pt-3 text-xs">Click a message or a line to edit it. {count} {count === 1 ? "message" : "messages"} so far.</p>
      {orphans.length > 0 && <p className="rounded-xl bg-warning-soft/60 px-3 py-2.5 text-xs text-warning">No answer leads to: {orphans.join(", ")}. Nobody will see {orphans.length === 1 ? "it" : "them"} until an answer is connected there.</p>}
    </div>
  );
}

function StepForm({ s, opening, steps, statuses, onChange, onRemove }: {
  s: FlowStep; opening: boolean; steps: FlowStep[]; statuses: { key: string; label: string }[]; onChange: (ch: Partial<FlowStep>) => void; onRemove: () => void;
}) {
  const setOpt = (k: number, ch: Partial<FlowOption>) => onChange({ options: s.options.map((o, j) => (j === k ? { ...o, ...ch } : o)) });
  const addOpt = () => onChange({ options: [...s.options, { id: uid(s.options.map((o) => o.id), "o"), label: "", next: null }] });
  const has = (t: FlowAction["type"]) => s.actions.find((a) => a.type === t);
  const toggle = (t: FlowAction["type"], on: boolean, extra: Partial<FlowAction> = {}) => onChange({ actions: on ? [...s.actions.filter((a) => a.type !== t), { type: t, ...extra }] : s.actions.filter((a) => a.type !== t) });
  const setAct = (t: FlowAction["type"], ch: Partial<FlowAction>) => onChange({ actions: s.actions.map((a) => (a.type === t ? { ...a, ...ch } : a)) });
  return (
    <div className="space-y-5" data-testid="flow-step">
      <div className="flex items-center gap-2">
        <Badge tone={opening ? "primary" : "neutral"}>{opening ? "Opening message" : "Message"}</Badge>
        <Input className="h-8 min-w-0 flex-1" value={s.name} maxLength={60} aria-label="Message name" onChange={(e) => onChange({ name: e.target.value })} />
        {!opening && <Button variant="ghost" size="icon" aria-label="Delete message" className="text-danger" onClick={onRemove}><Trash2 /></Button>}
      </div>
      {opening ? <p className="rounded-lg bg-bg-subtle px-3 py-2 text-xs text-fg-muted">This is the template you pick in the campaign. Add the same reply buttons to that template, then list their names below as the first answers.</p> : (
        <Field label="Message" hint={`${s.text.length}/1024`}>
          <Textarea rows={4} maxLength={1024} value={s.text} placeholder="What do you want to say?" onChange={(e) => onChange({ text: e.target.value })} />
        </Field>)}
      <div className="space-y-2">
        <p className="text-sm font-medium">Answers people can tap {s.options.length > 3 && <span className="text-xs font-normal text-fg-muted">· shown as a list</span>}</p>
        {!s.options.length && <p className="text-xs text-fg-muted">{opening ? "Add at least one answer." : "No answers: the chat ends after this message."}</p>}
        {s.options.map((o, k) => (
          <div key={o.id} className="space-y-1.5 rounded-xl border border-border p-2.5">
            <div className="flex items-center gap-2">
              <Input className="min-w-0 flex-1" value={o.label} maxLength={LABEL_MAX} placeholder="Answer" aria-label={`Answer ${k + 1}`} onChange={(e) => setOpt(k, { label: e.target.value })} />
              <Button variant="ghost" size="icon-sm" aria-label="Remove answer" onClick={() => onChange({ options: s.options.filter((_, j) => j !== k) })}><X /></Button>
            </div>
            <NativeSelect value={o.next ?? ""} aria-label={`Where “${o.label || "answer"}” goes`} onChange={(e) => setOpt(k, { next: e.target.value || null })}>
              <option value="">Then: end of chat</option>
              {steps.filter((x) => x.id !== s.id).map((x) => <option key={x.id} value={x.id}>Then send: {x.name || "Untitled"}</option>)}
              <option value={s.id}>Then: ask this again</option>
            </NativeSelect>
          </div>))}
        <Button size="sm" variant="secondary" onClick={addOpt} disabled={s.options.length >= MAX_OPTIONS}><Plus /> Add an answer</Button>
      </div>
      {!opening && <div className="space-y-2 border-t border-border pt-3">
        <p className="flex items-center gap-1.5 text-sm font-medium"><UserCheck className="size-4 text-fg-muted" /> When someone reaches this message <span className="text-xs font-normal text-fg-muted">(optional)</span></p>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!has("notify")} onChange={(e) => toggle("notify", e.target.checked)} /> Tell their rep</label>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!has("handover")} onChange={(e) => toggle("handover", e.target.checked)} /> Hand the chat to their rep <span className="text-xs text-fg-muted">(it stops replying)</span></label>
        <div className="flex flex-wrap items-center gap-2 text-sm"><label className="flex items-center gap-2"><input type="checkbox" checked={!!has("tag")} onChange={(e) => toggle("tag", e.target.checked, { tag: "" })} /> Add the tag</label>
          {has("tag") && <Input className="h-8 w-40" maxLength={40} value={has("tag")?.tag ?? ""} placeholder="e.g. hot-lead" aria-label="Tag" onChange={(e) => setAct("tag", { tag: e.target.value })} />}</div>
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
    </div>
  );
}
