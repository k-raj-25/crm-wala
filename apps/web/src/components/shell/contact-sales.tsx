"use client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Download, Mail, Phone, PhoneCall } from "lucide-react";
import * as React from "react";
import { Button, Card, Field, Input, Skeleton, useToast } from "@crm/ui";
import { api } from "@/lib/api";

type Renewal = { sales: { phone: string; email: string }; phone: string | null; requested_at: string | null };
const KEY = ["workspace-renewal"];

/** Trial ended (no billing for now): how to reach sales, and a phone box. Saving it emails every admin, marked urgent. */
export function ContactSales({ onExport }: { onExport: () => void }) {
  const qc = useQueryClient(); const toast = useToast();
  const q = useQuery({ queryKey: KEY, queryFn: () => api.get<Renewal>("/api/v1/workspace/renewal") });
  const [phone, setPhone] = React.useState<string | null>(null);
  const save = useMutation({
    mutationFn: (p: string) => api.post<Renewal>("/api/v1/workspace/renewal", { phone: p }),
    onSuccess: (r) => { qc.setQueryData(KEY, r); setPhone(null); toast.success("Thanks, we'll call you soon"); },
    onError: (e) => toast.error((e as Error).message),
  });
  const r = q.data; const value = phone ?? r?.phone ?? ""; const valid = value.replace(/\D/g, "").length >= 7;
  return (
    <div className="mx-auto flex min-h-[70dvh] max-w-xl flex-col items-center justify-center px-6 text-center">
      <div className="mb-6 flex size-16 items-center justify-center rounded-2xl bg-primary-soft text-primary [&_svg]:size-7"><PhoneCall /></div>
      <h1 className="text-3xl font-semibold tracking-tight">Your free trial has ended</h1>
      <p className="mt-3 text-lg text-fg-muted">Contact sales to renew. Your data is safe, nothing has been deleted.</p>
      {!r ? <Skeleton className="mt-8 h-40 w-full" /> : <>
        {(r.sales.phone || r.sales.email) && <div className="mt-6 flex flex-wrap justify-center gap-3">
          {r.sales.phone && <Button size="lg" asChild><a href={`tel:${r.sales.phone}`}><Phone /> {r.sales.phone}</a></Button>}
          {r.sales.email && <Button size="lg" variant="secondary" asChild><a href={`mailto:${r.sales.email}?subject=Renew my CRM`}><Mail /> {r.sales.email}</a></Button>}
        </div>}
        <Card className="mt-8 w-full p-5 text-left">
          {r.requested_at && phone === null
            ? <p className="flex items-start gap-2 text-sm"><CheckCircle2 className="mt-0.5 size-4 shrink-0 text-success" /><span>We have your number <b>{r.phone}</b> and will call you soon. <button className="font-medium text-primary underline" onClick={() => setPhone(r.phone ?? "")}>Change number</button></span></p>
            : <form onSubmit={(e) => { e.preventDefault(); if (valid) save.mutate(value); }}>
              {/* hint sits under the row, so the button lines up with the box */}
              <div className="flex flex-wrap items-end gap-3">
                <Field label="Your phone number" className="min-w-0 flex-1"><Input type="tel" autoComplete="tel" value={value} onChange={(e) => setPhone(e.target.value)} placeholder="+91 98765 43210" /></Field>
                <Button type="submit" disabled={!valid} loading={save.isPending}>Ask us to call</Button>
              </div>
              <p className="mt-1.5 text-xs text-fg-subtle">We'll call you to renew.</p>
            </form>}
        </Card>
      </>}
      <Button className="mt-6" variant="ghost" onClick={onExport}><Download /> Export my data</Button>
    </div>
  );
}
