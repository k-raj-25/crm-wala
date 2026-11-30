"use client";
import { useQuery } from "@tanstack/react-query";
import { Award, Crown, Eye, EyeOff, Flame, Medal, Settings2, Target, TrendingUp, Trophy, UserCheck, Handshake, X } from "lucide-react";
import Link from "next/link";
import { Dialog as D } from "radix-ui";
import * as React from "react";
import { Avatar, Progress, Tooltip, cn, currencySymbol, formatMoney } from "@crm/ui";
import { api } from "@/lib/api";
import { useAccess } from "@/lib/queries";

type Badge = { key: string; title: string; how: string; earned: boolean; progress: number };
type MyMonth = {
  month: string; currency: string; value: number; deals: number; today: { value: number; deals: number };
  target: { value: number; deals: number }; value_pct: number | null; deals_pct: number | null;
  best_month: number; is_best: boolean; streak: number; badges: Badge[]; earned: number; next_badge: Badge | null; rank: number | null;
};
type Board = {
  month: string;
  rows: { rank: number; user: { id: string; name: string; avatar_url: string | null }; closed: number; active_leads: number; hot_leads: number; me: boolean }[];
  team: { closed: number; active_leads: number; hot_leads: number; people: number };
};
type Money = (v: number) => string;

const SHOW_FOR = 5000; // how long amounts stay visible after the i is pressed

const useMyMonth = () => useQuery({ queryKey: ["my-month"], queryFn: () => api.get<MyMonth>("/api/v1/motivation/my-month"), staleTime: 60_000, refetchInterval: 300_000 });
const pctOf = (m?: MyMonth) => (m ? (m.value_pct ?? m.deals_pct) : null);

/** Amounts start hidden; the eye shows them for five seconds, then they hide again. */
function useReveal() {
  const [left, setLeft] = React.useState(0);
  React.useEffect(() => {
    if (left <= 0) return;
    const id = window.setTimeout(() => setLeft((n) => Math.max(0, n - 1)), 1000);
    return () => window.clearTimeout(id);
  }, [left]);
  return { shown: left > 0, left, show: () => setLeft(SHOW_FOR / 1000) };
}

function nudge(m: MyMonth, money: Money) {
  const pct = pctOf(m);
  const left = m.target.value ? money(Math.max(0, m.target.value - m.value)) : m.target.deals ? `${Math.max(0, m.target.deals - m.deals)} deals` : null;
  if (pct != null && pct >= 100) return "Target reached. Everything from here is extra.";
  if (m.deals === 0) return `Your first sale of ${m.month} is out there. Start with Do this next.`;
  if (m.is_best) return "Your best month yet. Keep it going.";
  if (pct != null && pct >= 75 && left) return `Nearly there: ${left} to go.`;
  if (left) return `${left} to go for ${m.month}.`;
  return "Nice work this month.";
}

/** The button next to Customize on Home. It shows how far along the month is and opens the full card. */
export function MyMonthButton() {
  const q = useMyMonth();
  const [open, setOpen] = React.useState(false);
  const m = q.data; const pct = pctOf(m);
  const done = pct != null && pct >= 100;
  return (
    <D.Root open={open} onOpenChange={setOpen}>
      <D.Trigger asChild>
        <button type="button" className={cn("month-btn group relative inline-flex h-9 items-center gap-2 overflow-hidden rounded-full pl-1 pr-3.5 text-left", done && "month-btn-done")}
          aria-label={m ? `Your ${m.month}${pct != null ? `: ${pct}% of target` : ""}. Open your earnings` : "Your month"}>
          <span className="money-coin grid size-7 shrink-0 place-items-center rounded-full"><Trophy className="size-3.5" /></span>
          <span className="flex min-w-0 flex-col justify-center leading-none">
            <span className="flex items-center gap-1.5 text-[0.75rem] font-semibold"><span>{m ? `My ${m.month}` : "My month"}</span>{m && m.today.deals > 0 && <span className="rounded-full bg-success px-1.5 py-px text-[0.625rem] font-bold text-white">+{m.today.deals}</span>}</span>
            {pct != null ? (
              <span className="mt-1 flex items-center gap-1.5">
                <span className="month-btn-track relative h-1.5 w-16 overflow-hidden rounded-full"><span className="month-btn-fill absolute inset-y-0 left-0 rounded-full" style={{ width: `${Math.min(100, pct)}%` }} /></span>
                <span className="tabular text-[0.6875rem] font-bold">{pct}%</span>
              </span>
            ) : <span className="mt-1 text-[0.6875rem] text-fg-muted">{m ? `${m.deals} ${m.deals === 1 ? "deal" : "deals"} · see earnings` : "…"}</span>}
          </span>
        </button>
      </D.Trigger>
      <D.Portal>
        <D.Overlay className="anim-overlay fixed inset-0 z-50 bg-[var(--overlay)] backdrop-blur-[3px]" />
        <D.Content aria-describedby={undefined} className="anim-dialog glass-pop fixed left-1/2 top-1/2 z-50 max-h-[min(90dvh,860px)] w-[calc(100vw-24px)] max-w-4xl -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-3xl border border-border shadow-lg focus:outline-none">
          <D.Close className="absolute right-3 top-3 z-10 rounded-full p-1.5 text-fg-subtle hover:bg-surface-hover hover:text-fg" aria-label="Close"><X className="size-4" /></D.Close>
          <MyMonthCard m={m} loading={q.isLoading} onNavigate={() => setOpen(false)} />
        </D.Content>
      </D.Portal>
    </D.Root>
  );
}

function MyMonthCard({ m, loading, onNavigate }: { m?: MyMonth; loading: boolean; onNavigate: () => void }) {
  const { can } = useAccess();
  const board = useQuery({ queryKey: ["leaderboard"], queryFn: () => api.get<Board>("/api/v1/motivation/leaderboard"), staleTime: 60_000, refetchInterval: 300_000, retry: false });
  const reveal = useReveal();
  const money: Money = (v) => (reveal.shown && m ? formatMoney(Math.round(v), m.currency) : `${currencySymbol(m?.currency)} •••••`);
  const pct = pctOf(m);
  return (
    <div className={cn("grid grid-cols-1", board.isSuccess && "lg:grid-cols-[1.25fr_1fr]")}>
      <div className="min-w-0 p-5 sm:p-6">
        <div className="flex items-start gap-3 pr-8">
          <div className="min-w-0 flex-1">
            <D.Title className="flex items-center gap-2 text-lg font-semibold tracking-tight"><Target className="size-5 text-success" /> <span>{m ? `Your ${m.month}` : "Your month"}</span></D.Title>
            <p className="mt-0.5 text-sm text-fg-muted">{m ? nudge(m, money) : loading ? "Adding up your sales…" : ""}</p>
          </div>
          {can("settings.manage") && <Link href="/app/settings/motivation" onClick={onNavigate} className="shrink-0 rounded-full p-1.5 text-fg-subtle hover:bg-surface-hover hover:text-fg" aria-label="Set targets"><Settings2 className="size-4" /></Link>}
        </div>
        {!m ? <div className="skeleton mt-5 h-28 rounded-xl" /> : <>
          <div className="mt-4 flex flex-wrap items-end gap-x-5 gap-y-2">
            <div>
              <div className="flex items-center gap-2">
                <p className={cn("tabular text-[1.75rem] font-bold leading-none tracking-tight sm:text-[2rem]", !reveal.shown && "tracking-[0.12em] text-fg-muted")} aria-live="polite">{money(m.value)}</p>
                <button type="button" onClick={reveal.show} className="relative grid size-8 shrink-0 place-items-center rounded-full text-fg-muted hover:bg-surface-hover hover:text-fg"
                  title="Show for 5 seconds" aria-label={reveal.shown ? `Showing for ${reveal.left} more seconds` : "Show the amounts for 5 seconds"}>
                  {reveal.shown ? <EyeOff className="size-[1.125rem]" /> : <Eye className="size-[1.125rem]" />}
                  {reveal.shown && <span className="tabular absolute -right-0.5 -top-0.5 grid size-4 place-items-center rounded-full bg-success text-[0.5625rem] font-bold text-white">{reveal.left}</span>}
                </button>
              </div>
              <p className="mt-1.5 text-[0.8125rem] text-fg-muted">{`${m.deals} ${m.deals === 1 ? "deal" : "deals"} won${m.target.value ? ` of ${money(m.target.value)}` : m.target.deals ? ` of ${m.target.deals}` : ""}`}</p>
            </div>
            {m.today.deals > 0 && <p className="rounded-full bg-success-soft px-2.5 py-1 text-xs font-semibold text-success">{`+${money(m.today.value)} today`}</p>}
          </div>
          {pct != null && <div className="mt-3 flex items-center gap-3"><Progress value={pct} tone={pct >= 100 ? "success" : "primary"} label={`${pct}% of target`} className="h-2" /><span className="tabular shrink-0 text-sm font-semibold">{pct}%</span></div>}
          <div className="mt-4 flex flex-wrap gap-2">
            <Chip icon={Flame} tone={m.streak >= 3 ? "text-warning bg-warning-soft" : "text-fg-muted bg-bg-subtle"} label={m.streak ? `${m.streak}-day streak` : "Start a streak today"} tip="Days in a row you did something in the CRM: a call, a note, a visit, an update." />
            {m.rank && <Chip icon={Medal} tone="text-primary bg-primary-soft" label={`#${m.rank} this month`} />}
            {m.best_month > 0 && <Chip icon={TrendingUp} tone={m.is_best ? "text-success bg-success-soft" : "text-fg-muted bg-bg-subtle"} label={m.is_best ? "Best month ever" : `Best: ${money(m.best_month)}`} />}
          </div>
          <div className="mt-4">
            <p className="text-xs font-medium uppercase tracking-wide text-fg-subtle">Badges · {m.earned} of {m.badges.length}</p>
            <ul className="mt-2 flex flex-wrap gap-1.5">
              {m.badges.map((b) => (
                <li key={b.key}><Tooltip content={b.earned ? `${b.title}: earned` : `${b.title}: ${b.how} (${Math.round(b.progress * 100)}%)`}>
                  <span tabIndex={0} aria-label={b.earned ? `${b.title}, earned` : `${b.title}, not yet: ${b.how}`} className={cn("grid size-9 place-items-center rounded-full border", b.earned ? "money-coin border-transparent" : "border-dashed border-border text-fg-subtle")}><Award className="size-4" /></span>
                </Tooltip></li>
              ))}
            </ul>
            {m.next_badge && <p className="mt-2 flex flex-wrap gap-x-1 text-xs text-fg-muted"><span>Next:</span><span className="font-medium text-fg">{m.next_badge.title}</span><span aria-hidden>·</span><span>{m.next_badge.how}</span></p>}
          </div>
        </>}
      </div>
      {board.isSuccess && <Leaders b={board.data} />}
    </div>
  );
}

function Chip({ icon: Icon, label, tone, tip }: { icon: React.ElementType; label: string; tone: string; tip?: string }) {
  const c = <span className={cn("inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold", tone)} tabIndex={tip ? 0 : undefined}><Icon className="size-3.5" />{label}</span>;
  return tip ? <Tooltip content={tip}>{c}</Tooltip> : c;
}

function Stat({ icon: Icon, n, label, tone }: { icon: React.ElementType; n: number; label: string; tone: string }) {
  return (
    <Tooltip content={label}>
      <span tabIndex={0} aria-label={`${n} ${label}`} className={cn("tabular inline-flex min-w-[2.75rem] items-center justify-center gap-1 rounded-full px-2 py-0.5 text-xs font-semibold", tone)}><Icon className="size-3" />{n}</span>
    </Tooltip>
  );
}

function Leaders({ b }: { b: Board }) {
  const top = b.rows[0];
  return (
    <div className="min-w-0 border-t border-border bg-bg-subtle/40 p-5 sm:p-6 lg:border-l lg:border-t-0">
      <h3 className="flex items-center gap-2 text-[0.9375rem] font-semibold"><Trophy className="size-4 text-[#b7861f]" /> <span>{`${b.month} leaders`}</span></h3>
      <p className="mt-0.5 text-[0.8125rem] text-fg-muted">{top && top.closed > 0
        ? `${top.user.name.split(" ")[0]} leads with ${top.closed} ${top.closed === 1 ? "deal" : "deals"} closed. Team: ${b.team.closed} closed, ${b.team.hot_leads} hot leads.`
        : "No sales yet this month. The first one takes the top spot."}</p>
      <div className="mt-3 flex flex-wrap gap-x-3 gap-y-1 text-[0.6875rem] text-fg-subtle">
        <span className="inline-flex items-center gap-1"><UserCheck className="size-3" />Active leads</span>
        <span className="inline-flex items-center gap-1"><Handshake className="size-3" />Closed</span>
        <span className="inline-flex items-center gap-1"><Flame className="size-3" />Hot leads</span>
      </div>
      {b.rows.length > 0 && <ol className="mt-2 space-y-1">
        {b.rows.map((r) => (
          <li key={r.user.id} className={cn("flex flex-wrap items-center gap-x-2.5 gap-y-1 rounded-xl px-2 py-1.5", r.me && "bg-primary-soft")}>
            <span className={cn("tabular grid size-6 shrink-0 place-items-center rounded-full text-xs font-bold", r.rank === 1 && r.closed > 0 ? "money-coin" : "bg-surface text-fg-muted")}>{r.rank === 1 && r.closed > 0 ? <Crown className="size-3.5" /> : r.rank}</span>
            <Avatar name={r.user.name} src={r.user.avatar_url} size={26} />
            <span className="min-w-[6.5rem] flex-1 truncate text-sm font-medium"><span translate="no">{r.user.name}</span>{r.me && <span className="font-normal text-fg-muted"> (you)</span>}</span>
            <span className="ml-auto flex shrink-0 gap-1">
              <Stat icon={UserCheck} n={r.active_leads} label="active leads" tone="bg-info-soft text-info" />
              <Stat icon={Handshake} n={r.closed} label="deals closed this month" tone="bg-success-soft text-success" />
              <Stat icon={Flame} n={r.hot_leads} label="hot leads" tone="bg-warning-soft text-warning" />
            </span>
          </li>
        ))}
      </ol>}
    </div>
  );
}
