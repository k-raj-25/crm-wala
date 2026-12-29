"use client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Upload } from "lucide-react";
import Link from "next/link";
import { useRef } from "react";
import { Button, Card, CardHeader, ColumnsTable, EmptyState, ErrorState, SkeletonRows, Table, TBody, TD, TH, THead, TR, cn, formatDate, useToast } from "@crm/ui";
import { PageHeader, Stat } from "@/components/bits";
import { A, api } from "@/lib/api";
import { useCan } from "@/lib/hooks";

type Overview = { total: number; updated_at: string | null; companies: { id: string; name: string; opened: number; people: number; last_opened_at: string; limit: number }[] };

export default function Page() {
  const q = useQuery({ queryKey: ["database"], queryFn: () => api.get<Overview>(`${A}/database`) });
  const can = useCan(); const toast = useToast(); const qc = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const upload = useMutation({
    mutationFn: (file: File) => { const form = new FormData(); form.append("file", file); return api.upload<{ added: number; updated: number; total: number }>(`${A}/database/upload`, form); },
    onSuccess: (r) => { toast.success(`${r.added} projects added, ${r.updated} updated`, `The Database now has ${r.total} projects.`); qc.invalidateQueries({ queryKey: ["database"] }); },
    onError: (e) => toast.error("The file wasn't loaded", (e as Error).message),
  });
  return (
    <>
      <PageHeader title="Project database" description="The projects every workspace sees on its Database page. Upload the Excel file again to add or update projects; nothing is deleted."
        actions={can() && <><input ref={input} type="file" accept=".xlsx" hidden onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) upload.mutate(f); }} />
          <Button loading={upload.isPending} onClick={() => input.current?.click()}><Upload /> Upload Excel</Button></>} />
      {q.isError ? <ErrorState kind="unavailable" onRetry={() => q.refetch()} /> : (
        <>
          <div className="mb-4 grid gap-4 sm:grid-cols-2"><Stat label="Projects" value={q.data?.total} loading={q.isLoading} /><Stat label="Last upload" value={q.data?.updated_at ? formatDate(q.data.updated_at) : "Never"} loading={q.isLoading} /></div>
          <Card className="overflow-x-auto">
            <CardHeader title="Who opens the most projects" description="Different projects each company opened in the last 30 days. You get an email when a company or a person reaches a limit." actions={<Button size="sm" variant="secondary" asChild><Link href="/settings">Change limits</Link></Button>} className="pb-3" />
            {q.isLoading ? <div className="p-4"><SkeletonRows rows={5} /></div> : !q.data?.companies.length ? <EmptyState compact title="Nobody has opened a project yet" /> : (
              <ColumnsTable id="admin-database" columns={[{ key: "company", label: "Company", locked: true }, { key: "opened", label: "Projects opened" }, { key: "people", label: "People" }, { key: "last", label: "Last opened" }]}>
                <Table><THead><TR><TH col="company">Company</TH><TH col="opened">Projects opened</TH><TH col="people">People</TH><TH col="last">Last opened</TH></TR></THead>
                  <TBody>{q.data.companies.map((c) => (
                    <TR key={c.id}><TD col="company"><Link href={`/workspaces/${c.id}`} className="font-medium hover:underline">{c.name}</Link></TD>
                      <TD col="opened" className={cn("tabular", c.opened >= c.limit && "font-medium text-danger")}>{c.opened} of {c.limit}</TD><TD col="people" className="tabular">{c.people}</TD><TD col="last">{formatDate(c.last_opened_at)}</TD></TR>))}</TBody></Table>
              </ColumnsTable>)}
          </Card>
        </>
      )}
    </>
  );
}
