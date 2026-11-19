"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Building2, Eye, FileText, Image as ImageIcon, Search, Send, X } from "lucide-react";
import * as React from "react";
import { ApiError, Button, Input, Skeleton, cn, useDebounce, useToast } from "@crm/ui";
import { api } from "@/lib/api";

/** A brochure, price list, floor plan or society photo saved on a project or flat (GET /whatsapp/documents). */
export type PropertyDoc = {
  id: string; filename: string; mime_type: string; size_bytes: number; doc_kind: string; kind_label: string; missing?: boolean;
  project: { id: string; name: string }; unit: { id: string; name: string } | null; sendable: boolean; for_them: boolean;
};
/** What is about to be sent: a saved property document, or a file picked from this phone / computer. */
export type DocChoice = { doc: PropertyDoc; local?: undefined } | { doc?: undefined; local: File };

const SEND_MIME = ["application/pdf", "image/jpeg", "image/png"];
const IMAGE_MAX = 5 * 1024 * 1024; const DOC_MAX = 100 * 1024 * 1024; // WhatsApp's own limits
const KINDS: [string, string][] = [["", "All"], ["brochure", "Brochures"], ["price_list", "Price lists"], ["floor_plan", "Floor plans"], ["photo", "Photos"], ["other", "Other"]];
const errText = (e: unknown) => (e instanceof ApiError ? e.message : "Something went wrong. Please try again.");
const isImage = (mime: string) => mime.startsWith("image/");

export function fileSize(n: number) {
  return n < 1024 * 1024 ? `${Math.max(1, Math.round(n / 1024))} KB` : `${(n / (1024 * 1024)).toFixed(n < 10 * 1024 * 1024 ? 1 : 0)} MB`;
}

/** Why a file picked from the device can't go on WhatsApp, in plain words (null when it can). */
export function localFileProblem(f: File): string | null {
  if (!SEND_MIME.includes(f.type)) return "WhatsApp can send PDFs and JPG or PNG photos. Save the file as a PDF and try again.";
  if (isImage(f.type) && f.size > IMAGE_MAX) return "WhatsApp accepts photos up to 5 MB. Choose a smaller photo, or send it as a PDF.";
  if (f.size > DOC_MAX) return "WhatsApp accepts documents up to 100 MB.";
  return null;
}

function why(d: PropertyDoc) {
  if (d.missing) return "Its saved copy is lost. Upload it again on the project.";
  if (!d.sendable) return "WhatsApp can't carry this file type. Upload it as a PDF.";
  return null;
}

const where = (d: PropertyDoc) => (d.unit ? `${d.project.name} · ${d.unit.name}` : d.project.name);

/** Step 1: pick a saved property document. Search covers the file, project, tower and flat; the person's own project comes first. */
export function DocPicker({ entity, id, firstName, onPick, onClose }: { entity: "lead" | "contact"; id: string; firstName: string; onPick: (d: PropertyDoc) => void; onClose: () => void }) {
  const [q, setQ] = React.useState(""); const dq = useDebounce(q.trim());
  const [kind, setKind] = React.useState("");
  // The type filter is asked of the server (the list is capped), so a brochure never drops off behind many photos or floor plans.
  const docs = useQuery({ queryKey: ["wa-property-docs", entity, id, dq, kind], placeholderData: (p) => p, staleTime: 30_000,
    queryFn: () => api.get<PropertyDoc[]>("/api/v1/whatsapp/documents", { [`${entity}_id`]: id, ...(dq ? { q: dq } : {}), ...(kind ? { kind } : {}) }) });
  const shown = docs.data ?? [];
  const theirs = shown.filter((d) => d.for_them); const rest = shown.filter((d) => !d.for_them);
  const row = (d: PropertyDoc) => {
    const r = why(d);
    return (
      <li key={d.id}>
        <button type="button" disabled={!!r} onClick={() => onPick(d)} className={cn("flex w-full items-center gap-3 rounded-lg px-2 py-2 text-left", r ? "cursor-not-allowed opacity-55" : "hover:bg-[color-mix(in_srgb,var(--wa-meta)_14%,transparent)]")}>
          <DocIcon mime={d.mime_type} />
          <span className="min-w-0 flex-1">
            <span className="block truncate text-sm font-medium">{d.filename}</span>
            <span className="block truncate text-xs" style={{ color: "var(--wa-meta)" }}>{r ?? `${d.kind_label} · ${where(d)}`}</span>
          </span>
        </button>
      </li>
    );
  };
  return (
    <div className="space-y-2">
      <PanelHead title="Share a property document" onClose={onClose} />
      <label className="wa-bar flex h-10 items-center gap-2 rounded-lg px-3">
        <Search className="size-4 shrink-0" style={{ color: "var(--wa-meta)" }} />
        <input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search project, flat or file name" aria-label="Search property documents" className="h-full min-w-0 flex-1 bg-transparent text-sm outline-none placeholder:text-[var(--wa-meta)]" />
        {q && <button type="button" onClick={() => setQ("")} aria-label="Clear search" className="wa-icon -mr-2 size-8"><X className="size-4" /></button>}
      </label>
      {(
        <div className="-mx-1 flex gap-1 overflow-x-auto px-1 pb-0.5" role="group" aria-label="Type of document">
          {KINDS.filter(([k]) => k !== "other").map(([k, l]) => (
            <button key={k} type="button" aria-pressed={kind === k} onClick={() => setKind(k)} className={cn("h-7 shrink-0 rounded-full border px-3 text-xs font-medium", kind === k ? "border-transparent bg-[var(--wa-green)] text-white" : "border-[color-mix(in_srgb,var(--wa-meta)_40%,transparent)]")} style={kind === k ? undefined : { color: "var(--wa-meta)" }}>{l}</button>
          ))}
        </div>
      )}
      <div className="max-h-[min(18rem,40dvh)] overflow-y-auto">
        {docs.isLoading ? <div className="space-y-2 p-1"><Skeleton className="h-10 w-full" /><Skeleton className="h-10 w-full" /><Skeleton className="h-10 w-full" /></div>
          : docs.isError ? <p className="p-2 text-sm text-danger">{errText(docs.error)}</p>
          : !shown.length ? (
            <p className="p-2 text-sm" style={{ color: "var(--wa-meta)" }}>{dq || kind ? `Nothing ${kind ? `in ${KINDS.find(([k]) => k === kind)?.[1].toLowerCase()} ` : ""}${dq ? `matches “${dq}”` : "yet"}. ${kind ? "Choose All to see every document, or add one on the project." : "Try a project or flat name."}` : "No property documents yet. Add brochures, price lists and floor plans on a project or flat, and they show up here."}</p>
          ) : <>
            {theirs.length > 0 && <Group label={`For ${firstName}`}>{theirs.map(row)}</Group>}
            {rest.length > 0 && <Group label={theirs.length ? "Other projects" : "All projects"}>{rest.map(row)}</Group>}
          </>}
      </div>
    </div>
  );
}

/** Step 2: check what goes, add a message, send. */
export function DocConfirm({ choice, firstName, windowOpen, busy, onBack, onClose, onSend }: { choice: DocChoice; firstName: string; windowOpen: boolean; busy: boolean; onBack?: () => void; onClose: () => void; onSend: (caption: string) => void }) {
  const [caption, setCaption] = React.useState("");
  const toast = useToast();
  const name = choice.doc ? choice.doc.filename : choice.local.name;
  const mime = choice.doc ? choice.doc.mime_type : choice.local.type;
  const size = choice.doc ? choice.doc.size_bytes : choice.local.size;
  const sub = choice.doc ? `${choice.doc.kind_label} · ${where(choice.doc)}` : "From this device";
  const hint = choice.doc ? (choice.doc.doc_kind === "brochure" ? `Here's the ${choice.doc.project.name} brochure` : choice.doc.doc_kind === "price_list" ? `Here's the price list for ${choice.doc.project.name}` : choice.doc.doc_kind === "floor_plan" ? "Here's the floor plan we discussed" : "Here you go") : "Here you go";
  const view = async () => {
    if (!choice.doc) { window.open(URL.createObjectURL(choice.local), "_blank"); return; }
    try { const r = await api.get<{ url: string }>(`/api/v1/files/${choice.doc.id}/url`); window.open(r.url, "_blank"); }
    catch (e) { toast.error("Couldn't open the file", errText(e)); }
  };
  return (
    <div className="space-y-3">
      <PanelHead title={`Send to ${firstName}`} onBack={onBack} onClose={onClose} />
      <div className="wa-bar flex items-center gap-3 rounded-lg p-3">
        <DocIcon mime={mime} big />
        <div className="min-w-0 flex-1">
          <p className="line-clamp-2 break-words text-sm font-medium" translate="no">{name}</p>
          <p className="mt-0.5 text-xs" style={{ color: "var(--wa-meta)" }}>{sub} · {fileSize(size)}</p>
        </div>
        <Button type="button" variant="ghost" size="sm" onClick={() => void view()} aria-label={`View ${name}`}><Eye /><span className="max-sm:hidden">View</span></Button>
      </div>
      {windowOpen ? (
        <label className="block">
          <span className="mb-1 block text-xs font-medium" style={{ color: "var(--wa-meta)" }}>Message with it (optional)</span>
          <Input value={caption} onChange={(e) => setCaption(e.target.value)} maxLength={1000} placeholder={hint} onKeyDown={(e) => { if (e.key === "Enter" && !busy) { e.preventDefault(); onSend(caption); } }} />
        </label>
      ) : (
        <p className="text-xs" style={{ color: "var(--wa-meta)" }}>{firstName} hasn&apos;t written in the last 24 hours, so this goes inside your brochure template, with their name and the file name filled in.</p>
      )}
      <div className="flex justify-end gap-2">
        {onBack && <Button type="button" variant="ghost" size="sm" onClick={onBack}>Choose another</Button>}
        <Button type="button" size="sm" loading={busy} onClick={() => onSend(caption)}><Send /> Send</Button>
      </div>
    </div>
  );
}

function PanelHead({ title, onBack, onClose }: { title: string; onBack?: () => void; onClose: () => void }) {
  return (
    <div className="flex items-center gap-1">
      {onBack && <button type="button" className="wa-icon -ml-1 size-8" aria-label="Back" title="Back" onClick={onBack}><ArrowLeft className="size-4" /></button>}
      <p className="flex-1 text-sm font-medium">{title}</p>
      <button type="button" className="wa-icon size-8" aria-label="Close" title="Close" onClick={onClose}><X className="size-4" /></button>
    </div>
  );
}

function Group({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <section className="mb-1">
      <p className="flex items-center gap-1.5 px-2 pb-1 pt-2 text-[0.6875rem] font-semibold uppercase tracking-wide" style={{ color: "var(--wa-meta)" }}><Building2 className="size-3.5" /> {label}</p>
      <ul>{children}</ul>
    </section>
  );
}

function DocIcon({ mime, big }: { mime: string; big?: boolean }) {
  const img = isImage(mime);
  return (
    <span className={cn("flex shrink-0 items-center justify-center rounded-lg text-white", big ? "size-11" : "size-9", img ? "bg-[#7f66ff]" : "bg-[#e5533d]")} aria-hidden>
      {img ? <ImageIcon className={big ? "size-5" : "size-4"} /> : <FileText className={big ? "size-5" : "size-4"} />}
    </span>
  );
}

/** Upload a file picked from the device to this lead / client, so it can be sent (and kept with their other files). */
export function useUploadToRecord(entity: "lead" | "contact", id: string) {
  const qc = useQueryClient();
  return async (f: File) => {
    const fd = new FormData(); fd.append("file", f); fd.append(`${entity}_id`, id);
    const r = await api.upload<{ id: string }>("/api/v1/files", fd);
    qc.invalidateQueries({ queryKey: ["files", entity, id] }); qc.invalidateQueries({ queryKey: ["wa-header-files", entity, id] });
    return r.id;
  };
}
