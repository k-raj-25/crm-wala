"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRightLeft, Check, Clipboard, Mic, MicOff, PhoneCall, PhoneIncoming, PhoneOff, PhoneOutgoing, X } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { Avatar, Button, Dialog, DialogContent, DialogFooter, Field, Input, NativeSelect, Skeleton, Switch, cn, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { BrowserPhoneBoot, dialInBrowser, phone, useBrowserPhone } from "./browser-phone";
import { useAccess, useMembers } from "@/lib/queries";

type Status = { enabled: boolean; provider: string | null; practice?: boolean; my_phone_set: boolean; can_transfer_inbound: boolean; can_transfer_outbound: boolean; mode: "phone" | "browser" | null };
export type LiveCall = { id: string; direction: "inbound" | "outbound"; status: "ringing" | "in_progress"; started_at: string; answered_at: string | null; phone: string | null; record: { type: "lead" | "contact"; id: string; name: string } | null; can_transfer: boolean; pending_transfer: { to: string; name: string } | null; transferred_from: string | null; practice?: boolean; via?: "company_number" | "browser"; live_transfer?: boolean };
type Target = { user_id: string; name: string; role: string; avatar_url: string | null; has_phone: boolean };
type ProviderField = { key: string; label: string; hint?: string; info?: string; secret?: boolean; optional?: boolean; options?: { value: string; label: string }[]; value?: string | null };
type Routing = { inbound: "lead_owner" | "fallback"; fallback_user_id: string | null; ring_fallback_too: boolean; create_leads: boolean; record: boolean; ring_seconds: number; client_first: boolean; greeting: boolean; mode: "phone" | "browser" };
export type CallingSettings = { provider: string; account_label: string; hooks: { key: string; label: string; url: string }[]; routing: Routing; has_flow: boolean; modes: ("phone" | "browser")[]; live_transfer: boolean; has_client_first: boolean; can_record?: boolean; auto_setup?: boolean | null; fields: ProviderField[] };
/** Integrations that are calling providers. One is connected at a time; connecting another switches calling over. */
export const CALLING_PROVIDERS = ["exotel", "twilio", "edesy"];

export const useCalling = () => useQuery({ queryKey: ["calling-status"], staleTime: 60_000, retry: false, enabled: useAccess().has("calling"), queryFn: () => api.get<Status>("/api/v1/calling/status") });

/** True when this member should call through the company number instead of dialling the client's phone directly. */
export function useCanCall() {
  const { can } = useAccess(); const s = useCalling();
  return !!s.data?.enabled && can("calls.place");
}

/** "Call" through the company number: rings the member's own phone, then the client. Neither sees the other's number. */
export function CallButton({ entity, id, name, size = "md", variant = "secondary", iconOnly, className, label }: { entity: "lead" | "contact"; id: string; name: string; size?: "xs" | "sm" | "md" | "lg"; variant?: "secondary" | "primary" | "ghost" | "go"; iconOnly?: boolean; className?: string; /** replaces the word "Call" */ label?: React.ReactNode }) {
  const qc = useQueryClient(); const toast = useToast(); const ok = useCanCall(); const st = useCalling().data; const practice = !!st?.practice;
  const ph = useBrowserPhone();
  const [busy, setBusy] = React.useState(false);
  if (!ok) return null;
  const call = async () => {
    // The server checks the caller's phone itself; a cached "no phone" status would block someone who just added one.
    if (st?.mode === "browser" && ph.call) { toast.toast({ tone: "warning", title: "You're already on a call", description: "Hang up first, then call again." }); return; }
    setBusy(true);
    try {
      const live = await api.post<LiveCall>("/api/v1/calling/call", { [`${entity}_id`]: id });
      if (live.via === "browser") {
        try { await dialInBrowser(live.id); }
        catch (e) {
          await api.post(`/api/v1/calling/calls/${live.id}/end`).catch(() => undefined);
          toast.error("Couldn't start the call here", `${(e as Error).message} Allow the microphone for this site and check your internet, then try again.`);
          return;
        }
        toast.toast({ tone: "info", title: "Calling from the CRM", description: "Talk with your headset or the computer's microphone. The client sees the company number." });
        qc.invalidateQueries({ queryKey: ["live-calls"] });
        return;
      }
      toast.toast(practice ? { tone: "info", title: "Practice call started", description: "In the training workspace no phone rings. It ends by itself in a few seconds." }
        : { tone: "info", title: "Ringing your phone", description: "Pick up and we'll connect the client. They see the company number, not yours." });
      qc.invalidateQueries({ queryKey: ["live-calls"] });
    } catch (e) {
      if ((e as { code?: string }).code === "calling_no_phone") toast.toast({ tone: "warning", title: "Add your mobile number first", description: "Settings → Profile → Phone. The CRM rings you on it, then connects the client." });
      else toast.error("Couldn't start the call", (e as Error).message);
    } finally { setBusy(false); qc.invalidateQueries({ queryKey: ["calling-status"] }); }
  };
  const btnSize = iconOnly ? (size === "xs" ? "icon-xs" : size === "sm" ? "icon-sm" : "icon") : size;
  return <Button size={btnSize} variant={variant} loading={busy} onClick={call} className={className} aria-label={`Call ${name} from the company number`} title="Call from the company number"><PhoneCall />{!iconOnly && (label ?? <span className={size === "md" ? "hidden sm:inline" : undefined}>Call</span>)}</Button>;
}

function useTicker(on: boolean) {
  const [, set] = React.useState(0);
  React.useEffect(() => { if (!on) return; const t = setInterval(() => set((n) => n + 1), 1000); return () => clearInterval(t); }, [on]);
}
const clock = (from: string) => { const s = Math.max(0, Math.floor((Date.now() - new Date(from).getTime()) / 1000)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };

/** Floating card for the member's live call (bottom right), with the hand-over picker. Polls while calling is set up. */
export function LiveCalls() {
  const ok = useCanCall(); const qc = useQueryClient(); const browser = useCalling().data?.mode === "browser"; const ph = useBrowserPhone();
  const incomingId = ph.call?.kind === "in" ? ph.call.id : null;
  React.useEffect(() => { if (incomingId) qc.invalidateQueries({ queryKey: ["live-calls"] }); }, [incomingId, qc]);
  const q = useQuery({ queryKey: ["live-calls"], enabled: ok, refetchInterval: (x) => (x.state.status === "error" ? 30_000 : (x.state.data?.length ? 3_000 : 8_000)), queryFn: () => api.get<LiveCall[]>("/api/v1/calling/active") });
  // a call that starts or ends is written to the lead's history by the server, so read that again
  const ids = q.data?.map((c) => c.id).join(); const was = React.useRef(ids);
  React.useEffect(() => { if (was.current !== undefined && was.current !== ids) for (const k of ["timeline", "calls"]) qc.invalidateQueries({ queryKey: [k] }); was.current = ids; }, [ids, qc]);
  const [hidden, setHidden] = React.useState<string[]>([]);
  const calls = (q.data ?? []).filter((c) => !hidden.includes(c.id));
  useTicker(calls.length > 0);
  const strayIncoming = ph.call?.kind === "in" && ph.call.state === "incoming" && !calls.some((c) => c.id === ph.call?.id);
  const boot = <BrowserPhoneBoot on={ok && browser} />;
  if (!ok || (!calls.length && !strayIncoming)) return boot;
  return (
    <div className="pointer-events-none fixed inset-x-3 bottom-[calc(208px+env(safe-area-inset-bottom))] z-40 flex flex-col items-end gap-2 sm:inset-x-auto sm:right-6 md:bottom-[88px]" aria-live="polite">
      {boot}
      {strayIncoming && <IncomingCard name={ph.call?.name ?? null} />}
      {calls.map((c) => <LiveCallCard key={c.id} c={c} onHide={() => setHidden((h) => [...h, c.id])} />)}
    </div>
  );
}

/** Answer / decline a call ringing in this CRM tab (browser calling), plus mute and hang up once it's going. */
function BrowserControls({ c }: { c: LiveCall }) {
  const ph = useBrowserPhone();
  const mine = !!ph.call && ph.call.id === c.id;
  if (!mine) return c.direction === "inbound" && c.status === "ringing" ? <p className="mt-2 text-xs text-fg-subtle">Ringing in your CRM tab and on your mobile, if it's on your profile.</p> : null;
  if (ph.call!.state === "incoming") return (
    <div className="mt-3 flex gap-2"><Button size="sm" className="flex-1" onClick={phone.answer}><PhoneCall /> Answer</Button><Button size="sm" variant="danger-soft" className="flex-1" onClick={phone.decline}><PhoneOff /> Decline</Button></div>
  );
  return (
    <div className="mt-3 flex gap-2">
      <Button size="sm" variant="secondary" onClick={() => phone.mute(!ph.call!.muted)} aria-pressed={ph.call!.muted}>{ph.call!.muted ? <><MicOff /> Unmute</> : <><Mic /> Mute</>}</Button>
      <Button size="sm" variant="danger-soft" onClick={phone.hangUp}><PhoneOff /> Hang up</Button>
    </div>
  );
}

function IncomingCard({ name }: { name: string | null }) {
  return (
    <div className="glass-pop pointer-events-auto w-full max-w-sm rounded-2xl border border-border p-4 shadow-lg sm:w-80" role="status">
      <div className="flex items-center gap-3">
        <span className="relative grid size-10 shrink-0 place-items-center rounded-full bg-primary-soft text-primary"><span className="absolute inset-0 animate-ping rounded-full bg-primary/20" /><PhoneIncoming className="size-5" /></span>
        <div className="min-w-0 flex-1"><p className="truncate font-semibold">{name ?? "Incoming call"}</p><p className="text-[0.8125rem] text-fg-muted">Incoming call · answer here</p></div>
      </div>
      <div className="mt-3 flex gap-2"><Button size="sm" className="flex-1" onClick={phone.answer}><PhoneCall /> Answer</Button><Button size="sm" variant="danger-soft" className="flex-1" onClick={phone.decline}><PhoneOff /> Decline</Button></div>
    </div>
  );
}

function LiveCallCard({ c, onHide }: { c: LiveCall; onHide: () => void }) {
  const qc = useQueryClient(); const toast = useToast();
  const [pick, setPick] = React.useState(false); const [busy, setBusy] = React.useState(false);
  const refresh = () => qc.invalidateQueries({ queryKey: ["live-calls"] });
  const cancel = async () => { setBusy(true); try { await api.delete(`/api/v1/calling/calls/${c.id}/transfer`); refresh(); } catch (e) { toast.error("Couldn't cancel", (e as Error).message); } finally { setBusy(false); } };
  const ringing = c.status === "ringing"; const browser = c.via === "browser";
  const Icon = c.direction === "inbound" ? PhoneIncoming : PhoneOutgoing;
  const what = c.practice ? (ringing ? "Practice call · ringing…" : `Practice call · ${clock(c.answered_at ?? c.started_at)}`)
    : ringing ? (c.direction === "inbound" ? (browser ? "Incoming call · answer here" : "Incoming call · pick up your phone") : (browser ? "Ringing the client…" : "Ringing your phone…"))
    : `On call · ${clock(c.answered_at ?? c.started_at)}`;
  return (
    <div className="glass-pop pointer-events-auto w-full max-w-sm rounded-2xl border border-border p-4 shadow-lg sm:w-80" role="status">
      <div className="flex items-start gap-3">
        <span className={cn("relative grid size-10 shrink-0 place-items-center rounded-full", ringing ? "bg-primary-soft text-primary" : "bg-success-soft text-success")}>
          {ringing && <span className="absolute inset-0 animate-ping rounded-full bg-primary/20" />}<Icon className="size-5" />
        </span>
        <div className="min-w-0 flex-1">
          {c.record ? <Link href={`/app/${c.record.type === "contact" ? "contacts" : "leads"}/${c.record.id}`} className="block truncate font-semibold hover:text-primary">{c.record.name}</Link> : <p className="truncate font-semibold">{c.phone ?? "Unknown caller"}</p>}
          <p className="tabular text-[0.8125rem] text-fg-muted">{what}</p>
          {c.transferred_from && <p className="mt-0.5 text-xs text-fg-subtle">Handed over by {c.transferred_from}</p>}
        </div>
        <button onClick={onHide} aria-label="Hide" title="Hide this card (the call isn't affected)" className="rounded-[2px] p-1 text-fg-subtle hover:text-fg"><X className="size-4" /></button>
      </div>
      {browser && <BrowserControls c={c} />}
      {c.pending_transfer ? (
        <div className="mt-3 rounded-xl bg-warning-soft p-3 text-[0.8125rem] text-warning">
          <p><b>Hang up your phone now.</b> {c.pending_transfer.name} will be rung and the client stays on the line.</p>
          <Button size="xs" variant="ghost" className="mt-2" loading={busy} onClick={cancel}>Keep the call</Button>
        </div>
      ) : c.can_transfer && !(c.live_transfer && ringing) && (
        <div className="mt-3 flex justify-end"><Button size="sm" variant="secondary" onClick={() => setPick(true)}><ArrowRightLeft /> Hand over</Button></div>
      )}
      {pick && <TransferDialog call={c} onClose={() => setPick(false)} onDone={refresh} />}
    </div>
  );
}

function TransferDialog({ call, onClose, onDone }: { call: LiveCall; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const q = useQuery({ queryKey: ["transfer-targets", call.id], queryFn: () => api.get<{ any: boolean; targets: Target[] }>(`/api/v1/calling/calls/${call.id}/transfer-targets`) });
  const [busy, setBusy] = React.useState<string | null>(null);
  const go = async (t: Target) => {
    setBusy(t.user_id);
    try {
      const r = await api.post<LiveCall & { moved?: boolean }>(`/api/v1/calling/calls/${call.id}/transfer`, { to_user_id: t.user_id }); onDone(); onClose();
      toast.toast(r.moved ? { tone: "success", title: `Handed over to ${t.name.split(" ")[0]}`, description: "Your side of the call ends now. The client stays on the line while they're rung." }
        : { tone: "info", title: `Hang up to hand over to ${t.name.split(" ")[0]}`, description: "The client stays on the line and hears hold music while they're rung." });
    }
    catch (e) { toast.error("Couldn't hand over", (e as Error).message); } finally { setBusy(null); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent size="sm" title="Hand over this call" description={call.live_transfer ? (q.data?.any ? "Pick anyone in the team. They're rung straight away and the client stays on the line." : "You can hand calls to your manager. They're rung straight away and the client stays on the line.")
        : q.data?.any ? "Pick anyone in the team. You hang up, they're rung, and the client stays on the line." : "You can hand calls to your manager. You hang up, they're rung, and the client stays on the line."}>
        {q.isLoading ? <Skeleton className="h-32" /> : !q.data?.targets.length ? <p className="text-sm text-fg-muted">There's nobody to hand this call to yet. Ask an admin to set who you report to in Settings → Team.</p> : (
          <ul className="divide-y divide-border rounded-xl border border-border">
            {q.data.targets.map((t) => (
              <li key={t.user_id} className="flex items-center gap-3 px-3 py-2.5">
                <Avatar name={t.name} src={t.avatar_url} size={32} />
                <div className="min-w-0 flex-1"><p className="truncate text-sm font-medium">{t.name}</p><p className="truncate text-xs text-fg-muted">{t.has_phone ? t.role : "No mobile number on their profile"}</p></div>
                <Button size="sm" variant="secondary" disabled={!t.has_phone || !!busy} loading={busy === t.user_id} onClick={() => go(t)}>Hand over</Button>
              </li>
            ))}
          </ul>
        )}
        <DialogFooter><Button variant="secondary" onClick={onClose}>Cancel</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

// ---- Integrations: connect + manage --------------------------------------------------------------------------------

export const EXOTEL_FIELDS: ProviderField[] = [
  { key: "account_sid", label: "Account SID", hint: "Exotel dashboard → Settings → API Settings", info: "Sign in at my.exotel.com, open Settings → API Settings. The Account SID is the first value there (usually your company name in lower case)." },
  { key: "api_key", label: "API key", info: "Exotel → Settings → API Settings, next to API Key. Copy it as shown." },
  { key: "api_token", label: "API token", secret: true, info: "Exotel → Settings → API Settings, next to API Token. Press the eye icon to show it, then copy it." },
  { key: "subdomain", label: "Region", info: "Exotel → Settings → API Settings shows your Subdomain. api.in.exotel.com means Mumbai, api.exotel.com means Singapore. Most Indian accounts are Mumbai.", options: [{ value: "api.in.exotel.com", label: "Mumbai (api.in.exotel.com)" }, { value: "api.exotel.com", label: "Singapore (api.exotel.com)" }] },
  { key: "exophone", label: "Company number (ExoPhone)", hint: "The virtual number clients see and call back", info: "Exotel → ExoPhones lists the numbers you have bought. Copy the one you want clients to see, with the 0 or country code as shown there." },
  { key: "flow_app_id", label: "Call flow app ID", optional: true, hint: "App Bazaar → My Apps: the ID of the CRM flow on your ExoPhone. Needed to ring the client first on outgoing calls.", info: "Exotel → App Bazaar → My Apps. Find the flow you built for the CRM; its number (App ID) is shown beside the name and in the page address when you open it." },
];
export const TWILIO_FIELDS: ProviderField[] = [
  { key: "account_sid", label: "Account SID", info: "Log in at console.twilio.com. It's on the home page in the Account Info box and starts with AC." },
  { key: "auth_token", label: "Auth Token", secret: true, info: "In the same Account Info box at console.twilio.com, press Show next to Auth Token and copy it. The CRM uses it to set up your number and browser calling for you." },
  { key: "number", label: "Twilio number", info: "Twilio console → Phone Numbers → Manage → Active numbers. Copy it with the country code, e.g. +1 415 555 0100. Clients see this number and can call it back." },
  { key: "mode", label: "How your team talks", info: "Ring their mobile: Twilio rings the employee's own phone first, then joins the client. Talk in the CRM: employees use a headset or the computer's microphone, no mobile needed. You can change this later.",
    options: [{ value: "phone", label: "Ring their mobile, then the client" }, { value: "browser", label: "Talk in the CRM with the computer's microphone" }] },
];
export const EDESY_FIELDS: ProviderField[] = [
  { key: "api_key", label: "API key", secret: true, hint: "Starts with sk_", info: "Sign in at voice-app.edesy.in and open API Keys. Create a key and copy it straight away: Edesy shows the whole key only once." },
  { key: "number", label: "Edesy number", hint: "The virtual number clients see and call back", info: "Edesy portal → Numbers lists the numbers you have bought (buying one needs KYC, about a day). Copy it with the country code, e.g. +91 80 4719 0000." },
  { key: "signing_secret", label: "Webhook signing secret", secret: true, optional: true, hint: "Only if Edesy gave you one", info: "Edesy gives this on request (edesy.in/contact). With it, the CRM checks every call update really comes from Edesy. Without it, the secret link the CRM gives Edesy is the check." },
];
const fieldsFor = (provider: string) => (provider === "twilio" ? TWILIO_FIELDS : provider === "edesy" ? EDESY_FIELDS : EXOTEL_FIELDS);
const PICKS = ["subdomain", "mode"]; // dropdowns with a default, not typed details
export const emptyCallingCreds = (provider = "exotel") => Object.fromEntries(fieldsFor(provider).map((f) => [f.key, f.key === "subdomain" ? "api.in.exotel.com" : f.key === "mode" ? "phone" : ""])) as Record<string, string>;
export const callingCredsReady = (v: Record<string, string>, reconnect: boolean, provider = "exotel") => reconnect ? Object.entries(v).some(([k, x]) => !PICKS.includes(k) && x.trim()) : fieldsFor(provider).every((f) => f.optional || PICKS.includes(f.key) || !!v[f.key]?.trim());
/** What to send on connect. A reconnect leaves "how your team talks" alone (it's changed in the manage view). */
export const callingBody = (v: Record<string, string>, reconnect: boolean) => (reconnect ? Object.fromEntries(Object.entries(v).filter(([k]) => k !== "mode")) : v);

/** Honest notes on Twilio in India, shown when connecting and managing it. */
export function TwilioIndiaNote() {
  return (
    <div className="rounded-lg bg-warning-soft p-3 text-xs leading-relaxed text-warning">
      <p className="font-semibold">Good to know for India</p>
      <ul className="mt-1 list-disc space-y-0.5 pl-4">
        <li>Twilio rings Indian mobiles only from a non-Indian Twilio number, so clients see a foreign number, and calling it back is an international call for them.</li>
        <li>Indian Twilio numbers can only take calls if they are toll-free, and they need KYC documents and Twilio's approval, which can take days.</li>
        <li>Talking in the CRM needs a steady internet connection and a headset or microphone. A weak connection means choppy sound.</li>
        <li>If you want a local Indian company number, Exotel fits better.</li>
      </ul>
    </div>
  );
}

/** What to know about Edesy before relying on it. */
export function EdesyNote() {
  return (
    <div className="rounded-lg bg-bg-subtle p-3 text-xs leading-relaxed text-fg-muted">
      <p className="font-semibold text-fg">Good to know</p>
      <ul className="mt-1 list-disc space-y-0.5 pl-4">
        <li>Calls cost about Rs 0.50 a minute from your Edesy wallet. Calls stop when the balance runs out.</li>
        <li>Recordings stay in Edesy. The CRM switches recording on for your number and plays each call\u2019s recording from the call list on the lead, so nobody needs the Edesy portal.</li>
        <li>Callbacks can be handed to a colleague (you hang up, they're rung). Outgoing calls end when you hang up.</li>
      </ul>
    </div>
  );
}

export function CallingConnectFields({ value, onChange, reconnect, provider = "exotel" }: { value: Record<string, string>; onChange: (v: Record<string, string>) => void; reconnect?: boolean; provider?: string }) {
  const twilio = provider === "twilio"; const edesy = provider === "edesy";
  const fields = fieldsFor(provider).filter((f) => !(reconnect && f.key === "mode"));
  return (
    <div className="space-y-3">
      <p className="text-sm text-fg-muted">{twilio ? "Use your firm's own Twilio account. The CRM sets up your number's call settings and browser calling in it for you, so clients never see an employee's number and employees never see the client's."
        : edesy ? "Use your firm's own Edesy account. Every call goes out from your Edesy number, and the CRM sets up the number's incoming calls for you, so clients never see an employee's number and employees never see the client's."
        : "Use your firm's own Exotel account. Every call then goes out from your ExoPhone, so clients never see an employee's number and employees never see the client's."}{reconnect && " Leave a field empty to keep the saved value."}</p>
      <div className="grid gap-3 sm:grid-cols-2">
        {fields.map((f) => (
          <Field key={f.key} label={f.label + (f.optional ? " (optional)" : "")} hint={f.hint} info={f.info} className={["flow_app_id", "exophone", "number", "mode"].includes(f.key) ? "sm:col-span-2" : undefined}>
            {f.options ? <NativeSelect value={value[f.key] || f.options[0].value} onChange={(e) => onChange({ ...value, [f.key]: e.target.value })}>{f.options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</NativeSelect>
              : <Input type={f.secret ? "password" : "text"} value={value[f.key] ?? ""} onChange={(e) => onChange({ ...value, [f.key]: e.target.value })} autoComplete="off" inputMode={f.key === "number" ? "tel" : undefined} />}
          </Field>
        ))}
      </div>
      {twilio && <TwilioIndiaNote />}
      {edesy && <EdesyNote />}
    </div>
  );
}

function CopyRow({ label, text }: { label: string; text: string }) {
  const [ok, setOk] = React.useState(false);
  return (
    <Field label={label}>
      <div className="flex items-center gap-2 rounded-lg border border-border bg-bg-subtle px-3 py-2"><code className="min-w-0 flex-1 truncate text-xs">{text}</code><Button size="xs" variant="ghost" aria-label={`Copy ${label}`} onClick={() => { navigator.clipboard?.writeText(text); setOk(true); setTimeout(() => setOk(false), 1500); }}>{ok ? <Check /> : <Clipboard />}</Button></div>
    </Field>
  );
}

export function CallingHooks({ hooks, intro, provider = "exotel", autoSetup }: { hooks: CallingSettings["hooks"]; intro?: boolean; provider?: string; autoSetup?: boolean | null }) {
  if (provider === "edesy") return (
    <div className="space-y-3">
      {intro && <p className="text-sm">Connected. Press Call on any lead: your mobile rings from the Edesy number, then the client.</p>}
      <p className="text-xs text-fg-muted">{autoSetup === false
        ? <>The CRM couldn't set up your number's incoming calls by itself. So callbacks reach your team, paste this in the Edesy portal under <b className="text-fg">Numbers → your number → When a call comes in</b> (Webhook, POST).</>
        : <>Your number's incoming calls are set up. If someone changes them in the Edesy portal later, put this back under <b className="text-fg">Numbers → your number → When a call comes in</b> (Webhook, POST).</>}</p>
      {hooks.map((h) => <CopyRow key={h.key} label="When a call comes in" text={h.url} />)}
    </div>
  );
  if (provider === "twilio") return (
    <div className="space-y-3">
      {intro && <p className="text-sm">Connected. Your Twilio number is set up: calls to it now ring your team through the CRM, and browser calling is ready if you turn it on.</p>}
      <p className="text-xs text-fg-muted">Nothing to paste. If someone changes the number in Twilio later, put this back under <b className="text-fg">Phone Numbers → your number → Voice → A call comes in</b> (Webhook, HTTP POST).</p>
      {hooks.map((h) => <CopyRow key={h.key} label="A call comes in" text={h.url} />)}
    </div>
  );
  return (
    <div className="space-y-3">
      {intro && <p className="text-sm">Connected. So callbacks reach the right person, build a call flow for your ExoPhone in <b>Exotel → App Bazaar</b>: a <b>Connect</b> applet using the first URL, then a <b>Passthru</b> applet with the second (200 leads to another Connect with the first URL, 302 to Hangup).</p>}
      {hooks.map((h) => <CopyRow key={h.key} label={h.label} text={h.url} />)}
    </div>
  );
}

function Row({ title, hint, children }: { title: string; hint?: string; children: React.ReactNode }) {
  return <div className="flex items-start justify-between gap-4"><div className="min-w-0"><p className="text-sm font-medium">{title}</p>{hint && <p className="mt-0.5 text-xs text-fg-muted">{hint}</p>}</div><div className="shrink-0">{children}</div></div>;
}

/** Manage view: webhook URLs for the call flow, and who callbacks ring. */
export function CallingManage() {
  const qc = useQueryClient(); const toast = useToast(); const members = useMembers();
  const s = useQuery({ queryKey: ["calling-settings"], queryFn: () => api.get<CallingSettings>("/api/v1/calling/settings") });
  const [busy, setBusy] = React.useState(false);
  if (s.isLoading) return <Skeleton className="h-40 w-full" />;
  if (!s.data) return null;
  const r = s.data.routing;
  const save = async (patch: Partial<Routing>) => {
    setBusy(true);
    try { await api.patch("/api/v1/calling/settings", patch); qc.invalidateQueries({ queryKey: ["calling-settings"] }); qc.invalidateQueries({ queryKey: ["calling-status"] }); toast.success("Saved"); }
    catch (e) { toast.error("Couldn't save", (e as Error).message); } finally { setBusy(false); }
  };
  const active = (members.data ?? []).filter((m) => m.status === "active");
  const browser = r.mode === "browser";
  return (
    <div className="space-y-4 border-t border-border pt-4">
      <CallingHooks hooks={s.data.hooks} provider={s.data.provider} autoSetup={s.data.auto_setup} />
      <div className="space-y-4 border-t border-border pt-4">
        {s.data.modes.length > 1 && (
          <Field label="How your team talks" info="Ring their mobile: the employee's own phone rings first, then the client is joined. Talk in the CRM: employees use a headset or the computer's microphone, and callbacks ring in the CRM tab (and on their mobile too, if it's on their profile)."
            hint={browser ? "Keep the CRM open in a tab to get callbacks. The browser asks for the microphone on the first call." : "Everyone who calls needs their mobile number in Settings → Profile."}>
            <NativeSelect value={r.mode} disabled={busy} onChange={(e) => save({ mode: e.target.value as Routing["mode"] })}>
              <option value="phone">Ring their mobile, then the client</option>
              <option value="browser">Talk in the CRM with the computer's microphone</option>
            </NativeSelect>
          </Field>
        )}
        <Field label="When a client calls back, ring" hint="Whoever handles the lead is its owner in the CRM. Clients not in the CRM ring the fallback person.">
          <NativeSelect value={r.inbound} disabled={busy} onChange={(e) => save({ inbound: e.target.value as Routing["inbound"] })}>
            <option value="lead_owner">The person handling that lead, else the fallback person</option>
            <option value="fallback">Always the fallback person</option>
          </NativeSelect>
        </Field>
        <Field label="Fallback person" hint={browser ? "Rung in the CRM, and on their mobile too if it's on their profile." : "Needs a mobile number on their profile."}>
          <NativeSelect value={r.fallback_user_id ?? ""} disabled={busy} onChange={(e) => save({ fallback_user_id: e.target.value || null })}>
            <option value="">Workspace owner</option>
            {active.map((m) => <option key={m.user_id} value={m.user_id}>{m.name} ({m.role.name})</option>)}
          </NativeSelect>
        </Field>
        <Row title="Ring the fallback person if nobody picks up" hint="Also sends an unanswered hand-over back to whoever handed it over."><Switch checked={r.ring_fallback_too} disabled={busy} onCheckedChange={(v) => save({ ring_fallback_too: v })} aria-label="Ring the fallback person if nobody picks up" /></Row>
        <Row title="New numbers become leads" hint="A caller who isn't in the CRM yet is added as a lead from “call”."><Switch checked={r.create_leads} disabled={busy} onCheckedChange={(v) => save({ create_leads: v })} aria-label="New numbers become leads" /></Row>
        {s.data.can_record !== false && <Row title="Record calls" hint="Recordings are linked on each call. Tell clients calls may be recorded."><Switch checked={r.record} disabled={busy} onCheckedChange={(v) => save({ record: v })} aria-label="Record calls" /></Row>}
        <Row title="Tell the client who they're being connected to" hint="“Please hold, connecting you to Priya.”"><Switch checked={r.greeting} disabled={busy} onCheckedChange={(v) => save({ greeting: v })} aria-label="Greeting" /></Row>
        {s.data.has_client_first && <Row title="Ring the client first on outgoing calls" hint={s.data.has_flow ? "The client is rung, hears a short hold message, then your phone rings. Lets outgoing calls be handed over too." : "Add the call flow app ID (reconnect) to turn this on. Without it, outgoing calls can't be handed over."}><Switch checked={r.client_first} disabled={busy || !s.data.has_flow} onCheckedChange={(v) => save({ client_first: v })} aria-label="Ring the client first on outgoing calls" /></Row>}
        {s.data.live_transfer && <p className="text-xs text-fg-muted">Any live call can be handed over: the colleague is rung straight away and nobody has to hang up first.</p>}
        {s.data.provider === "twilio" && <TwilioIndiaNote />}
        {s.data.provider === "edesy" && <EdesyNote />}
        <Field label="Ring each phone for"><NativeSelect value={String(r.ring_seconds)} disabled={busy} onChange={(e) => save({ ring_seconds: Number(e.target.value) })}>{[15, 20, 30, 45, 60].map((n) => <option key={n} value={n}>{n} seconds</option>)}</NativeSelect></Field>
      </div>
    </div>
  );
}
