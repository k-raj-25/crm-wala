"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { UserCheck } from "lucide-react";
import * as React from "react";
import { Button, Dialog, DialogContent, DialogFooter, Field, PriceInput, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import type { Deal } from "@/lib/types";
import { celebrateDeal, useMotivationPrefs, type Celebration } from "../motivation/celebration";
import { AsyncSelect } from "../forms/fields";

/** Recording a sale needs all three: the lead becomes a client, and its deal is made (if needed) and closed. */
export const canMarkClient = (can: (p: string) => boolean) => can("leads.convert") && can("deals.create") && can("deals.close");
export type ClientLead = { id: string; name?: string; unit_id?: string | null; unit_label?: string | null };

/** The sale is done: records it on the lead's deal (making one when there is none) and the lead's status becomes Client. */
export function MarkClientDialog({ lead, onClose }: { lead: ClientLead; onClose: () => void }) {
  const qc = useQueryClient(); const toast = useToast(); const cheer = useMotivationPrefs();
  const deals = useQuery({ queryKey: ["deals", "mark-client", lead.id], queryFn: () => api.page<Deal>("/api/v1/deals", { lead_id: lead.id, status: "open", sort: "-probability", per_page: 1 }) });
  const deal = deals.data?.data[0];
  const [unit, setUnit] = React.useState<string | null | undefined>(); const [value, setValue] = React.useState<string>();
  const [busy, setBusy] = React.useState(false); const [err, setErr] = React.useState<string | null>(null);
  const unitId = unit === undefined ? deal?.unit_id ?? lead.unit_id ?? null : unit;
  const price = value ?? (deal?.value ? String(deal.value) : "");
  const go = async () => {
    setBusy(true); setErr(null);
    try {
      const r = await api.post<{ deal_id: string; celebration: Celebration | null }>(`/api/v1/leads/${lead.id}/convert`, { unit_id: unitId, value: price === "" ? null : Number(price) });
      if (r.celebration && cheer.celebrate) celebrateDeal({ ...r.celebration, celebration: r.celebration }, cheer, toast);
      else toast.success(`${lead.name} is now a client`);
      void qc.invalidateQueries(); onClose();
    } catch (e) { setErr((e as Error).message); setBusy(false); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent size="sm" title={`Mark ${lead.name} as a client`} description="For when the sale is done. They stay in Leads with their full history, and their status becomes Client.">
        <div className="space-y-4">
          <Field label="Flat sold or rented" hint="It will be marked as sold or rented. Leave empty if it isn't in your inventory.">
            <AsyncSelect value={unitId} initialLabel={deal?.unit_id ? deal.unit?.label : lead.unit_label} endpoint="/api/v1/units" labelKey="label" placeholder="Search by flat number…" onChange={setUnit} /></Field>
          <Field label="Final price" hint={unitId && price === "" ? "Leave empty to use the flat's price." : undefined}><PriceInput value={price} onValueChange={setValue} placeholder="0" /></Field>
          {err && <p role="alert" className="text-sm text-danger">{err}</p>}
        </div>
        <DialogFooter><Button variant="secondary" onClick={onClose}>Cancel</Button><Button onClick={go} loading={busy} disabled={deals.isLoading}><UserCheck /> Mark as client</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
