"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { FileText, Megaphone, Plus, Settings2, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import * as React from "react";
import {
  Badge, Button, Card, Dialog, DialogContent, DialogFooter, EmptyState, ErrorState, Field, Input, NativeSelect, Progress, Segmented, Skeleton, formatDate, useToast,
} from "@crm/ui";
import { TagInput } from "@/components/forms/fields";
import { PageContainer, PageHeader } from "@/components/shell/page";
import { api } from "@/lib/api";
import { OVERVIEW_KEY, QUALITY, StatusBadge, hourLabel, nf, pct, tierLabel, useOverview, type Campaign, type CampaignSettings, type Overview } from "./shared";

type View = "all" | "active" | "drafts" | "finished";

/** WhatsApp is connected and healthy, or a plain line on what's wrong. */
export function ConnectionStrip({ o }: { o: Overview }) {
  const q = o.health?.quality ? QUALITY[o.health.quality] : null;
  const tier = tierLabel(o.health?.limit_tier ?? null);
  const s = o.settings;
  return (
    <div className="mb-5 grid gap-3 sm:grid-cols-3">
      <div className="rounded-xl border border-border px-4 py-3">
        <p className="text-xs text-fg-muted">Sent today</p>
        <p className="mt-0.5 text-lg font-semibold tabular">{nf(o.sent_today)} <span className="text-sm font-normal text-fg-muted">of {nf(s.daily_limit)}</span></p>
        <Progress className="mt-2" value={o.sent_today} max={s.daily_limit} tone={o.sent_today >= s.daily_limit ? "warning" : "primary"} label="Today's limit used" />
      </div>
      <div className="rounded-xl border border-border px-4 py-3">
        <p className="text-xs text-fg-muted">Sending hours</p>
        <p className="mt-0.5 text-lg font-semibold">{s.quiet_start === 0 && s.quiet_end === 24 ? "All day" : `${hourLabel(s.quiet_start)} to ${hourLabel(s.quiet_end)}`}</p>
        <p className="text-xs text-fg-subtle">{o.quiet_now ? "Quiet now: campaigns wait until the window opens" : "Open now"}</p>
      </div>
      <div className="rounded-xl border border-border px-4 py-3">
        <p className="text-xs text-fg-muted">WhatsApp number</p>
        <p className="mt-0.5 flex flex-wrap items-center gap-2 text-sm font-medium"><span className="truncate">{o.account_label}</span></p>
        <p className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-fg-subtle">
          <ShieldCheck className="size-3.5" />Quality {q ? <Badge tone={q.tone}>{q.label}</Badge> : "not reported"}{tier && <span className="min-w-0">· Meta allows {tier}</span>}
        </p>
      </div>
    </div>
  );
}

export function CampaignsPage() {
  const router = useRouter(); const toast = useToast();
  const [view, setView] = React.useState<View>("all");
  const [settings, setSettings] = React.useState(false); const [creating, setCreating] = React.useState(false);
  const ov = useOverview();
  const list = useQuery({ queryKey: ["wa-campaigns", "list", view], enabled: !!ov.data?.connected, refetchInterval: (q) => (q.state.data?.some((c) => c.status === "sending") ? 5_000 : false),
    queryFn: () => api.get<Campaign[]>("/api/v1/wa-campaigns/campaigns", { view: view === "all" ? undefined : view }) });
  const create = async () => {
    setCreating(true);
    try { const c = await api.post<Campaign>("/api/v1/wa-campaigns/campaigns", { name: `Campaign ${formatDate(new Date().toISOString())}` }); router.push(`/app/campaigns/${c.id}`); }
    catch (e) { toast.error("Couldn't start a campaign", (e as Error).message); setCreating(false); }
  };
  const o = ov.data;
  return (
    <PageContainer>
      <PageHeader title="Campaigns" description="Send one WhatsApp message to many buyers at once: new launches, offers, price changes. Replies land in each buyer's chat."
        actions={o?.connected && <>
          <Button variant="ghost" onClick={() => setSettings(true)}><Settings2 /> Settings</Button>
          <Button variant="secondary" asChild><Link href="/app/campaigns/templates"><FileText /> Templates</Link></Button>
          <Button onClick={create} loading={creating}><Plus /> New campaign</Button>
        </>} />
      {ov.isError ? <ErrorState onRetry={() => ov.refetch()} description={(ov.error as Error).message} /> : !o ? <Skeleton className="h-72 rounded-2xl" /> : !o.connected ? (
        <Card><EmptyState icon={<Megaphone />} title="Connect WhatsApp first" description="Campaigns go out from your WhatsApp Business number. Connect it in Integrations, then come back here."
          action={<Button asChild><Link href="/app/integrations?connect=whatsapp">Open Integrations</Link></Button>} /></Card>
      ) : <>
        <ConnectionStrip o={o} />
        <div className="mb-4"><Segmented value={view} onChange={setView} options={[{ value: "all", label: "All" }, { value: "active", label: "Running" }, { value: "drafts", label: "Drafts" }, { value: "finished", label: "Finished" }]} /></div>
        {list.isError ? <ErrorState onRetry={() => list.refetch()} /> : !list.data ? <Skeleton className="h-60 rounded-2xl" /> : !list.data.length ? (
          <Card><EmptyState icon={<Megaphone />} title={view === "all" ? "No campaigns yet" : "Nothing here"}
            description="Write a template, pick who gets it, and send it now or at a time you choose. Only buyers who allowed WhatsApp offers (or enquired recently, if you choose) get it."
            action={<Button onClick={create} loading={creating}><Plus /> New campaign</Button>}
            secondary={<Button variant="ghost" asChild><Link href="/app/campaigns/templates">Write a template</Link></Button>} /></Card>
        ) : (
          <Card className="overflow-hidden"><ul className="divide-y divide-border">{list.data.map((c) => <Row key={c.id} c={c} />)}</ul></Card>
        )}
      </>}
      {o && <SettingsDialog open={settings} onOpenChange={setSettings} s={o.settings} />}
    </PageContainer>
  );
}

function Row({ c }: { c: Campaign }) {
  const n = c.counts;
  const when = c.status === "scheduled" && c.scheduled_at ? `Goes out ${formatDate(c.scheduled_at, "datetime")}` : c.finished_at ? `Finished ${formatDate(c.finished_at, "datetime")}`
    : c.started_at ? `Started ${formatDate(c.started_at, "datetime")}` : `Created ${formatDate(c.created_at)}`;
  return (
    <li>
      <Link href={`/app/campaigns/${c.id}`} className="grid gap-3 px-4 py-3.5 hover:bg-surface-hover sm:grid-cols-[1fr_auto] sm:items-center sm:px-5">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2"><p translate="no" className="truncate font-medium">{c.name}</p><StatusBadge status={c.status} /></div>
          <p className="mt-0.5 truncate text-xs text-fg-muted">{c.template ? <span translate="no">{c.template.name.replace(/_/g, " ")}</span> : "No template yet"} · {when}</p>
        </div>
        {n && n.total > 0 ? (
          <div className="grid grid-cols-4 gap-3 text-right text-xs sm:w-[360px]">
            <Num label="People" v={nf(n.total)} /><Num label="Sent" v={nf(n.sent)} /><Num label="Read" v={`${pct(n.read, n.sent)}%`} /><Num label="Replied" v={nf(n.replied)} />
          </div>
        ) : <span className="text-xs text-fg-subtle">{c.status === "draft" ? "Not sent yet" : ""}</span>}
      </Link>
    </li>
  );
}
const Num = ({ label, v }: { label: string; v: string }) => <div className="min-w-0"><p className="text-fg-subtle">{label}</p><p className="text-sm font-semibold tabular text-fg">{v}</p></div>;

const LIMITS = [100, 250, 500, 1000, 2000, 5000, 10000];

export function SettingsDialog({ open, onOpenChange, s }: { open: boolean; onOpenChange: (o: boolean) => void; s: CampaignSettings }) {
  const qc = useQueryClient(); const toast = useToast();
  const [f, setF] = React.useState(s); const [busy, setBusy] = React.useState(false);
  React.useEffect(() => { if (open) setF(s); }, [open, s]);
  const set = (ch: Partial<CampaignSettings>) => setF((x) => ({ ...x, ...ch }));
  const save = async () => {
    setBusy(true);
    try {
      const r = await api.put<Overview>("/api/v1/wa-campaigns/settings", { daily_limit: f.daily_limit, quiet_start: f.quiet_start, quiet_end: f.quiet_end, gap_days: f.gap_days,
        exclude_tags: f.exclude_tags, price_marketing: Number(f.price_marketing), price_utility: Number(f.price_utility), gst: Number(f.gst) });
      qc.setQueryData(OVERVIEW_KEY, r); qc.invalidateQueries({ queryKey: ["wa-campaigns"] }); toast.success("Campaign settings saved"); onOpenChange(false);
    } catch (e) { toast.error("Couldn't save", (e as Error).message); } finally { setBusy(false); }
  };
  const hours = Array.from({ length: 25 }, (_, h) => h);
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title="Campaign settings" description="These apply to every campaign. Messages over the daily limit or outside sending hours wait and go out next time.">
        <div className="space-y-4">
          <Field label="Most messages a day" hint="Across all campaigns, counted in your time zone. Keep it within the limit Meta gives your number.">
            <NativeSelect value={String(f.daily_limit)} onChange={(e) => set({ daily_limit: Number(e.target.value) })}>
              {[...new Set([...LIMITS, f.daily_limit])].sort((a, b) => a - b).map((n) => <option key={n} value={n}>{nf(n)} a day</option>)}
            </NativeSelect>
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Send from"><NativeSelect value={String(f.quiet_start)} onChange={(e) => set({ quiet_start: Number(e.target.value) })}>{hours.slice(0, 24).map((h) => <option key={h} value={h}>{hourLabel(h)}</option>)}</NativeSelect></Field>
            <Field label="Until"><NativeSelect value={String(f.quiet_end)} onChange={(e) => set({ quiet_end: Number(e.target.value) })}>{hours.slice(1).map((h) => <option key={h} value={h}>{h === 24 ? "Midnight" : hourLabel(h)}</option>)}</NativeSelect></Field>
          </div>
          <Field label="Leave a gap between campaigns" hint="Someone who got any campaign this recently is left out of the next one, so nobody feels spammed.">
            <NativeSelect value={String(f.gap_days)} onChange={(e) => set({ gap_days: Number(e.target.value) })}>
              {[0, 1, 3, 7, 14, 30].map((n) => <option key={n} value={n}>{n === 0 ? "No gap" : `${n} ${n === 1 ? "day" : "days"}`}</option>)}
            </NativeSelect>
          </Field>
          <Field label="Never send to these tags" hint="New campaigns start with these left out; you can change it per campaign."><TagInput value={f.exclude_tags} onChange={(v) => set({ exclude_tags: v })} /></Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Meta's price per offer message (₹)" hint="India, before GST. GST is added on top in the cost estimate."><Input inputMode="decimal" value={String(f.price_marketing)} onChange={(e) => set({ price_marketing: e.target.value.replace(/[^\d.]/g, "") as unknown as number })} /></Field>
            <Field label="Per update message (₹)" hint="Utility templates."><Input inputMode="decimal" value={String(f.price_utility)} onChange={(e) => set({ price_utility: e.target.value.replace(/[^\d.]/g, "") as unknown as number })} /></Field>
          </div>
          <Field label="GST on Meta's price (%)" hint="Meta adds this on its bill. Cost estimates show the total with GST and the price before it. India is 18%; use 0 to see prices before GST only.">
            <Input inputMode="decimal" value={String(f.gst)} onChange={(e) => set({ gst: e.target.value.replace(/[^\d.]/g, "") as unknown as number })} />
          </Field>
        </div>
        <DialogFooter><Button variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button><Button onClick={save} loading={busy}>Save</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
