"use client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Camera, Eraser, PenLine, Star } from "lucide-react";
import * as React from "react";
import { Badge, Button, Drawer, Field, Input, Textarea, cn, formatDate, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { useAccess } from "@/lib/queries";
import type { FeedbackOptions, FeedbackStage, VisitFeedback } from "@/lib/types";

export const STAGE_TONE: Record<FeedbackStage, "warning" | "primary" | "success"> = { feedback_pending: "warning", follow_up_required: "primary", feedback_completed: "success" };

export function FeedbackBadge({ stage, label }: { stage: FeedbackStage; label: string }) {
  return <Badge dot tone={STAGE_TONE[stage]} data-feedback={stage}>{label}</Badge>;
}

export function useFeedbackOptions() {
  return useQuery({ queryKey: ["visit-feedback", "options"], queryFn: () => api.get<FeedbackOptions>("/api/v1/visit-feedback/options"), staleTime: 5 * 60_000 });
}

function Stars({ value, onChange, label }: { value: number | null; onChange: (v: number) => void; label: string }) {
  return (
    <div role="radiogroup" aria-label={label} className="flex gap-1">
      {[1, 2, 3, 4, 5].map((n) => (
        <button key={n} type="button" role="radio" aria-checked={value === n} aria-label={`${n} of 5`} onClick={() => onChange(n)}
          className="flex size-11 items-center justify-center rounded-lg hover:bg-surface-hover focus-visible:outline-2 focus-visible:outline-primary">
          <Star className={cn("size-7", value && n <= value ? "fill-warning text-warning" : "text-fg-subtle")} />
        </button>))}
    </div>
  );
}

function Chips({ options, value, onChange, label }: { options: Record<string, string>; value: string | null; onChange: (v: string | null) => void; label: string }) {
  return (
    <div role="radiogroup" aria-label={label} className="flex flex-wrap gap-2">
      {Object.entries(options).map(([k, l]) => (
        <button key={k} type="button" role="radio" aria-checked={value === k} onClick={() => onChange(value === k ? null : k)}
          className={cn("min-h-10 rounded-full border px-3.5 text-sm transition-colors", value === k ? "border-primary bg-primary-soft font-medium text-primary" : "border-border bg-surface text-fg-muted hover:border-border-strong")}>
          {l}
        </button>))}
    </div>
  );
}

/** A finger-friendly signature box. Calls onChange with a PNG blob once something is drawn, or null when cleared. */
function SignaturePad({ onChange }: { onChange: (b: Blob | null) => void }) {
  const ref = React.useRef<HTMLCanvasElement>(null); const drawing = React.useRef(false); const [empty, setEmpty] = React.useState(true);
  React.useEffect(() => {
    const c = ref.current; if (!c) return;
    const r = c.getBoundingClientRect(); const dpr = window.devicePixelRatio || 1;
    c.width = r.width * dpr; c.height = r.height * dpr;
    const ctx = c.getContext("2d"); if (!ctx) return;
    ctx.scale(dpr, dpr); ctx.lineWidth = 2.2; ctx.lineCap = "round"; ctx.strokeStyle = "#111";
  }, []);
  const pt = (e: React.PointerEvent) => { const r = ref.current!.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top] as const; };
  const down = (e: React.PointerEvent) => { const ctx = ref.current?.getContext("2d"); if (!ctx) return; drawing.current = true; ref.current!.setPointerCapture(e.pointerId); const [x, y] = pt(e); ctx.beginPath(); ctx.moveTo(x, y); };
  const move = (e: React.PointerEvent) => { if (!drawing.current) return; const ctx = ref.current!.getContext("2d")!; const [x, y] = pt(e); ctx.lineTo(x, y); ctx.stroke(); if (empty) setEmpty(false); };
  const up = () => { if (!drawing.current) return; drawing.current = false; ref.current?.toBlob((b) => onChange(b), "image/png"); };
  const clear = () => { const c = ref.current; if (!c) return; c.getContext("2d")!.clearRect(0, 0, c.width, c.height); setEmpty(true); onChange(null); };
  return (
    <div>
      <canvas ref={ref} aria-label="Client signature" className="h-36 w-full touch-none rounded-lg border border-dashed border-border-strong bg-white" onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerLeave={up} />
      <div className="mt-1 flex items-center justify-between text-xs text-fg-subtle"><span>{empty ? "Ask the client to sign with a finger" : "Signed"}</span>{!empty && <Button type="button" variant="ghost" size="xs" onClick={clear}><Eraser /> Clear</Button>}</div>
    </div>
  );
}

const toLocal = (iso: string | null) => (iso ? new Date(new Date(iso).getTime() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 16) : "");

/** The short survey a sales rep fills in after a site visit. Opens as a bottom sheet on phones. */
export function FeedbackForm({ feedback, open, onOpenChange }: { feedback: VisitFeedback | null; open: boolean; onOpenChange: (o: boolean) => void }) {
  const opts = useFeedbackOptions().data; const qc = useQueryClient(); const toast = useToast(); const { can } = useAccess();
  const fb = feedback;
  const [rating, setRating] = React.useState<number | null>(null); const [prop, setProp] = React.useState<number | null>(null); const [loc, setLoc] = React.useState<number | null>(null);
  const [liked, setLiked] = React.useState(""); const [disliked, setDisliked] = React.useState(""); const [concerns, setConcerns] = React.useState("");
  const [interest, setInterest] = React.useState<string | null>(null); const [next, setNext] = React.useState<string | null>(null);
  const [answers, setAnswers] = React.useState<Record<string, string>>({});
  const [confirm, setConfirm] = React.useState<"signature" | "photo" | null>(null); const [blob, setBlob] = React.useState<Blob | null>(null);
  const [followAt, setFollowAt] = React.useState(""); const [followNote, setFollowNote] = React.useState("");
  React.useEffect(() => {
    if (!fb) return;
    setRating(fb.rating); setProp(fb.property_rating); setLoc(fb.location_rating); setLiked(fb.liked ?? ""); setDisliked(fb.disliked ?? ""); setConcerns(fb.concerns ?? "");
    setInterest(fb.interest); setNext(fb.next_action); setAnswers(Object.fromEntries((fb.answers ?? []).map((a) => [a.question, a.answer])));
    setConfirm(null); setBlob(null); setFollowAt(toLocal(fb.follow_up_at)); setFollowNote("");
  }, [fb]);
  const questions = Array.from(new Set([...(opts?.questions ?? []), ...Object.keys(answers)]));
  const save = useMutation({
    mutationFn: async () => {
      if (!fb) return;
      let confirmation_file_id: string | undefined;
      if (blob && confirm) {
        const f = new FormData(); f.append("file", new File([blob], confirm === "signature" ? "client-signature.png" : "visit-photo.jpg", { type: blob.type || "image/png" }));
        if (fb.lead_id) f.append("lead_id", fb.lead_id); else if (fb.contact_id) f.append("contact_id", fb.contact_id); else if (fb.deal_id) f.append("deal_id", fb.deal_id);
        confirmation_file_id = (await api.upload<{ id: string }>("/api/v1/files", f)).id;
      }
      return api.put<VisitFeedback>(`/api/v1/visit-feedback/${fb.id}`, {
        rating, property_rating: prop, location_rating: loc, liked, disliked, concerns, interest, next_action: next,
        answers: questions.map((q) => ({ question: q, answer: answers[q] ?? "" })),
        ...(confirmation_file_id ? { confirmation_file_id, confirmation_kind: confirm } : {}),
        ...(followAt ? { follow_up_at: new Date(followAt).toISOString(), follow_up_note: followNote } : {}),
      });
    },
    onSuccess: () => {
      toast.success("Feedback saved"); onOpenChange(false);
      for (const k of ["visit-feedback", "meetings", "tasks", "timeline", "deals"]) void qc.invalidateQueries({ queryKey: [k] });
    },
    onError: (e) => toast.error("Couldn't save the feedback", (e as Error).message),
  });
  const visit = fb?.visit; const who = fb?.related?.[0]?.label;
  return (
    <Drawer open={open} onOpenChange={onOpenChange} width={560} title="Site visit feedback"
      description={visit ? `${who ? `${who} · ` : ""}${fb?.unit?.label ?? fb?.project?.name ?? visit.title} · ${formatDate(visit.starts_at, "datetime")}` : undefined}
      footer={<div className="flex w-full items-center gap-2"><span className="text-xs text-fg-subtle">{!rating && "Pick a star rating to save"}</span>
        <Button className="ml-auto" size="lg" disabled={!rating || !can("meetings.update")} loading={save.isPending} onClick={() => save.mutate()}>Save feedback</Button></div>}>
      <div className="space-y-6 pb-4">
        <Field label="How happy was the client overall?" required><Stars label="Overall satisfaction" value={rating} onChange={setRating} /></Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="The property"><Stars label="Property" value={prop} onChange={setProp} /></Field>
          <Field label="The location"><Stars label="Location" value={loc} onChange={setLoc} /></Field>
        </div>
        <Field label="What did they like?"><Textarea rows={2} value={liked} onChange={(e) => setLiked(e.target.value)} placeholder="Big balcony, park view…" /></Field>
        <Field label="What didn't they like?"><Textarea rows={2} value={disliked} onChange={(e) => setDisliked(e.target.value)} placeholder="Far from the metro…" /></Field>
        <Field label="Interested in"><Chips label="Interest" options={opts?.interest ?? {}} value={interest} onChange={setInterest} /></Field>
        <Field label="Any concerns or objections?"><Textarea rows={2} value={concerns} onChange={(e) => setConcerns(e.target.value)} placeholder="Price, possession date, loan…" /></Field>
        <Field label="What would the client like next?"><Chips label="Next step" options={opts?.next_actions ?? {}} value={next} onChange={setNext} /></Field>
        {!!questions.length && (
          <details className="rounded-xl border border-border bg-bg-subtle p-3" open={Object.keys(answers).length > 0}>
            <summary className="cursor-pointer text-sm font-medium">Suggested questions <span className="text-fg-subtle">({questions.length})</span></summary>
            <div className="mt-3 space-y-3">{questions.map((q) => (
              <Field key={q} label={q}><Input value={answers[q] ?? ""} onChange={(e) => setAnswers((a) => ({ ...a, [q]: e.target.value }))} placeholder="Their answer (optional)" /></Field>))}</div>
          </details>)}
        <Field label="Client confirmation" hint="Optional: the client's signature or a photo from the visit.">
          <div className="flex flex-wrap gap-2">
            <Button type="button" variant={confirm === "signature" ? "soft" : "secondary"} size="sm" onClick={() => { setConfirm("signature"); setBlob(null); }}><PenLine /> Signature</Button>
            <Button type="button" variant={confirm === "photo" ? "soft" : "secondary"} size="sm" onClick={() => { setConfirm("photo"); setBlob(null); }}><Camera /> Photo</Button>
            {fb?.confirmation_file_id && !confirm && <Badge tone="success">{fb.confirmation_kind === "signature" ? "Signed" : "Photo added"}</Badge>}
          </div>
          {confirm === "signature" && <div className="mt-3"><SignaturePad onChange={setBlob} /></div>}
          {confirm === "photo" && <Input className="mt-3" type="file" accept="image/*" capture="environment" aria-label="Visit photo" onChange={(e) => setBlob(e.target.files?.[0] ?? null)} />}
        </Field>
        {can("tasks.create") && (
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Next follow-up" hint="Adds a follow-up to your Today's Plan."><Input type="datetime-local" value={followAt} onChange={(e) => setFollowAt(e.target.value)} /></Field>
            <Field label="Follow-up note"><Input value={followNote} onChange={(e) => setFollowNote(e.target.value)} placeholder="Share the revised price" disabled={!followAt} /></Field>
          </div>)}
      </div>
    </Drawer>
  );
}

/** Opens the form for one site visit's feedback (used by the Site visits tab and lead Visits card). */
export function useFeedbackOpener() {
  const [fb, setFb] = React.useState<VisitFeedback | null>(null); const toast = useToast();
  const open = async (id: string) => { try { setFb(await api.get<VisitFeedback>(`/api/v1/visit-feedback/${id}`)); } catch (e) { toast.error("Couldn't open the feedback", (e as Error).message); } };
  const form = <FeedbackForm feedback={fb} open={!!fb} onOpenChange={(o) => !o && setFb(null)} />;
  return { open, form };
}
