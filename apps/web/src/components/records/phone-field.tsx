"use client";
import { Eye, Lock, Phone } from "lucide-react";
import * as React from "react";
import { Button, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { useAccess } from "@/lib/queries";
import { InlineField } from "./inline-field";

/** The server masks numbers (`+91 ••••• •••10`) for members who can't see them. */
export const isMasked = (v: unknown): boolean => typeof v === "string" && v.includes("•");

/** A phone number in a list or card: a call link when it's real, plain text with a lock when it's hidden. */
export function PhoneText({ value, className, onClick }: { value: string | null | undefined; className?: string; onClick?: () => void }) {
  if (!value) return null;
  if (isMasked(value)) return <span className={className} title="Hidden by your workspace owner"><Lock className="mr-1 inline size-3 align-[-1px]" />{value}</span>;
  return <a href={`tel:${value}`} className={className} onClick={onClick}><Phone className="mr-1 inline size-3 align-[-1px]" />{value}</a>;
}

/** The Phone row on a record page. Hidden numbers can't be edited; members allowed to reveal get a logged "Show" button. */
export function PhoneField({ plural, id, value, editable, onSave, label = "Phone", field = "phone" }: { plural: "leads" | "contacts" | "companies"; id: string; value: string | null; editable: boolean; onSave: (v: string | null) => Promise<unknown> | unknown; label?: string; field?: "phone" | "alternate_phone" }) {
  const { can } = useAccess(); const toast = useToast();
  const [shown, setShown] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);
  React.useEffect(() => setShown(null), [id, value]);
  if (!isMasked(value)) return <InlineField label={label} type="tel" value={value} onSave={onSave} editable={editable} />;
  const reveal = async () => {
    setBusy(true);
    try { setShown((await api.post<Record<typeof field, string | null>>(`/api/v1/${plural}/${id}/reveal-phone`, {}))[field]); }
    catch (e) { toast.error("Couldn't show the number", (e as Error).message); } finally { setBusy(false); }
  };
  return (
    <div className="grid grid-cols-[110px_1fr] items-center gap-3 py-2 text-sm">
      <dt className="text-[0.8125rem] text-fg-muted">{label}</dt>
      <dd className="flex min-w-0 items-center gap-2">
        {shown ? <a href={`tel:${shown}`} className="tabular hover:text-primary">{shown}</a>
          : <span className="tabular text-fg-muted" title="Phone numbers are hidden by your workspace owner. Call or WhatsApp the client from here: they see the company number."><Lock className="mr-1 inline size-3 align-[-1px]" />{value}</span>}
        {!shown && can("phones.reveal") && <Button size="xs" variant="ghost" loading={busy} onClick={reveal} title="Your workspace owner can see who viewed each number"><Eye /> Show</Button>}
      </dd>
    </div>
  );
}
