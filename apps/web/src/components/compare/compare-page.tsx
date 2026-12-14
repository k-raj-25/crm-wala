"use client";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { motion } from "framer-motion";
import { Building2, Download, Plus, Scale, Search, Share2, Trash2, X } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import * as React from "react";
import { ApiError, Button, Card, EmptyState, ErrorState, Skeleton, Switch, cn, useTheme, useToast } from "@crm/ui";
import { PageContainer, PageHeader } from "@/components/shell/page";
import { api } from "@/lib/api";
import { MAX_COMPARE, compare, useCompare } from "@/lib/compare";
import { STATUS } from "@/lib/realestate";
import type { UnitStatus } from "@/lib/realestate";
import { CompareHero, ParamBar, ParamRow, PickerLabel, Section, gridCols } from "./compare-layout";
import type { CompareRow } from "./compare-layout";
import { CompareTabs } from "./compare-tabs";
import { FlatPicker } from "./flat-picker";
import { ShareComparison, comparisonPdf } from "./share-dialog";

export type Comparison = {
  flats: { id: string; number: string; title: string; subtitle: string; project_id: string; tower_id: string; status: UnitStatus }[];
  rows: (CompareRow & { group?: string; same: boolean })[];
  sections?: { key: string; title: string }[];
};

export function ComparePage() {
  const list = useCompare();
  const sp = useSearchParams();
  const toast = useToast();
  const { resolved } = useTheme();
  const [picker, setPicker] = React.useState(false);
  const [share, setShare] = React.useState(false);
  const [diffOnly, setDiffOnly] = React.useState(false);
  const [downloading, setDownloading] = React.useState(false);
  const [closed, setClosed] = React.useState<Set<string>>(new Set());
  const [mounted, setMounted] = React.useState(false);
  React.useEffect(() => setMounted(true), []);
  // "New comparison" from the Create menu lands here with ?pick=1: open the search straight away when nothing is picked yet
  React.useEffect(() => { if (mounted && sp.get("pick") && !list.length) setPicker(true); }, [mounted]); // eslint-disable-line react-hooks/exhaustive-deps

  const ids = list.map((f) => f.id);
  const q = useQuery({ queryKey: ["comparison", ids], enabled: ids.length > 0, placeholderData: keepPreviousData, queryFn: () => api.get<Comparison>("/api/v1/comparisons/preview", { ids }), retry: false });
  // a flat that was deleted since it was picked: drop it instead of failing the whole page
  React.useEffect(() => {
    const e = q.error;
    const gone = e instanceof ApiError && e.status === 404 ? (e.details as unknown as { missing?: string[] } | undefined)?.missing : undefined;
    if (Array.isArray(gone)) {
      const missing = new Set(gone);
      compare.set(list.filter((f) => !missing.has(f.id)));
      toast.toast({ tone: "info", title: "A flat in your list no longer exists, so we removed it" });
    }
  }, [q.error]); // eslint-disable-line react-hooks/exhaustive-deps

  const download = async () => {
    setDownloading(true);
    try {
      const f = await comparisonPdf("flats", { unit_ids: ids });
      const url = URL.createObjectURL(f); const a = document.createElement("a"); a.href = url; a.download = f.name; a.click(); setTimeout(() => URL.revokeObjectURL(url), 2000);
    } catch (e) { toast.error((e as Error).message); } finally { setDownloading(false); }
  };

  // keepPreviousData shows the old report while a just-added flat loads; line columns up by id so nothing shifts
  const d = q.data;
  const idx = list.map((f) => d?.flats.findIndex((x) => x.id === f.id) ?? -1);
  const cells = idx.map((i) => (i < 0 ? null : { i }));
  const slot = list.length < MAX_COMPARE && list.length < 4;
  const cols = gridCols(list.length, slot);
  const rows = (d?.rows ?? []).filter((r) => !diffOnly || list.length < 2 || new Set(idx.map((i) => (i < 0 ? null : r.values[i]))).size > 1);
  const sections = d?.sections ?? [{ key: "", title: "Details" }];
  const flatsLabel = list.map((f) => `Flat ${f.number}`).join(", ");
  const toggle = (k: string) => setClosed((c) => { const n = new Set(c); if (n.has(k)) n.delete(k); else n.add(k); return n; });

  return (
    <PageContainer>
      <PageHeader title="Compare flats" tabs={<CompareTabs value="flats" />} />

      {!mounted ? <Skeleton className="h-96" /> : (
        <div className="space-y-4">
          <CompareHero tag="Flat comparison" title={list.length ? list.map((f) => `Flat ${f.number}`).join(" vs ") : "Compare flats side by side"}
            subtitle={list.length ? "Project, size, floor, facing and price for each flat, best values marked." : `Pick up to ${MAX_COMPARE} flats below, or tap Compare on a tower to pick them on the building.`}
            actions={list.length ? <>
              <Button onClick={download} loading={downloading} className="bg-amber-500 text-slate-950 hover:bg-amber-400"><Download /> Export as PDF</Button>
              <Button variant="secondary" onClick={() => setShare(true)}><Share2 /> Share</Button>
            </> : undefined} />

          <div className="z-20 -mx-1 overflow-x-auto sm:sticky sm:top-0 rounded-xl border border-border bg-surface/95 px-4 py-3 shadow-xs backdrop-blur supports-[backdrop-filter]:bg-surface/85">
            <div className="grid min-w-max items-center gap-x-4 gap-y-3 sm:min-w-0" style={cols}>
              <PickerLabel title="Select flats" hint={`Add up to ${MAX_COMPARE} to compare`} />
              {list.map((f, n) => {
                const meta = d?.flats.find((x) => x.id === f.id);
                const s = meta ? STATUS[meta.status] : null;
                return (
                  <motion.div layout key={f.id} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} className="flex min-w-0 items-start gap-2.5 rounded-lg border border-border bg-surface p-2.5">
                    <span className="grid size-7 shrink-0 place-items-center rounded-md bg-bg-subtle text-xs font-semibold text-fg-muted">{n + 1}</span>
                    <div className="min-w-0 flex-1">
                      <Link href={meta ? `/app/projects/${meta.project_id}?tower=${meta.tower_id}&unit=${meta.id}` : "#"} className="block truncate text-sm font-semibold hover:text-primary">Flat {f.number}</Link>
                      <p className="truncate text-xs text-fg-muted">{meta?.subtitle ?? f.where}</p>
                      {s && <span className="mt-1 inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-[0.6875rem] font-semibold" style={{ background: resolved === "dark" ? s.bgDark : s.bg, color: resolved === "dark" ? s.inkDark : s.ink }}><s.icon className="size-3" />{s.label}</span>}
                    </div>
                    <button type="button" onClick={() => compare.remove(f.id)} aria-label={`Remove flat ${f.number}`} className="grid size-7 shrink-0 place-items-center rounded-md text-fg-subtle hover:bg-surface-hover hover:text-fg"><X className="size-4" /></button>
                  </motion.div>
                );
              })}
              {list.length < MAX_COMPARE && <Button variant="secondary" className={cn("justify-start", !slot && "col-span-full sm:col-span-1")} onClick={() => setPicker(true)}><Search /> Find a flat…</Button>}
            </div>
          </div>

          {!list.length ? (
            <Card>
              <EmptyState icon={<Scale />} title="Pick flats to compare" description="Search any flat by number or size, or open a tower and tap Compare to pick flats right on the building."
                action={<Button onClick={() => setPicker(true)}><Plus /> Search flats</Button>} secondary={<Button variant="secondary" asChild><Link href="/app/projects"><Building2 /> Pick from a tower</Link></Button>} />
            </Card>
          ) : q.isError && !d ? <ErrorState kind="unavailable" onRetry={() => q.refetch()} />
          : (
            <div className="overflow-x-auto pb-1">
              <div className="min-w-max space-y-3 sm:min-w-0">
                <ParamBar cols={cols} items={list.map((f) => { const m = d?.flats.find((x) => x.id === f.id); return { key: f.id, name: `Flat ${f.number}`, sub: m?.subtitle ?? f.where }; })} empty={slot ? `Flat ${list.length + 1}` : null} />
                <div className="flex flex-wrap items-center justify-between gap-3 px-1">
                  <label className="flex items-center gap-2.5 text-sm text-fg-muted"><Switch checked={diffOnly} onCheckedChange={setDiffOnly} aria-label="Only show differences" />Only show differences</label>
                  <button type="button" onClick={() => compare.clear()} className="inline-flex items-center gap-1.5 text-sm text-fg-muted hover:text-danger"><Trash2 className="size-4" /> Clear all</button>
                </div>
                {sections.map((sec, si) => {
                  const rs = rows.filter((r) => !sec.key || r.group === sec.key);
                  if (d && !rs.length) return null;
                  return (
                    <Section key={sec.key || "all"} n={si + 1} title={sec.title} open={!closed.has(sec.key)} onToggle={() => toggle(sec.key)}>
                      {!d ? <div className="space-y-3 py-2">{[0, 1, 2].map((k) => <Skeleton key={k} className="h-5" />)}</div>
                        : <div role="table" aria-label={sec.title}>{rs.map((r) => <ParamRow key={r.key} row={r} cols={cols} cells={cells} slot={slot} />)}</div>}
                    </Section>
                  );
                })}
                {d && !rows.length && <Card className="px-4 py-8 text-center text-sm text-fg-muted">These flats are the same on every detail we have.</Card>}
                {list.length === 1 && <p className="px-1 text-sm text-fg-muted">Add at least one more flat to see them side by side. <button type="button" onClick={() => setPicker(true)} className="font-medium text-primary hover:underline">Add flats</button></p>}
              </div>
            </div>
          )}
        </div>
      )}

      <FlatPicker open={picker} onOpenChange={setPicker} />
      <ShareComparison open={share} onOpenChange={setShare} body={{ unit_ids: ids }} label={flatsLabel} />
    </PageContainer>
  );
}
