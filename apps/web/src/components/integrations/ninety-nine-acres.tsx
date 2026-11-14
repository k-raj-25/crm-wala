"use client";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, ChevronDown, Clipboard, Inbox, RefreshCw } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { Button, Field, Input, cn, timeAgo, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { newLeadsText, useLeadRoutingMode } from "@/components/settings/lead-routing";

export type AcresCreds = { username: string; password: string };
export type AcresResult = { seen: number; created: number; skipped?: number; at?: string; error?: string };
type Integ = { last_synced_at: string | null; last_error: string | null; status: string; account_label: string | null; config: { last_result?: AcresResult } };

export const emptyAcresCreds = (): AcresCreds => ({ username: "", password: "" });

function CopyRow({ label, text }: { label: string; text: string }) {
  const [ok, setOk] = React.useState(false);
  return (
    <Field label={label}>
      <div className="flex items-center gap-2 rounded-lg border border-border bg-bg-subtle px-3 py-2"><code className="min-w-0 flex-1 truncate text-xs">{text}</code><Button size="xs" variant="ghost" aria-label={`Copy ${label}`} onClick={() => { navigator.clipboard?.writeText(text); setOk(true); setTimeout(() => setOk(false), 1500); }}>{ok ? <Check /> : <Clipboard />}</Button></div>
    </Field>
  );
}

/** The owner's own 99acres login. We check it with 99acres before saving; on a reconnect a blank password keeps the saved one. */
export function AcresConnectFields({ value, onChange, reconnect }: { value: AcresCreds; onChange: (v: AcresCreds) => void; reconnect?: boolean }) {
  const mode = useLeadRoutingMode();
  return (
    <div className="space-y-3">
      <p className="text-sm text-fg-muted">Use the login of your firm's <b className="text-fg">99acres advertiser account</b>, the one you use on 99acres.com to see responses. We check it with 99acres, bring in the last 7 days of enquiries, then look for new ones every 15 minutes.{reconnect && " Leave the password empty to keep the saved one."}</p>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="99acres username or email" info="The login you use at 99acres.com → Login → Owner / Agent / Builder to see your responses. If someone else manages your 99acres listings, ask them for it."><Input value={value.username} onChange={(e) => onChange({ ...value, username: e.target.value })} autoComplete="off" /></Field>
        <Field label="99acres password" info="The password for that same 99acres login. Forgot it? Use Forgot password on the 99acres login page, then paste the new one here."><Input type="password" value={value.password} onChange={(e) => onChange({ ...value, password: e.target.value })} autoComplete="new-password" /></Field>
      </div>
      <p className="text-xs text-fg-subtle">The password is stored encrypted and is only ever sent to 99acres. {mode === "review"
        ? <>New enquiries wait in <b>Awaiting review</b> so you decide who handles each one.</>
        : <>New enquiries go straight to a salesperson. <Link href="/app/settings/lead-assignment" className="text-primary hover:underline">Change who gets them</Link></>}</p>
    </div>
  );
}

export function acresSummary(r?: AcresResult) {
  if (!r) return null;
  return r.created ? `${r.created} new lead${r.created === 1 ? "" : "s"}` : r.seen ? "no new enquiries" : "no enquiries in this period";
}

/** Manage view: when 99acres was last checked, a "check now" button, and the optional instant (push) and email routes. */
export function AcresManage({ integ, pushUrl, emailUrl, onChangeLogin }: { integ: Integ; pushUrl?: string; emailUrl?: string; onChangeLogin: () => void }) {
  const qc = useQueryClient(); const toast = useToast(); const [more, setMore] = React.useState(false); const mode = useLeadRoutingMode();
  const sync = useMutation({
    mutationFn: () => api.post<{ imported: number; result: AcresResult }>("/api/v1/integrations/99acres/sync"),
    onSuccess: (r) => { qc.invalidateQueries({ queryKey: ["integrations"] }); qc.invalidateQueries({ queryKey: ["leads"] }); toast.success("99acres checked", r.imported ? `${newLeadsText(r.imported, mode)}.` : "No new enquiries."); },
    onError: (e) => { qc.invalidateQueries({ queryKey: ["integrations"] }); toast.error("Couldn't reach 99acres", (e as Error).message); },
  });
  const last = integ.config.last_result;
  return (
    <div className="space-y-4">
      <div className="rounded-xl border border-border bg-bg-subtle p-4">
        <p className="text-sm font-medium">{integ.status === "connected" ? "Checking 99acres every 15 minutes" : "Paused until the problem below is fixed"}</p>
        <p className="mt-1 text-xs text-fg-muted">{mode === "review" ? "New enquiries wait in Awaiting review. " : "New enquiries go straight to a salesperson. "}<Link href="/app/settings/lead-assignment" className="text-primary hover:underline">Lead assignment</Link></p>
        <p className="mt-1 text-xs text-fg-muted">{integ.last_synced_at ? <>Last checked {timeAgo(integ.last_synced_at)}{last && <> · {acresSummary(last)}</>}</> : "Not checked yet."}</p>
        {integ.last_error && <p role="alert" className="mt-2 text-xs text-danger">{integ.last_error}</p>}
        <div className="mt-3 flex flex-wrap gap-2">
          <Button size="sm" variant="secondary" loading={sync.isPending} disabled={integ.status === "reconnect"} onClick={() => sync.mutate()}><RefreshCw /> Check now</Button>
          {mode === "review"
            ? <Button size="sm" variant="ghost" asChild><Link href="/app/leads?status=pending_review"><Inbox /> Leads awaiting review</Link></Button>
            : <Button size="sm" variant="ghost" asChild><Link href="/app/leads?source=99acres"><Inbox /> 99acres leads</Link></Button>}
          <Button size="sm" variant="ghost" onClick={onChangeLogin}>Change 99acres login</Button>
        </div>
      </div>
      <div className="rounded-xl border border-border">
        <button type="button" className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left text-sm font-medium" onClick={() => setMore(!more)} aria-expanded={more}>
          Get enquiries the moment they arrive (optional)<ChevronDown className={cn("size-4 shrink-0 text-fg-muted transition-transform", more && "rotate-180")} />
        </button>
        {more && <div className="space-y-3 border-t border-border px-4 pb-4 pt-3">
          <p className="text-xs text-fg-muted">99acres can also send each enquiry to the CRM instantly. Email your 99acres account manager the link below and ask them to switch on <b>lead push</b> for your account. Enquiries that come both ways are only added once.</p>
          {pushUrl && <CopyRow label="Lead push link for 99acres" text={pushUrl} />}
          {emailUrl && <><p className="text-xs text-fg-muted">Or forward 99acres response emails here with an inbound email service (for example Zapier Email Parser).</p><CopyRow label="Email forwarding address (webhook)" text={emailUrl} /></>}
        </div>}
      </div>
    </div>
  );
}
