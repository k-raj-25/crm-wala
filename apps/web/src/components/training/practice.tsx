"use client";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight, ArrowRightLeft, Award, BookOpen, Brain, Building2, CalendarDays, Check, CheckSquare, ChevronDown, Flame, FlaskConical, Footprints, GraduationCap, Hand,
  History, LogOut, MessageCircle, Phone, PlayCircle, Rocket, Sparkles, Star, Trash2, Trophy, UserPlus, XCircle, Zap,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { Badge, Button, Card, Progress, Skeleton, Tooltip, cn, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { celebrate } from "@/lib/confetti";
import type { MyTraining } from "./training";

export type Mission = { id: string; title: string; hint: string; points: number; icon: string; link: string; done_at: string | null };
export type GameBadge = { id: string; title: string; about: string; icon: string; earned_at: string | null };
export type Game = { points: number; level: { index: number; name: string; from: number; next: string | null; next_at: number | null; count: number }; streak: number; badges: GameBadge[] };
export type TimelineItem = { id: string; kind: string; ref: string | null; title: string; points: number; data: Record<string, unknown>; at: string };
export type NewStep = { kind: string; ref: string | null; title: string; points: number };

export const MISSION_ICONS: Record<string, LucideIcon> = { "user-plus": UserPlus, phone: Phone, "arrow-right": ArrowRightLeft, calendar: CalendarDays, message: MessageCircle, building: Building2, check: CheckSquare, trophy: Trophy };
export const BADGE_ICONS: Record<string, LucideIcon> = { footprints: Footprints, brain: Brain, hand: Hand, star: Star, zap: Zap, graduation: GraduationCap };
const STEP_ICONS: Record<string, LucideIcon> = {
  workspace_opened: FlaskConical, workspace_deleted: Trash2, tutorial_started: BookOpen, quiz_passed: Check, quiz_missed: XCircle, mission_done: Hand,
  badge: Award, level_up: Sparkles, tour_done: PlayCircle, finished: Trophy,
};
const STEP_TONE: Record<string, string> = {
  quiz_passed: "bg-success-soft text-success", mission_done: "bg-success-soft text-success", badge: "bg-warning-soft text-warning", level_up: "bg-primary-soft text-primary",
  finished: "bg-warning-soft text-warning", quiz_missed: "bg-danger-soft text-danger", workspace_deleted: "bg-bg-subtle text-fg-muted",
};

/** Open (or come back to) the training workspace. The whole app reloads so every screen shows the practice data. */
export async function openPractice() {
  await api.post("/api/v1/training/practice/start");
  window.location.href = "/app/training";
}
export async function leavePractice() {
  await api.post("/api/v1/training/practice/leave");
  window.location.href = "/app";
}
export async function finishPractice() {
  await api.post("/api/v1/training/practice/finish");
  window.location.href = "/app/training?finished=1";
}

/** Inside the training workspace: a slim bar on every page saying where you are and how far you've got. */
export function PracticeBar({ d }: { d: MyTraining }) {
  const s = d.steps;
  return (
    <div className="glass mx-3 mt-3 rounded-2xl border border-warning/40 bg-warning-soft text-[0.8125rem] text-warning sm:mx-8" role="status" data-tour="practice-bar">
      <div className="mx-auto flex max-w-[1600px] flex-wrap items-center gap-x-4 gap-y-1.5 px-4 py-2">
        <span className="flex min-w-0 items-center gap-2"><FlaskConical className="size-4 shrink-0" /><span className="min-w-0"><strong className="font-semibold">Training workspace</strong><span className="hidden sm:inline"> · practice data, nothing here reaches a real buyer</span></span></span>
        <span className="ml-auto flex items-center gap-3">
          {s.total > 0 && <span className="flex items-center gap-2"><span className="hidden w-24 sm:block"><Progress value={s.done} max={s.total} tone="warning" label="Training steps done" /></span><span className="tabular font-medium">{s.done}/{s.total}</span></span>}
          <span className="flex items-center gap-1 tabular font-semibold"><Star className="size-3.5" />{d.game.points}</span>
          <Link href="/app/training" className="shrink-0 rounded-full bg-current/10 px-2.5 py-1 font-semibold hover:bg-current/20"><span className="text-inherit">{d.practice.can_finish && d.required ? "Finish →" : "Training →"}</span></Link>
        </span>
      </div>
    </div>
  );
}

/** Says "well done" for each practice task, badge and level as it happens (the server reports each one once). */
export function useStepToasts(d: MyTraining | undefined) {
  const toast = useToast(); const seen = React.useRef<NewStep[] | null>(null);
  React.useEffect(() => {
    if (!d?.new?.length || seen.current === d.new) return;
    seen.current = d.new;
    let party = false;
    for (const n of d.new) {
      if (n.kind === "mission_done") toast.toast({ tone: "success", title: n.title, description: `+${n.points} points` });
      else if (n.kind === "badge") { party = true; toast.toast({ tone: "success", title: n.title, description: n.points ? `+${n.points} points` : undefined }); }
      else if (n.kind === "level_up") { party = true; toast.toast({ tone: "info", title: n.title }); }
    }
    if (party) celebrate();
  }, [d?.new, toast]);
}

/** Level, points, streak and how far along: the top of the Training page. */
export function GameCard({ d, children }: { d: MyTraining; children?: React.ReactNode }) {
  const g = d.game; const lv = g.level;
  const toNext = lv.next_at !== null ? lv.next_at - g.points : 0;
  const earned = g.badges.filter((b) => b.earned_at).length;
  return (
    <Card className="overflow-hidden p-0">
      <div className="flex flex-wrap items-center gap-4 p-4 sm:gap-5 sm:p-5">
        <div className="relative grid size-16 shrink-0 place-items-center rounded-2xl bg-primary text-primary-fg shadow-sm" aria-hidden>
          <Trophy className="size-7" />
          <span className="absolute -bottom-1.5 -right-1.5 grid size-7 place-items-center rounded-full border-2 border-surface bg-warning text-xs font-bold text-white tabular">{lv.index + 1}</span>
        </div>
        <div className="min-w-[12rem] flex-1">
          <p className="text-xs font-medium uppercase tracking-wide text-fg-subtle">Level {lv.index + 1} of {lv.count}</p>
          <p className="text-xl font-semibold tracking-tight">{lv.name}</p>
          <div className="mt-2 flex items-center gap-3">
            <Progress value={lv.next_at !== null ? g.points - lv.from : 1} max={lv.next_at !== null ? lv.next_at - lv.from : 1} tone="warning" label="Points to the next level" />
            <span className="shrink-0 text-xs text-fg-muted tabular">{lv.next ? `${toNext} points to ${lv.next}` : "Top level"}</span>
          </div>
        </div>
        <dl className="grid w-full grid-cols-3 gap-2 sm:w-auto">
          <Stat icon={Star} label="Points" value={g.points} tone="text-warning" />
          <Stat icon={Flame} label={g.streak === 1 ? "Day streak" : "Days streak"} value={g.streak} tone="text-danger" />
          <Stat icon={Award} label="Badges" value={`${earned}/${g.badges.length}`} tone="text-primary" />
        </dl>
      </div>
      {d.steps.total > 0 && (
        <div className="border-t border-border bg-bg-subtle/40 px-4 py-3 sm:px-5">
          <div className="flex items-center justify-between gap-3 text-[0.8125rem]"><span className="font-medium">{d.finished_at ? "Training done" : "Your training"}</span><span className="tabular text-fg-muted">{d.steps.done} of {d.steps.total} steps</span></div>
          <Progress className="mt-2" value={d.steps.done} max={d.steps.total} tone={d.steps.done === d.steps.total ? "success" : "primary"} label="Training steps done" />
          {children}
        </div>
      )}
    </Card>
  );
}

function Stat({ icon: I, label, value, tone }: { icon: LucideIcon; label: string; value: React.ReactNode; tone: string }) {
  return (
    <div className="min-w-[5.5rem] rounded-xl border border-border bg-surface px-3 py-2 text-center">
      <dt className="sr-only">{label}</dt>
      <dd className="flex items-center justify-center gap-1.5 text-lg font-semibold tabular"><I className={cn("size-4", tone)} />{value}</dd>
      <dd className="text-[0.6875rem] text-fg-subtle" aria-hidden>{label}</dd>
    </div>
  );
}

export function Badges({ badges }: { badges: GameBadge[] }) {
  return (
    <section aria-label="Badges">
      <h2 className="mb-2.5 text-sm font-semibold">Badges</h2>
      <ul className="grid grid-cols-3 gap-2 sm:grid-cols-6">
        {badges.map((b) => {
          const I = BADGE_ICONS[b.icon] ?? Award; const on = !!b.earned_at;
          return (
            <li key={b.id}>
              <Tooltip content={on ? `${b.about} Earned ${new Date(b.earned_at!).toLocaleDateString("en-IN", { day: "numeric", month: "short" })}.` : `Locked: ${b.about}`}>
                <span tabIndex={0} aria-label={`${b.title}: ${on ? "earned" : "locked"}. ${b.about}`} className={cn("flex h-full flex-col items-center gap-1.5 rounded-xl border px-2 py-3 text-center transition-colors", on ? "border-warning/40 bg-warning-soft" : "border-dashed border-border")}>
                  <span className={cn("grid size-9 place-items-center rounded-full", on ? "bg-warning text-white" : "bg-bg-subtle text-fg-subtle")}><I className="size-4" /></span>
                  <span className={cn("text-xs font-medium leading-tight", !on && "text-fg-subtle")}>{b.title}</span>
                </span>
              </Tooltip>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/** The hands-on tasks done in the training workspace. Each one is ticked by itself once it really happens there. */
export function Missions({ d }: { d: MyTraining }) {
  const inside = d.practice.inside; const left = d.missions.filter((m) => !m.done_at).length;
  const nextId = d.missions.find((m) => !m.done_at)?.id;
  return (
    <section aria-label="Practice tasks">
      <div className="mb-2.5 flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-sm font-semibold">Practice tasks</h2>
        <span className="text-xs text-fg-muted">{left ? `${left} left · ticked by themselves when you do them` : "All done"}</span>
      </div>
      {!inside && left > 0 && <p className="mb-2.5 rounded-xl bg-bg-subtle px-3 py-2 text-[0.8125rem] text-fg-muted">These are done in your training workspace, on practice data.</p>}
      <ol className="space-y-2">
        {d.missions.map((m) => {
          const I = MISSION_ICONS[m.icon] ?? Hand; const done = !!m.done_at; const next = m.id === nextId && inside;
          return (
            <li key={m.id} className={cn("flex flex-wrap items-center gap-x-3 gap-y-2 rounded-2xl border p-3 sm:flex-nowrap sm:p-3.5", next ? "border-primary/50 bg-primary-soft/40" : "border-border bg-surface")}>
              <span className={cn("grid size-10 shrink-0 place-items-center rounded-xl", done ? "bg-success-soft text-success" : "bg-primary-soft text-primary")}>{done ? <Check className="size-5" strokeWidth={2.5} /> : <I className="size-5" />}</span>
              <span className="min-w-0 flex-1">
                <span className="flex flex-wrap items-center gap-x-2 gap-y-0.5"><span className={cn("text-sm font-semibold", done && "text-fg-muted line-through decoration-fg-subtle/60")}>{m.title}</span>{next && <Badge tone="primary">Next</Badge>}</span>
                {!done && <span className="mt-0.5 block text-[0.8125rem] text-fg-muted">{m.hint}</span>}
              </span>
              <span className={cn("flex shrink-0 items-center gap-2", inside && !done && "basis-full justify-between pl-[3.25rem] sm:basis-auto sm:pl-0")}>
                <span className={cn("rounded-full px-2 py-0.5 text-xs font-semibold tabular", done ? "bg-success-soft text-success" : "bg-warning-soft text-warning")}>+{m.points}</span>
                {inside && !done && <Button size="sm" variant={next ? "primary" : "secondary"} asChild><Link href={m.link} aria-label={`Go: ${m.title}`}>Go <ArrowRight /></Link></Button>}
              </span>
            </li>
          );
        })}
      </ol>
    </section>
  );
}

/** Every training step, newest first. Used on the Training page and in the owner's view of one person. */
export function Timeline({ items, empty = "Nothing yet." }: { items: TimelineItem[]; empty?: string }) {
  if (!items.length) return <p className="py-4 text-center text-sm text-fg-muted">{empty}</p>;
  let lastDay = "";
  return (
    <ol className="relative">
      {items.map((e) => {
        const I = STEP_ICONS[e.kind] ?? History; const at = new Date(e.at);
        const day = at.toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" });
        const showDay = day !== lastDay; lastDay = day;
        return (
          <React.Fragment key={e.id}>
            {showDay && <li className="sticky top-0 z-[1] py-1.5"><span className="rounded-full bg-bg-subtle px-2.5 py-0.5 text-xs font-medium text-fg-muted">{day}</span></li>}
            <li className="relative flex gap-3 pb-3 pl-1 before:absolute before:bottom-0 before:left-[1.1rem] before:top-9 before:w-px before:bg-border last:before:hidden">
              <span className={cn("relative grid size-8 shrink-0 place-items-center rounded-full", STEP_TONE[e.kind] ?? "bg-primary-soft text-primary")}><I className="size-4" /></span>
              <span className="min-w-0 flex-1 pt-1">
                <span className="block text-sm">{e.title}</span>
                <span className="text-xs text-fg-subtle tabular">{at.toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" })}</span>
              </span>
              {e.points > 0 && <span className="mt-1 shrink-0 self-start rounded-full bg-warning-soft px-2 py-0.5 text-xs font-semibold text-warning tabular">+{e.points}</span>}
            </li>
          </React.Fragment>
        );
      })}
    </ol>
  );
}

export function MyTimeline() {
  const [open, setOpen] = React.useState(false);
  const q = useQuery({ queryKey: ["training", "timeline"], enabled: open, queryFn: () => api.get<TimelineItem[]>("/api/v1/training/timeline") });
  return (
    <Card className="p-0">
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} className="flex w-full items-center gap-3 px-4 py-3.5 text-left sm:px-5">
        <History className="size-4 text-fg-muted" /><span className="flex-1 text-sm font-semibold">Your timeline</span>
        <span className="hidden text-xs text-fg-muted sm:inline">Every step you've taken</span><ChevronDown className={cn("size-4 text-fg-subtle transition-transform", open && "rotate-180")} />
      </button>
      {open && <div className="max-h-[28rem] overflow-y-auto border-t border-border px-4 py-3 sm:px-5">{q.data ? <Timeline items={q.data} /> : <div className="space-y-3">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-10" />)}</div>}</div>}
    </Card>
  );
}

/** Outside the training workspace: what it is, and the button to go in. */
export function PracticeInvite({ d, auto }: { d: MyTraining; auto?: boolean }) {
  const toast = useToast(); const [busy, setBusy] = React.useState(false);
  const go = React.useCallback(async () => {
    setBusy(true);
    try { await openPractice(); } catch (e) { setBusy(false); toast.error("Couldn't open your training workspace", (e as Error).message); }
  }, [toast]);
  const started = React.useRef(false);
  React.useEffect(() => { if (auto && !started.current) { started.current = true; go(); } }, [auto, go]);
  const back = !!d.practice.workspace;
  return (
    <Card className="border-primary/30 bg-primary-soft/30 p-5 sm:p-6">
      <div className="flex flex-wrap items-start gap-4">
        <span className="grid size-12 shrink-0 place-items-center rounded-2xl bg-primary text-primary-fg"><FlaskConical className="size-6" /></span>
        <div className="min-w-[14rem] flex-1">
          <h2 className="text-base font-semibold">{busy ? "Getting your training workspace ready…" : back ? "Your training workspace is waiting" : "Train in your own practice workspace"}</h2>
          <p className="mt-1 text-sm text-fg-muted">A small copy of the CRM with made-up leads, projects and tasks, just for you. Try every button: no buyer is messaged or called, and the company's real data isn't there. It's deleted when you finish.</p>
        </div>
        <Button size="lg" onClick={go} loading={busy} className="w-full sm:w-auto">{back ? "Continue training" : "Open training workspace"} <ArrowRight /></Button>
      </div>
    </Card>
  );
}

/** Inside, once everything is done: finish, which deletes the training workspace. */
export function FinishCard({ d }: { d: MyTraining }) {
  const toast = useToast(); const [busy, setBusy] = React.useState(false);
  const finish = async () => { setBusy(true); try { await finishPractice(); } catch (e) { setBusy(false); toast.error("Couldn't finish", (e as Error).message); } };
  return (
    <Card className="border-success/40 bg-success-soft/40 p-5 text-center sm:p-6">
      <Trophy className="mx-auto size-10 text-warning" />
      <h2 className="mt-2 text-lg font-semibold">{d.required ? "Everything done. Ready to finish?" : "Done practising?"}</h2>
      <p className="mx-auto mt-1 max-w-md text-sm text-fg-muted">Finishing deletes this training workspace and all its practice data, and takes you to the real CRM.</p>
      <Button size="lg" className="mt-4" onClick={finish} loading={busy}><GraduationCap /> {d.required ? "Finish training" : "Finish and delete it"}</Button>
    </Card>
  );
}

/** After finishing: the well-done screen. */
export function Celebration({ d }: { d: MyTraining }) {
  React.useEffect(() => { celebrate(); const t = window.setTimeout(() => celebrate(), 900); return () => window.clearTimeout(t); }, []);
  const earned = d.game.badges.filter((b) => b.earned_at);
  return (
    <Card className="relative overflow-hidden p-6 text-center sm:p-8">
      <div className="mx-auto grid size-16 place-items-center rounded-full bg-warning text-white shadow-sm"><Trophy className="size-8" /></div>
      <h2 className="mt-3 text-2xl font-semibold tracking-tight">Training complete!</h2>
      <p className="mt-1 text-sm font-medium text-fg-muted">{`You finished as ${d.game.level.name} with ${d.game.points} points.`}</p>
      {earned.length > 0 && <ul className="mt-4 flex flex-wrap justify-center gap-2">{earned.map((b) => { const I = BADGE_ICONS[b.icon] ?? Award; return <li key={b.id} className="flex items-center gap-1.5 rounded-full bg-warning-soft px-3 py-1 text-xs font-medium text-warning"><I className="size-3.5" />{b.title}</li>; })}</ul>}
      <p className="mx-auto mt-4 max-w-md text-[0.8125rem] text-fg-subtle">Your training workspace and its practice data have been deleted. Everything you do now is real.</p>
      <Button size="lg" className="mt-5" asChild><Link href="/app"><Rocket /> Go to Home</Link></Button>
    </Card>
  );
}

export function LeaveButton() {
  const [busy, setBusy] = React.useState(false);
  return <Button variant="secondary" loading={busy} onClick={async () => { setBusy(true); try { await leavePractice(); } catch { setBusy(false); } }}><LogOut /> Back to the real CRM</Button>;
}
