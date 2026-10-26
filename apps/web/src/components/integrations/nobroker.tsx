"use client";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, ChevronDown, Clipboard, Inbox, RefreshCw } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { Button, Field, Input, cn, timeAgo, useToast } from "@crm/ui";
import { api } from "@/lib/api";

export type NbCreds = { use_company_email: boolean; username: string; password: string; host: string };
export type NbResult = { seen: number; created: number; hidden?: number; at?: string; error?: string };
type Integ = { last_synced_at: string | null; last_error: string | null; status: string; account_label: string | null; config: { last_result?: NbResult } };

export const emptyNbCreds = (companyMailbox?: string | null): NbCreds => ({ use_company_email: !!companyMailbox, username: "", password: "", host: "" });

// Mail servers we can fill in from the address; anything else asks for the IMAP server.
const KNOWN: Record<string, string> = { "gmail.com": "imap.gmail.com", "googlemail.com": "imap.gmail.com", "outlook.com": "outlook.office365.com", "hotmail.com": "outlook.office365.com", "live.com": "outlook.office365.com", "zoho.com": "imap.zoho.com", "zohomail.in": "imap.zoho.in", "yahoo.com": "imap.mail.yahoo.com", "yahoo.co.in": "imap.mail.yahoo.com", "rediffmail.com": "imap.rediffmail.com" };
const knownHost = (address: string) => KNOWN[address.split("@")[1]?.trim().toLowerCase() ?? ""];

export const nbCredsReady = (v: NbCreds, reconnect: boolean) => v.use_company_email || (!!v.username.trim() && (reconnect || !!v.password) && (!!knownHost(v.username) || !!v.host.trim() || reconnect));

function CopyRow({ label, text }: { label: string; text: string }) {
  const [ok, setOk] = React.useState(false);
  return (
    <Field label={label}>
      <div className="flex items-center gap-2 rounded-lg border border-border bg-bg-subtle px-3 py-2"><code className="min-w-0 flex-1 truncate text-xs">{text}</code><Button size="xs" variant="ghost" aria-label={`Copy ${label}`} onClick={() => { navigator.clipboard?.writeText(text); setOk(true); setTimeout(() => setOk(false), 1500); }}>{ok ? <Check /> : <Clipboard />}</Button></div>
    </Field>
  );
}

/** NoBroker has no lead API, so we read its lead alert emails from the mailbox they go to: the company email or another one. */
export function NbConnectFields({ value, onChange, reconnect, companyMailbox }: { value: NbCreds; onChange: (v: NbCreds) => void; reconnect?: boolean; companyMailbox?: string | null }) {
  const saved = React.useRef(reconnect ? value.username : ""); // reconnecting the same mailbox keeps its saved IMAP server
  const needHost = value.username.includes("@") && !knownHost(value.username) && value.username !== saved.current;
  return (
    <div className="space-y-3">
      <p className="text-sm text-fg-muted">NoBroker emails you every time someone enquires on your listing or project. Connect the <b className="text-fg">mailbox those emails go to</b> (the one your NoBroker account uses). We read only mail from NoBroker, bring in the last 7 days, then check for new enquiries every 15 minutes. Nothing is marked read or deleted.</p>
      {companyMailbox && <div className="space-y-2">
        {[[true, `Use the company email (${companyMailbox})`], [false, "Use a different mailbox"]].map(([on, label]) => (
          <label key={String(on)} className="flex items-center gap-2 text-sm"><input type="radio" name="nb-mailbox" checked={value.use_company_email === on} onChange={() => onChange({ ...value, use_company_email: on as boolean })} />{label as string}</label>
        ))}
      </div>}
      {!value.use_company_email && <>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Email address NoBroker writes to"><Input type="email" value={value.username} onChange={(e) => onChange({ ...value, username: e.target.value })} autoComplete="off" placeholder="sales@yourfirm.in" /></Field>
          <Field label="App password" hint="Gmail: myaccount.google.com/apppasswords"><Input type="password" value={value.password} onChange={(e) => onChange({ ...value, password: e.target.value })} autoComplete="new-password" /></Field>
        </div>
        {needHost && <Field label="IMAP server" hint="Ask your email host, for example imap.yourhost.com"><Input value={value.host} onChange={(e) => onChange({ ...value, host: e.target.value })} autoComplete="off" placeholder="imap.yourhost.com" /></Field>}
        {reconnect && <p className="text-xs text-fg-subtle">Leave the password empty to keep the saved one.</p>}
      </>}
      <p className="text-xs text-fg-subtle">The password is stored encrypted and only used to read NoBroker mail. New enquiries arrive in <b>Awaiting review</b> so you decide who handles each one.</p>
    </div>
  );
}

export function nbSummary(r?: NbResult) {
  if (!r) return null;
  const base = r.created ? `${r.created} new lead${r.created === 1 ? "" : "s"}` : r.seen ? "no new enquiries" : "no NoBroker enquiries in this period";
  return r.hidden ? `${base}, ${r.hidden} with the number hidden by NoBroker` : base;
}

/** Manage view: when the mailbox was last checked, "check now", and the optional push link and forwarding address. */
export function NbManage({ integ, pushUrl, emailUrl, onChangeMailbox }: { integ: Integ; pushUrl?: string; emailUrl?: string; onChangeMailbox: () => void }) {
  const qc = useQueryClient(); const toast = useToast(); const [more, setMore] = React.useState(false);
  const sync = useMutation({
    mutationFn: () => api.post<{ imported: number; result: NbResult }>("/api/v1/integrations/nobroker/sync"),
    onSuccess: (r) => { qc.invalidateQueries({ queryKey: ["integrations"] }); qc.invalidateQueries({ queryKey: ["leads"] }); toast.success("NoBroker checked", r.imported ? `${r.imported} new lead${r.imported === 1 ? "" : "s"} waiting for review.` : "No new enquiries."); },
    onError: (e) => { qc.invalidateQueries({ queryKey: ["integrations"] }); toast.error("Couldn't check the mailbox", (e as Error).message); },
  });
  const last = integ.config.last_result;
  return (
    <div className="space-y-4">
      <div className="rounded-xl border border-border bg-bg-subtle p-4">
        <p className="text-sm font-medium">{integ.status === "connected" ? "Checking for NoBroker enquiries every 15 minutes" : "Paused until the problem below is fixed"}</p>
        <p className="mt-1 text-xs text-fg-muted">{integ.last_synced_at ? <>Last checked {timeAgo(integ.last_synced_at)}{last && <> · {nbSummary(last)}</>}</> : "Not checked yet."}</p>
        {!!last?.hidden && <p className="mt-2 text-xs text-fg-muted">NoBroker sometimes hides the buyer's number in its email (98XXXXXX10). Those enquiries can't be called, so open them in NoBroker.</p>}
        {integ.last_error && <p role="alert" className="mt-2 text-xs text-danger">{integ.last_error}</p>}
        <div className="mt-3 flex flex-wrap gap-2">
          <Button size="sm" variant="secondary" loading={sync.isPending} disabled={integ.status === "reconnect"} onClick={() => sync.mutate()}><RefreshCw /> Check now</Button>
          <Button size="sm" variant="ghost" asChild><Link href="/app/leads?status=pending_review"><Inbox /> Leads awaiting review</Link></Button>
          <Button size="sm" variant="ghost" onClick={onChangeMailbox}>Change mailbox</Button>
        </div>
      </div>
      <div className="rounded-xl border border-border">
        <button type="button" className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left text-sm font-medium" onClick={() => setMore(!more)} aria-expanded={more}>
          Other ways to bring NoBroker leads in (optional)<ChevronDown className={cn("size-4 shrink-0 text-fg-muted transition-transform", more && "rotate-180")} />
        </button>
        {more && <div className="space-y-3 border-t border-border px-4 pb-4 pt-3">
          <p className="text-xs text-fg-muted">If your NoBroker relationship manager can send leads to a CRM, give them the link below. It takes JSON or form posts. A lead that arrives both ways is added once if it carries the same NoBroker lead id.</p>
          {pushUrl && <CopyRow label="Lead push link for NoBroker" text={pushUrl} />}
          {emailUrl && <><p className="text-xs text-fg-muted">Or forward NoBroker emails here with an inbound email service (for example Zapier Email Parser), instead of connecting a mailbox.</p><CopyRow label="Email forwarding address (webhook)" text={emailUrl} /></>}
        </div>}
      </div>
    </div>
  );
}
