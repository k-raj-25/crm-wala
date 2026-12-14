"use client";
import { keepPreviousData, useQueries, useQuery } from "@tanstack/react-query";
import { AlertTriangle, Building2, Check, Download, ImageOff, Info, LayoutTemplate, Plus, Scale, Search, Share2, Trash2, X } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import * as React from "react";
import { ApiError, Button, Card, EmptyState, ErrorState, Input, NativeSelect, Skeleton, Spinner, Switch, cn, formatMoneyCompact, useDebounce, useToast } from "@crm/ui";
import { PageContainer, PageHeader } from "@/components/shell/page";
import { navigate } from "@/components/shell/pending-nav";
import { api } from "@/lib/api";
import { useAccess } from "@/lib/queries";
import { DEFAULT_PHOTOS, MAX_SOCIETIES, societyCompare, useSocietyCompare } from "@/lib/compare";
import type { CompareSociety } from "@/lib/compare";
import { where } from "@/lib/realestate";
import type { Project, ProjectMedia, StoredFile } from "@/lib/realestate";
import { CompareHero, ParamBar, ParamRow, PickerLabel, ScoreBar, ScoreRing, Section, SubHead, gridCols } from "./compare-layout";
import type { CompareRow } from "./compare-layout";
import { CompareTabs } from "./compare-tabs";
import { ShareComparison, comparisonPdf } from "./share-dialog";

type SocietySize = { label: string; area_sqft: number | null; has_floor_plan: boolean };
type Score = { total: number | null; parts: { key: string; label: string; value: number | null }[] };
export type SocietyComparison = {
  societies: { id: string; name: string; subtitle: string; developer: string | null; target_market: string | null; stage: string; sizes: SocietySize[]; size: string | null; size_text: string | null;
    score: Score | null; best_for: string | null; strengths: string[]; watch_outs: string[] }[];
  rows: (CompareRow & { group: string; same: boolean })[];
  sections: { key: string; title: string }[];
  best_pick: { index: number; score: number } | null;
  tier: string | null;
};

const toastFull = (toast: ReturnType<typeof useToast>) => toast.error(`You can compare up to ${MAX_SOCIETIES} societies`, "Remove one to add another.");
const sizeText = (z: SocietySize) => (z.area_sqft ? `${z.label} (${Math.round(z.area_sqft).toLocaleString("en-IN")} sq ft)` : z.label);
const PILL: Record<string, string> = { target: "bg-warning-soft text-warning", stage: "bg-primary-soft text-primary" };

/** The photos that go in the PDF: the ones the user ticked (still on the project), or the first few until they choose. */
const photoIds = (s: CompareSociety, m?: ProjectMedia) => {
  const all = (m?.photos ?? []).map((f) => f.id);
  return s.photos ? s.photos.filter((id) => all.includes(id)) : all.slice(0, DEFAULT_PHOTOS);
};

export function SocietyComparePage({ openPicker }: { openPicker?: boolean }) {
  const list = useSocietyCompare();
  const toast = useToast();
  const { has } = useAccess();
  const [share, setShare] = React.useState(false);
  const [diffOnly, setDiffOnly] = React.useState(false);
  const [downloading, setDownloading] = React.useState(false);
  const [closed, setClosed] = React.useState<Set<string>>(new Set());
  const [mounted, setMounted] = React.useState(false);
  React.useEffect(() => setMounted(true), []);
  const search = React.useRef<HTMLInputElement>(null);
  React.useEffect(() => { if (mounted && openPicker && !list.length) search.current?.focus(); }, [mounted]); // eslint-disable-line react-hooks/exhaustive-deps

  const pick = list.map((s) => ({ project_id: s.id, size: s.size ?? null }));
  const q = useQuery({ queryKey: ["society-comparison", pick], enabled: list.length > 0, placeholderData: keepPreviousData, retry: false,
    queryFn: () => api.post<SocietyComparison>("/api/v1/comparisons/societies/preview", { societies: pick }) });
  const media = useQueries({ queries: list.map((s) => ({ queryKey: ["project", s.id, "media"], staleTime: 30 * 60_000, queryFn: () => api.get<ProjectMedia>(`/api/v1/projects/${s.id}/media`) })) });
  const mediaOf = (i: number) => media[i]?.data;

  React.useEffect(() => {
    const e = q.error;
    const gone = e instanceof ApiError && e.status === 404 ? (e.details as unknown as { missing?: string[] } | undefined)?.missing : undefined;
    if (Array.isArray(gone)) {
      const missing = new Set(gone);
      societyCompare.set(list.filter((s) => !missing.has(s.id)));
      toast.toast({ tone: "info", title: "A society in your list no longer exists, so we removed it" });
    }
  }, [q.error]); // eslint-disable-line react-hooks/exhaustive-deps

  const body = { societies: list.map((s, i) => ({ project_id: s.id, size: s.size ?? null, floor_plan: s.plan !== false, photo_ids: photoIds(s, mediaOf(i)) })) };
  const download = async () => {
    setDownloading(true);
    try {
      const f = await comparisonPdf("societies", body);
      const url = URL.createObjectURL(f); const a = document.createElement("a"); a.href = url; a.download = f.name; a.click(); setTimeout(() => URL.revokeObjectURL(url), 2000);
    } catch (e) { toast.error((e as Error).message); } finally { setDownloading(false); }
  };

  const d = q.data;
  const idx = list.map((s) => d?.societies.findIndex((x) => x.id === s.id) ?? -1);
  const metaOf = (i: number) => (idx[i] >= 0 ? d?.societies[idx[i]] : undefined);
  const cells = idx.map((i) => (i < 0 ? null : { i }));
  const slot = list.length < MAX_SOCIETIES;
  const cols = gridCols(list.length, slot);
  const rows = (d?.rows ?? []).filter((r) => !diffOnly || list.length < 2 || new Set(idx.map((i) => (i < 0 ? null : r.values[i]))).size > 1);
  const label = list.map((s) => s.name).join(", ");
  const pickName = d?.best_pick ? d.societies[d.best_pick.index]?.name : null;
  const toggle = (k: string) => setClosed((c) => { const n = new Set(c); if (n.has(k)) n.delete(k); else n.add(k); return n; });
  const canEdit = has("projects.update");
  const anyVerdict = d?.societies.some((s) => s.best_for || s.strengths.length || s.watch_outs.length || s.score);

  return (
    <PageContainer>
      <PageHeader title="Compare societies" tabs={<CompareTabs value="societies" />} />

      {!mounted ? <Skeleton className="h-96" /> : (
        <div className="space-y-4">
          <CompareHero tag="Society comparison" title={list.length ? list.map((s) => s.name).join(" vs ") : "Compare societies side by side"}
            subtitle={list.length ? "Layout, carpet efficiency, prices, nearby places and our team's scores, one layout per society." : "Pick up to 4 societies below. Each is compared on the layout you choose."}
            pick={pickName && d?.best_pick ? { name: pickName, score: d.best_pick.score } : null}
            actions={list.length ? <>
              <Button onClick={download} loading={downloading} className="bg-amber-500 text-slate-950 hover:bg-amber-400"><Download /> Export as PDF</Button>
              <Button variant="secondary" onClick={() => setShare(true)}><Share2 /> Share</Button>
            </> : undefined} />

          {/* the picker stays in view while the sections scroll under it */}
          <div className="z-20 -mx-1 overflow-x-auto sm:sticky sm:top-0 rounded-xl border border-border bg-surface/95 px-4 py-3 shadow-xs backdrop-blur supports-[backdrop-filter]:bg-surface/85">
            <div className="grid items-center gap-x-4 gap-y-3 min-w-max sm:min-w-0" style={cols}>
              <PickerLabel title="Select societies" hint={`Add up to ${MAX_SOCIETIES} to compare`} />
              {list.map((s, i) => {
                const m = metaOf(i);
                return (
                  <div key={s.id} className="flex min-w-0 items-start gap-2.5 rounded-lg border border-border bg-surface p-2.5">
                    <span className="grid size-7 shrink-0 place-items-center rounded-md bg-bg-subtle text-xs font-semibold text-fg-muted">{i + 1}</span>
                    <Link href={`/app/projects/${s.id}`} className="min-w-0 flex-1">
                      <span className="block truncate text-sm font-semibold hover:text-primary">{m?.name ?? s.name}</span>
                      <span className="block truncate text-xs text-fg-muted">{m?.developer || m?.subtitle || s.where || "\u00a0"}</span>
                      {m?.target_market && <span className="block truncate text-[0.6875rem] text-fg-subtle">{m.target_market}</span>}
                    </Link>
                    <button type="button" onClick={() => societyCompare.remove(s.id)} aria-label={`Remove ${s.name}`} className="grid size-7 shrink-0 place-items-center rounded-md text-fg-subtle hover:bg-surface-hover hover:text-fg"><X className="size-4" /></button>
                  </div>
                );
              })}
              {slot && <SocietySearch inputRef={search} />}

              {list.length > 0 && <>
                <PickerLabel title="Unit configuration" hint="Compare one layout per society" />
                {list.map((s, i) => {
                  const m = metaOf(i);
                  if (!m) return <Skeleton key={s.id} className="h-9" />;
                  if (!m.sizes.length) return <p key={s.id} className="text-xs text-fg-subtle">No layouts added to this project yet{canEdit ? <> · <Link href={`/app/projects/${s.id}?edit=details`} className="text-primary hover:underline">Add sizes</Link></> : null}</p>;
                  return (
                    <NativeSelect key={s.id} aria-label={`Layout for ${s.name}`} value={m.sizes.findIndex((z) => z.label === m.size)}
                      onChange={(e) => societyCompare.update(s.id, { size: m.sizes[Number(e.target.value)]?.label ?? null })}>
                      {m.sizes.map((z, k) => <option key={k} value={k}>{sizeText(z)}</option>)}
                    </NativeSelect>
                  );
                })}
                {slot && <span />}
              </>}
            </div>
          </div>

          {!list.length ? (
            <Card>
              <EmptyState icon={<Building2 />} title="Pick societies to compare" description="Type a society, builder or area in the box above, or open a project and tap Compare society."
                action={<Button onClick={() => search.current?.focus()}><Search /> Search societies</Button>} secondary={<Button variant="secondary" asChild><Link href="/app/projects"><Building2 /> Browse projects</Link></Button>} />
            </Card>
          ) : q.isError && !d ? <ErrorState kind="unavailable" onRetry={() => q.refetch()} />
          : (
            <div className="space-y-3 overflow-x-auto pb-1">
              <div className="min-w-max space-y-3 sm:min-w-0">
                <ParamBar cols={cols} items={list.map((s, i) => ({ key: s.id, name: metaOf(i)?.name ?? s.name, sub: metaOf(i)?.size_text }))} empty={slot ? `Society ${list.length + 1}` : null} />
                <div className="flex flex-wrap items-center justify-between gap-3 px-1">
                  <label className="flex items-center gap-2.5 text-sm text-fg-muted"><Switch checked={diffOnly} onCheckedChange={setDiffOnly} aria-label="Only show differences" />Only show differences</label>
                  <button type="button" onClick={() => societyCompare.clear()} className="inline-flex items-center gap-1.5 text-sm text-fg-muted hover:text-danger"><Trash2 className="size-4" /> Clear all</button>
                </div>

                {(d?.sections ?? [{ key: "overview", title: "Project overview" }]).map((sec, si) => {
                  const rs = rows.filter((r) => r.group === sec.key);
                  if (d && !rs.length) return null;
                  const subs = sec.key === "nearby" ? [["landmarks", "City landmarks"], ["essentials", "Nearest essentials"]] : [[undefined, null]];
                  return (
                    <Section key={sec.key} n={si + 1} title={sec.title} open={!closed.has(sec.key)} onToggle={() => toggle(sec.key)}>
                      {!d ? <div className="space-y-3 py-2">{[0, 1, 2, 3].map((k) => <Skeleton key={k} className="h-5" />)}</div>
                        : subs.map(([sub, cap]) => {
                          const part = sub ? rs.filter((r) => r.sub === sub) : rs;
                          if (!part.length) return null;
                          return (
                            <div key={sub ?? "all"} role="table" aria-label={cap ?? sec.title}>
                              {cap && <SubHead>{cap}</SubHead>}
                              {part.map((r) => <ParamRow key={r.key} row={r} cols={cols} cells={cells} slot={slot}
                                render={PILL[r.key] ? (v) => (v === "—" ? v : <span className={cn("rounded-full px-2 py-0.5 text-xs font-semibold", PILL[r.key])}>{v}</span>) : undefined} />)}
                            </div>
                          );
                        })}
                    </Section>
                  );
                })}
                {d && !rows.length && <Card className="px-4 py-8 text-center text-sm text-fg-muted">These societies are the same on every detail we have.</Card>}
                {d && sectionsHint(d, canEdit)}

                {d && (
                  <Section n={(d.sections.filter((x) => rows.some((r) => r.group === x.key)).length) + 1} title="Scores" open={!closed.has("scores")} onToggle={() => toggle("scores")}>
                    <div className="py-3">
                      <p className="text-xs font-semibold uppercase tracking-wide text-primary">Score breakdown</p>
                      <h3 className="text-lg font-semibold tracking-tight">Our team&apos;s score</h3>
                      <p className="text-xs text-fg-muted">Four parts, each out of 25. {canEdit ? "Set them in each project's Details › Comparison details." : "Set by the owner on each project."}</p>
                      <div className="mt-4 grid gap-3" style={{ gridTemplateColumns: `repeat(${list.length + (slot ? 1 : 0)}, minmax(12rem, 1fr))` }}>
                        {list.map((s, i) => {
                          const m = metaOf(i);
                          return (
                            <div key={s.id} className="rounded-xl border border-border border-l-4 border-l-warning bg-surface p-4">
                              <div className="flex items-start justify-between gap-2">
                                <p className="min-w-0 truncate text-sm font-semibold">{m?.name ?? s.name}</p>
                                <div className="text-right"><p className="text-2xl font-bold leading-none tabular-nums text-success">{m?.score?.total ?? "—"}</p><p className="mt-1 text-[0.625rem] text-fg-subtle">out of 100</p></div>
                              </div>
                              {m?.score ? <div className="mt-3 space-y-2.5">{m.score.parts.map((x) => <ScoreBar key={x.key} label={x.label} value={x.value} />)}</div>
                                : <p className="mt-3 text-xs text-fg-subtle">Not scored yet.</p>}
                            </div>
                          );
                        })}
                        {slot && <div className="grid place-items-center rounded-xl border border-dashed border-border p-4 text-center text-xs text-fg-subtle"><span><b className="block text-[0.6875rem] uppercase tracking-wide">Society {list.length + 1}</b>Use the search above to add one</span></div>}
                      </div>

                      {anyVerdict && <>
                        <p className="mt-8 text-xs font-semibold uppercase tracking-wide text-primary">Advisory summary</p>
                        <h3 className="text-lg font-semibold tracking-tight">Our verdict</h3>
                        <p className="text-xs text-fg-muted">Who each society suits, its strengths and what to watch out for.</p>
                        <div className="mt-4 grid gap-3" style={{ gridTemplateColumns: `repeat(${list.length + (slot ? 1 : 0)}, minmax(12rem, 1fr))` }}>
                          {list.map((s, i) => {
                            const m = metaOf(i);
                            const best = d.best_pick?.index === idx[i];
                            return (
                              <div key={s.id} className={cn("rounded-xl border border-border border-t-4 bg-surface p-4", best ? "border-t-success" : "border-t-warning")}>
                                <div className="flex items-start justify-between gap-3">
                                  <div className="min-w-0"><p className="truncate font-semibold">{m?.name ?? s.name}</p>{best && <p className="text-xs font-semibold text-success">Best overall pick</p>}</div>
                                  <ScoreRing value={m?.score?.total ?? null} />
                                </div>
                                {m?.best_for && <p className="mt-3 text-sm"><span className="text-fg-muted">Best for: </span>{m.best_for}</p>}
                                {!!m?.strengths.length && <ul className="mt-3 space-y-1 text-sm">{m.strengths.map((x) => <li key={x} className="flex gap-1.5"><Check className="mt-0.5 size-3.5 shrink-0 text-success" />{x}</li>)}</ul>}
                                {!!m?.watch_outs.length && <ul className="mt-2 space-y-1 text-sm">{m.watch_outs.map((x) => <li key={x} className="flex gap-1.5"><AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-warning" />{x}</li>)}</ul>}
                                {m && !m.best_for && !m.strengths.length && !m.watch_outs.length && <p className="mt-3 text-xs text-fg-subtle">No verdict written yet.</p>}
                              </div>
                            );
                          })}
                          {slot && <div className="grid place-items-center rounded-xl border border-dashed border-border p-4 text-center text-xs text-fg-subtle"><span><b className="block text-[0.6875rem] uppercase tracking-wide">Society {list.length + 1}</b>Use the search above to add one</span></div>}
                        </div>
                      </>}
                    </div>
                  </Section>
                )}

                {d && (
                  <Section title="What goes in the PDF" open={!closed.has("send")} onToggle={() => toggle("send")}>
                    <p className="pt-2 text-xs text-fg-muted">One PDF: the report above, then each society&apos;s ticked photos and the floor plan of its chosen layout.</p>
                    <div className="grid gap-x-4 py-3" style={cols}>
                      <p className="text-sm text-fg-muted">Floor plan</p>
                      {list.map((s, i) => {
                        const m = metaOf(i);
                        const z = m?.sizes.find((x) => x.label === m.size);
                        return <div key={s.id}>{!z ? <p className="text-xs text-fg-subtle">No layout chosen</p> : !z.has_floor_plan ? <p className="text-xs text-fg-subtle">No floor plan uploaded for {z.label}</p>
                          : <label className="flex items-center gap-2 text-sm"><Switch checked={s.plan !== false} onCheckedChange={(v) => societyCompare.update(s.id, { plan: v })} aria-label={`Attach the ${z.label} floor plan of ${s.name}`} /><LayoutTemplate className="size-4 text-fg-muted" />{z.label}</label>}</div>;
                      })}
                      {slot && <span />}
                    </div>
                    <div className="grid gap-x-4 border-t border-border py-3" style={cols}>
                      <p className="text-sm text-fg-muted">Photos</p>
                      {list.map((s, i) => <PhotoPicker key={s.id} s={s} m={mediaOf(i)} loading={!!media[i]?.isLoading} />)}
                      {slot && <span />}
                    </div>
                  </Section>
                )}
              </div>
            </div>
          )}
        </div>
      )}

      <ShareComparison open={share} onOpenChange={setShare} kind="societies" body={body} label={label} />
    </PageContainer>
  );
}

/** Says which rows stay empty until the details are filled in, so a sparse report doesn't look broken. */
function sectionsHint(d: SocietyComparison, canEdit: boolean) {
  const keys = new Set(d.rows.map((r) => r.key));
  const missing = [!keys.has("carpet_eff") && "carpet area", !keys.has("ceiling") && "ceiling height", !d.rows.some((r) => r.group === "nearby") && "nearby places", !d.societies.some((s) => s.score) && "scores"].filter(Boolean);
  if (!missing.length) return null;
  return <p className="flex items-start gap-2 px-1 text-xs text-fg-muted"><Info className="mt-0.5 size-3.5 shrink-0" />No {missing.join(", ")} yet for these societies. {canEdit ? "Add them in each project's Details (Comparison details and Sizes) and they appear here and in the PDF." : "Ask the owner to add them to the projects."}</p>;
}

/** Type a society, builder or area; pick from the list to add it as the next column. */
function SocietySearch({ inputRef }: { inputRef: React.RefObject<HTMLInputElement | null> }) {
  const list = useSocietyCompare();
  const toast = useToast();
  const [q, setQ] = React.useState("");
  const [open, setOpen] = React.useState(false);
  const dq = useDebounce(q, 200);
  const res = useQuery({ queryKey: ["compare-society-picker", dq], enabled: open, staleTime: 15_000, queryFn: () => api.page<Project>("/api/v1/projects", { q: dq, per_page: 20 }) });
  const picked = new Set(list.map((s) => s.id));
  const rows = (res.data?.data ?? []).filter((p) => !picked.has(p.id));
  const add = (p: Project) => { if (societyCompare.toggle({ id: p.id, name: p.name, where: where(p) }) === "full") toastFull(toast); setQ(""); setOpen(false); };
  return (
    <div className="relative min-w-0" onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setOpen(false); }}>
      <Input ref={inputRef} icon={<Search />} value={q} onChange={(e) => { setQ(e.target.value); setOpen(true); }} onFocus={() => setOpen(true)} placeholder="Type a society name…" aria-label="Search societies to add"
        onKeyDown={(e) => { if (e.key === "Enter" && rows[0]) { e.preventDefault(); add(rows[0]); } if (e.key === "Escape") setOpen(false); }} />
      {open && (
        <ul className="absolute inset-x-0 top-full z-30 mt-1 max-h-72 min-w-64 overflow-y-auto rounded-lg border border-border bg-surface-solid py-1 shadow-lg" aria-label="Societies">
          {res.isLoading && <li className="flex justify-center py-6"><Spinner /></li>}
          {!res.isLoading && !rows.length && <li className="px-3 py-6 text-center text-sm text-fg-muted">No societies match.</li>}
          {rows.map((p) => (
            <li key={p.id}>
              <button type="button" onMouseDown={(e) => e.preventDefault()} onClick={() => add(p)} className="flex w-full items-center gap-2 px-3 py-2 text-left hover:bg-surface-hover">
                <Plus className="size-3.5 shrink-0 text-fg-subtle" />
                <span className="min-w-0 flex-1"><span className="block truncate text-sm font-medium">{p.name}</span><span className="block truncate text-xs text-fg-subtle">{[p.developer, where(p)].filter(Boolean).join(" · ") || "No details yet"}</span></span>
                {p.starting_price != null && <span className="shrink-0 text-xs tabular-nums text-fg-muted">from {formatMoneyCompact(p.starting_price)}</span>}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function PhotoPicker({ s, m, loading }: { s: CompareSociety; m?: ProjectMedia; loading: boolean }) {
  if (loading || !m) return <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-3">{[0, 1, 2].map((i) => <Skeleton key={i} className="aspect-[4/3]" />)}</div>;
  if (!m.photos.length) return <p className="flex items-center gap-1.5 text-xs text-fg-subtle"><ImageOff className="size-3.5" />No society photos yet.</p>;
  const on = new Set(photoIds(s, m));
  const toggle = (f: StoredFile) => societyCompare.update(s.id, { photos: m.photos.map((p) => p.id).filter((id) => (id === f.id ? !on.has(id) : on.has(id))) });
  return (
    <div>
      <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-3">
        {m.photos.map((f, i) => {
          const picked = on.has(f.id);
          return (
            <button key={f.id} type="button" onClick={() => toggle(f)} aria-pressed={picked} aria-label={`Photo ${i + 1}`}
              className={cn("relative aspect-[4/3] overflow-hidden rounded-md ring-2 ring-offset-1 ring-offset-surface transition", picked ? "ring-primary" : "ring-transparent opacity-60 hover:opacity-100")}>
              <img src={f.url} alt="" className="size-full object-cover" />
              <span className={cn("absolute right-1 top-1 grid size-5 place-items-center rounded-full border text-white", picked ? "border-primary bg-primary" : "border-white/80 bg-black/30")}>{picked && <Check className="size-3" />}</span>
            </button>
          );
        })}
      </div>
      <div className="mt-1.5 flex items-center justify-between text-xs text-fg-subtle">
        <span>{on.size} of {m.photos.length}</span>
        <button type="button" className="font-medium text-primary hover:underline" onClick={() => societyCompare.update(s.id, { photos: on.size === m.photos.length ? [] : m.photos.map((p) => p.id) })}>{on.size === m.photos.length ? "None" : "All"}</button>
      </div>
    </div>
  );
}

/** "Compare" on a project page: adds the society to the list, then offers the way to the comparison. */
export function SocietyCompareButton({ p }: { p: Project }) {
  const list = useSocietyCompare(); const toast = useToast(); const router = useRouter();
  const inList = list.some((s) => s.id === p.id);
  const toggle = () => { if (societyCompare.toggle({ id: p.id, name: p.name, where: where(p) }) === "full") toastFull(toast); };
  return (
    <>
      <Button variant={inList ? "soft" : "secondary"} onClick={toggle} aria-pressed={inList} aria-label={inList ? "In comparison" : "Compare society"}>{inList ? <Check /> : <Scale />} <span className="hidden sm:inline">{inList ? "In comparison" : "Compare society"}</span></Button>
      {inList && list.length > 1 && <Button variant="ghost" onClick={() => navigate(router, "/app/compare?tab=societies")}>Compare {list.length}</Button>}
    </>
  );
}
