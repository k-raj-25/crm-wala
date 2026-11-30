"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Check, CheckCircle2, ExternalLink, FileText, GraduationCap, Link2, MoreHorizontal, Pencil, Play, Plus, Search, SkipForward, Trash2, Upload, Users, Video, X } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import {
  Badge, Button, ConfirmDialog, Dialog, DialogContent, DialogFooter, DropdownContent, DropdownItem, DropdownMenu, DropdownSeparator, DropdownTrigger,
  EmptyState, ErrorState, Field, Input, Progress, Segmented, Skeleton, Textarea, cn, useToast,
} from "@crm/ui";
import { PageContainer, PageHeader } from "@/components/shell/page";
import { api } from "@/lib/api";
import { KIND_LABEL, SECTION_INFO, embedUrl, learnKey, thumbUrl, uploadLearnFile, useLearnItems, type LearnItem, type LearnKind, type LearnSection } from "@/lib/learn";
import { useRoles } from "@/lib/queries";

const KIND_ICON: Record<LearnKind, LucideIcon> = { video: Video, link: Link2, article: FileText, file: FileText };
const fmtDate = (iso: string) => new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });

/* ---------------------------------------------------------------------------------------------------------------------------- */
/* One section's list (Employee Training, Real Estate Learning, and the notes in Society Knowledge)                             */

export function LearnSectionPage({ section, intro, cat, onCat }: {
  section: Exclude<LearnSection, "society">; intro?: (q: ListQuery, open: (it: LearnItem) => void) => React.ReactNode; cat?: string | null; onCat?: (c: string | null) => void;
}) {
  const info = SECTION_INFO[section];
  const [adding, setAdding] = React.useState(false);
  const [opened, setOpened] = React.useState<LearnItem | null>(null);
  const q = useLearnItems(section);
  return (
    <PageContainer>
      <PageHeader title={info.title} description={info.blurb}
        back={<Link href="/app/learn" className="mb-3 inline-flex items-center gap-1 text-[0.8125rem] font-medium text-fg-muted hover:text-fg">← Learn & Grow</Link>}
        actions={q.data?.meta.can_manage ? <Button onClick={() => setAdding(true)}><Plus /> {info.add}</Button> : undefined} />
      {intro?.(q, setOpened)}
      <LearnList section={section} q={q} onAdd={() => setAdding(true)} cat={cat} onCat={onCat} opened={opened} onOpened={setOpened} />
      {adding && q.data && <ItemEditor section={section} categories={q.data.meta.categories} onClose={() => setAdding(false)} />}
    </PageContainer>
  );
}

type ListQuery = ReturnType<typeof useLearnItems>;

/** Search, category chips, then the items grouped by category in the owner's order. */
export function LearnList({ section, q, onAdd, projectId, compact, cat: catIn, onCat, opened, onOpened, hideCategories }: {
  section: LearnSection; q: ListQuery; onAdd?: () => void; projectId?: string; compact?: boolean;
  cat?: string | null; onCat?: (c: string | null) => void; opened?: LearnItem | null; onOpened?: (it: LearnItem | null) => void; hideCategories?: boolean;
}) {
  const info = SECTION_INFO[section];
  const [term, setTerm] = React.useState("");
  const [catOwn, setCatOwn] = React.useState<string | null>(null);
  const cat = catIn !== undefined ? catIn : catOwn; const setCat = onCat ?? setCatOwn;
  const [openOwn, setOpenOwn] = React.useState<LearnItem | null>(null);
  const open = opened !== undefined ? opened : openOwn; const setOpen = onOpened ?? setOpenOwn;
  const [edit, setEdit] = React.useState<LearnItem | null>(null);
  const [who, setWho] = React.useState<LearnItem | null>(null);
  const [del, setDel] = React.useState<LearnItem | null>(null);
  const qc = useQueryClient(); const toast = useToast();
  if (q.error) return <ErrorState onRetry={() => q.refetch()} />;
  if (!q.data) return <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{Array.from({ length: compact ? 2 : 6 }).map((_, i) => <Skeleton key={i} className="h-56 rounded-2xl" />)}</div>;
  const { items, meta } = q.data;
  const manage = meta.can_manage;
  const t = term.trim().toLowerCase();
  const shown = items.filter((i) => (!cat || (i.category ?? "Other") === cat) && (!t || `${i.title} ${i.description ?? ""} ${i.category ?? ""} ${i.project_name ?? ""}`.toLowerCase().includes(t)));
  const cats = [...new Set(items.map((i) => i.category ?? "Other"))];
  const groups = cats.map((c) => ({ c, rows: shown.filter((i) => (i.category ?? "Other") === c) })).filter((g) => g.rows.length);
  const refresh = () => qc.invalidateQueries({ queryKey: ["learn"] });
  const move = async (it: LearnItem, by: -1 | 1) => {
    const ids = items.map((i) => i.id); const at = ids.indexOf(it.id); const to = at + by;
    if (to < 0 || to >= ids.length) return;
    [ids[at], ids[to]] = [ids[to], ids[at]];
    qc.setQueryData(learnKey(section, projectId), { items: ids.map((id) => items.find((i) => i.id === id)!), meta });
    try { await api.post("/api/v1/learn/order", { ids }); } catch (e) { toast.error("Couldn't move it", (e as Error).message); }
    refresh();
  };
  if (!items.length) {
    return compact ? <p className="rounded-xl border border-dashed border-border p-4 text-[0.8125rem] text-fg-muted">{manage ? "Nothing here yet. Add the first note." : "Nothing here yet."}</p>
      : <EmptyState icon={<GraduationCap />} title={info.empty}
        description={manage ? (section === "training" ? "Paste a YouTube, Vimeo, Loom or Google Drive link, or upload the video. Your team can watch it here straight away." : "Add a link, upload a video or PDF, or write a short article. Your team sees it here straight away.") : "Your owner hasn't added anything yet. Check back soon."}
        action={manage && onAdd ? <Button onClick={onAdd}><Plus /> {info.add}</Button> : undefined} />;
  }
  const done = items.filter((i) => i.done).length;
  return (
    <div className="space-y-5">
      {!compact && (
        <div className="space-y-3">
          <div className="flex items-center gap-3">
            <Input icon={<Search />} value={term} onChange={(e) => setTerm(e.target.value)} placeholder={`Search ${info.title}`} className="min-w-0 flex-1 sm:max-w-xs" aria-label={`Search ${info.title}`} />
            <span className="ml-auto shrink-0 text-xs text-fg-subtle">{done} of {items.length} {info.doneWord}</span>
          </div>
          {!hideCategories && <div className="hide-scrollbar -mx-4 flex gap-1.5 overflow-x-auto px-4 sm:mx-0 sm:flex-wrap sm:px-0">
            {[null, ...cats].map((c) => (
              <button key={c ?? "all"} type="button" onClick={() => setCat(c)} aria-pressed={cat === c}
                className={cn("h-8 shrink-0 rounded-full border px-3 text-[0.8125rem] font-medium transition-colors", cat === c ? "border-primary/40 bg-primary-soft text-primary" : "border-border text-fg-muted hover:bg-surface-hover hover:text-fg")}>{c ?? "All"}</button>
            ))}
          </div>}
        </div>
      )}
      {!groups.length && <p className="py-8 text-center text-sm text-fg-muted">Nothing matches that search.</p>}
      {groups.map((g) => (
        <section key={g.c} aria-label={g.c}>
          {(cats.length > 1 || !compact) && <h2 className="mb-2.5 text-sm font-semibold">{g.c} <span className="font-normal text-fg-subtle">· {g.rows.length}</span></h2>}
          <ul className={cn("grid gap-3", compact ? "sm:grid-cols-2" : section === "training" ? "sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-4" : "sm:grid-cols-2 xl:grid-cols-3")}>
            {g.rows.map((it) => (
              <ItemCard key={it.id} it={it} manage={manage} members={meta.members} onOpen={() => setOpen(it)}
                menu={manage ? (
                  <DropdownMenu>
                    <DropdownTrigger asChild><Button variant="ghost" size="icon-sm" aria-label={`More for ${it.title}`} className="bg-surface/80 backdrop-blur"><MoreHorizontal /></Button></DropdownTrigger>
                    <DropdownContent>
                      <DropdownItem icon={<Pencil />} onSelect={() => setEdit(it)}>Edit</DropdownItem>
                      <DropdownItem icon={<Users />} onSelect={() => setWho(it)}>Who has {info.doneWord} it</DropdownItem>
                      <DropdownItem icon={<ArrowUp />} disabled={items[0].id === it.id} onSelect={() => move(it, -1)}>Move up</DropdownItem>
                      <DropdownItem icon={<ArrowDown />} disabled={items[items.length - 1].id === it.id} onSelect={() => move(it, 1)}>Move down</DropdownItem>
                      <DropdownSeparator />
                      <DropdownItem icon={<Trash2 />} danger onSelect={() => setDel(it)}>Remove</DropdownItem>
                    </DropdownContent>
                  </DropdownMenu>
                ) : undefined} />
            ))}
          </ul>
        </section>
      ))}
      {open && <Viewer it={items.find((i) => i.id === open.id) ?? open} list={section === "training" ? items : undefined} onOpen={setOpen} onClose={() => setOpen(null)} />}
      {edit && <ItemEditor section={section} item={edit} categories={meta.categories} projectId={projectId} onClose={() => setEdit(null)} />}
      {who && <WhoDone it={who} word={info.doneWord} onClose={() => setWho(null)} />}
      <ConfirmDialog open={!!del} onOpenChange={(o) => !o && setDel(null)} title={`Remove “${del?.title ?? ""}”?`} description="It disappears for the whole team, with any uploaded video or file. This can't be undone." confirmLabel="Remove"
        onConfirm={async () => { if (!del) return; try { await api.delete(`/api/v1/learn/items/${del.id}`); toast.success("Removed"); refresh(); } catch (e) { toast.error("Couldn't remove it", (e as Error).message); } setDel(null); }} />
    </div>
  );
}

export function ItemCard({ it, manage, members, onOpen, menu }: { it: LearnItem; manage: boolean; members: number | null; onOpen: () => void; menu?: React.ReactNode }) {
  const I = KIND_ICON[it.kind];
  const meta = (
    <span className="mt-auto flex flex-wrap items-center gap-1.5 pt-2.5 text-xs text-fg-subtle">
      {it.kind !== "video" && <Badge tone="neutral"><I className="mr-1 size-3" />{KIND_LABEL[it.kind]}</Badge>}
      {it.kind !== "video" && it.minutes ? <span>{it.minutes} min read</span> : null}
      {it.project_name && <Badge tone="info" translate="no">{it.project_name}</Badge>}
      {manage && it.starter && <Badge tone="outline">Starter guide</Badge>}
      {manage && it.audience.length > 0 && <Badge tone="warning">Some roles only</Badge>}
      {it.done && it.kind !== "video" && <span className="inline-flex items-center gap-1 font-medium text-success"><CheckCircle2 className="size-3.5" />Done</span>}
      {manage && members != null && <span className="ml-auto">{it.done_count ?? 0} of {members} {it.kind === "video" ? "watched" : "done"}</span>}
    </span>
  );
  if (it.kind !== "video") {
    return (
      <li className="relative">
        <button type="button" onClick={onOpen} className={cn("flex h-full w-full gap-3 rounded-2xl border bg-surface p-3.5 pr-11 text-left transition-colors hover:border-border-strong hover:bg-surface-hover", it.done ? "border-success/30" : "border-border")}>
          <span className={cn("flex size-10 shrink-0 items-center justify-center rounded-xl", it.done ? "bg-success-soft text-success" : "bg-primary-soft text-primary")}>{it.done ? <Check className="size-5" strokeWidth={2.5} /> : <I className="size-5" />}</span>
          <span className="flex min-w-0 flex-1 flex-col">
            <span className="text-sm font-semibold leading-snug" translate="no">{it.title}</span>
            {it.description && <span className="mt-1 line-clamp-2 text-[0.8125rem] text-fg-muted" translate="no">{it.description}</span>}
            {meta}
          </span>
        </button>
        {menu && <div className="absolute right-2 top-2">{menu}</div>}
      </li>
    );
  }
  return (
    <li className="relative">
      <button type="button" onClick={onOpen} className={cn("group flex h-full w-full flex-col overflow-hidden rounded-2xl border bg-surface text-left transition-colors hover:border-border-strong hover:bg-surface-hover", it.done ? "border-success/30" : "border-border")}>
        <VideoThumb it={it} />
        <span className="flex flex-1 flex-col p-3.5">
          <span className="text-sm font-semibold leading-snug" translate="no">{it.title}</span>
          {it.description && <span className="mt-1 line-clamp-2 text-[0.8125rem] text-fg-muted" translate="no">{it.description}</span>}
          {meta}
        </span>
      </button>
      {menu && <div className="absolute right-2 top-2">{menu}</div>}
    </li>
  );
}

/** A video's still (YouTube), or a calm tile for uploads and other sites, with the play button, length and a Watched tag. */
export function VideoThumb({ it, big, small, className }: { it: LearnItem; big?: boolean; small?: boolean; className?: string }) {
  const thumb = thumbUrl(it.url);
  const [noThumb, setNoThumb] = React.useState(false); // a blocked or removed YouTube still: show the plain tile instead of a broken image
  return (
    <span className={cn("relative flex aspect-video w-full items-center justify-center overflow-hidden bg-gradient-to-br from-primary/25 via-primary/10 to-bg-subtle", className)}>
      {thumb && !noThumb ? <img src={thumb} alt="" loading="lazy" onError={() => setNoThumb(true)} className="absolute inset-0 size-full object-cover" />
        : !small && <Video className={cn("absolute text-primary/25", big ? "size-28" : "size-16")} strokeWidth={1.25} />}
      <span className={cn("relative flex items-center justify-center rounded-full bg-black/60 text-white shadow-lg transition-transform group-hover:scale-105", big ? "size-16" : small ? "size-7" : "size-12")}><Play className={cn("ml-0.5 fill-current", big ? "size-7" : small ? "size-3.5" : "size-5")} /></span>
      {it.minutes && !small ? <span className="absolute bottom-2 right-2 rounded-md bg-black/70 px-1.5 py-0.5 text-[0.6875rem] font-semibold tabular-nums text-white">{it.minutes} min</span> : null}
      {it.done && !small && <span className="absolute left-2.5 top-2.5 inline-flex items-center gap-1 rounded-full bg-success px-2 py-0.5 text-[0.6875rem] font-semibold text-white"><Check className="size-3" strokeWidth={3} />Watched</span>}
      {it.done && <span className="absolute inset-x-0 bottom-0 h-1 bg-success" />}
    </span>
  );
}

/** Article text: "## " a heading, "- " a bullet, "1. " a numbered step, blank line a new paragraph. */
export function ArticleBody({ text }: { text: string }) {
  const blocks: React.ReactNode[] = [];
  let list: { ordered: boolean; items: string[] } | null = null;
  let para: string[] = [];
  const flushPara = () => { if (para.length) blocks.push(<p key={blocks.length} className="leading-relaxed">{para.join(" ")}</p>); para = []; };
  const flushList = () => {
    if (!list) return;
    const L = list.ordered ? "ol" : "ul";
    blocks.push(<L key={blocks.length} className={cn("space-y-1.5 pl-5", list.ordered ? "list-decimal" : "list-disc marker:text-primary")}>{list.items.map((x, i) => <li key={i} className="pl-1 leading-relaxed">{x}</li>)}</L>);
    list = null;
  };
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    const bullet = /^[-•]\s+(.*)$/.exec(line); const num = /^\d+[.)]\s+(.*)$/.exec(line);
    if (!line) { flushPara(); flushList(); continue; }
    if (line.startsWith("## ")) { flushPara(); flushList(); blocks.push(<h3 key={blocks.length} className="pt-1 text-[0.9375rem] font-semibold">{line.slice(3)}</h3>); continue; }
    if (bullet || num) {
      flushPara();
      const ordered = !!num;
      if (!list || list.ordered !== ordered) { flushList(); list = { ordered, items: [] }; }
      list.items.push((bullet ?? num)![1]);
      continue;
    }
    flushList(); para.push(line);
  }
  flushPara(); flushList();
  return <div className="space-y-3 text-sm text-fg" translate="no">{blocks}</div>;
}

/* ---------------------------------------------------------------------------------------------------------------------------- */
/* Watching / reading one item                                                                                                   */

export function Viewer({ it, list, onOpen, onClose }: { it: LearnItem; list?: LearnItem[]; onOpen?: (it: LearnItem) => void; onClose: () => void }) {
  const qc = useQueryClient(); const toast = useToast();
  const [busy, setBusy] = React.useState(false);
  const file = useQuery({ queryKey: ["learn", "file", it.id, it.file?.id], enabled: !!it.file, queryFn: () => api.get<{ url: string; mime: string; name: string }>(`/api/v1/learn/items/${it.id}/file`), staleTime: 30 * 60_000 });
  const embed = embedUrl(it.url);
  const word = SECTION_INFO[it.section].doneWord;
  const mark = async (done: boolean) => {
    setBusy(true);
    try { await api.post(`/api/v1/learn/items/${it.id}/done`, { done }); await qc.invalidateQueries({ queryKey: ["learn"] }); if (done) toast.success(`Marked as ${word}`); }
    catch (e) { toast.error("Couldn't save that", (e as Error).message); } finally { setBusy(false); }
  };
  const isVideo = !!file.data && (file.data.mime.startsWith("video/") || file.data.mime.startsWith("audio/"));
  // Employee Training plays like a playlist: the next video in the owner's order, preferring ones not watched yet
  const at = list ? list.findIndex((x) => x.id === it.id) : -1;
  const next = list && at >= 0 ? (list.slice(at + 1).find((x) => !x.done) ?? list[at + 1] ?? list.slice(0, at).find((x) => !x.done)) : undefined;
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent size="xl" title={<span translate="no">{it.title}</span>} description={[it.category, it.minutes ? `${it.minutes} min` : null, it.project_name].filter(Boolean).join(" · ") || undefined}>
        <div className="space-y-4">
          {it.file && (file.isLoading ? <Skeleton className="aspect-video w-full rounded-xl" />
            : file.error ? <ErrorState compact title="This file can't be opened" description={(file.error as Error).message} />
            : isVideo ? <video key={file.data!.url} src={file.data!.url} controls autoPlay playsInline preload="auto" className="aspect-video w-full rounded-xl bg-black" onEnded={() => !it.done && mark(true)} />
            : file.data!.mime.startsWith("image/") ? <img src={file.data!.url} alt={it.title} className="max-h-[60vh] w-full rounded-xl object-contain" />
            : file.data!.mime === "application/pdf" ? <iframe src={file.data!.url} title={it.title} className="h-[60vh] w-full rounded-xl border border-border bg-white" />
            : null)}
          {!it.file && embed && <div className="aspect-video w-full overflow-hidden rounded-xl bg-black"><iframe src={embed} title={it.title} className="size-full" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; fullscreen" allowFullScreen /></div>}
          {it.description && <p className="whitespace-pre-wrap text-sm text-fg-muted" translate="no">{it.description}</p>}
          {it.body && <div className="rounded-xl bg-bg-subtle p-4 sm:p-5"><ArticleBody text={it.body} /></div>}
          <div className="flex flex-wrap gap-2">
            {it.url && !embed && <Button variant="secondary" asChild><a href={it.url} target="_blank" rel="noopener noreferrer"><ExternalLink /> Open link</a></Button>}
            {it.url && embed && <Button variant="ghost" size="sm" asChild><a href={it.url} target="_blank" rel="noopener noreferrer"><ExternalLink /> Open on the website</a></Button>}
            {file.data && !isVideo && <Button variant="secondary" asChild><a href={file.data.url} target="_blank" rel="noopener noreferrer"><FileText /> Open {file.data.name}</a></Button>}
          </div>
        </div>
        <DialogFooter>
          {it.done
            ? <><span className="mr-auto inline-flex items-center gap-1.5 text-sm font-medium text-success"><CheckCircle2 className="size-4" />You've {word} this</span><Button variant="ghost" loading={busy} onClick={() => mark(false)}>Mark as not {word}</Button></>
            : <Button variant="go" loading={busy} onClick={() => mark(true)}><Check /> Mark as {word}</Button>}
          {next && onOpen && <Button variant="secondary" onClick={() => onOpen(next)}><SkipForward /> Next: <span className="max-w-[12rem] truncate" translate="no">{next.title}</span></Button>}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function WhoDone({ it, word, onClose }: { it: LearnItem; word: string; onClose: () => void }) {
  const q = useQuery({ queryKey: ["learn", "progress", it.id], queryFn: () => api.get<{ user_id: string; name: string; done_at: string | null }[]>(`/api/v1/learn/items/${it.id}/progress`) });
  const done = q.data?.filter((p) => p.done_at).length ?? 0;
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent size="sm" title={`Who has ${word} it`} description={q.data ? `${done} of ${q.data.length} people` : undefined}>
        {q.error ? <ErrorState compact onRetry={() => q.refetch()} /> : !q.data ? <Skeleton className="h-32" /> : (
          <ul className="max-h-[50vh] divide-y divide-border overflow-y-auto">
            {q.data.map((p) => (
              <li key={p.user_id} className="flex items-center gap-2 py-2 text-sm">
                {p.done_at ? <CheckCircle2 className="size-4 text-success" /> : <span className="size-4 rounded-full border-2 border-border-strong" />}
                <span className="flex-1 truncate" translate="no">{p.name}</span>
                <span className="text-xs text-fg-subtle">{p.done_at ? fmtDate(p.done_at) : "Not yet"}</span>
              </li>
            ))}
          </ul>
        )}
      </DialogContent>
    </Dialog>
  );
}

/* ---------------------------------------------------------------------------------------------------------------------------- */
/* Adding and editing (people with learn.manage: the owner by default)                                                           */

export function ItemEditor({ section, item, categories, projectId, projects, onClose }: {
  section: LearnSection; item?: LearnItem; categories: string[]; projectId?: string; projects?: { id: string; name: string }[]; onClose: () => void;
}) {
  const qc = useQueryClient(); const toast = useToast();
  const roles = useRoles();
  const [kind, setKind] = React.useState<LearnKind>(item?.kind ?? (section === "society" ? "article" : "video"));
  const [title, setTitle] = React.useState(item?.title ?? "");
  const [category, setCategory] = React.useState(item?.category ?? "");
  const [url, setUrl] = React.useState(item?.url ?? "");
  const [description, setDescription] = React.useState(item?.description ?? "");
  const [body, setBody] = React.useState(item?.body ?? "");
  const [minutes, setMinutes] = React.useState(item?.minutes ? String(item.minutes) : "");
  const [audience, setAudience] = React.useState<string[]>(item?.audience ?? []);
  const [project, setProject] = React.useState(item?.project_id ?? projectId ?? "");
  const [file, setFile] = React.useState<File | null>(null);
  const [pct, setPct] = React.useState<number | null>(null);
  const [err, setErr] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);
  const videoOnly = section === "training"; // Employee Training holds videos only
  // a video comes from a link (YouTube, Vimeo, Loom, Drive) or is uploaded
  const [source, setSource] = React.useState<"link" | "upload">(item?.file && !item.url ? "upload" : "link");
  const wantsFile = kind === "file" || (kind === "video" && source === "upload");
  const save = async () => {
    setErr(null);
    if (!title.trim()) return setErr("Give it a title.");
    if (kind === "link" && !url.trim()) return setErr("Paste the link.");
    if (kind === "article" && !body.trim()) return setErr("Write the article.");
    if (kind === "video" && source === "link" && !url.trim()) return setErr("Paste the video's YouTube, Vimeo, Loom or Google Drive link.");
    if (kind === "video" && source === "upload" && !file && !item?.file) return setErr("Choose the video file to upload.");
    if (kind === "file" && !file && !item?.file) return setErr("Choose the file to upload.");
    setBusy(true);
    const linkOnly = kind === "link" || (kind === "video" && source === "link");
    const payload = { title, kind, category: category || null, url: linkOnly ? url || null : null, description: description || null,
      ...(item?.file && (kind === "link" || kind === "article" || (kind === "video" && source === "link")) ? { remove_file: true } : {}),
      body: kind === "article" ? body : null, minutes: minutes ? Math.max(0, Math.round(Number(minutes))) || null : null, audience, ...(section === "society" ? { project_id: project || null } : {}) };
    try {
      let saved = item ? await api.patch<LearnItem>(`/api/v1/learn/items/${item.id}`, payload) : await api.post<LearnItem>("/api/v1/learn/items", { section, ...payload });
      if (file) {
        setPct(0);
        try { saved = await uploadLearnFile(saved.id, file, setPct); }
        catch (e) { setPct(null); setBusy(false); qc.invalidateQueries({ queryKey: ["learn"] }); return setErr(`Saved, but the upload failed: ${(e as Error).message}`); }
      }
      await qc.invalidateQueries({ queryKey: ["learn"] });
      toast.success(item ? "Saved" : `Added “${saved.title}”`);
      onClose();
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const roleOpts = (roles.data ?? []).filter((r) => r.key !== "owner");
  return (
    <Dialog open onOpenChange={(o) => !o && !busy && onClose()}>
      <DialogContent size="lg" title={item ? "Edit" : SECTION_INFO[section].add} description="Everyone in the team can watch or read it here. Only you (and anyone you allow) can change it.">
        <div className="space-y-4">
          {!videoOnly && <Segmented<LearnKind> value={kind} onChange={setKind} className="w-full" options={[
            { value: "video", label: "Video", icon: <Video className="size-4" /> }, { value: "link", label: "Link", icon: <Link2 className="size-4" /> },
            { value: "article", label: "Article", icon: <FileText className="size-4" /> }, { value: "file", label: "Document", icon: <Upload className="size-4" /> },
          ]} />}
          {kind === "video" && (
            <div>
              {videoOnly && <p className="mb-2 text-[0.8125rem] text-fg-muted">Employee Training holds videos only. Paste a link to the video, or upload the video file.</p>}
              <Segmented<"link" | "upload"> value={source} onChange={setSource} className="w-full" options={[
                { value: "link", label: "Video link", icon: <Link2 className="size-4" /> }, { value: "upload", label: "Upload a video", icon: <Upload className="size-4" /> },
              ]} />
            </div>
          )}
          <Field label="Title" required><Input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} placeholder={section === "training" ? "e.g. JJ: how to make the first call" : section === "society" ? "e.g. Clubhouse and parking rules" : "e.g. Home loan basics for buyers"} autoFocus /></Field>
          <div className="grid gap-4 sm:grid-cols-[1fr_8rem]">
            <Field label="Category" hint="Pick one or type your own">
              <Input value={category} onChange={(e) => setCategory(e.target.value)} list={`learn-cats-${section}`} maxLength={80} placeholder={categories[0] ? `e.g. ${categories[0]}` : "e.g. Sales training"} />
            </Field>
            <datalist id={`learn-cats-${section}`}>{categories.map((c) => <option key={c} value={c} />)}</datalist>
            <Field label={kind === "video" ? "Length (min)" : "Minutes"}><Input type="number" inputMode="numeric" min={0} max={1000} value={minutes} onChange={(e) => setMinutes(e.target.value)} placeholder="10" /></Field>
          </div>
          {section === "society" && projects && (
            <Field label="Society" hint="Leave empty for a general guide">
              <select value={project} onChange={(e) => setProject(e.target.value)} className="h-9 w-full rounded-lg border border-border bg-surface px-3 text-sm">
                <option value="">General guide (all societies)</option>
                {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            </Field>
          )}
          {(kind === "link" || (kind === "video" && source === "link")) && (
            <Field label={kind === "video" ? "Video link" : "Link"} hint={kind === "video" ? "YouTube, Vimeo, Loom or Google Drive. It plays inside the CRM." : undefined}>
              <Input value={url} onChange={(e) => setUrl(e.target.value)} inputMode="url" placeholder={kind === "video" ? "https://youtu.be/…" : "https://…"} maxLength={1000} />
            </Field>
          )}
          {wantsFile && (
            <Field label={kind === "video" ? "Video file" : "File"} hint={kind === "video" ? "MP4, WebM or MOV, up to 500 MB. Long videos upload faster as a YouTube link (it can be unlisted)." : "PDF, image or Office document."}>
              <div className="flex flex-wrap items-center gap-2">
                <label className="inline-flex h-9 cursor-pointer items-center gap-2 rounded-lg border border-border px-3 text-sm font-medium hover:bg-surface-hover">
                  <Upload className="size-4" />{file ? "Choose another" : item?.file ? "Replace file" : "Choose file"}
                  <input type="file" className="sr-only" accept={kind === "video" ? "video/mp4,video/webm,video/quicktime,video/x-m4v" : ".pdf,image/*,.doc,.docx,.xls,.xlsx,.pptx,.txt,.csv"} onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
                </label>
                <span className="min-w-0 truncate text-[0.8125rem] text-fg-muted" translate="no">{file ? `${file.name} · ${(file.size / 1024 / 1024).toFixed(1)} MB` : item?.file?.name ?? ""}</span>
                {file && <Button variant="ghost" size="icon-xs" aria-label="Remove file" onClick={() => setFile(null)}><X /></Button>}
              </div>
            </Field>
          )}
          {pct !== null && <div><Progress value={pct} /><p className="mt-1 text-xs text-fg-muted">Uploading… {pct}%</p></div>}
          {kind === "article" && <Field label="Article" required hint={'Start a line with "## " for a heading, "- " for a bullet or "1. " for a step.'}><Textarea value={body} onChange={(e) => setBody(e.target.value)} rows={10} maxLength={50000} placeholder="Write the steps, tips or facts the team should know." /></Field>}
          <Field label="Short description"><Textarea value={description} onChange={(e) => setDescription(e.target.value)} rows={2} maxLength={4000} placeholder={kind === "video" ? "What will they learn from this video?" : "What will they learn?"} /></Field>
          <Field label="Who should see it">
            <div className="flex flex-wrap gap-1.5">
              <button type="button" onClick={() => setAudience([])} aria-pressed={!audience.length} className={cn("h-8 rounded-full border px-3 text-[0.8125rem] font-medium", !audience.length ? "border-primary/40 bg-primary-soft text-primary" : "border-border text-fg-muted hover:bg-surface-hover")}>Everyone</button>
              {roleOpts.map((r) => {
                const on = audience.includes(r.key);
                return <button key={r.id} type="button" aria-pressed={on} onClick={() => setAudience(on ? audience.filter((a) => a !== r.key) : [...audience, r.key])}
                  className={cn("h-8 rounded-full border px-3 text-[0.8125rem] font-medium", on ? "border-primary/40 bg-primary-soft text-primary" : "border-border text-fg-muted hover:bg-surface-hover")}>{r.name}</button>;
              })}
            </div>
          </Field>
          {err && <p role="alert" className="text-sm text-danger">{err}</p>}
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose} disabled={busy}>Cancel</Button>
          <Button onClick={save} loading={busy}>{item ? "Save" : "Add"}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
