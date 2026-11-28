"use client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, CheckCircle2, ExternalLink, FileUp, Pencil, Plus, RefreshCw, Trash2, Undo2, Unplug, Wallet, Zap } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import * as React from "react";
import {
  Badge, Button, Card, CardBody, CardHeader, ConfirmDialog, EmptyState, ErrorState, Field, Input, NativeSelect, Skeleton, Tabs, TabsContent, TabsList, TabsTrigger, cn, formatMoney,
  formatNumber, timeAgo, useToast,
} from "@crm/ui";
import { PageContainer, PageHeader } from "@/components/shell/page";
import { api } from "@/lib/api";
import { label as sourceLabel } from "@/lib/constants";
import { useAccess } from "@/lib/queries";
import {
  BudgetDialog, ImportDialog, ORIGIN, PlatformDialog, SpendDialog, num, platformColor, rangeLabel, useInvalidateMarketing, usePlatforms, type Budget, type MarketingSettings, type Platform, type Spend,
} from "./marketing-shared";

const TABS = ["spend", "budgets", "platforms", "connections"] as const;
type Tab = (typeof TABS)[number];

export function MarketingDataPage() {
  const { can, me } = useAccess(); const router = useRouter(); const path = usePathname(); const params = useSearchParams();
  const tab = (TABS as readonly string[]).includes(params.get("tab") ?? "") ? (params.get("tab") as Tab) : "spend";
  const setTab = (v: string) => router.replace(v === "spend" ? path : `${path}?tab=${v}`, { scroll: false });
  const plats = usePlatforms(); const cur = me?.workspace?.currency ?? "INR"; const manage = can("marketing.manage");
  if (me && !can("marketing.read")) return <PageContainer><ErrorState kind="permission" title="Marketing money is for the owner and admins" description="Ask the owner for the “See ad spend, budgets and returns” permission." /></PageContainer>;
  const all = plats.data?.platforms ?? [];
  return (
    <PageContainer>
      <PageHeader title="Marketing data" description="What you spend and plan to spend on each platform. Reports › Marketing & ROI adds your CRM's leads, visits and sales to it."
        back={<Button variant="link" asChild className="mb-2 text-fg-muted"><Link href="/app/reports"><ArrowLeft /> Reports</Link></Button>} />
      <Tabs value={tab} onValueChange={setTab}>
        <TabsList><TabsTrigger value="spend">Spend</TabsTrigger><TabsTrigger value="budgets">Budgets</TabsTrigger><TabsTrigger value="platforms">Platforms</TabsTrigger><TabsTrigger value="connections">Connections</TabsTrigger></TabsList>
        {plats.isError ? <ErrorState kind="unavailable" onRetry={() => plats.refetch()} /> : !plats.data ? <Skeleton className="mt-4 h-64" /> : <>
          <TabsContent value="spend" className="mt-4"><SpendTab platforms={all} cur={cur} manage={manage} /></TabsContent>
          <TabsContent value="budgets" className="mt-4"><BudgetsTab platforms={all} cur={cur} manage={manage} /></TabsContent>
          <TabsContent value="platforms" className="mt-4"><PlatformsTab platforms={all} manage={manage} /></TabsContent>
          <TabsContent value="connections" className="mt-4"><ConnectionsTab manage={manage} /></TabsContent>
        </>}
      </Tabs>
    </PageContainer>
  );
}

function SpendTab({ platforms, cur, manage }: { platforms: Platform[]; cur: string; manage: boolean }) {
  const toast = useToast(); const refresh = useInvalidateMarketing();
  const [pid, setPid] = React.useState(""); const [page, setPage] = React.useState(1);
  const [edit, setEdit] = React.useState<Partial<Spend> | null>(null); const [open, setOpen] = React.useState<null | "spend" | "import">(null);
  const [del, setDel] = React.useState<Spend | null>(null);
  const q = useQuery({ queryKey: ["marketing", "spend", pid, page], placeholderData: (x) => x, queryFn: () => api.page<Spend>("/api/v1/marketing/spend", { platform_id: pid || undefined, page, per_page: 50 }) });
  const rows = q.data?.data ?? []; const meta = q.data?.meta;
  const undo = async (batch: string) => { const r = await api.delete(`/api/v1/marketing/spend?batch=${batch}`) as unknown as { data?: { deleted: number } }; refresh(); toast.success("Import removed", r?.data ? `${r.data.deleted} entries deleted.` : undefined); };
  return (
    <Card>
      <CardHeader title="Spend entries" description="One line per platform, dates and campaign. Typing the same platform, dates and campaign again updates that line."
        actions={manage ? <div className="flex gap-2"><Button size="sm" onClick={() => { setEdit(null); setOpen("spend"); }}><Plus /> Add spend</Button><Button size="sm" variant="secondary" onClick={() => setOpen("import")}><FileUp /> Import</Button></div> : undefined} />
      <CardBody>
        <div className="mb-3 flex flex-wrap items-center gap-2"><NativeSelect className="h-8 w-56 text-[0.8125rem]" value={pid} onChange={(e) => { setPid(e.target.value); setPage(1); }} aria-label="Platform"><option value="">All platforms</option>{platforms.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</NativeSelect>{meta && <span className="text-xs text-fg-subtle">{formatNumber(meta.total)} entries</span>}</div>
        {q.isLoading ? <Skeleton className="h-40" /> : !rows.length ? <EmptyState compact icon={<Wallet />} title="No spend added yet" description="Type in what you spent, import a report from Meta, Google or a portal, or connect Meta Ads under Connections." /> : (
          <div className="overflow-x-auto rounded-lg border border-border">
            <table className="w-full min-w-[820px] text-[0.8125rem]">
              <thead className="bg-surface-solid text-left text-xs text-fg-subtle"><tr><th className="px-3 py-2 font-medium">Dates</th><th className="px-3 py-2 font-medium">Platform</th><th className="px-3 py-2 font-medium">Campaign</th><th className="px-3 py-2 text-right font-medium">Spent</th><th className="px-3 py-2 text-right font-medium">Impressions</th><th className="px-3 py-2 text-right font-medium">Clicks</th><th className="px-3 py-2 text-right font-medium">Messages</th><th className="px-3 py-2 text-right font-medium">Leads</th><th className="px-3 py-2 font-medium">From</th><th className="px-2 py-2" /></tr></thead>
              <tbody>{rows.map((r) => (
                <tr key={r.id} className="border-t border-border">
                  <td className="whitespace-nowrap px-3 py-2">{rangeLabel(r.start_date, r.end_date)}</td>
                  <td className="max-w-[180px] px-3 py-2" title={r.platform}><span className="flex items-center gap-1.5"><span className="size-2 shrink-0 rounded-full" style={{ background: platformColor(platforms, platforms.find((p) => p.id === r.platform_id)?.key ?? "") }} /><span className="truncate">{r.platform}</span></span></td>
                  <td className="max-w-[220px] truncate px-3 py-2 text-fg-muted" title={r.note ?? undefined}>{r.campaign || "—"}</td>
                  <td className="tabular whitespace-nowrap px-3 py-2 text-right">{r.amount == null ? <span className="text-fg-subtle">Not added</span> : formatMoney(r.amount, cur)}</td>
                  <td className="tabular px-3 py-2 text-right">{num(r.impressions)}</td><td className="tabular px-3 py-2 text-right">{num(r.clicks)}</td><td className="tabular px-3 py-2 text-right">{num(r.messages)}</td><td className="tabular px-3 py-2 text-right">{num(r.platform_leads)}</td>
                  <td className="px-3 py-2 text-xs text-fg-muted"><span className="whitespace-nowrap">{ORIGIN[r.origin] ?? r.origin}</span>{r.import_batch && manage && <button className="flex items-center gap-0.5 whitespace-nowrap text-primary hover:underline" onClick={() => undo(r.import_batch!)} title="Remove every entry this import added"><Undo2 className="size-3" />Undo import</button>}</td>
                  <td className="whitespace-nowrap px-2 py-2 text-right">{manage && <><Button variant="ghost" size="icon-xs" aria-label="Change" onClick={() => { setEdit(r); setOpen("spend"); }}><Pencil /></Button><Button variant="ghost" size="icon-xs" aria-label="Delete" onClick={() => setDel(r)}><Trash2 /></Button></>}</td>
                </tr>))}</tbody>
            </table>
          </div>
        )}
        {meta && meta.pages > 1 && <div className="mt-3 flex items-center justify-end gap-2 text-sm"><Button size="sm" variant="secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button><span className="text-fg-muted">Page {page} of {meta.pages}</span><Button size="sm" variant="secondary" disabled={page >= meta.pages} onClick={() => setPage(page + 1)}>Next</Button></div>}
      </CardBody>
      <SpendDialog open={open === "spend"} onOpenChange={(o) => setOpen(o ? "spend" : null)} platforms={platforms} currency={cur} initial={edit} />
      <ImportDialog open={open === "import"} onOpenChange={(o) => setOpen(o ? "import" : null)} platforms={platforms} currency={cur} />
      <ConfirmDialog open={!!del} onOpenChange={(o) => !o && setDel(null)} title="Delete this entry?" description={del ? `${del.platform}, ${rangeLabel(del.start_date, del.end_date)}${del.campaign ? `, ${del.campaign}` : ""}. Reports stop counting it.` : ""} confirmLabel="Delete"
        onConfirm={async () => { await api.delete(`/api/v1/marketing/spend/${del!.id}`); refresh(); setDel(null); }} />
    </Card>
  );
}

function BudgetsTab({ platforms, cur, manage }: { platforms: Platform[]; cur: string; manage: boolean }) {
  const refresh = useInvalidateMarketing();
  const [edit, setEdit] = React.useState<Budget | null>(null); const [open, setOpen] = React.useState(false); const [del, setDel] = React.useState<Budget | null>(null);
  const q = useQuery({ queryKey: ["marketing", "budgets"], queryFn: () => api.get<Budget[]>("/api/v1/marketing/budgets") });
  return (
    <Card>
      <CardHeader title="Budgets" description="What you plan to spend on each platform. Reports count the part of a budget that falls in the dates you pick." actions={manage ? <Button size="sm" onClick={() => { setEdit(null); setOpen(true); }}><Plus /> Set budget</Button> : undefined} />
      <CardBody>
        {q.isLoading ? <Skeleton className="h-32" /> : !q.data?.length ? <EmptyState compact icon={<Wallet />} title="No budgets yet" description="Set a monthly budget for a platform to see what's spent and what's left." /> : (
          <ul className="divide-y divide-border">{q.data.map((b) => (
            <li key={b.id} className="flex flex-wrap items-center justify-between gap-3 py-2.5 text-sm">
              <span className="flex min-w-0 items-center gap-2"><span className="size-2.5 rounded-full" style={{ background: platformColor(platforms, platforms.find((p) => p.id === b.platform_id)?.key ?? "") }} /><span className="font-medium">{b.platform}</span><span className="text-fg-muted">{rangeLabel(b.start_date, b.end_date)}</span>{b.note && <span className="truncate text-xs text-fg-subtle">{b.note}</span>}</span>
              <span className="flex items-center gap-2"><span className="tabular font-semibold">{formatMoney(b.amount, cur)}</span>{manage && <><Button variant="ghost" size="icon-xs" aria-label="Change" onClick={() => { setEdit(b); setOpen(true); }}><Pencil /></Button><Button variant="ghost" size="icon-xs" aria-label="Delete" onClick={() => setDel(b)}><Trash2 /></Button></>}</span>
            </li>))}</ul>
        )}
      </CardBody>
      <BudgetDialog open={open} onOpenChange={setOpen} platforms={platforms} initial={edit} />
      <ConfirmDialog open={!!del} onOpenChange={(o) => !o && setDel(null)} title="Delete this budget?" description={del ? `${del.platform}, ${rangeLabel(del.start_date, del.end_date)}.` : ""} confirmLabel="Delete"
        onConfirm={async () => { await api.delete(`/api/v1/marketing/budgets/${del!.id}`); refresh(); setDel(null); }} />
    </Card>
  );
}

function PlatformsTab({ platforms, manage }: { platforms: Platform[]; manage: boolean }) {
  const toast = useToast(); const refresh = useInvalidateMarketing();
  const [edit, setEdit] = React.useState<Platform | null>(null); const [open, setOpen] = React.useState(false); const [del, setDel] = React.useState<{ p: Platform; n: number } | null>(null);
  const taken = Object.fromEntries(platforms.flatMap((p) => p.lead_sources.map((s) => [s, p.id])));
  const tryDelete = async (p: Platform) => {
    try { await api.delete(`/api/v1/marketing/platforms/${p.id}`); refresh(); toast.success(`${p.name} deleted`); }
    catch (e) { const err = e as Error & { details?: { entries?: number } }; if (err.details?.entries) setDel({ p, n: err.details.entries }); else toast.error("Couldn't delete", err.message); }
  };
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader title="Platforms" description="Where your enquiries come from. A lead counts for a platform when its Source is one of the platform's sources." actions={manage ? <Button size="sm" onClick={() => { setEdit(null); setOpen(true); }}><Plus /> Add platform</Button> : undefined} />
        <CardBody>
          <ul className="divide-y divide-border">{platforms.map((p) => (
            <li key={p.id} className={cn("flex flex-wrap items-center justify-between gap-3 py-3", !p.active && "opacity-60")}>
              <div className="min-w-0">
                <p className="flex items-center gap-2 text-sm font-semibold"><span className="size-2.5 rounded-full" style={{ background: platformColor(platforms, p.key) }} />{p.name}<Badge tone="neutral">{p.kind_label}</Badge>{!p.active && <Badge tone="outline">Hidden from Reports</Badge>}</p>
                <p className="mt-1 text-xs text-fg-muted">Leads from: {p.lead_sources.length ? p.lead_sources.map(sourceLabel).join(", ") : <span className="text-warning">no sources yet, so no leads count for it</span>}</p>
              </div>
              {manage && <div className="flex gap-1"><Button size="sm" variant="secondary" onClick={() => { setEdit(p); setOpen(true); }}><Pencil /> Change</Button><Button size="icon-sm" variant="ghost" aria-label={`Delete ${p.name}`} onClick={() => tryDelete(p)}><Trash2 /></Button></div>}
            </li>))}</ul>
        </CardBody>
      </Card>
      <RevenueSetting manage={manage} />
      <PlatformDialog open={open} onOpenChange={setOpen} initial={edit} taken={taken} />
      <ConfirmDialog open={!!del} onOpenChange={(o) => !o && setDel(null)} title={`Delete ${del?.p.name ?? ""}?`} description={`It has ${del?.n ?? 0} spend or budget entries, which are deleted with it. To keep them, hide the platform instead (Change › Show it in Reports).`} confirmLabel="Delete platform and entries"
        onConfirm={async () => { await api.delete(`/api/v1/marketing/platforms/${del!.p.id}?confirm=1`); refresh(); setDel(null); }} />
    </div>
  );
}

function RevenueSetting({ manage }: { manage: boolean }) {
  const toast = useToast(); const qc = useQueryClient();
  const q = useQuery({ queryKey: ["marketing", "settings"], queryFn: () => api.get<MarketingSettings>("/api/v1/marketing/settings") });
  const [basis, setBasis] = React.useState<MarketingSettings["revenue_basis"]>("deal_value"); const [pct, setPct] = React.useState("2");
  React.useEffect(() => { if (q.data) { setBasis(q.data.revenue_basis); setPct(String(q.data.commission_pct)); } }, [q.data]);
  const save = useMutation({ mutationFn: () => api.put<MarketingSettings>("/api/v1/marketing/settings", { revenue_basis: basis, commission_pct: Number(pct) || 0 }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["marketing"] }); toast.success("Saved", "Reports now use this for revenue and returns."); }, onError: (e) => toast.error("Couldn't save", (e as Error).message) });
  return (
    <Card>
      <CardHeader title="What counts as revenue" description="Brokers usually earn a commission, not the flat's full price. Pick what Reports should compare your spend with." />
      <CardBody>
        <div className="flex flex-wrap items-end gap-3">
          <Field label="Revenue is"><NativeSelect value={basis} onChange={(e) => setBasis(e.target.value as MarketingSettings["revenue_basis"])} disabled={!manage}><option value="deal_value">The full value of each sale</option><option value="commission">My commission on each sale</option></NativeSelect></Field>
          {basis === "commission" && <Field label="Commission %"><Input className="w-28" inputMode="decimal" value={pct} onChange={(e) => setPct(e.target.value)} disabled={!manage} /></Field>}
          {manage && <Button onClick={() => save.mutate()} loading={save.isPending}>Save</Button>}
        </div>
      </CardBody>
    </Card>
  );
}

type Conn = { provider: string; name: string; status: string; account: string | null; last_synced_at: string | null; last_error: string | null; config: Record<string, unknown>; available: boolean; note?: string | null };

function ConnectionsTab({ manage }: { manage: boolean }) {
  const toast = useToast(); const refresh = useInvalidateMarketing();
  const q = useQuery({ queryKey: ["marketing", "connections"], queryFn: () => api.get<{ connections: Conn[] }>("/api/v1/marketing/connections") });
  const [meta, setMeta] = React.useState({ ad_account_id: "", access_token: "" }); const [prop, setProp] = React.useState("");
  const [busy, setBusy] = React.useState<string | null>(null); const [err, setErr] = React.useState<Record<string, string>>({});
  const [drop, setDrop] = React.useState<Conn | null>(null);
  const run = async (key: string, fn: () => Promise<unknown>, ok: string) => {
    setBusy(key); setErr((e) => ({ ...e, [key.split(":")[0]]: "" }));
    try { const r = await fn() as { result?: { rows?: number } }; refresh(); toast.success(ok, r?.result?.rows != null ? `${formatNumber(r.result.rows)} day-and-campaign rows brought in.` : undefined); }
    catch (e) { setErr((x) => ({ ...x, [key.split(":")[0]]: (e as Error).message })); } finally { setBusy(null); }
  };
  if (q.isError) return <ErrorState kind="unavailable" onRetry={() => q.refetch()} />;
  if (!q.data) return <Skeleton className="h-48" />;
  const by = Object.fromEntries(q.data.connections.map((c) => [c.provider, c]));
  const m = by.meta_ads; const ga = by.google_analytics;
  const state = (c?: Conn) => !c || c.status === "not_connected" ? <Badge tone="neutral">Not connected</Badge> : c.status === "connected" ? <Badge tone="success" dot>Connected</Badge> : <Badge tone="danger" dot>{c.status === "reconnect" ? "Needs reconnecting" : "Sync problem"}</Badge>;
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card>
        <CardHeader title="Meta Ads (Facebook & Instagram)" description="Every day, brings each campaign's spend, impressions, link clicks, leads and messaging chats into Reports." actions={state(m)} />
        <CardBody className="space-y-3">
          {m?.status === "connected" || m?.status === "error" || m?.status === "reconnect" ? (
            <>
              <p className="text-sm">Ad account <span className="font-semibold">{m.account}</span>{m.last_synced_at && <span className="text-fg-muted"> · last brought in {timeAgo(m.last_synced_at)}</span>}</p>
              {m.last_error && <p className="rounded-lg bg-danger-soft p-2.5 text-sm text-danger">{m.last_error}</p>}
              {manage && <div className="flex flex-wrap gap-2"><Button size="sm" variant="secondary" loading={busy === "meta:sync"} onClick={() => run("meta:sync", () => api.post("/api/v1/marketing/connections/meta_ads/sync"), "Meta Ads is up to date")}><RefreshCw /> Bring in now</Button><Button size="sm" variant="ghost" onClick={() => setDrop(m)}><Unplug /> Disconnect</Button></div>}
            </>
          ) : manage ? (
            <>
              <ol className="list-decimal space-y-1 pl-5 text-sm text-fg-muted">
                <li>In Meta Business Settings, open <span className="font-medium text-fg">Users › System users</span>, add one, and give it your ad account with “View performance”.</li>
                <li>Press <span className="font-medium text-fg">Generate new token</span>, tick <span className="font-mono text-xs">ads_read</span>, and copy it.</li>
                <li>Copy the ad account ID from Ads Manager (the number after “act_”).</li>
              </ol>
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Ad account ID"><Input value={meta.ad_account_id} onChange={(e) => setMeta({ ...meta, ad_account_id: e.target.value })} placeholder="123456789012345" /></Field>
                <Field label="Access token"><Input type="password" value={meta.access_token} onChange={(e) => setMeta({ ...meta, access_token: e.target.value })} placeholder="EAAG…" autoComplete="off" /></Field>
              </div>
              {err.meta && <p role="alert" className="text-sm text-danger">{err.meta}</p>}
              <Button loading={busy === "meta"} disabled={!meta.ad_account_id.trim() || !meta.access_token.trim()} onClick={() => run("meta", () => api.post("/api/v1/marketing/connections/meta_ads", meta), "Meta Ads connected")}><Zap /> Connect and bring in the last 30 days</Button>
              <p className="text-xs text-fg-subtle">The token is stored encrypted and only used to read reports. Without connecting, you can still import the CSV that Ads Manager exports.</p>
            </>
          ) : <p className="text-sm text-fg-muted">Not connected. The owner can connect it here.</p>}
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Google Analytics (SEO & website)" description="Every day, brings visits to your website from Google search (organic) into Reports as the SEO platform's clicks." actions={state(ga)} />
        <CardBody className="space-y-3">
          {!ga?.available && ga?.status !== "connected" ? <p className="rounded-lg bg-bg-subtle p-3 text-sm text-fg-muted">{ga?.note ?? "Google sign-in isn't set up on this server yet."} Until then, export the Traffic acquisition report from Google Analytics as CSV and import it with the SEO & website platform picked.</p>
            : ga?.status === "connected" || ga?.status === "error" || ga?.status === "reconnect" ? (
              <>
                <p className="text-sm">Signed in as <span className="font-semibold">{ga.account}</span>{ga.last_synced_at && <span className="text-fg-muted"> · last brought in {timeAgo(ga.last_synced_at)}</span>}</p>
                {ga.last_error && <p className="rounded-lg bg-danger-soft p-2.5 text-sm text-danger">{ga.last_error}</p>}
                {manage && (
                  <div className="flex flex-wrap items-end gap-2">
                    <Field label="GA4 property ID" hint="Admin › Property details"><Input className="w-48" value={prop || String(ga.config.property_id ?? "")} onChange={(e) => setProp(e.target.value)} placeholder="412345678" /></Field>
                    <Button size="sm" loading={busy === "ga:prop"} disabled={!(prop || ga.config.property_id)} onClick={() => run("ga:prop", () => api.put("/api/v1/marketing/connections/google_analytics", { property_id: prop || ga.config.property_id }), "Google Analytics is up to date")}><CheckCircle2 /> Save and bring in</Button>
                    <Button size="sm" variant="ghost" onClick={() => setDrop(ga)}><Unplug /> Disconnect</Button>
                  </div>
                )}
                {err.ga && <p role="alert" className="text-sm text-danger">{err.ga}</p>}
              </>
            ) : manage ? (
              <>
                <p className="text-sm text-fg-muted">Sign in with the Google account that can see your Analytics property. We only ask to read reports.</p>
                {err.ga && <p role="alert" className="text-sm text-danger">{err.ga}</p>}
                <Button loading={busy === "ga"} onClick={async () => { setBusy("ga"); try { const r = await api.post<{ auth_url: string }>("/api/v1/marketing/connections/google_analytics"); window.location.href = r.auth_url; } catch (e) { setErr((x) => ({ ...x, ga: (e as Error).message })); setBusy(null); } }}><ExternalLink /> Sign in with Google</Button>
              </>
            ) : <p className="text-sm text-fg-muted">Not connected. The owner can connect it here.</p>}
        </CardBody>
      </Card>

      <Card className="lg:col-span-2">
        <CardHeader title="Google Ads, 99acres, MagicBricks and others" description="These have no reporting connection the CRM can use yet, so their spend is typed in or imported." />
        <CardBody className="text-sm text-fg-muted">
          <ul className="list-disc space-y-1 pl-5">
            <li><span className="font-medium text-fg">Google Ads:</span> in Google Ads open Campaigns, pick the dates, add the Day segment and press Download › CSV, then import it here.</li>
            <li><span className="font-medium text-fg">99acres:</span> its leads already come in by themselves when 99acres is connected in Integrations. Add the package price as spend for its months.</li>
            <li><span className="font-medium text-fg">MagicBricks, Housing.com, newspapers, hoardings:</span> add each bill as spend for the dates it covers, or keep a monthly sheet and import it.</li>
          </ul>
        </CardBody>
      </Card>
      <ConfirmDialog open={!!drop} onOpenChange={(o) => !o && setDrop(null)} title={`Disconnect ${drop?.name ?? ""}?`} description="New figures stop coming in. What it already brought in stays in Reports, and you can delete it under Spend." confirmLabel="Disconnect"
        onConfirm={async () => { await api.delete(`/api/v1/marketing/connections/${drop!.provider}`); refresh(); setDrop(null); }} />
    </div>
  );
}
