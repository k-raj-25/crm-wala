"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, Building2, Check, Copy, ExternalLink, Handshake, Home, Link2, Mail, Search, Send, Share2, Sparkles, X } from "lucide-react";
import { useRouter } from "next/navigation";
import * as React from "react";
import { ApiError, Badge, Button, Checkbox, Dialog, DialogContent, DialogFooter, EmptyState, Field, Input, Segmented, SkeletonRows, Switch, Textarea, cn, useToast, WhatsAppIcon } from "@crm/ui";
import { api } from "@/lib/api";
import { useAccess } from "@/lib/queries";

export type PickKind = "unit" | "project" | "broker";
type Candidate = { kind: PickKind; id: string; label: string; sub?: string; price?: string | null; status?: string; matched?: boolean; reasons?: string[]; area_sqft?: number | null; facing?: string | null };
type Candidates = { flats: Candidate[]; projects: Candidate[]; brokers: Candidate[]; max: number };
type Picked = Candidate & { note: string };
type Channel = "whatsapp" | "email" | "link";
type Out = { id: string; url: string; chat_url?: string | null; text?: string; status?: string };

const GROUPS: { k: "flats" | "projects" | "brokers"; label: string; icon: React.ReactNode }[] = [
  { k: "flats", label: "Flats", icon: <Home /> },
  { k: "projects", label: "Societies", icon: <Building2 /> },
  { k: "brokers", label: "Broker flats", icon: <Handshake /> },
];
const keyOf = (c: { kind: string; id: string }) => `${c.kind}:${c.id}`;

/** "Send shortlist" on a lead or client: pick flats (their matches come first), societies or outside brokers' flats, then send one link. */
export function SendShortlistDialog({ open, onOpenChange, leadId, contactId, name, email }: {
  open: boolean; onOpenChange: (o: boolean) => void; leadId?: string; contactId?: string; name: string; email?: string | null;
}) {
  const router = useRouter(); const toast = useToast(); const qc = useQueryClient(); const { can } = useAccess();
  const canEmail = can("emails.create");
  const first = name.trim().split(/\s+/)[0] || "there";
  const [step, setStep] = React.useState<"pick" | "send">("pick");
  const [group, setGroup] = React.useState<"flats" | "projects" | "brokers">("flats");
  const [q, setQ] = React.useState("");
  const [term, setTerm] = React.useState("");
  const [picked, setPicked] = React.useState<Picked[]>([]);
  const [channel, setChannel] = React.useState<Channel>("whatsapp");
  const [prices, setPrices] = React.useState(true);
  const [intro, setIntro] = React.useState("");
  const [message, setMessage] = React.useState("");
  const [to, setTo] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [err, setErr] = React.useState<string | null>(null);
  const [link, setLink] = React.useState<string | null>(null);

  React.useEffect(() => {
    if (!open) return;
    setStep("pick"); setGroup("flats"); setQ(""); setTerm(""); setPicked([]); setChannel("whatsapp"); setPrices(true); setErr(null); setLink(null);
    setIntro(""); setTo(email ?? "");
  }, [open, email]);
  React.useEffect(() => { const t = setTimeout(() => setTerm(q.trim()), 250); return () => clearTimeout(t); }, [q]);

  const rel = leadId ? { lead_id: leadId } : { contact_id: contactId };
  const cands = useQuery({ queryKey: ["shortlist-candidates", rel, term], enabled: open, staleTime: 30_000,
    queryFn: () => api.get<Candidates>("/api/v1/shortlists/candidates", { ...rel, q: term || undefined }) });
  const max = cands.data?.max ?? 12;
  const list = cands.data?.[group] ?? [];
  const isOn = (c: Candidate) => picked.some((p) => keyOf(p) === keyOf(c));
  const toggle = (c: Candidate) => setPicked((xs) => (xs.some((p) => keyOf(p) === keyOf(c)) ? xs.filter((p) => keyOf(p) !== keyOf(c)) : xs.length >= max ? xs : [...xs, { ...c, note: "" }]));
  const n = picked.length;
  const what = `${n} ${n === 1 ? "flat" : "flats"}`;

  React.useEffect(() => {
    if (step === "send") setMessage(`Hi ${first}, I've picked ${what} for you. Tap Like or Not for me on each one so I know what you think.`);
  }, [step]); // eslint-disable-line react-hooks/exhaustive-deps

  const fail = (e: unknown) => setErr(e instanceof ApiError ? (e.details ? String(Object.values(e.details)[0]) : e.message) : "Couldn't send. Please try again.");
  const send = async () => {
    setErr(null); setBusy(true);
    try {
      const body = { ...rel, channel, hide_prices: !prices, intro: intro.trim() || undefined,
        items: picked.map((p) => ({ kind: p.kind, id: p.id, note: p.note.trim() || undefined })),
        ...(channel === "whatsapp" ? { message } : channel === "email" ? { to: to.split(/[,;\s]+/).filter(Boolean), message: undefined } : {}) };
      const r = await api.post<Out>("/api/v1/shortlists", body);
      qc.invalidateQueries({ queryKey: ["shortlists"] }); qc.invalidateQueries({ queryKey: ["timeline"] });
      if (channel === "link") {
        setLink(r.url);
        try { await navigator.clipboard.writeText(r.url); toast.success("Link copied", "Paste it in any chat or email."); } catch { /* shown on screen */ }
        return;
      }
      if (channel === "whatsapp" && r.chat_url) { onOpenChange(false); router.push(r.chat_url); toast.success("WhatsApp chat is open with your message and the link"); return; }
      toast.success(r.status === "scheduled" ? "Email scheduled" : "Shortlist sent");
      onOpenChange(false);
    } catch (e) { fail(e); } finally { setBusy(false); }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent size="lg" title={step === "pick" ? `Shortlist for ${name}` : `Send ${what} to ${first}`}
        description={step === "pick" ? `Pick up to ${max}. They get one page where they tap Like, Maybe or Not for me on each.` : "No login needed. You'll see what they open and choose on their timeline."}>
        {step === "pick" ? (
          <div className="space-y-3" data-step="pick">
            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-fg-subtle" />
              <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search flat, tower, society or sector…" className="pl-9" aria-label="Search" />
            </div>
            <Segmented size="sm" value={group} onChange={setGroup} className="w-full [&>*]:flex-1"
              options={GROUPS.map((g) => ({ value: g.k, icon: g.icon, label: <>{g.label}{cands.data && cands.data[g.k].length > 0 && <span className="ml-1 text-fg-subtle">{cands.data[g.k].length}</span>}</> }))} />
            {group === "flats" && !term && (cands.data?.flats.length ?? 0) > 0 && <p className="flex items-center gap-1.5 text-xs text-fg-muted"><Sparkles className="size-3.5 text-primary" />Free flats that fit their size, budget and areas. Search to add others.</p>}
            <div className="max-h-[42vh] overflow-y-auto rounded-xl border border-border">
              {cands.isLoading ? <div className="p-3"><SkeletonRows rows={4} /></div> : !list.length ? (
                <EmptyState compact icon={GROUPS.find((g) => g.k === group)!.icon} title={term ? "Nothing found" : group === "flats" ? "No matching free flats yet" : group === "brokers" ? "No open broker flats" : "No societies"}
                  description={group === "flats" && !term ? "Search above to pick any free flat." : group === "brokers" ? "Flats from outside brokers come from Broker Requirements." : undefined} />
              ) : (
                <ul className="divide-y divide-border/70">
                  {list.map((c) => {
                    const on = isOn(c); const full = !on && n >= max;
                    return (
                      <li key={keyOf(c)}>
                        <label className={cn("flex cursor-pointer items-start gap-3 px-3 py-2.5 transition-colors hover:bg-surface-hover", on && "bg-primary-soft/40", full && "cursor-not-allowed opacity-50")}>
                          <Checkbox checked={on} disabled={full} onCheckedChange={() => toggle(c)} className="mt-0.5" aria-label={c.label} />
                          <span className="min-w-0 flex-1">
                            <span className="block truncate text-sm font-medium">{c.label}</span>
                            <span className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-fg-muted">
                              {c.sub && <span className="truncate">{c.sub}</span>}
                              {c.area_sqft ? <span>{`${Math.round(c.area_sqft).toLocaleString("en-IN")} sq ft`}</span> : null}
                              {c.facing && <span>{c.facing} facing</span>}
                              {c.status === "on_hold" && <Badge tone="warning">On hold</Badge>}
                              {c.reasons?.slice(0, 2).map((r) => <span key={r} className="text-success">{r}</span>)}
                            </span>
                          </span>
                          {c.price && <span className="shrink-0 text-sm font-semibold tabular-nums">{c.price}</span>}
                        </label>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
            {n > 0 && (
              <div className="space-y-1.5" data-picked>
                <p className="text-xs font-medium text-fg-muted">{`Picked ${n} of ${max}. Add a line for the client if you like.`}</p>
                <ul className="max-h-[24vh] space-y-1.5 overflow-y-auto pr-1">
                  {picked.map((p, i) => (
                    <li key={keyOf(p)} className="flex items-center gap-2 rounded-lg border border-border bg-surface-2/60 px-2.5 py-1.5">
                      <span className="shrink-0 text-xs font-semibold tabular-nums text-fg-subtle">{i + 1}</span>
                      <span className="w-40 shrink-0 truncate text-sm font-medium sm:w-56" title={p.label}>{p.label}</span>
                      <Input value={p.note} maxLength={300} onChange={(e) => setPicked((xs) => xs.map((x) => (keyOf(x) === keyOf(p) ? { ...x, note: e.target.value } : x)))}
                        placeholder="e.g. East facing, best view" className="h-8 min-w-0 flex-1 text-sm" aria-label={`Note for ${p.label}`} />
                      <Button variant="ghost" size="icon-sm" aria-label={`Remove ${p.label}`} onClick={() => toggle(p)}><X /></Button>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        ) : (
          <div className="space-y-4" data-step="send">
            <Segmented value={channel} onChange={(v) => { setChannel(v); setErr(null); setLink(null); }} className="w-full [&>*]:flex-1"
              options={[{ value: "whatsapp", label: "WhatsApp", icon: <WhatsAppIcon /> }, ...(canEmail ? [{ value: "email" as Channel, label: "Email", icon: <Mail /> }] : []), { value: "link", label: "Copy link", icon: <Link2 /> }]} />
            {channel === "email" && <Field label="Email"><Input type="email" value={to} onChange={(e) => setTo(e.target.value)} placeholder="name@example.com" /></Field>}
            {channel === "whatsapp" && (
              <Field label="Message" hint="Sent from their WhatsApp chat in the CRM. The link is added at the end.">
                <Textarea rows={3} value={message} onChange={(e) => setMessage(e.target.value)} maxLength={5000} />
              </Field>
            )}
            <Field label="A line at the top of their page" hint="Optional">
              <Textarea rows={2} value={intro} onChange={(e) => setIntro(e.target.value)} maxLength={2000} placeholder={`e.g. ${first}, these fit your budget and are close to your office.`} />
            </Field>
            <label className="flex items-center justify-between gap-3 rounded-xl border border-border bg-surface-2/60 px-3 py-2.5">
              <span><span className="block text-sm font-medium">Show prices</span><span className="block text-xs text-fg-muted">Today's price of each flat. Sold or held flats show as no longer available.</span></span>
              <Switch checked={prices} onCheckedChange={setPrices} aria-label="Show prices" />
            </label>
            {link && (
              <div className="flex gap-2">
                <Input readOnly value={link} onFocus={(e) => e.currentTarget.select()} aria-label="Link to the shortlist" className="font-mono text-xs" />
                <Button asChild variant="secondary" size="icon" aria-label="Open the page"><a href={link} target="_blank" rel="noopener noreferrer"><ExternalLink /></a></Button>
              </div>
            )}
            <p className="text-xs text-fg-subtle">The link works for 30 days. You can turn it off any time from their page.</p>
          </div>
        )}
        {err && <p role="alert" className="mt-3 text-sm text-danger">{err}</p>}
        <DialogFooter className="sm:items-center">
          {step === "pick" ? (
            <>
              <Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button>
              <Button onClick={() => { setErr(null); setStep("send"); }} disabled={!n}>Next <ArrowRight /></Button>
            </>
          ) : link ? (
            <>
              {typeof navigator !== "undefined" && !!navigator.share && <Button variant="secondary" className="sm:mr-auto" onClick={() => navigator.share({ title: `Flats for ${first}`, url: link }).catch(() => {})}><Share2 /> Share…</Button>}
              <Button variant="secondary" onClick={() => { navigator.clipboard?.writeText(link); toast.success("Link copied"); }}><Copy /> Copy again</Button>
              <Button onClick={() => onOpenChange(false)}><Check /> Done</Button>
            </>
          ) : (
            <>
              <Button variant="secondary" className="sm:mr-auto" onClick={() => setStep("pick")}><ArrowLeft /> Back</Button>
              <Button onClick={send} loading={busy} disabled={channel === "email" && !to.trim()}>
                {channel === "whatsapp" ? <><WhatsAppIcon mono /> Open WhatsApp</> : channel === "email" ? <><Send /> Send email</> : <><Copy /> Copy link</>}
              </Button>
            </>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
