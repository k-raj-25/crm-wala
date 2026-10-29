"use client";
import { useQuery } from "@tanstack/react-query";
import { Award, Crown, Flame, Medal, Settings2, Target, TrendingUp, Trophy } from "lucide-react";
import Link from "next/link";
import { Avatar, Card, Progress, Tooltip, cn, formatMoneyCompact } from "@crm/ui";
import { api } from "@/lib/api";
import { useAccess } from "@/lib/queries";

type Badge = { key: string; title: string; how: string; earned: boolean; progress: number };
type MyMonth = {
  month: string; currency: string; value: number; deals: number; today: { value: number; deals: number };
  target: { value: number; deals: number }; value_pct: number | null; deals_pct: number | null;
  best_month: number; is_best: boolean; streak: number; badges: Badge[]; earned: number; next_badge: Badge | null; rank: number | null;
};
type Board = { month: string; currency: string; rows: { rank: number; user: { id: string; name: string; avatar_url: string | null }; value: number; deals: number; value_pct: number | null; me: boolean }[]; team: { value: number; deals: number; people: number } };

function nudge(m: MyMonth) {
  const pct = m.value_pct ?? m.deals_pct;
  const left = m.target.value ? formatMoneyCompact(Math.max(0, m.target.value - m.value), m.currency) : m.target.deals ? `${Math.max(0, m.target.deals - m.deals)} deals` : null;
  if (pct != null && pct >= 100) return "Target reached. Everything from here is extra.";
  if (m.deals === 0) return `Your first sale of ${m.month} is out there. Start with Do this next.`;
  if (m.is_best) return "Your best month yet. Keep it going.";
  if (pct != null && pct >= 75 && left) return `Nearly there: ${left} to go.`;
  if (left) return `${left} to go for ${m.month}.`;
  return "Nice work this month.";
}

export function MyMonthCard() {
  const { can } = useAccess();
  const q = useQuery({ queryKey: ["my-month"], queryFn: () => api.get<MyMonth>("/api/v1/motivation/my-month"), staleTime: 60_000, refetchInterval: 300_000 });
  const board = useQuery({ queryKey: ["leaderboard"], queryFn: () => api.get<Board>("/api/v1/motivation/leaderboard"), staleTime: 60_000, refetchInterval: 300_000, retry: false });
  const m = q.data;
  const pct = m ? (m.value_pct ?? m.deals_pct) : null;
  const showBoard = board.isSuccess;
  return (
    <Card className="overflow-hidden">
      <div className={cn("grid", showBoard && "lg:grid-cols-[1.25fr_1fr]")}>
        <div className="p-5 sm:p-6">
          <div className="flex items-start justify-between gap-3">
            <div>
              <h2 className="flex items-center gap-2 text-lg font-semibold tracking-tight"><Target className="size-5 text-success" /> <span>{m ? `Your ${m.month}` : "Your month"}</span></h2>
              <p className="mt-0.5 text-sm text-fg-muted">{m ? nudge(m) : "Adding up your sales…"}</p>
            </div>
            {can("settings.manage") && <Link href="/app/settings/motivation" className="shrink-0 rounded-full p-1.5 text-fg-subtle hover:bg-surface-hover hover:text-fg" aria-label="Set targets"><Settings2 className="size-4" /></Link>}
          </div>
          {!m ? <div className="skeleton mt-5 h-28 rounded-xl" /> : <>
            <div className="mt-4 flex flex-wrap items-end gap-x-6 gap-y-2">
              <div><p className="tabular text-[2rem] font-bold leading-none tracking-tight">{formatMoneyCompact(m.value, m.currency)}</p>
                <p className="mt-1 text-[0.8125rem] text-fg-muted">{m.deals} {m.deals === 1 ? "deal" : "deals"} won{m.target.value ? ` of ${formatMoneyCompact(m.target.value, m.currency)}` : m.target.deals ? ` of ${m.target.deals}` : ""}</p></div>
              {m.today.deals > 0 && <p className="rounded-full bg-success-soft px-2.5 py-1 text-xs font-semibold text-success">+{formatMoneyCompact(m.today.value, m.currency)} today</p>}
            </div>
            {pct != null && <div className="mt-3 flex items-center gap-3"><Progress value={pct} tone={pct >= 100 ? "success" : "primary"} label={`${pct}% of target`} className="h-2" /><span className="tabular shrink-0 text-sm font-semibold">{pct}%</span></div>}
            <div className="mt-4 flex flex-wrap gap-2">
              <Chip icon={Flame} tone={m.streak >= 3 ? "text-warning bg-warning-soft" : "text-fg-muted bg-bg-subtle"} label={m.streak ? `${m.streak}-day streak` : "Start a streak today"} tip="Days in a row you did something in the CRM: a call, a note, a visit, an update." />
              {m.rank && <Chip icon={Medal} tone="text-primary bg-primary-soft" label={`#${m.rank} this month`} />}
              {m.best_month > 0 && <Chip icon={TrendingUp} tone={m.is_best ? "text-success bg-success-soft" : "text-fg-muted bg-bg-subtle"} label={m.is_best ? "Best month ever" : `Best: ${formatMoneyCompact(m.best_month, m.currency)}`} />}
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
        {showBoard && <Leaders b={board.data} />}
      </div>
    </Card>
  );
}

function Chip({ icon: Icon, label, tone, tip }: { icon: React.ElementType; label: string; tone: string; tip?: string }) {
  const c = <span className={cn("inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold", tone)} tabIndex={tip ? 0 : undefined}><Icon className="size-3.5" />{label}</span>;
  return tip ? <Tooltip content={tip}>{c}</Tooltip> : c;
}

function Leaders({ b }: { b: Board }) {
  const top = b.rows[0];
  return (
    <div className="border-t border-border bg-bg-subtle/40 p-5 sm:p-6 lg:border-l lg:border-t-0">
      <h3 className="flex items-center gap-2 text-[0.9375rem] font-semibold"><Trophy className="size-4 text-[#b7861f]" /> <span>{`${b.month} leaders`}</span></h3>
      <p className="mt-0.5 text-[0.8125rem] text-fg-muted">{top ? `${top.user.name.split(" ")[0]} leads with ${formatMoneyCompact(top.value, b.currency)}. Team: ${formatMoneyCompact(b.team.value, b.currency)} from ${b.team.deals} ${b.team.deals === 1 ? "deal" : "deals"}.` : "No sales yet this month. The first one takes the top spot."}</p>
      {b.rows.length > 0 && <ol className="mt-3 space-y-1">
        {b.rows.map((r) => (
          <li key={r.user.id} className={cn("flex items-center gap-3 rounded-xl px-2 py-1.5", r.me && "bg-primary-soft")}>
            <span className={cn("tabular grid size-6 shrink-0 place-items-center rounded-full text-xs font-bold", r.rank === 1 ? "money-coin" : "bg-surface text-fg-muted")}>{r.rank === 1 ? <Crown className="size-3.5" /> : r.rank}</span>
            <Avatar name={r.user.name} src={r.user.avatar_url} size={26} />
            <span className="min-w-0 flex-1 truncate text-sm font-medium"><span translate="no">{r.user.name}</span>{r.me && <span className="font-normal text-fg-muted"> (you)</span>}</span>
            <span className="shrink-0 text-right"><span className="tabular block text-sm font-semibold">{formatMoneyCompact(r.value, b.currency)}</span><span className="block text-[0.6875rem] text-fg-subtle">{r.deals} {r.deals === 1 ? "deal" : "deals"}{r.value_pct != null ? ` · ${r.value_pct}%` : ""}</span></span>
          </li>
        ))}
      </ol>}
    </div>
  );
}
