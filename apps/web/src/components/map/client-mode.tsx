"use client";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, Building2, Check, Heart, LogOut, MapPin, Maximize2, Star } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import * as React from "react";
import { ApiError, Button, ConfirmDialog, ErrorState, Field, Input, Skeleton, Textarea, cn, formatMoneyCompact, setCurrency, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { driveMin, fmtKm, fmtMin, km, pointOf, roadKm, shortestOrder } from "@/lib/map";
import type { MapData, MapProject } from "@/lib/map";
import { useMe } from "@/lib/queries";
import type { SocietyComparison } from "@/components/compare/society-compare";
import { ASPECTS, FEEL } from "./signed-visits";
import type { Aspect, Signoff } from "./signed-visits";
import { SignaturePad } from "./signature-pad";
import { SiteMap } from "./site-map";

const REQUESTS = ["Floor plans", "Price & payment plan", "Home loan help", "Visit again with family", "See a sample flat", "Call me tomorrow"];
const STEPS = ["See them side by side", "Rate what you saw", "Sign your visit"] as const;
type Ratings = Record<string, Partial<Record<Aspect, number>>>;

/** Client mode: the page handed to the client at the end of a site visit. No CRM menus, phone numbers or alerts. */
export function ClientMode() {
  const sp = useSearchParams();
  const router = useRouter();
  const me = useMe();
  const ids = React.useMemo(() => (sp.get("p") ?? "").split(",").filter((x) => /^[0-9a-f-]{36}$/i.test(x)).slice(0, 6), [sp]);
  const leadId = sp.get("lead");

  const map = useQuery({ queryKey: ["site-map"], queryFn: () => api.get<MapData>("/api/v1/site-visits/map"), enabled: !!me.data?.workspace });
  const cmp = useQuery({ queryKey: ["society-comparison-client", ids], enabled: ids.length > 0 && !!me.data?.workspace, retry: false,
    queryFn: () => api.post<SocietyComparison>("/api/v1/comparisons/societies/preview", { societies: ids.map((id) => ({ project_id: id })) }) });
  const lead = useQuery({ queryKey: ["lead", leadId, "client-mode"], enabled: !!leadId && !!me.data?.workspace, retry: false,
    queryFn: () => api.get<{ id: string; first_name: string; last_name: string | null }>(`/api/v1/leads/${leadId}`) });

  const [step, setStep] = React.useState(0);
  const [ratings, setRatings] = React.useState<Ratings>({});
  const [fav, setFav] = React.useState<string | null>(null);
  const [feel, setFeel] = React.useState<number | null>(null);
  const [name, setName] = React.useState("");
  const [phone, setPhone] = React.useState("");
  const [asks, setAsks] = React.useState<string[]>([]);
  const [note, setNote] = React.useState("");
  const [sig, setSig] = React.useState<string | null>(null);
  const [saving, setSaving] = React.useState(false);
  const [done, setDone] = React.useState<Signoff | null>(null);
  const [exit, setExit] = React.useState(false);
  const toast = useToast();
  const top = React.useRef<HTMLDivElement>(null);

  React.useEffect(() => { if (lead.data && !name) setName([lead.data.first_name, lead.data.last_name].filter(Boolean).join(" ")); }, [lead.data]); // eslint-disable-line react-hooks/exhaustive-deps
  React.useEffect(() => { top.current?.scrollIntoView({ behavior: "smooth", block: "start" }); }, [step, done]);
  React.useEffect(() => {
    const code = (me.error as { code?: string } | null)?.code;
    if (code && ["unauthenticated", "session_revoked", "token_expired", "invalid_token"].includes(code)) window.location.href = `/login?next=${encodeURIComponent(location.pathname + location.search)}`;
  }, [me.error]);
  if (me.data?.workspace) setCurrency(me.data.workspace.currency);

  const ws = me.data?.workspace;
  const office = map.data?.office ? { lat: map.data.office.latitude, lng: map.data.office.longitude, name: map.data.office.name } : null;
  const byId = new Map((map.data?.projects ?? []).map((p) => [p.id, p]));
  const picked = ids.map((id) => byId.get(id)).filter((p): p is MapProject => !!p);
  const ordered = shortestOrder(office, picked.filter((p) => pointOf(p)).map((p) => ({ item: p, at: pointOf(p)! })));
  // shown in the order they were visited (unpinned ones last)
  const societies = [...ordered.map((o) => o.item), ...picked.filter((p) => !pointOf(p))];

  const rated = (id: string) => ASPECTS.every((a) => ratings[id]?.[a.key]);
  const canNext = step === 0 ? true : step === 1 ? societies.every((p) => rated(p.id)) && (!!fav || societies.length === 1) : !!sig && !!name.trim() && (!!leadId || phone.replace(/\D/g, "").length >= 10);

  const submit = async () => {
    setSaving(true);
    try {
      const r = await api.post<Signoff>("/api/v1/site-visits/signoffs", {
        lead_id: leadId || null, client_name: name.trim(), client_phone: phone.trim() || null,
        societies: societies.map((p) => ({ project_id: p.id, ratings: ratings[p.id] ?? {} })), preferred_project_id: fav ?? (societies.length === 1 ? societies[0].id : null),
        satisfaction: feel, requests: asks, notes: note.trim() || null, signature: sig,
      });
      setDone(r);
    } catch (e) { toast.error(e instanceof ApiError ? e.message : "Couldn't save. Check the internet and try again."); } finally { setSaving(false); }
  };

  const loading = me.isLoading || map.isLoading || (ids.length > 0 && cmp.isLoading);
  return (
    <div className="min-h-dvh bg-bg text-fg">
      <header className="sticky top-0 z-20 border-b border-border bg-surface-solid/95 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center gap-3 px-4 py-3 sm:px-6">
          {ws?.logo_url ? <img src={ws.logo_url} alt="" className="size-9 rounded-lg object-contain" /> : <span className="grid size-9 place-items-center rounded-lg bg-primary text-sm font-bold text-primary-fg">{(ws?.name ?? "·").slice(0, 1)}</span>}
          <div className="min-w-0 flex-1">
            <p className="truncate font-semibold tracking-tight">{ws?.name ?? " "}</p>
            <p className="truncate text-xs text-fg-muted">Your site visit{me.data?.user ? ` with ${me.data.user.name}` : ""}</p>
          </div>
          <Button variant="ghost" size="icon" aria-label="Full screen" className="hidden sm:inline-flex" onClick={() => document.documentElement.requestFullscreen?.().catch(() => undefined)}><Maximize2 /></Button>
          <Button variant="secondary" size="sm" onClick={() => setExit(true)}><LogOut /> <span className="hidden sm:inline">Hand back</span></Button>
        </div>
        {!done && (
          <ol className="mx-auto flex max-w-6xl gap-2 px-4 pb-3 sm:px-6" aria-label="Steps">
            {STEPS.map((s, i) => (
              <li key={s} className="flex-1">
                <div className={cn("h-1 rounded-full transition-colors", i <= step ? "bg-primary" : "bg-border")} />
                <p className={cn("mt-1.5 hidden text-xs sm:block", i === step ? "font-medium text-fg" : "text-fg-subtle")}>{i + 1}. {s}</p>
              </li>
            ))}
          </ol>
        )}
      </header>

      <main ref={top} className="mx-auto max-w-6xl scroll-mt-32 px-4 pb-32 pt-6 sm:px-6 sm:pt-8">
        {loading ? <div className="space-y-4"><Skeleton className="h-10 w-72" /><Skeleton className="h-64" /><Skeleton className="h-48" /></div>
          : me.isError || map.isError ? <ErrorState kind="unavailable" onRetry={() => window.location.reload()} />
          : !societies.length ? <ErrorState title="No societies picked" description="Go back to the Map, add the societies you showed, then start client mode again." action={<Button onClick={() => router.push("/app/map")}><MapPin /> Back to the Map</Button>} />
          : done ? <Thanks r={done} onBack={() => router.push(done.lead_id ? `/app/leads/${done.lead_id}` : "/app/map?tab=signed")} />
          : step === 0 ? <CompareStep societies={societies} cmp={cmp.data} office={office} ordered={ordered} />
          : step === 1 ? <RateStep societies={societies} ratings={ratings} setRatings={setRatings} fav={fav} setFav={setFav} />
          : (
            <SignStep {...{ feel, setFeel, name, setName, phone, setPhone, asks, setAsks, note, setNote, setSig }} hasLead={!!leadId} advisor={me.data?.user?.name ?? ""} />
          )}
      </main>

      {!loading && !done && societies.length > 0 && (
        <footer className="fixed inset-x-0 bottom-0 z-20 border-t border-border bg-surface-solid/95 pb-[env(safe-area-inset-bottom)] backdrop-blur">
          <div className="mx-auto flex max-w-6xl items-center justify-between gap-3 px-4 py-3 sm:px-6">
            {step > 0 ? <Button variant="secondary" size="lg" onClick={() => setStep(step - 1)}><ArrowLeft /> Back</Button> : <span />}
            <p className="hidden text-sm text-fg-muted md:block">{step === 1 && !canNext ? "Rate every society, then pick the one you liked most" : step === 2 && !canNext ? (!sig ? "Sign in the box to finish" : "Add your name" + (leadId ? "" : " and phone")) : ""}</p>
            {step < 2 ? <Button size="lg" onClick={() => setStep(step + 1)} disabled={!canNext}>{step === 0 ? "Rate them" : "Next"} <ArrowRight /></Button>
              : <Button size="lg" onClick={submit} disabled={!canNext} loading={saving}><Check /> Sign and finish</Button>}
          </div>
        </footer>
      )}

      <ConfirmDialog open={exit} onOpenChange={setExit} title="Hand back to your advisor?" description={done ? "The signed sheet is saved." : "What has been filled in so far will not be saved."}
        confirmLabel="Leave client mode" tone={done ? "primary" : "danger"} onConfirm={() => router.push("/app/map")} />
    </div>
  );
}

function CompareStep({ societies, cmp, office, ordered }: { societies: MapProject[]; cmp?: SocietyComparison; office: { lat: number; lng: number; name: string } | null; ordered: { item: MapProject }[] }) {
  const n = societies.length;
  const idx = societies.map((p) => cmp?.societies.findIndex((x) => x.id === p.id) ?? -1);
  const rows = (cmp?.rows ?? []).filter((r) => r.group !== "overview" || !["rera", "total", "kind"].includes(r.key));
  const stop = new Map(ordered.map((o, i) => [o.item.id, i + 1]));
  const route = [...(office ? [office] : []), ...ordered.map((o) => pointOf(o.item)!)];
  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">The {n === 1 ? "society" : `${n} societies`} you saw today</h1>
        <p className="mt-1 text-fg-muted">Prices, space and what each one offers, side by side.</p>
      </div>
      <div className={cn("grid gap-4", n === 2 ? "sm:grid-cols-2" : n >= 3 ? "sm:grid-cols-2 lg:grid-cols-3" : "")}>
        {societies.map((p) => {
          const d = office && pointOf(p) ? roadKm(office, pointOf(p)!) : null;
          return (
            <article key={p.id} className="overflow-hidden rounded-2xl border border-border bg-surface">
              <div className="relative aspect-[16/10] bg-bg-subtle">
                {p.cover_url ? <img src={p.cover_url} alt="" className="size-full object-cover" /> : <span className="grid size-full place-items-center text-fg-subtle"><Building2 className="size-8" /></span>}
                {stop.get(p.id) && <span className="absolute left-3 top-3 grid size-8 place-items-center rounded-full bg-primary text-sm font-bold text-primary-fg shadow">{stop.get(p.id)}</span>}
              </div>
              <div className="p-4">
                <h2 className="text-lg font-semibold tracking-tight">{p.name}</h2>
                <p className="text-sm text-fg-muted">{[p.developer && `by ${p.developer}`, p.where].filter(Boolean).join(" · ")}</p>
                <div className="mt-3 flex flex-wrap items-baseline gap-x-4 gap-y-1">
                  {p.starting_price != null && <p><span className="text-xs text-fg-subtle">from </span><span className="text-xl font-semibold tabular-nums">{formatMoneyCompact(p.starting_price)}</span></p>}
                  {d != null && <p className="text-sm text-fg-muted">{fmtKm(d)} · {fmtMin(driveMin(d))} from our office</p>}
                </div>
                {p.sizes.length > 0 && <p className="mt-2 text-sm">{p.sizes.join(" · ")}</p>}
              </div>
            </article>
          );
        })}
      </div>

      {n > 1 && cmp && (
        <section className="overflow-hidden rounded-2xl border border-border bg-surface">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[560px] border-separate border-spacing-0 text-[0.9375rem]">
              <thead>
                <tr>
                  <th className="sticky left-0 z-10 w-40 border-b border-border bg-surface-solid px-4 py-3 text-left text-sm font-medium text-fg-muted" scope="col">Compare</th>
                  {societies.map((p) => <th key={p.id} scope="col" className="border-b border-l border-border px-4 py-3 text-left font-semibold">{p.name}</th>)}
                </tr>
              </thead>
              <tbody>
                {office && (
                  <tr>
                    <th scope="row" className="sticky left-0 border-t border-border bg-surface-solid px-4 py-3 text-left text-sm font-normal text-fg-muted">From our office</th>
                    {societies.map((p) => <td key={p.id} className="border-l border-t border-border px-4 py-3 tabular-nums">{pointOf(p) ? `about ${fmtKm(roadKm(office, pointOf(p)!))}` : "—"}</td>)}
                  </tr>
                )}
                {rows.map((r) => (
                  <tr key={r.key}>
                    <th scope="row" className="sticky left-0 border-t border-border bg-surface-solid px-4 py-3 text-left text-sm font-normal text-fg-muted">{r.label}</th>
                    {idx.map((i, c) => {
                      const v = i < 0 ? "—" : r.values[i];
                      const best = i >= 0 && r.best.includes(i) && n > 1;
                      return (
                        <td key={c} className={cn("border-l border-t border-border px-4 py-3 align-top", best && "font-semibold text-success")}>
                          {r.group === "amenities" && r.key !== "amenity_count" ? (v === "Yes" ? <Check className="size-5 text-success" aria-label="Yes" /> : <span className="text-fg-subtle" aria-label="No">—</span>) : v}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {ordered.length > 0 && (
        <section>
          <h2 className="mb-3 text-lg font-semibold tracking-tight">Where they are</h2>
          <SiteMap className="h-[340px] rounded-2xl border border-border sm:h-[420px]" office={office}
            pins={ordered.map((o, i) => ({ id: o.item.id, name: o.item.name, at: pointOf(o.item)!, stop: i + 1 }))} route={route} fitKey={ordered.map((o) => o.item.id).join()} />
        </section>
      )}
    </div>
  );
}

function StarInput({ value, onChange, label }: { value?: number; onChange: (n: number) => void; label: string }) {
  return (
    <div className="flex gap-1" role="radiogroup" aria-label={label}>
      {[1, 2, 3, 4, 5].map((i) => (
        <button key={i} type="button" role="radio" aria-checked={value === i} aria-label={`${i} of 5`} onClick={() => onChange(i)}
          className="grid size-11 place-items-center rounded-lg transition-colors hover:bg-warning-soft focus-visible:outline-2 focus-visible:outline-primary">
          <Star className={cn("size-7 transition-transform", value && i <= value ? "scale-105 fill-warning text-warning" : "text-border-strong")} />
        </button>
      ))}
    </div>
  );
}

function RateStep({ societies, ratings, setRatings, fav, setFav }: { societies: MapProject[]; ratings: Ratings; setRatings: React.Dispatch<React.SetStateAction<Ratings>>; fav: string | null; setFav: (id: string) => void }) {
  const set = (id: string, k: Aspect, n: number) => setRatings((r) => ({ ...r, [id]: { ...r[id], [k]: n } }));
  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">How did each one feel?</h1>
        <p className="mt-1 text-fg-muted">Tap the stars. There are no wrong answers: this helps us find the right home for you.</p>
      </div>
      <div className={cn("grid gap-4", societies.length > 1 && "lg:grid-cols-2")}>
        {societies.map((p) => (
          <section key={p.id} className="rounded-2xl border border-border bg-surface p-4 sm:p-5">
            <h2 className="text-lg font-semibold tracking-tight">{p.name}</h2>
            <p className="text-sm text-fg-muted">{p.where}</p>
            <div className="mt-4 space-y-3">
              {ASPECTS.map((a) => (
                <div key={a.key} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
                  <div className="min-w-0"><p className="font-medium">{a.label}</p><p className="text-xs text-fg-subtle">{a.hint}</p></div>
                  <StarInput label={`${a.label} for ${p.name}`} value={ratings[p.id]?.[a.key]} onChange={(n) => set(p.id, a.key, n)} />
                </div>
              ))}
            </div>
          </section>
        ))}
      </div>
      {societies.length > 1 && (
        <section>
          <h2 className="text-xl font-semibold tracking-tight">Which one did you like most?</h2>
          <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-3" role="radiogroup" aria-label="Favourite society">
            {societies.map((p) => {
              const on = fav === p.id;
              const r = ratings[p.id] ?? {}; const vals = Object.values(r).filter(Boolean) as number[];
              return (
                <button key={p.id} type="button" role="radio" aria-checked={on} onClick={() => setFav(p.id)}
                  className={cn("flex items-center gap-3 rounded-2xl border-2 p-4 text-left transition-colors", on ? "border-primary bg-primary-soft/60" : "border-border bg-surface hover:border-border-strong")}>
                  <Heart className={cn("size-7 shrink-0", on ? "fill-danger text-danger" : "text-fg-subtle")} />
                  <span className="min-w-0 flex-1"><span className="block truncate font-semibold">{p.name}</span>
                    <span className="block text-sm text-fg-muted">{vals.length ? `Your stars: ${(vals.reduce((a, b) => a + b, 0) / vals.length).toFixed(1)} of 5` : "Not rated yet"}</span></span>
                </button>
              );
            })}
          </div>
        </section>
      )}
    </div>
  );
}

function SignStep({ feel, setFeel, name, setName, phone, setPhone, asks, setAsks, note, setNote, setSig, hasLead, advisor }: {
  feel: number | null; setFeel: (n: number) => void; name: string; setName: (s: string) => void; phone: string; setPhone: (s: string) => void; asks: string[]; setAsks: (a: string[]) => void;
  note: string; setNote: (s: string) => void; setSig: (s: string | null) => void; hasLead: boolean; advisor: string;
}) {
  return (
    <div className="mx-auto max-w-2xl space-y-8">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">How was your visit today?</h1>
        <div className="mt-4 grid grid-cols-5 gap-2" role="radiogroup" aria-label="How was your visit">
          {FEEL.map((f, i) => (
            <button key={f} type="button" role="radio" aria-checked={feel === i + 1} onClick={() => setFeel(i + 1)}
              className={cn("flex flex-col items-center gap-1 rounded-xl border-2 px-1 py-3 text-center transition-colors", feel === i + 1 ? "border-primary bg-primary-soft/60" : "border-border bg-surface hover:border-border-strong")}>
              <span className="text-xl font-semibold tabular-nums">{i + 1}</span><span className="text-[0.6875rem] leading-tight text-fg-muted sm:text-xs">{f}</span>
            </button>
          ))}
        </div>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Your name" required><Input value={name} onChange={(e) => setName(e.target.value)} maxLength={120} autoComplete="name" className="h-11 text-base" /></Field>
        <Field label="Your phone / WhatsApp" required={!hasLead} hint={hasLead ? "Optional. We already have your number." : undefined}>
          <Input type="tel" inputMode="tel" value={phone} onChange={(e) => setPhone(e.target.value.replace(/[^\d\s+-]/g, ""))} maxLength={20} placeholder="98765 43210" autoComplete="tel" className="h-11 text-base" />
        </Field>
      </div>
      <div>
        <p className="mb-2 text-sm font-medium">What would you like next?</p>
        <div className="flex flex-wrap gap-2">
          {REQUESTS.map((r) => {
            const on = asks.includes(r);
            return <button key={r} type="button" aria-pressed={on} onClick={() => setAsks(on ? asks.filter((x) => x !== r) : [...asks, r])}
              className={cn("inline-flex h-10 items-center gap-1.5 rounded-full border px-4 text-sm font-medium transition-colors", on ? "border-primary bg-primary-soft text-primary" : "border-border bg-surface text-fg-muted hover:text-fg")}>{on && <Check className="size-4" />}{r}</button>;
          })}
        </div>
      </div>
      <Field label="Any questions or doubts?"><Textarea value={note} onChange={(e) => setNote(e.target.value)} rows={3} maxLength={2000} className="text-base" /></Field>
      <div>
        <p className="mb-2 text-sm font-medium">Your signature</p>
        <SignaturePad onChange={setSig} className="h-48 sm:h-56" label="Sign here with your finger" />
        <p className="mt-2 text-xs text-fg-subtle">By signing you confirm you visited these societies{advisor ? ` with ${advisor}` : ""} today.</p>
      </div>
    </div>
  );
}

function Thanks({ r, onBack }: { r: Signoff; onBack: () => void }) {
  const first = r.client_name.split(" ")[0];
  return (
    <div className="mx-auto max-w-xl py-10 text-center">
      <span className="mx-auto grid size-16 place-items-center rounded-full bg-success-soft text-success"><Check className="size-8" /></span>
      <h1 className="mt-5 text-3xl font-semibold tracking-tight">Thank you, {first}</h1>
      <p className="mt-2 text-fg-muted">Your visit is signed and saved. {r.preferred_name ? <>We'll follow up on <b className="text-fg">{r.preferred_name}</b>.{r.requests.length ? ` You asked for: ${r.requests.join(", ").toLowerCase()}.` : ""}</> : "We'll be in touch soon."}</p>
      {r.signature && <img src={r.signature} alt="" className="mx-auto mt-6 max-h-24 rounded-lg bg-white p-2" />}
      <Button variant="secondary" size="lg" className="mt-8" onClick={onBack}>Hand back to {r.advisor ?? "your advisor"}</Button>
    </div>
  );
}
