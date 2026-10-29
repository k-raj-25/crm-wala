"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, BookOpen, Building2, CalendarDays, Check, CheckCircle2, ChevronDown, ChevronLeft, Clock, GraduationCap, Hand, Kanban, Lightbulb, MessageCircle, Phone, PlayCircle, Rocket, Settings2, Share2, Users, XCircle } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import * as React from "react";
import { Badge, Button, Card, ErrorState, Progress, Skeleton, cn, useToast } from "@crm/ui";
import { PageContainer, PageHeader } from "@/components/shell/page";
import { api } from "@/lib/api";
import { celebrate } from "@/lib/confetti";
import { useAccess } from "@/lib/queries";
import { getFlow } from "./flows";
import { useTour } from "./tour";
import { readLangCookie, useLanguage } from "@/lib/i18n";

export type Lesson = { id: string; title: string; summary: string; steps: string[]; tips: string[]; url: string };
export type Tutorial = { id: string; title: string; blurb: string; minutes: number; icon: string; walkthrough?: string; perm?: string; lessons: Lesson[]; quiz: { q: string; options: string[] }[] };
export type MyTraining = {
  required: boolean; mode: "gate" | "remind"; assigned: string[]; done: number; total: number; pending: boolean;
  progress: Record<string, { started_at: string | null; completed_at: string | null; score: number | null }>;
  tour: { done_at: string | null; auto: boolean };
};
type CheckResult = { passed: boolean; results: { correct: boolean; why: string }[]; completed_at: string | null; me: MyTraining };

export const ICONS: Record<string, LucideIcon> = { rocket: Rocket, users: Users, phone: Phone, calendar: CalendarDays, message: MessageCircle, building: Building2, share: Share2, kanban: Kanban, clock: Clock };
const ME = ["training", "me"];

export const useMyTraining = () => useQuery({ queryKey: ME, queryFn: () => api.get<MyTraining>("/api/v1/training/me"), staleTime: 60_000 });
export const useLibrary = () => { const { lang } = useLanguage(); return useQuery({ queryKey: ["training", "library", lang], queryFn: () => api.get<Tutorial[]>("/api/v1/training/library", { lang }), staleTime: Infinity }); };

/** Starts the tour, and remembers it was seen (finished or skipped) so it doesn't open by itself again. */
export function useStartTour() {
  const tour = useTour(); const qc = useQueryClient();
  return React.useCallback((returnTo?: string) => tour.start("tour", {
    returnTo, onEnd: () => api.post<MyTraining>("/api/v1/training/tour", { done: true }).then((d) => qc.setQueryData(ME, d)).catch(() => {}),
  }), [tour, qc]);
}

const FREE = ["/app/training", "/app/help", "/app/settings/profile", "/app/settings/security", "/app/settings/appearance", "/app/settings/notifications", "/app/billing"];

let sentToTraining = false; // once per visit, so the tour can come back to Home without being sent away
let tourAsked = false;

/** Wraps every page: opens the tour once for someone new, and keeps people with training to do on it first. */
export function TrainingGate({ children }: { children: React.ReactNode }) {
  const { data: d } = useMyTraining(); const path = usePathname(); const router = useRouter();
  const tour = useTour(); const startTour = useStartTour();
  const free = FREE.some((p) => path.startsWith(p));
  const gate = !!d?.pending && d.mode === "gate";

  React.useEffect(() => {
    if (!d?.tour.auto || tourAsked || tour.running || path !== "/app") return;
    const t = window.setTimeout(() => { tourAsked = true; startTour(); }, 900);
    return () => window.clearTimeout(t);
  }, [d?.tour.auto, path, tour.running, startTour]);
  // first thing after signing in: straight to the training
  React.useEffect(() => { if (gate && path === "/app" && !tour.running && !sentToTraining) { sentToTraining = true; router.replace("/app/training"); } }, [gate, path, tour.running, router]);

  if (gate && !free && !tour.running) return <GateScreen d={d!} />;
  return <>{d?.pending && d.mode === "remind" && !free && <TrainingBanner d={d} />}{children}</>;
}

function GateScreen({ d }: { d: MyTraining }) {
  const left = d.total - d.done;
  return (
    <div className="mx-auto flex min-h-[70dvh] max-w-xl flex-col items-center justify-center px-6 text-center">
      <div className="mb-6 flex size-16 items-center justify-center rounded-2xl bg-primary-soft text-primary"><GraduationCap className="size-7" /></div>
      <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">Finish your training first</h1>
      <p className="mt-3 text-base text-fg-muted">Your owner asked everyone new to take {d.total} short tutorials before using the CRM. {left === d.total ? "Each one takes about two minutes." : `${left} left, about two minutes each.`}</p>
      <div className="mt-6 w-full max-w-xs"><Progress value={d.done} max={d.total} label="Training done" /><p className="mt-2 text-[0.8125rem] text-fg-subtle tabular">{d.done} of {d.total} done</p></div>
      <div className="mt-6 flex flex-wrap justify-center gap-3">
        <Button size="lg" asChild><Link href="/app/training">{d.done ? "Continue training" : "Start training"} <ArrowRight /></Link></Button>
        <Button size="lg" variant="secondary" asChild><Link href="/app/help">Help</Link></Button>
      </div>
    </div>
  );
}

function TrainingBanner({ d }: { d: MyTraining }) {
  return (
    <div className="glass mx-3 mt-3 rounded-2xl border border-border bg-primary-soft text-[0.8125rem] text-primary sm:mx-8 sm:rounded-full" role="status">
      <div className="mx-auto flex max-w-[1600px] flex-wrap items-center justify-center gap-x-3 gap-y-1 px-4 py-1.5 text-center">
        <GraduationCap className="hidden size-4 shrink-0 sm:block" /><span><strong>Training:</strong> {d.done} of {d.total} tutorials done. Please finish the rest.</span>
        <Link href="/app/training" className="shrink-0 rounded-full bg-current/10 px-2.5 py-1 font-semibold hover:bg-current/20"><span className="text-inherit">Continue →</span></Link>
      </div>
    </div>
  );
}

const fmtDate = (iso: string) => new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short" });

/** /app/training: the person's tutorials, or one tutorial when `?t=` is set. */
export function TrainingPage() {
  const params = useSearchParams(); const t = params.get("t");
  const lib = useLibrary(); const mine = useMyTraining();
  if (lib.error || mine.error) return <PageContainer><ErrorState onRetry={() => { lib.refetch(); mine.refetch(); }} /></PageContainer>;
  if (!lib.data || !mine.data) return <PageContainer><Skeleton className="h-9 w-48" /><Skeleton className="mt-6 h-24" /><div className="mt-4 space-y-3">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-20" />)}</div></PageContainer>;
  const tut = t ? lib.data.find((x) => x.id === t) : null;
  return tut ? <TutorialView key={tut.id} t={tut} lib={lib.data} me={mine.data} /> : <Overview lib={lib.data} me={mine.data} />;
}

function Overview({ lib, me }: { lib: Tutorial[]; me: MyTraining }) {
  const { me: who, can } = useAccess(); const owner = who?.role?.key === "owner"; const startTour = useStartTour();
  const [more, setMore] = React.useState(false);
  const usable = lib.filter((t) => !t.perm || can(t.perm));
  const assigned = me.assigned.map((id) => lib.find((t) => t.id === id)).filter((t): t is Tutorial => !!t);
  const rest = usable.filter((t) => !me.assigned.includes(t.id));
  const nextId = assigned.find((t) => !me.progress[t.id]?.completed_at)?.id;
  return (
    <PageContainer>
      <PageHeader title="Training" description={me.required ? "Short tutorials on the basics. Read a few steps, try it, and answer two or three questions." : "Short tutorials on the basics. Take any you like, in any order."}
        actions={<>
          <Button variant="secondary" onClick={() => startTour("/app/training")}><PlayCircle /> Take the tour</Button>
          {owner && <Button variant="secondary" asChild><Link href="/app/settings/training"><Settings2 /> Team training</Link></Button>}
        </>} />
      <div className="max-w-3xl space-y-6">
        {me.required && (
          <Card className="p-4 sm:p-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="min-w-0"><p className="text-sm font-semibold">{me.pending ? "Your training" : "Training done"}</p>
                <p className="mt-0.5 text-[0.8125rem] text-fg-muted">{me.pending ? (me.mode === "gate" ? "Your owner asked you to finish these before using the CRM." : "Your owner asked you to finish these.") : "Thank you. You can use the whole CRM."}</p></div>
              <span className="text-sm font-semibold tabular">{me.done} of {me.total}</span>
            </div>
            <Progress className="mt-3" value={me.done} max={me.total} tone={me.pending ? "primary" : "success"} label="Training done" />
            {!me.pending && <Button className="mt-4" asChild><Link href="/app">Go to Home <ArrowRight /></Link></Button>}
          </Card>
        )}
        {me.required ? (
          <>
            <ol className="space-y-2.5">{assigned.map((t, i) => <TutorialRow key={t.id} t={t} n={i + 1} me={me} next={t.id === nextId} />)}</ol>
            {rest.length > 0 && (
              <section>
                <button type="button" onClick={() => setMore(!more)} aria-expanded={more} className="flex items-center gap-1 text-[0.8125rem] font-medium text-primary hover:underline">More tutorials ({rest.length})<ChevronDown className={cn("size-4 transition-transform", more && "rotate-180")} /></button>
                {more && <ul className="mt-2.5 space-y-2.5">{rest.map((t) => <TutorialRow key={t.id} t={t} me={me} />)}</ul>}
              </section>
            )}
          </>
        ) : <ul className="space-y-2.5">{usable.map((t) => <TutorialRow key={t.id} t={t} me={me} />)}</ul>}
      </div>
    </PageContainer>
  );
}

function TutorialRow({ t, n, me, next }: { t: Tutorial; n?: number; me: MyTraining; next?: boolean }) {
  const p = me.progress[t.id]; const done = !!p?.completed_at; const I = ICONS[t.icon] ?? BookOpen;
  return (
    <li>
      <Link href={`/app/training?t=${t.id}`} className={cn("flex items-center gap-3 rounded-2xl border p-3.5 transition-colors sm:gap-4 sm:p-4", next ? "border-primary/50 bg-primary-soft/40 hover:bg-primary-soft/60" : "border-border bg-surface hover:border-border-strong hover:bg-surface-hover")}>
        <span className={cn("flex size-10 shrink-0 items-center justify-center rounded-xl", done ? "bg-success-soft text-success" : "bg-primary-soft text-primary")}>{done ? <Check className="size-5" strokeWidth={2.5} /> : <I className="size-5" />}</span>
        <span className="min-w-0 flex-1">
          <span className="flex flex-wrap items-center gap-x-2 gap-y-0.5"><span className="text-sm font-semibold">{n ? `${n}. ` : ""}{t.title}</span>{next && <Badge tone="primary">Next</Badge>}</span>
          <span className="mt-0.5 block text-[0.8125rem] text-fg-muted">{t.blurb}</span>
          <span className="mt-1 block text-xs text-fg-subtle">{done ? `Done ${fmtDate(p!.completed_at!)}` : `About ${t.minutes} min${t.walkthrough ? " · with a try-it" : ""}`}</span>
        </span>
        <ArrowRight className="size-4 shrink-0 text-fg-subtle" />
      </Link>
    </li>
  );
}

type Part = "learn" | "try" | "check";

function TutorialView({ t, lib, me }: { t: Tutorial; lib: Tutorial[]; me: MyTraining }) {
  const params = useSearchParams(); const router = useRouter(); const qc = useQueryClient(); const toast = useToast();
  const tour = useTour(); const startTour = useStartTour(); const { me: who, can } = useAccess();
  const flow = t.walkthrough ? getFlow(t.walkthrough, { role: who?.role?.key ?? "sales_rep", can }) : null;
  const parts: Part[] = flow?.steps.length ? ["learn", "try", "check"] : ["learn", "check"];
  const [part, setPart] = React.useState<Part>(() => (parts.includes(params.get("step") as Part) ? params.get("step") as Part : "learn"));
  const want = params.get("step") as Part | null;
  React.useEffect(() => { if (want && parts.includes(want)) setPart(want); }, [want]); // eslint-disable-line react-hooks/exhaustive-deps
  const [answers, setAnswers] = React.useState<(number | null)[]>(() => t.quiz.map(() => null));
  // Options show in a shuffled order, so the right answer isn't always in the same place.
  const [order] = React.useState(() => t.quiz.map((q) => q.options.map((_, i) => i).sort(() => Math.random() - 0.5)));
  const [result, setResult] = React.useState<CheckResult | null>(null);
  const [busy, setBusy] = React.useState(false);
  const done = !!me.progress[t.id]?.completed_at;
  const pos = me.assigned.indexOf(t.id);
  const nextT = (() => {
    const pending = me.assigned.filter((id) => id !== t.id && !me.progress[id]?.completed_at);
    return lib.find((x) => x.id === (pending.find((id) => me.assigned.indexOf(id) > pos) ?? pending[0]));
  })();

  React.useEffect(() => { if (!done) api.post("/api/v1/training/tutorials/" + t.id + "/start").catch(() => {}); }, [t.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const to = (p: Part) => { setPart(p); router.replace(`/app/training?t=${t.id}&step=${p}`, { scroll: false }); window.scrollTo({ top: 0, behavior: "smooth" }); };
  const tryIt = () => {
    const back = `/app/training?t=${t.id}&step=check`;
    if (t.walkthrough === "tour") startTour(back);
    else if (!tour.start(t.walkthrough!, { returnTo: back })) to("check");
  };
  const check = async () => {
    const lang = readLangCookie() ?? "en";
    setBusy(true);
    try {
      const r = await api.post<CheckResult>(`/api/v1/training/tutorials/${t.id}/check?lang=${encodeURIComponent(lang)}`, { answers });
      setResult(r); qc.setQueryData(ME, r.me);
      if (r.passed) { celebrate(); qc.invalidateQueries({ queryKey: ["training"] }); }
    } catch (e) { toast.error("Couldn't check your answers", (e as Error).message); } finally { setBusy(false); }
  };
  const passed = !!result?.passed;

  return (
    <PageContainer>
      <Link href="/app/training" className="mb-4 inline-flex items-center gap-1 text-[0.8125rem] font-medium text-fg-muted hover:text-fg"><ChevronLeft className="size-4" />All training</Link>
      <PageHeader title={t.title} description={<>{pos >= 0 ? `Tutorial ${pos + 1} of ${me.assigned.length} · ` : ""}about {t.minutes} minute{t.minutes === 1 ? "" : "s"}{done && !result ? " · done" : ""}</>} />
      <div className="max-w-3xl">
        <ol className="mb-6 flex items-center gap-2" aria-label="Parts">
          {parts.map((p, i) => {
            const cur = p === part; const past = parts.indexOf(part) > i || passed;
            return (
              <li key={p} className="flex min-w-0 flex-1 items-center gap-2">
                <button type="button" onClick={() => to(p)} aria-current={cur ? "step" : undefined} className={cn("flex min-w-0 items-center gap-2 rounded-full py-1 pl-1 pr-3 text-[0.8125rem] font-medium transition-colors", cur ? "bg-primary-soft text-primary" : past ? "text-fg" : "text-fg-subtle hover:text-fg")}>
                  <span className={cn("flex size-6 shrink-0 items-center justify-center rounded-full text-xs font-semibold tabular", cur ? "bg-primary text-primary-fg" : past ? "bg-success-soft text-success" : "bg-bg-subtle")}>{past && !cur ? <Check className="size-3.5" strokeWidth={3} /> : i + 1}</span>
                  <span className="truncate">{{ learn: "Learn", try: "Try it", check: "Questions" }[p]}</span>
                </button>
                {i < parts.length - 1 && <span className="h-px flex-1 bg-border" aria-hidden />}
              </li>
            );
          })}
        </ol>

        {part === "learn" && (
          <div className="space-y-4">
            {t.lessons.map((l) => (
              <Card key={l.id} className="p-4 sm:p-5">
                <h2 className="text-base font-semibold">{l.title}</h2>
                <p className="mt-0.5 text-[0.8125rem] text-fg-muted">{l.summary}</p>
                <ol className="mt-3 space-y-2">{l.steps.map((s, i) => <li key={i} className="flex gap-3 text-sm"><span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-primary-soft text-xs font-semibold text-primary tabular">{i + 1}</span><span className="pt-0.5">{s}</span></li>)}</ol>
                {l.tips.map((tip, i) => <p key={i} className="mt-3 flex gap-2 rounded-lg bg-bg-subtle px-3 py-2 text-[0.8125rem] text-fg-muted"><Lightbulb className="mt-0.5 size-4 shrink-0 text-warning" /><span>{tip}</span></p>)}
              </Card>
            ))}
            <div className="flex justify-end"><Button onClick={() => to(parts[1])}>{parts[1] === "try" ? "Next: try it" : "Next: questions"} <ArrowRight /></Button></div>
          </div>
        )}

        {part === "try" && flow && (
          <Card className="p-5 sm:p-6">
            <div className="flex items-start gap-4">
              <span className="flex size-11 shrink-0 items-center justify-center rounded-xl bg-primary-soft text-primary"><Hand className="size-5" /></span>
              <div className="min-w-0">
                <h2 className="text-base font-semibold">{flow.title}</h2>
                <p className="mt-1 text-sm text-fg-muted">{flow.key === "tour" ? "We'll point at each thing on your real screen. Press Next to move on." : "You'll press the real buttons yourself, step by step. Everything else is dimmed so you can't go wrong."}</p>
                {flow.practice && <p className="mt-2 rounded-lg bg-success-soft px-3 py-2 text-[0.8125rem] text-success">This is practice: nothing you type is saved, and no buyer is messaged.</p>}
                <p className="mt-2 text-xs text-fg-subtle">{flow.steps.length} steps · press × or Esc to stop any time</p>
              </div>
            </div>
            <div className="mt-5 flex flex-wrap justify-end gap-2">
              <Button variant="ghost" onClick={() => to("check")}>Skip</Button>
              <Button onClick={tryIt}><PlayCircle /> Start</Button>
            </div>
          </Card>
        )}

        {part === "check" && (
          <div className="space-y-4">
            {t.quiz.map((q, qi) => {
              const r = result?.results[qi];
              return (
                <Card key={qi} className="p-4 sm:p-5">
                  <p id={`q-${qi}`} className="text-sm font-semibold"><span className="text-fg-subtle tabular">{qi + 1}. </span>{q.q}</p>
                  <div role="radiogroup" aria-labelledby={`q-${qi}`} className="mt-3 grid gap-2">
                    {order[qi].map((oi) => {
                      const o = q.options[oi]; const on = answers[qi] === oi;
                      return (
                        <button key={oi} type="button" role="radio" aria-checked={on} disabled={passed}
                          onClick={() => { setAnswers((a) => a.map((x, i) => (i === qi ? oi : x))); if (result && !passed) setResult(null); }}
                          className={cn("flex min-h-11 items-center gap-3 rounded-xl border px-3.5 py-2.5 text-left text-sm transition-colors disabled:cursor-default",
                            on ? (r ? (r.correct ? "border-success bg-success-soft" : "border-danger bg-danger-soft") : "border-primary bg-primary-soft ring-1 ring-primary") : "border-border hover:border-border-strong hover:bg-surface-hover")}>
                          <span className={cn("flex size-5 shrink-0 items-center justify-center rounded-full border-2", on ? "border-toggle bg-toggle" : "border-border-strong")}>{on && <span className="size-2 rounded-full bg-white" />}</span>
                          <span className="min-w-0 flex-1">{o}</span>
                          {on && r && (r.correct ? <CheckCircle2 className="size-5 shrink-0 text-success" /> : <XCircle className="size-5 shrink-0 text-danger" />)}
                        </button>
                      );
                    })}
                  </div>
                  {r && <p className={cn("mt-3 text-[0.8125rem]", r.correct ? "text-success" : "text-danger")}><b className="font-semibold">{r.correct ? "Right. " : "Not quite. "}</b>{r.why}</p>}
                </Card>
              );
            })}
            {passed ? (
              <Card className="border-success/40 bg-success-soft/40 p-5 text-center sm:p-6">
                <CheckCircle2 className="mx-auto size-10 text-success" />
                <h2 className="mt-2 text-lg font-semibold">Tutorial done</h2>
                <p className="mt-1 text-sm text-fg-muted">{result!.me.required ? (result!.me.pending ? `${result!.me.done} of ${result!.me.total} done.` : "That was the last one. Your training is done, and the whole CRM is open.") : "Nicely done."}</p>
                <div className="mt-4 flex flex-wrap justify-center gap-2">
                  {nextT && result!.me.pending ? <Button asChild><Link href={`/app/training?t=${nextT.id}`}>Next: {nextT.title} <ArrowRight /></Link></Button>
                    : <Button asChild><Link href={result!.me.required ? "/app" : "/app/training"}>{result!.me.required ? "Go to Home" : "All training"} <ArrowRight /></Link></Button>}
                </div>
              </Card>
            ) : (
              <div className="flex flex-wrap items-center justify-end gap-3">
                {result && <p className="mr-auto text-[0.8125rem] text-fg-muted">Change the answers in red and check again.</p>}
                <Button variant="ghost" onClick={() => to("learn")}>Read again</Button>
                <Button onClick={check} loading={busy} disabled={answers.some((a) => a === null) || (!!result && !passed)}>Check answers</Button>
              </div>
            )}
          </div>
        )}
      </div>
    </PageContainer>
  );
}

/** On the Help page: the tour, the try-it walkthroughs and the way to training, in one small card. */
export function TourAndTraining() {
  const { me: who, can } = useAccess(); const tour = useTour(); const startTour = useStartTour(); const mine = useMyTraining();
  const w = { role: who?.role?.key ?? "sales_rep", can };
  const flows = (["leads", "day"] as const).map((k) => getFlow(k, w)).filter((f) => f && (!f.perm || can(f.perm)) && f.steps.length);
  const d = mine.data;
  return (
    <Card className="p-4 sm:p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0"><h2 className="flex items-center gap-2 text-sm font-semibold"><GraduationCap className="size-4 text-primary" />New here?</h2>
          <p className="mt-0.5 text-[0.8125rem] text-fg-muted">A one-minute tour, a hands-on try, or a short tutorial.</p></div>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" onClick={() => startTour()}><PlayCircle /> Take the tour</Button>
          <Button size="sm" variant="secondary" asChild><Link href="/app/training"><GraduationCap /> Training{d?.required ? ` · ${d.done}/${d.total}` : ""}</Link></Button>
        </div>
      </div>
      {flows.length > 0 && (
        <div className="mt-3 flex flex-wrap items-center gap-1.5 border-t border-border pt-3">
          <span className="text-xs text-fg-subtle">Try it:</span>
          {flows.map((f) => <button key={f!.key} type="button" onClick={() => tour.start(f!.key)} className="rounded-full border border-border px-2.5 py-1 text-xs text-fg-muted transition-colors hover:border-primary/40 hover:text-primary">{f!.title}</button>)}
        </div>
      )}
    </Card>
  );
}
