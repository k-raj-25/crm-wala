"use client";
import { BarChart3, BookOpen, Building2, CalendarDays, ChevronDown, ChevronLeft, Clock, CreditCard, ExternalLink, Kanban, LifeBuoy, MessageCircle, MessageSquareText, Phone, Rocket, Search, Settings, Share2, Sparkles, Users, X } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import * as React from "react";
import { Badge, Button, Card, EmptyState, ErrorState, Input, Segmented, Skeleton, Switch, cn, useToast } from "@crm/ui";
import { Composer } from "@/components/ai/chat";
import { Markdown } from "@/components/markdown";
import { PageContainer, PageHeader } from "@/components/shell/page";
import { api } from "@/lib/api";
import { useAccess } from "@/lib/queries";
import { TourAndTraining } from "@/components/training/training";
import { type HelpAnswer, type HelpArticle, type HelpGuide, audience, searchGuide, useHelpGuide, whoCan } from "./guide";
import { useLanguage } from "@/lib/i18n";

const ICONS: Record<string, LucideIcon> = { rocket: Rocket, users: Users, phone: Phone, message: MessageCircle, building: Building2, share: Share2, kanban: Kanban,
  calendar: CalendarDays, clock: Clock, chart: BarChart3, sparkles: Sparkles, settings: Settings, card: CreditCard };

/** A few articles to start with, by role. Custom roles get the sales rep's list. */
const START: Record<string, string[]> = {
  owner: ["owner-setup", "invite-team", "lead-assignment", "assign-training", "appearance", "reports"],
  admin: ["invite-team", "lead-assignment", "connect-whatsapp", "connect-email", "import-leads", "reports"],
  manager: ["team-attendance", "do-this-next", "hand-over-call", "reports", "pipeline", "phone-privacy"],
  sales_rep: ["add-lead", "do-this-next", "call-client", "send-whatsapp", "flat-status", "check-in"],
  viewer: ["find-your-way", "roles-overview", "find-leads", "reports"],
};
const ASK: Record<string, string[]> = {
  owner: ["Who gets new leads from 99acres?", "How do I hide client numbers from my team?", "How do I make the text bigger for everyone?"],
  sales_rep: ["How do I hold a flat for a client?", "How do I send a brochure on WhatsApp?", "Leave kaise apply kare?"],
  manager: ["How do I approve leave?", "How do I take over a call from my rep?", "Where do I see who called late?"],
};

type Msg = { role: "user" | "assistant"; content: string; articles?: string[]; ai?: boolean; note?: string | null };

export function HelpPage() {
  const { data, isLoading, error, refetch } = useHelpGuide();
  const { me, can } = useAccess();
  const role = me?.role?.key ?? "sales_rep";
  const params = useSearchParams(); const router = useRouter(); const pathname = usePathname();
  const [tab, setTab] = React.useState<"guide" | "ask">(params.get("tab") === "ask" ? "ask" : "guide");
  const [open, setOpen] = React.useState<string | null>(params.get("a"));
  const [draft, setDraft] = React.useState<string | null>(null);
  const canDo = React.useCallback((a: HelpArticle) => (a.perm ? can(a.perm) : !a.roles || a.roles.includes(role) || can("*")), [can, role]);

  // Open an article from the chat (or a ?a= link): show it in the guide and scroll to it.
  const show = (id: string) => {
    setOpen(id); setTab("guide");
    router.replace(`${pathname}?a=${id}`, { scroll: false });
    requestAnimationFrame(() => requestAnimationFrame(() => document.getElementById(`help-${id}`)?.scrollIntoView({ behavior: "smooth", block: "start" })));
  };
  React.useEffect(() => { if (data && open) document.getElementById(`help-${open}`)?.scrollIntoView({ block: "start" }); }, [!!data]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <PageContainer>
      <PageHeader title="Help" description="Search for what you want to do, or ask a question." />
      <Segmented className="mb-5 lg:hidden" value={tab} onChange={setTab} options={[{ value: "guide", label: "Guide", icon: <BookOpen /> }, { value: "ask", label: "Ask a question", icon: <MessageSquareText /> }]} />
      {error ? <ErrorState onRetry={() => refetch()} /> : (
        <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-6 lg:grid-cols-[minmax(0,1fr)_400px]">
          <div className={cn("min-w-0", tab !== "guide" && "hidden lg:block")}>
            {isLoading || !data ? <GuideSkeleton /> : <Guide g={data} role={role} canDo={canDo} open={open} setOpen={setOpen} onAsk={(q) => { setDraft(q); setTab("ask"); }} />}
          </div>
          <div className={cn("min-w-0 lg:sticky lg:top-24", tab !== "ask" && "hidden lg:block")}>
            <HelpChat g={data} role={role} onOpen={show} draft={draft} clearDraft={() => setDraft(null)} />
          </div>
        </div>
      )}
    </PageContainer>
  );
}

function GuideSkeleton() {
  return <div className="space-y-3"><Skeleton className="h-11" /><Skeleton className="h-9 w-2/3" />{Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-16" />)}</div>;
}

/** Opens calm: a search box and a handful of popular how-tos. Whole topics and full articles appear only when someone searches or picks a topic. */
function Guide({ g, role, canDo, open, setOpen, onAsk }: { g: HelpGuide; role: string; canDo: (a: HelpArticle) => boolean; open: string | null; setOpen: (id: string | null) => void; onAsk: (q: string) => void }) {
  const [q, setQ] = React.useState(""); const [area, setArea] = React.useState<string | null>(null); const [mine, setMine] = React.useState(false);
  const [browse, setBrowse] = React.useState(false);
  const byId = React.useMemo(() => new Map(g.articles.map((a) => [a.id, a])), [g.articles]);
  const popular = (START[role] ?? START.sales_rep).map((id) => byId.get(id)).filter((a): a is HelpArticle => !!a);
  const results = q.trim() ? searchGuide(g.articles, q).map((r) => r.a).filter((a) => !mine || canDo(a)) : null;
  const topic = area ? g.areas.find((x) => x.key === area) : null;
  const areaTitle = (k: string) => g.areas.find((x) => x.key === k)?.title ?? "";
  const row = (a: HelpArticle, opts: { showArea?: boolean; compact?: boolean } = {}) => <ArticleRow key={a.id} a={a} open={open === a.id} onToggle={() => setOpen(open === a.id ? null : a.id)} canDo={canDo(a)} area={opts.showArea ? areaTitle(a.area) : undefined} compact={opts.compact} />;
  // An article opened from the chat or a link that isn't on screen: show its topic.
  React.useEffect(() => { const a = open ? byId.get(open) : null; if (a && !q && !popular.some((p) => p.id === a.id)) setArea(a.area); }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  // Searching for something specific: open the best answer straight away.
  const top = results?.[0]?.id;
  React.useEffect(() => { if (top) setOpen(top); }, [top]); // eslint-disable-line react-hooks/exhaustive-deps
  const roleSwitch = <label className="flex shrink-0 items-center gap-2 whitespace-nowrap text-[0.8125rem] text-fg-muted"><Switch checked={mine} onCheckedChange={setMine} aria-label="Only show what my role can do" />My role only</label>;
  const home = () => { setArea(null); setQ(""); };

  return (
    <div className="space-y-4">
      <div className="relative">
        <Input value={q} onChange={(e) => setQ(e.target.value)} icon={<Search />} placeholder="What do you want to do? e.g. hold a flat" aria-label="Search the guide" className="h-11 pr-10" />
        {q && <button type="button" onClick={() => setQ("")} aria-label="Clear search" className="absolute right-3 top-1/2 -translate-y-1/2 rounded-full p-1 text-fg-subtle hover:text-fg"><X className="size-4" /></button>}
      </div>

      {results ? (
        <>
          <div className="flex items-center justify-between gap-3"><p className="text-xs font-medium text-fg-subtle">{results.length} {results.length === 1 ? "answer" : "answers"} for “{q.trim()}”</p>{roleSwitch}</div>
          {results.length ? <Card className="divide-y divide-border overflow-hidden">{results.map((a) => row(a, { showArea: true }))}</Card>
            : <EmptyState icon={<Search />} title="Nothing in the guide matches" description="Try other words, or ask the question and get an answer from the guide." action={<Button onClick={() => onAsk(q.trim())}><MessageSquareText /> Ask “{q.trim().slice(0, 40)}”</Button>} />}
        </>
      ) : topic ? (
        <>
          <div className="flex items-center justify-between gap-3">
            <button type="button" onClick={home} className="flex items-center gap-1 text-[0.8125rem] font-medium text-fg-muted hover:text-primary"><ChevronLeft className="size-4" />All help</button>{roleSwitch}
          </div>
          <div><h2 className="text-base font-semibold">{topic.title}</h2><p className="text-[0.8125rem] text-fg-muted">{topic.blurb}</p></div>
          <Card className="divide-y divide-border overflow-hidden">{g.articles.filter((a) => a.area === topic.key && (!mine || canDo(a))).map((a) => row(a))}</Card>
        </>
      ) : (
        <>
          <TourAndTraining />
          <section aria-labelledby="help-popular">
            <h2 id="help-popular" className="mb-2 text-sm font-semibold">Popular{me(role)}</h2>
            <Card className="divide-y divide-border overflow-hidden">{popular.map((a) => row(a, { compact: true }))}</Card>
          </section>
          <section aria-label="Topics">
            {!browse ? <button type="button" onClick={() => setBrowse(true)} className="flex items-center gap-1 text-[0.8125rem] font-medium text-primary hover:underline">Browse all {g.areas.length} topics<ChevronDown className="size-4" /></button> : (
              <>
                <h2 className="mb-2 text-sm font-semibold">All topics</h2>
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">{g.areas.map((x) => { const I = ICONS[x.icon] ?? BookOpen; return (
                  <button key={x.key} type="button" onClick={() => setArea(x.key)} className="flex items-center gap-2 rounded-lg border border-border px-3 py-2 text-left text-[0.8125rem] font-medium text-fg-muted transition-colors hover:border-primary/40 hover:text-primary"><I className="size-4 shrink-0 text-primary" /><span className="truncate">{x.title}</span></button>); })}</div>
              </>
            )}
          </section>
        </>
      )}
      <p className="flex flex-wrap items-center gap-1.5 text-[0.8125rem] text-fg-subtle"><LifeBuoy className="size-4" />Still stuck? Email <a className="text-primary hover:underline" href={`mailto:${g.support}`}>{g.support}</a></p>
    </div>
  );
}

const me = (role: string) => <span className="font-normal text-fg-subtle"> · for {({ owner: "owners", admin: "admins", manager: "managers", viewer: "viewers" } as Record<string, string>)[role] ?? "sales reps"}</span>;

function ArticleRow({ a, open, onToggle, canDo, area, compact }: { a: HelpArticle; open: boolean; onToggle: () => void; canDo: boolean; area?: string; compact?: boolean }) {
  const who = audience(a);
  return (
    <article id={`help-${a.id}`} className="scroll-mt-24">
      <button type="button" onClick={onToggle} aria-expanded={open} className={cn("flex w-full items-start gap-3 px-4 text-left transition-colors hover:bg-surface-hover sm:px-5", compact && !open ? "py-2.5" : "py-3.5")}>
        <span className="min-w-0 flex-1">
          <span className="flex flex-wrap items-center gap-x-2 gap-y-1"><span className="text-sm font-medium">{a.title}</span>{who && (!compact || !canDo) && <Badge tone={canDo ? "outline" : "warning"}>{who}</Badge>}{area && <span className="text-xs text-fg-subtle">{area}</span>}</span>
          {(!compact || open) && <span className="mt-0.5 block text-[0.8125rem] text-fg-muted">{a.summary}</span>}
        </span>
        <ChevronDown className={cn("mt-0.5 size-4 shrink-0 text-fg-subtle transition-transform", open && "rotate-180")} />
      </button>
      {open && (
        <div className="space-y-3 px-4 pb-4 sm:px-5">
          <ol className="space-y-2">{a.steps.map((s, i) => <li key={i} className="flex gap-3 text-sm"><span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-primary-soft text-xs font-semibold text-primary tabular">{i + 1}</span><span className="pt-0.5">{s}</span></li>)}</ol>
          {a.tips.map((t, i) => <p key={i} className="rounded-lg bg-bg-subtle px-3 py-2 text-[0.8125rem] text-fg-muted"><b className="font-medium text-fg">Tip:</b> {t}</p>)}
          {!canDo && <p className="rounded-lg bg-warning-soft px-3 py-2 text-[0.8125rem] text-warning">Your role can't do this one. Ask {whoCan(a)}.</p>}
          {a.url !== "/app/help" && <Button size="sm" variant="secondary" asChild><Link href={a.url}><ExternalLink /> Go there</Link></Button>}
        </div>
      )}
    </article>
  );
}

function HelpChat({ g, role, onOpen, draft, clearDraft }: { g?: HelpGuide; role: string; onOpen: (id: string) => void; draft: string | null; clearDraft: () => void }) {
  const toast = useToast(); const { lang } = useLanguage();
  const [msgs, setMsgs] = React.useState<Msg[]>([]); const [busy, setBusy] = React.useState(false);
  const end = React.useRef<HTMLDivElement>(null);
  const byId = React.useMemo(() => new Map((g?.articles ?? []).map((a) => [a.id, a])), [g?.articles]);
  React.useEffect(() => { if (msgs.length) end.current?.scrollIntoView({ behavior: "smooth", block: "nearest" }); }, [msgs, busy]);
  const send = async (question: string) => {
    if (!question.trim() || busy) return false;
    const history = msgs.slice(-6).map(({ role, content }) => ({ role, content }));
    setMsgs((m) => [...m, { role: "user", content: question }]); setBusy(true);
    try {
      const r = await api.post<HelpAnswer>(`/api/v1/help/ask?lang=${encodeURIComponent(lang)}`, { question, history });
      setMsgs((m) => [...m, { role: "assistant", content: r.answer, articles: r.articles, ai: r.ai, note: r.note }]);
      return true;
    } catch (e) { setMsgs((m) => m.slice(0, -1)); toast.error("Couldn't answer that", (e as Error).message); return false; } finally { setBusy(false); }
  };
  React.useEffect(() => { if (draft) { send(draft); clearDraft(); } }, [draft]); // eslint-disable-line react-hooks/exhaustive-deps
  const examples = ASK[role] ?? ASK.sales_rep;

  return (
    // On a phone the conversation flows down the page and the box to type in stays just above the bottom menu,
    // leaving room on the right for the assistant's round button.
    <Card className="flex flex-col lg:max-h-[calc(100dvh-8rem)] lg:min-h-[28rem] lg:overflow-hidden">
      <div className="flex items-start justify-between gap-3 border-b border-border px-4 py-3.5">
        <div className="min-w-0"><h2 className="flex items-center gap-2 text-base font-semibold"><MessageSquareText className="size-4 text-primary" />Ask a question</h2>
          <p className="mt-0.5 text-xs text-fg-muted">{g?.ai ? "Answers are written by AI, only from this guide." : "Answers come straight from this guide."}</p></div>
        {msgs.length > 0 && <Button size="sm" variant="ghost" onClick={() => setMsgs([])}>Clear</Button>}
      </div>
      <div className="min-h-[12rem] px-4 py-4 lg:min-h-0 lg:flex-1 lg:overflow-y-auto" aria-live="polite">
        {!msgs.length && (
          <div className="space-y-3">
            <p className="text-sm text-fg-muted">Ask how to do something in your own words, in English or Hinglish. For example:</p>
            <div className="flex flex-col items-start gap-1.5">{examples.map((e) => <button key={e} type="button" onClick={() => send(e)} className="rounded-full border border-border px-3 py-1.5 text-left text-[0.8125rem] text-fg-muted transition-colors hover:border-primary/40 hover:text-primary">{e}</button>)}</div>
          </div>
        )}
        <ul className="space-y-4">
          {msgs.map((m, i) => m.role === "user"
            ? <li key={i} className="flex justify-end"><p className="max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-primary px-3.5 py-2 text-sm text-primary-fg">{m.content}</p></li>
            : <li key={i} className="space-y-2">
                <div className="rounded-2xl rounded-tl-md border border-border bg-surface px-3.5 py-2.5 text-sm"><Markdown>{m.content}</Markdown></div>
                {m.note && <p className="text-xs text-fg-subtle">{m.note}</p>}
                {!!m.articles?.length && <div className="flex flex-wrap items-center gap-1.5"><span className="text-xs text-fg-subtle">In the guide:</span>
                  {m.articles.filter((id) => byId.has(id)).map((id) => <button key={id} type="button" onClick={() => onOpen(id)} className="rounded-full border border-border px-2.5 py-0.5 text-xs text-fg-muted transition-colors hover:border-primary/40 hover:text-primary">{byId.get(id)!.title}</button>)}</div>}
              </li>)}
          {busy && <li className="flex w-fit items-center gap-1 rounded-2xl border border-border px-4 py-3" aria-label="Finding the answer">{[0, 1, 2].map((d) => <span key={d} className="size-2 animate-bounce rounded-full bg-fg-subtle" style={{ animationDelay: `${d * 120}ms` }} />)}</li>}
        </ul>
        <div ref={end} className="scroll-mb-44 lg:scroll-mb-0" />
      </div>
      <div className="sticky bottom-[calc(5.5rem+env(safe-area-inset-bottom))] rounded-b-[inherit] border-t border-border bg-surface p-3 pr-[4.25rem] md:pr-3 lg:static">
        <Composer onSend={send} busy={busy} placeholder="Ask a question…" />
        <p className="mt-2 text-xs text-fg-subtle">This chat explains how to use the CRM. It can't see or change your leads or data.</p>
      </div>
    </Card>
  );
}
