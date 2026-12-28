"use client";
import { useQuery } from "@tanstack/react-query";
import { Mail, MessagesSquare, Phone } from "lucide-react";
import * as React from "react";
import { Button, Segmented, WhatsAppIcon, timeAgo } from "@crm/ui";
import { api } from "@/lib/api";
import { useAccess } from "@/lib/queries";
import { waNumber } from "@/lib/wa-chat";
import { CallButton } from "../calls/calling";
import { useUI } from "../shell/ui-context";
import { isMasked } from "./phone-field";
import { Timeline } from "./timeline";

/** The lead tabs that live inside Communication: everything together, or one channel. Links and buttons still ask for "whatsapp" directly. */
const CHANNELS = ["communication", "calls", "whatsapp", "emails"];
export const isCommunication = (tab: string) => CHANNELS.includes(tab);

/** One of the three big actions, with a line under it saying what it does or why it can't. */
function Action({ hint, children }: { hint: string; children: React.ReactNode }) {
  return <div className="min-w-0 flex-1 [&>:first-child]:w-full">{children}<p className="mt-1.5 line-clamp-2 break-words text-center text-xs text-fg-subtle">{hint}</p></div>;
}

/** Call, WhatsApp and Email in one place, above one history of all three. A channel that isn't connected to the CRM opens the person's own app instead. */
export function LeadCommunication({ id, name, phone, email, tab, setTab, companyCall, wa, panes }: {
  id: string; name: string; phone?: string | null; email?: string | null; tab: string; setTab: (t: string) => void; companyCall: boolean;
  /** null when WhatsApp is off for the workspace; `connected` is undefined until known */ wa: { connected?: boolean; lastAt?: string } | null;
  panes: { calls: React.ReactNode; whatsapp: React.ReactNode | null; emails: React.ReactNode };
}) {
  const { can, has } = useAccess(); const ui = useUI();
  const canLog = can("meetings.create"); const canSend = can("emails.create"); const mail = has("email");
  // same key as the compose window, so it is read once
  const sender = useQuery({ queryKey: ["email-sender"], enabled: mail && canSend && !!email, queryFn: () => api.get<{ mode: string; can_deliver?: boolean }>("/api/v1/emails/sender") });
  const mailOut = sender.data?.mode === "platform" && sender.data.can_deliver === false;
  const dial = phone && !isMasked(phone) ? phone : null; // a hidden number is never put in a link
  const waOut = wa?.connected === false && dial;
  const log = () => ui.openCreate("call", { lead_id: id });

  const views = [
    { value: "communication", label: "All", icon: <MessagesSquare /> },
    { value: "calls", label: "Calls", icon: <Phone /> },
    ...(panes.whatsapp ? [{ value: "whatsapp", label: "WhatsApp", icon: <WhatsAppIcon /> }] : []),
    ...(mail ? [{ value: "emails", label: "Emails", icon: <Mail /> }] : []),
  ];
  const view = views.some((v) => v.value === tab) ? tab : "communication";

  return (
    <div className="space-y-5" data-communication>
      <div className="flex gap-2 sm:gap-3" data-comm-actions>
        {companyCall ? <Action hint="From the company number"><CallButton entity="lead" id={id} name={name} label="Call" /></Action>
          : canLog && <Action hint={dial ? "Opens your phone app, then log it here" : phone ? "Note a call you made" : "No phone number yet"}>
            {dial ? <Button variant="secondary" asChild><a href={`tel:${dial}`} onClick={log}><Phone /> Call</a></Button>
              : <Button variant="secondary" disabled={!phone} onClick={log}><Phone /> Log a call</Button>}
          </Action>}
        {wa && canSend && <Action hint={!phone ? "No phone number yet" : waOut ? "Opens WhatsApp" : wa.lastAt ? `Last message ${timeAgo(wa.lastAt)}` : "Chat from here"}>
          {waOut ? <Button variant="secondary" asChild><a href={`https://wa.me/${waNumber(waOut)}`} target="_blank" rel="noreferrer"><WhatsAppIcon /> WhatsApp</a></Button>
            : <Button variant="secondary" disabled={!phone} onClick={() => setTab("whatsapp")}><WhatsAppIcon /> WhatsApp</Button>}
        </Action>}
        {mail && canSend && <Action hint={!email ? "No email address yet" : mailOut ? "Opens your email app" : "Write it here"}>
          {email && mailOut ? <Button variant="secondary" asChild><a href={`mailto:${email}`}><Mail /> Email</a></Button>
            : <Button variant="secondary" disabled={!email} onClick={() => ui.openCompose({ to: email!, lead_id: id })}><Mail /> Email</Button>}
        </Action>}
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Segmented size="sm" value={view} onChange={setTab} options={views} />
        {view === "communication" && companyCall && canLog && <Button size="xs" variant="ghost" onClick={log}><Phone /> Log a call</Button>}
      </div>
      {view === "calls" ? panes.calls : view === "whatsapp" ? panes.whatsapp : view === "emails" ? panes.emails
        : <Timeline entity="lead" id={id} types="call,whatsapp,email" empty={{ title: "No conversations yet", description: "Calls, WhatsApp messages and emails with this lead will show here." }} />}
    </div>
  );
}
