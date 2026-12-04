"use client";
import { Presentation } from "lucide-react";
import { useRouter } from "next/navigation";
import * as React from "react";
import { Button, Dialog, DialogContent, DialogFooter, Field } from "@crm/ui";
import { AsyncSelect } from "@/components/forms/fields";

/** Before handing the phone or tablet over: which lead this visit is for (optional), then Client mode opens full screen. */
export function StartClientMode({ open, onOpenChange, ids, leadId: initialLead }: { open: boolean; onOpenChange: (o: boolean) => void; ids: string[]; leadId?: string | null }) {
  const router = useRouter();
  const [lead, setLead] = React.useState<string | null>(initialLead ?? null);
  const go = () => {
    const qs = new URLSearchParams({ p: ids.join(",") });
    if (lead) qs.set("lead", lead);
    onOpenChange(false);
    router.push(`/visit?${qs}`);
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent size="sm" title="Start client mode" description="A clean full-screen page to hand to the client. Menus, phone numbers and alerts stay hidden.">
        <Field label="Which lead is this visit for?" hint="Their name fills in, the signed sheet goes on their timeline and today's site visit with them is marked done. Leave empty for a walk-in.">
          <AsyncSelect value={lead} onChange={(id) => setLead(id)} endpoint="/api/v1/leads" placeholder="Search leads…" />
        </Field>
        <DialogFooter>
          <Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button onClick={go} disabled={!ids.length}><Presentation /> Open client mode</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
