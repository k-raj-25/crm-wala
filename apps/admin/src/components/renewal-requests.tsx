"use client";
import { useMutation, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { Button, Card, CardBody, CardHeader, useToast } from "@crm/ui";
import { A, api } from "@/lib/api";
import { useCan } from "@/lib/hooks";

type Req = { id: string; name: string; owner: { name: string; email: string } | null; renewal_phone: string | null; renewal_requested_at: string | null };

/** Clients whose trial ended and who left a phone on "Contact sales to renew". Hidden when there are none. */
export function RenewalRequests() {
  const toast = useToast(); const can = useCan();
  const q = useQuery({ queryKey: ["renewal-requests"], queryFn: () => api.get<Req[]>(`${A}/workspaces`, { status: "renewal", per_page: 50 }) });
  const done = useMutation({
    mutationFn: (id: string) => api.post(`${A}/workspaces/${id}/renewal-contacted`, {}),
    onSuccess: () => { toast.success("Marked contacted"); q.refetch(); }, onError: (e) => toast.error((e as Error).message),
  });
  if (!q.data?.length) return null;
  return (
    <Card className="border-warning"><CardHeader title={`Renewal requests (${q.data.length})`} description="Trial ended and they want to continue. Call them, then extend the trial from the workspace page." />
      <CardBody><ul className="divide-y divide-border">{q.data.map((w) => (
        <li key={w.id} className="flex flex-wrap items-center gap-3 py-2.5 text-sm">
          <div className="min-w-0 flex-1"><Link href={`/workspaces/${w.id}`} className="font-medium hover:underline">{w.name}</Link>
            <p className="text-fg-muted">{w.owner ? `${w.owner.name} · ${w.owner.email}` : ""}{w.renewal_requested_at && ` · asked ${new Date(w.renewal_requested_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })}`}</p></div>
          {w.renewal_phone && <a href={`tel:${w.renewal_phone}`} className="tabular font-medium text-primary">{w.renewal_phone}</a>}
          {can("support", "finance") && <Button size="sm" variant="secondary" loading={done.isPending && done.variables === w.id} onClick={() => done.mutate(w.id)}>Mark contacted</Button>}
        </li>))}</ul></CardBody></Card>
  );
}
