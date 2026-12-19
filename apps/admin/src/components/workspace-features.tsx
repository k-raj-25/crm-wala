"use client";
import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { Badge, Button, Card, CardBody, ConfirmDialog, Switch, useToast } from "@crm/ui";
import { A, api } from "@/lib/api";

export type Pack = { key: string; name: string; description: string; setup: boolean | null };
/** What every workspace always has in Starter mode (see backend core/features.py). */
const BASIC = ["Home", "Today's Plan", "Attendance", "Leads", "Clients", "Pipeline", "Projects", "Inventory", "Flat and society comparison", "Site visits", "Custom fields", "Import & export"];

/** Starter mode switches: which add-on packs this workspace sees. Off = hidden everywhere, data kept. */
export function WorkspaceFeatures({ id, addons, packs, demo, editable, onSaved }: { id: string; addons: string[]; packs: Pack[]; demo: boolean; editable: boolean; onSaved: () => void }) {
  const toast = useToast(); const [confirm, setConfirm] = useState<"all" | "starter" | null>(null);
  const save = useMutation({
    mutationFn: (next: string[]) => api.put<{ addons: string[] }>(`${A}/workspaces/${id}/addons`, { addons: next }),
    onSuccess: () => { toast.success("Features updated"); onSaved(); }, onError: (e) => toast.error((e as Error).message),
  });
  const on = new Set(addons); const locked = !editable || demo || save.isPending;
  return (
    <div className="space-y-4">
      {demo && <p className="rounded-lg bg-warning-soft p-3 text-sm text-warning">This is the demo workspace, so it always sees every feature.</p>}
      <Card><CardBody>
        <p className="mb-2 text-sm font-medium">Always on (Starter mode)</p>
        <div className="flex flex-wrap gap-1.5">{BASIC.map((b) => <Badge key={b}>{b}</Badge>)}</div>
      </CardBody></Card>
      <div className="flex flex-wrap items-center gap-2">
        <p className="mr-auto text-sm text-fg-muted">{demo ? "All add-ons on" : `${on.size} of ${packs.length} add-ons on`}. The owner gets an alert when you turn one on.</p>
        {editable && !demo && <><Button size="sm" variant="secondary" disabled={locked || on.size === packs.length} onClick={() => setConfirm("all")}>Turn everything on</Button>
          <Button size="sm" variant="secondary" disabled={locked || !on.size} onClick={() => setConfirm("starter")}>Back to Starter</Button></>}
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        {packs.map((p) => (
          <Card key={p.key} data-pack={p.key}><CardBody className="flex items-start gap-3">
            <div className="min-w-0 flex-1">
              <p className="flex flex-wrap items-center gap-2 font-medium">{p.name}{p.setup && <Badge tone="outline">Needs setup</Badge>}</p>
              <p className="mt-1 text-sm text-fg-muted">{p.description}</p>
            </div>
            <Switch checked={demo || on.has(p.key)} disabled={locked} aria-label={p.name} onCheckedChange={(v) => save.mutate(v ? [...addons, p.key] : addons.filter((k) => k !== p.key))} />
          </CardBody></Card>
        ))}
      </div>
      <ConfirmDialog open={!!confirm} onOpenChange={(o) => !o && setConfirm(null)}
        title={confirm === "all" ? "Turn every add-on on?" : "Back to Starter?"}
        description={confirm === "all" ? "This workspace will see every page and setting." : "Every add-on is hidden again. Nothing is deleted; it all comes back when you turn a pack on."}
        confirmLabel={confirm === "all" ? "Turn everything on" : "Back to Starter"}
        onConfirm={() => save.mutateAsync(confirm === "all" ? packs.map((p) => p.key) : [])} />
    </div>
  );
}
