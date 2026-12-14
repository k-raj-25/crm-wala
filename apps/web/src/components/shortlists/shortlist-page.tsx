"use client";
import { Building2, CalendarCheck, Check, Heart, HelpCircle, LayoutTemplate, Link2Off, MapPin, Send, ThumbsDown } from "lucide-react";
import * as React from "react";
import { Avatar, Button, Dialog, DialogContent, DialogFooter, Switch, Textarea, cn } from "@crm/ui";
import { LanguageMenu } from "@/components/i18n/language-picker";
import { Lightbox } from "@/components/society/society-page";
import type { PublicFile, View } from "@/components/society/society-page";

type Reaction = "like" | "maybe" | "no";
export type ShortlistCard = {
  id: string; kind: "unit" | "project" | "broker"; title: string; subtitle: string | null; project: string | null; note: string | null;
  price: string | null; available: boolean; photos: PublicFile[]; floor_plan: PublicFile | null; maps?: string | null;
  facts: { label: string; value: string }[]; reaction: Reaction | null; reason: string | null; comment: string | null;
};
export type ShortlistPageData = {
  title: string | null; message: string | null; state: "live" | "off" | "expired"; hide_prices?: boolean; answered_at?: string | null; visit_requested_at?: string | null;
  shared_with: string | null; advisor: { name: string; avatar_url: string | null } | null;
  company: { name: string; logo_url: string | null; website: string | null } | null;
  items: ShortlistCard[]; reasons: string[];
};

const CHOICES: { k: Reaction; label: string; icon: React.ElementType; on: string }[] = [
  { k: "like", label: "Like", icon: Heart, on: "border-success bg-success text-white hover:bg-success" },
  { k: "maybe", label: "Maybe", icon: HelpCircle, on: "border-warning bg-warning text-white hover:bg-warning" },
  { k: "no", label: "Not for me", icon: ThumbsDown, on: "border-danger bg-danger text-white hover:bg-danger" },
];

const post = (url: string, body?: unknown) =>
  fetch(url, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body ?? {}), keepalive: true });

/** The client's page: the flats their advisor picked, one card each, with Like / Maybe / Not for me. No login, no phone numbers. */
export function ShortlistPage({ data, token }: { data: ShortlistPageData; token: string }) {
  const base = `/api/v1/public/shortlists/${token}`;
  const [items, setItems] = React.useState(data.items);
  const [view, setView] = React.useState<View | null>(null);
  const [sendOpen, setSendOpen] = React.useState(false);
  const [sent, setSent] = React.useState<{ visit: boolean } | null>(data.answered_at ? { visit: !!data.visit_requested_at } : null);
  const [err, setErr] = React.useState<string | null>(null);
  const { company, advisor } = data;
  const answered = items.filter((i) => i.reaction).length;
  const liked = items.filter((i) => i.reaction === "like").length;

  // the advisor hears the client is looking (once per visit; link-preview bots never run this)
  React.useEffect(() => {
    if (data.state !== "live") return;
    const key = `shortlist-opened:${token}`;
    try { if (sessionStorage.getItem(key)) return; sessionStorage.setItem(key, "1"); } catch { /* private mode: still note it */ }
    post(`${base}/opened`).catch(() => {});
  }, [token, base, data.state]);

  const save = (id: string, patch: Partial<ShortlistCard>) => {
    setErr(null);
    setItems((xs) => {
      const next = xs.map((x) => (x.id === id ? { ...x, ...patch } : x));
      const it = next.find((x) => x.id === id)!;
      post(`${base}/items/${id}/react`, { reaction: it.reaction, reason: it.reason, comment: it.comment })
        .then((r) => { if (!r.ok) setErr("Couldn't save that. Please check your connection and try again."); })
        .catch(() => setErr("Couldn't save that. Please check your connection and try again."));
      return next;
    });
  };

  if (data.state !== "live") {
    return (
      <Shell company={company}>
        <div className="mx-auto grid max-w-md place-items-center px-6 py-24 text-center">
          <span className="grid size-14 place-items-center rounded-2xl bg-bg-subtle text-fg-subtle"><Link2Off className="size-7" /></span>
          <h1 className="mt-5 text-2xl font-semibold tracking-tight">This shortlist is no longer available</h1>
          <p className="mt-2 text-fg-muted">{advisor ? `Please ask ${advisor.name} for a new link.` : "Please ask your advisor for a new link."} Prices and availability change often, so links stop working after a while.</p>
        </div>
      </Shell>
    );
  }

  return (
    <Shell company={company}>
      <main className="mx-auto max-w-3xl px-4 pb-32 sm:px-6">
        <section className="pt-6 sm:pt-10">
          <p className="text-sm font-medium text-primary">{`${items.length} ${items.length === 1 ? "home" : "homes"} picked for you`}</p>
          <h1 className="mt-1 text-[28px] font-semibold leading-tight tracking-tight sm:text-4xl">{data.shared_with ? `Hi ${data.shared_with}, have a look` : "Have a look"}</h1>
          <p className="mt-2 text-[0.9375rem] text-fg-muted">Tap <b className="font-semibold text-fg">Like</b>, <b className="font-semibold text-fg">Maybe</b> or <b className="font-semibold text-fg">Not for me</b> on each one, then send your choices. It helps {advisor?.name ?? "your advisor"} show you better options.</p>
          {(data.message || advisor) && (
            <div className="glass mt-5 flex items-start gap-3 rounded-2xl border border-border bg-surface p-4 shadow-sm">
              {advisor && <Avatar name={advisor.name} src={advisor.avatar_url ?? undefined} size={40} />}
              <div className="min-w-0">
                {advisor && <p className="text-sm font-semibold">{advisor.name}<span className="font-normal text-fg-muted">{company ? ` · ${company.name}` : ""}</span></p>}
                {data.message ? <p className="mt-0.5 whitespace-pre-line text-[0.9375rem] leading-relaxed">{data.message}</p> : <p className="mt-0.5 text-sm text-fg-muted">Your property advisor</p>}
              </div>
            </div>
          )}
        </section>

        <ol className="mt-8 space-y-6">
          {items.map((it, n) => (
            <FlatCard key={it.id} it={it} n={n + 1} reasons={data.reasons} base={base} onSave={(p) => save(it.id, p)}
              onPhoto={(i) => setView({ title: it.title, items: it.photos, i })}
              onPlan={() => it.floor_plan && (it.floor_plan.mime_type.startsWith("image/") ? setView({ title: "Floor plan", items: [it.floor_plan], i: 0 }) : window.open(it.floor_plan.url, "_blank", "noopener"))} />
          ))}
        </ol>

        <footer className="mt-14 border-t border-border py-6 text-center text-xs text-fg-subtle">
          Prices and availability change often. Please confirm with your advisor before booking.
          <div className="mt-3 flex justify-center"><LanguageMenu /></div>
        </footer>
      </main>

      {/* always in reach: how far they are, and send */}
      <div className="glass fixed inset-x-0 bottom-0 z-30 border-t border-border bg-surface/90 px-4 pt-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]" data-send-bar>
        <div className="mx-auto flex max-w-3xl items-center gap-3">
          <div className="min-w-0 flex-1">
            {sent ? <p className="flex items-center gap-1.5 text-sm font-medium text-success"><Check className="size-4" />{sent.visit ? "Sent. Your advisor will call to fix the visit." : "Sent to your advisor. You can still change your choices."}</p> : <>
              <p className="text-sm font-medium">{`${answered} of ${items.length} marked`}{liked ? <span className="text-fg-muted">{` · ${liked} liked`}</span> : null}</p>
              <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-bg-subtle"><div className="h-full rounded-full bg-primary transition-[width] duration-500" style={{ width: `${(answered / Math.max(items.length, 1)) * 100}%` }} /></div>
            </>}
            {err && <p role="alert" className="mt-1 text-xs text-danger">{err}</p>}
          </div>
          <Button size="lg" onClick={() => setSendOpen(true)} disabled={!answered} variant={sent ? "secondary" : "primary"}><Send /> {sent ? "Send again" : "Send my choices"}</Button>
        </div>
      </div>

      <SendChoices open={sendOpen} onOpenChange={setSendOpen} liked={liked} base={base} advisor={advisor?.name} onSent={(visit) => { setSent({ visit }); setSendOpen(false); }} />
      <Lightbox view={view} onClose={() => setView(null)} onMove={(i) => setView((x) => (x ? { ...x, i } : x))} />
    </Shell>
  );
}

function Shell({ company, children }: { company: ShortlistPageData["company"]; children: React.ReactNode }) {
  return (
    <div className="min-h-dvh text-fg">
      <header className="glass sticky top-0 z-30 border-b border-border bg-surface/80">
        <div className="mx-auto flex h-14 max-w-3xl items-center gap-2.5 px-4 sm:px-6">
          {company?.logo_url ? <img src={company.logo_url} alt="" className="size-8 rounded-lg object-contain" />
            : <span className="grid size-8 place-items-center rounded-lg bg-primary text-sm font-bold text-primary-fg">{(company?.name ?? "H").slice(0, 1).toUpperCase()}</span>}
          <span className="truncate text-sm font-semibold tracking-tight">{company?.name ?? "Your shortlist"}</span>
        </div>
      </header>
      {children}
    </div>
  );
}

function FlatCard({ it, n, reasons, base, onSave, onPhoto, onPlan }: {
  it: ShortlistCard; n: number; reasons: string[]; base: string; onSave: (p: Partial<ShortlistCard>) => void; onPhoto: (i: number) => void; onPlan: () => void;
}) {
  const ref = React.useRef<HTMLLIElement>(null);
  const [at, setAt] = React.useState(0);
  const [comment, setComment] = React.useState(it.comment ?? "");
  // a card counts as seen once half of it has been on screen for a moment
  React.useEffect(() => {
    const el = ref.current; if (!el || typeof IntersectionObserver === "undefined") return;
    let t: ReturnType<typeof setTimeout> | undefined; let done = false;
    const io = new IntersectionObserver(([e]) => {
      if (done) return;
      if (e.isIntersecting) t = setTimeout(() => { done = true; post(`${base}/items/${it.id}/viewed`).catch(() => {}); io.disconnect(); }, 1500);
      else if (t) clearTimeout(t);
    }, { threshold: 0.5 });
    io.observe(el);
    return () => { io.disconnect(); if (t) clearTimeout(t); };
  }, [base, it.id]);

  const pick = (k: Reaction) => onSave(it.reaction === k ? { reaction: null, reason: null } : { reaction: k, reason: k === "like" ? null : it.reason });
  const tone = it.reaction === "like" ? "ring-2 ring-success/60" : it.reaction === "no" ? "opacity-80" : it.reaction === "maybe" ? "ring-2 ring-warning/50" : "";

  return (
    <li ref={ref} className={cn("glass overflow-hidden rounded-3xl border border-border bg-surface shadow-sm transition-shadow", tone)} data-card={it.kind} data-reaction={it.reaction ?? ""}>
      {/* photos: swipe */}
      <div className="relative">
        {it.photos.length ? (
          <div onScroll={(e) => setAt(Math.round(e.currentTarget.scrollLeft / e.currentTarget.clientWidth))}
            className="flex aspect-[16/10] snap-x snap-mandatory overflow-x-auto bg-bg-subtle [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
            {it.photos.map((f, i) => (
              <button key={f.id} type="button" onClick={() => onPhoto(i)} className="h-full w-full shrink-0 snap-center" aria-label={`Open photo ${i + 1} of ${it.photos.length}`}>
                <img src={f.url} alt={i === 0 ? it.title : ""} loading={n === 1 && i === 0 ? "eager" : "lazy"} className="size-full object-cover" />
              </button>
            ))}
          </div>
        ) : (
          <div className="grid aspect-[16/7] place-items-center bg-gradient-to-br from-primary-soft via-surface to-surface-2"><Building2 className="size-12 text-fg-subtle/60" strokeWidth={1.2} /></div>
        )}
        <span className="absolute left-3 top-3 rounded-full bg-black/60 px-2.5 py-1 text-xs font-semibold text-white backdrop-blur">{`#${n}`}</span>
        {it.photos.length > 1 && <span className="pointer-events-none absolute bottom-3 right-3 rounded-full bg-black/55 px-2.5 py-1 text-xs font-medium text-white backdrop-blur">{at + 1} / {it.photos.length}</span>}
        {!it.available && <span className="absolute inset-x-0 bottom-0 bg-black/70 px-4 py-2 text-center text-sm font-semibold text-white">No longer available</span>}
      </div>

      <div className="space-y-4 p-4 sm:p-5">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h2 className="text-xl font-semibold leading-snug tracking-tight">{it.title}</h2>
            {it.subtitle && <p className="mt-0.5 text-sm text-fg-muted">{it.subtitle}</p>}
          </div>
          {it.price && <p className="shrink-0 text-right text-lg font-semibold tabular-nums">{it.price}</p>}
        </div>
        {it.note && <p className="rounded-xl bg-primary-soft/60 px-3 py-2 text-sm"><span className="font-medium">Why I picked it: </span>{it.note}</p>}
        {it.facts.length > 0 && (
          <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-border bg-border sm:grid-cols-3">
            {it.facts.map((f) => <div key={f.label} className="bg-surface-solid/90 px-3 py-2"><dt className="text-[0.6875rem] font-medium uppercase tracking-wide text-fg-subtle">{f.label}</dt><dd className="text-sm font-semibold">{f.value}</dd></div>)}
          </dl>
        )}
        {(it.floor_plan || it.maps) && (
          <div className="flex flex-wrap gap-2">
            {it.floor_plan && <Button variant="secondary" size="sm" onClick={onPlan}><LayoutTemplate /> Floor plan</Button>}
            {it.maps && <Button asChild variant="ghost" size="sm"><a href={it.maps} target="_blank" rel="noopener noreferrer"><MapPin /> Map</a></Button>}
          </div>
        )}

        {/* the choice */}
        <div className="grid grid-cols-3 gap-2" role="group" aria-label={`Your choice for #${n}`}>
          {CHOICES.map((c) => {
            const on = it.reaction === c.k; const Icon = c.icon;
            return (
              <button key={c.k} type="button" aria-pressed={on} onClick={() => pick(c.k)} disabled={!it.available && !on && c.k !== "no"}
                className={cn("flex h-12 items-center justify-center gap-1.5 rounded-xl border border-border-strong bg-surface text-sm font-semibold transition-colors hover:bg-surface-hover disabled:opacity-40", on && c.on)}>
                <Icon className={cn("size-4", on && c.k === "like" && "fill-current")} />{c.label}
              </button>
            );
          })}
        </div>
        {(it.reaction === "no" || it.reaction === "maybe") && (
          <div className="space-y-2">
            <p className="text-xs font-medium text-fg-muted">{it.reaction === "no" ? "What didn't work?" : "What's holding you back?"}</p>
            <div className="flex flex-wrap gap-1.5">
              {reasons.map((r) => (
                <button key={r} type="button" aria-pressed={it.reason === r} onClick={() => onSave({ reason: it.reason === r ? null : r })}
                  className={cn("rounded-full border border-border px-3 py-1 text-xs font-medium transition-colors hover:bg-surface-hover", it.reason === r && "border-primary bg-primary-soft text-primary")}>{r}</button>
              ))}
            </div>
          </div>
        )}
        {it.reaction && (
          <Textarea rows={1} value={comment} maxLength={500} onChange={(e) => setComment(e.target.value)} onBlur={() => comment !== (it.comment ?? "") && onSave({ comment })}
            placeholder={it.reaction === "like" ? "Anything you'd like to ask about it? (optional)" : "Anything else? (optional)"} className="min-h-10 text-sm" aria-label="Your comment" />
        )}
      </div>
    </li>
  );
}

function SendChoices({ open, onOpenChange, liked, base, advisor, onSent }: { open: boolean; onOpenChange: (o: boolean) => void; liked: number; base: string; advisor?: string; onSent: (visit: boolean) => void }) {
  const [visit, setVisit] = React.useState(liked > 0);
  const [note, setNote] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [err, setErr] = React.useState<string | null>(null);
  React.useEffect(() => { if (open) { setVisit(liked > 0); setErr(null); } }, [open, liked]);
  const go = async () => {
    setBusy(true); setErr(null);
    try {
      const r = await post(`${base}/submit`, { visit, note: note.trim() || undefined });
      if (!r.ok) throw new Error();
      onSent(visit);
    } catch { setErr("Couldn't send. Please check your connection and try again."); } finally { setBusy(false); }
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent size="sm" title="Send your choices" description={`${advisor ?? "Your advisor"} will see which homes you liked and why.`}>
        <div className="space-y-3">
          <label className="flex items-center justify-between gap-3 rounded-xl border border-border bg-surface-2/60 px-3 py-2.5">
            <span className="flex items-start gap-2.5"><CalendarCheck className="mt-0.5 size-4 shrink-0 text-primary" /><span><span className="block text-sm font-medium">Book a site visit</span><span className="block text-xs text-fg-muted">{liked ? `To see the ${liked === 1 ? "home" : `${liked} homes`} you liked` : "To see a few in person"}</span></span></span>
            <Switch checked={visit} onCheckedChange={setVisit} aria-label="Book a site visit" />
          </label>
          <Textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000} placeholder={visit ? "When suits you? e.g. Saturday morning" : "Anything to add? (optional)"} aria-label="Your note" />
          {err && <p role="alert" className="text-sm text-danger">{err}</p>}
        </div>
        <DialogFooter>
          <Button variant="secondary" onClick={() => onOpenChange(false)}>Not yet</Button>
          <Button onClick={go} loading={busy}><Send /> Send</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
