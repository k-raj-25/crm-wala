"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Building2, Check, CheckCheck, Download, EllipsisVertical, ExternalLink, FileText, Megaphone, Mic, Monitor, Paperclip, PictureInPicture2, Search, Send, SendHorizontal, Smile, Speech, Trash2, UploadCloud, X, XCircle } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { ApiError, Avatar, Badge, Button, ConfirmDialog, DropdownContent, DropdownItem, DropdownMenu, DropdownTrigger, EmptyState, ErrorState, Field, Input, NativeSelect, Popover, PopoverContent, PopoverTrigger, Skeleton, Spinner, cn, dayLabel, formatDate, useToast, WhatsAppIcon, MetaIcon } from "@crm/ui";
import { AsyncSelect } from "@/components/forms/fields";
import { useDictation } from "@/lib/ai";
import { api } from "@/lib/api";
import { useAccess } from "@/lib/queries";
import { useWaPopup } from "@/lib/wa-popup";
import { WaMedia, type WaMediaInfo } from "./media";
import { DocConfirm, DocPicker, localFileProblem, useUploadToRecord, type DocChoice } from "./doc-share";
import { RecordingBar, useVoiceRecorder, voiceSupported } from "./recorder";

export type WaTemplate = { name: string; language: string; category: string | null; body: string; body_params: number; param_names: string[]; header: string | null; header_text?: string | null; footer?: string | null; supported: boolean; header_file?: HeaderFile | null };
type HeaderFile = { id: string; filename: string; mime_type: string; missing?: boolean };
export type WaMessage = { id: string; direction: "inbound" | "outbound"; status: "sent" | "delivered" | "read" | "failed" | "received"; kind: string; body: string | null; template_name: string | null; error: string | null; error_from_meta?: boolean; created_at: string; data: { filename?: string }; sender?: { id: string; name: string } | null; campaign?: { id: string; name: string } | null; media?: WaMediaInfo | null };
export type Consent = { status: "allowed" | "stopped" | null; at: string | null; source: string | null };
type Conversation = { phone: string | null; connected: boolean; window_open: boolean; practice?: boolean; doc_template?: boolean; messages: WaMessage[]; has_more?: boolean; wa_marketing?: Consent };
/** How many messages the chat opens with; older ones load in pages of this size as the rep scrolls up. */
const PAGE = 30;
/** Messages kept per chat for this visit to the CRM (cleared on reload). */
const chats = new Map<string, { byId: Map<string, WaMessage>; more: boolean | null }>();
const chatStore = (key: string) => { let x = chats.get(key); if (!x) { x = { byId: new Map(), more: null }; chats.set(key, x); } return x; };
const byTime = (a: WaMessage, b: WaMessage) => (a.created_at < b.created_at ? -1 : a.created_at > b.created_at ? 1 : a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
export type UnitDoc = { id: string; filename: string; mime_type: string; size_bytes: number; doc_kind: string | null; scope: "unit" | "project"; created_at: string };

export const DOC_KINDS: [string, string][] = [["brochure", "Brochure"], ["floor_plan", "Floor plan"], ["price_list", "Price list"], ["other", "Other"]];
export const WA_GREEN = "#25d366";
const errText = (e: unknown) => (e instanceof ApiError ? e.message : "Something went wrong. Please try again.");
const templateKey = (t: WaTemplate) => `${t.name}|${t.language}`;
const fill = (body: string, names: string[], params: string[]) => body.replace(/\{\{\s*(\w+)\s*\}\}/g, (m, n) => params[names.indexOf(n)] || m);

export function useWaTemplates(enabled = true) {
  return useQuery({ queryKey: ["wa-templates"], enabled, staleTime: 5 * 60_000, retry: false, queryFn: () => api.get<WaTemplate[]>("/api/v1/whatsapp/templates") });
}

function Ticks({ m }: { m: WaMessage }) {
  if (m.direction === "inbound") return null;
  if (m.status === "failed") return <XCircle className="size-3.5 text-danger" aria-label="Failed" />;
  if (m.status === "sent") return <Check className="size-4" aria-label="Sent" />;
  return <CheckCheck className="size-4" style={m.status === "read" ? { color: "var(--wa-read)" } : undefined} aria-label={m.status === "read" ? "Read" : "Delivered"} />;
}

/** Why an approved template can't go to this person from the chat, or null when it can. Shown next to it, never hidden. */
function blockedReason(t: WaTemplate, stopped: boolean): string | null {
  if (!t.supported) return "needs link or header values the CRM can't fill yet";
  if (stopped && t.category?.toUpperCase() === "MARKETING") return "they asked to stop offers";
  return null;
}
const isMediaHeader = (t?: WaTemplate) => t?.header === "IMAGE" || t?.header === "DOCUMENT";
const fitsHeader = (t: WaTemplate, mime: string) => (t.header === "IMAGE" ? mime === "image/jpeg" || mime === "image/png" : ["application/pdf", "image/jpeg", "image/png"].includes(mime));

/** Template picker: every approved template, one input per {{n}} placeholder, a photo / PDF for templates that show one at the top, and a live preview. */
function TemplateComposer({ templates, defaults, onSend, busy, entity, id, stopped }: { templates: WaTemplate[]; defaults: string[]; onSend: (t: WaTemplate, params: string[], fileId?: string) => Promise<unknown>; busy: boolean; entity: "lead" | "contact"; id: string; stopped: boolean }) {
  const toast = useToast(); const qc = useQueryClient();
  const [key, setKey] = React.useState("");
  const t = templates.find((x) => templateKey(x) === key && !blockedReason(x, stopped));
  const [params, setParams] = React.useState<string[]>([]);
  const [fileId, setFileId] = React.useState("");
  const [uploading, setUploading] = React.useState(false);
  const picker = React.useRef<HTMLInputElement>(null);
  const media = isMediaHeader(t);
  // Files already on this record, for the photo / PDF at the top of the template.
  // Each is marked if its saved copy is gone from the server's storage: WhatsApp can't be sent those, so they can't be picked.
  const files = useQuery({ queryKey: ["wa-header-files", entity, id], enabled: media, queryFn: () => api.get<HeaderFile[]>("/api/v1/whatsapp/header-files", { [`${entity}_id`]: id }) });
  const [lost, setLost] = React.useState<string | null>(null);
  const choices = React.useMemo(() => {
    if (!t || !media) return [];
    const list = [...(t.header_file ? [t.header_file] : []), ...(files.data ?? []).filter((f) => f.id !== t.header_file?.id)];
    return list.filter((f) => fitsHeader(t, f.mime_type));
  }, [t, media, files.data]);
  React.useEffect(() => {
    if (t) setParams(Array.from({ length: t.body_params }, (_, i) => defaults[i] ?? ""));
    setFileId(t?.header_file && !t.header_file.missing && fitsHeader(t, t.header_file.mime_type) ? t.header_file.id : "");
    setLost(null);
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  const upload = async (f: File | undefined) => {
    if (!f || !t) return;
    if (!fitsHeader(t, f.type)) { toast.error("That file can't go at the top", t.header === "IMAGE" ? "This template shows a photo. Choose a JPG or PNG." : "Choose a PDF, JPG or PNG."); return; }
    setUploading(true);
    try {
      const fd = new FormData(); fd.append("file", f); fd.append(`${entity}_id`, id);
      const r = await api.upload<HeaderFile>("/api/v1/files", fd);
      qc.invalidateQueries({ queryKey: ["wa-header-files", entity, id] }); qc.invalidateQueries({ queryKey: ["files", entity, id] }); setFileId(r.id); setLost(null);
    } catch (e) { toast.error(`Couldn't upload ${f.name}`, errText(e)); } finally { setUploading(false); if (picker.current) picker.current.value = ""; }
  };
  if (!templates.length) return <p className="text-sm text-fg-muted">No approved templates yet. Write one under Campaigns › Templates, or in WhatsApp Manager, and it shows up here once Meta approves it.</p>;
  const label = (x: WaTemplate) => `${x.name.replace(/_/g, " ")} (${x.language})${x.category ? ` · ${humanise(x.category.toLowerCase())}` : ""}`;
  const submit = async () => {
    if (!t) return;
    const err = await onSend(t, params, media ? fileId : undefined);
    // The file's saved copy was lost after the list loaded: say so right here, next to Upload, and stop offering it.
    if (err instanceof ApiError && err.code === "file_missing") {
      setLost(choices.find((f) => f.id === fileId)?.filename ?? "That file"); setFileId("");
      qc.invalidateQueries({ queryKey: ["wa-header-files", entity, id] }); qc.invalidateQueries({ queryKey: ["wa-templates"] });
    }
  };
  const picked = templates.find((x) => templateKey(x) === key);
  const why = picked ? blockedReason(picked, stopped) : null;
  return (
    <div className="space-y-3">
      <Field label="Template"><NativeSelect value={key} onChange={(e) => setKey(e.target.value)}><option value="">Choose an approved template…</option>{templates.map((x) => { const r = blockedReason(x, stopped); return <option key={templateKey(x)} value={templateKey(x)} disabled={!!r}>{`${label(x)}${r ? ` (${r})` : ""}`}</option>; })}</NativeSelect></Field>
      {why && <p className="text-sm text-fg-muted">This template can&apos;t be sent here: {why}.</p>}
      {t && <>
        {media && <Field label={t.header === "IMAGE" ? "Photo at the top" : "PDF at the top"}>
          <div className="flex gap-2">
            <NativeSelect className="min-w-0 flex-1" value={fileId} onChange={(e) => setFileId(e.target.value)}>
              <option value="">{files.isLoading ? "Loading files…" : choices.length ? "Choose a file…" : "No files yet: upload one"}</option>
              {choices.map((f) => <option key={f.id} value={f.id} disabled={!!f.missing}>{`${f.filename}${f.missing ? " (lost from storage: upload it again)" : f.id === t.header_file?.id ? " (approved with the template)" : ""}`}</option>)}
            </NativeSelect>
            <input ref={picker} type="file" hidden accept={t.header === "IMAGE" ? "image/jpeg,image/png" : "application/pdf,image/jpeg,image/png"} onChange={(e) => void upload(e.target.files?.[0])} />
            <Button type="button" size="sm" variant="secondary" loading={uploading} onClick={() => picker.current?.click()}><UploadCloud /> Upload</Button>
          </div>
          {lost && <p role="alert" className="mt-1.5 text-xs text-danger">{lost}&apos;s saved copy is gone from the server, so it can&apos;t be sent. Press Upload to add the file again, or choose another.</p>}
        </Field>}
        {params.map((p, i) => <Field key={i} label={/^\d+$/.test(t.param_names[i] ?? "") ? `Placeholder {{${t.param_names[i]}}}` : (t.param_names[i] ?? "").replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase())}><Input value={p} onChange={(e) => setParams(params.map((x, j) => (j === i ? e.target.value : x)))} maxLength={200} /></Field>)}
        <p translate="no" className="whitespace-pre-line rounded-lg bg-bg-subtle px-3 py-2 text-[0.8125rem] text-fg-muted">{fill(t.body, t.param_names, params)}</p>
        <div className="flex justify-end"><Button size="sm" loading={busy} disabled={params.some((p) => !p.trim()) || (media && !fileId)} onClick={() => void submit()}><Send /> Send template</Button></div>
      </>}
    </div>
  );
}

const CONSENT_LABEL = { allowed: "Allowed", stopped: "Stopped", none: "Not asked yet" } as const;

/** Whether this person may get WhatsApp campaigns: who recorded it and when, and a way to change it. */
export function ConsentRow({ entity, id, consent, canEdit }: { entity: "lead" | "contact"; id: string; consent: Consent; canEdit: boolean }) {
  const qc = useQueryClient(); const toast = useToast();
  const set = async (status: Consent["status"]) => {
    try { await api.post("/api/v1/wa-campaigns/consent", { entity_type: entity, ids: [id], status }); qc.invalidateQueries({ queryKey: ["wa-conversation", entity, id] }); qc.invalidateQueries({ queryKey: ["timeline"] }); toast.success("Saved"); }
    catch (e) { toast.error("Couldn't save", errText(e)); }
  };
  const key = consent.status ?? "none";
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-xl border border-border px-3 py-2 text-xs">
      <Megaphone className="size-3.5 text-fg-subtle" /><span className="text-fg-muted">WhatsApp offers</span>
      <Badge tone={key === "allowed" ? "success" : key === "stopped" ? "danger" : "neutral"}>{CONSENT_LABEL[key]}</Badge>
      {consent.source && <span className="min-w-0 truncate text-fg-subtle" title={consent.at ? formatDate(consent.at, "datetime") : undefined}>{consent.source}{consent.at ? ` · ${formatDate(consent.at)}` : ""}</span>}
      {canEdit && <DropdownMenu><DropdownTrigger asChild><Button size="sm" variant="ghost" className="ml-auto h-7 px-2 text-xs">Change</Button></DropdownTrigger><DropdownContent>
        <DropdownItem onSelect={() => set("allowed")}>Allowed: they said yes</DropdownItem>
        <DropdownItem onSelect={() => set(null)}>Not asked yet</DropdownItem>
        <DropdownItem onSelect={() => set("stopped")}>Stopped: don't send offers</DropdownItem>
      </DropdownContent></DropdownMenu>}
    </div>
  );
}

const EMOJIS = ["😊", "🙏", "👍", "😀", "😂", "😍", "🤝", "👏", "🎉", "🙂", "😅", "🤔", "😇", "👌", "✅", "❤️", "🔥", "⭐", "🏠", "🏢", "🔑", "📍", "📞", "📅", "⏰", "📄", "💰", "🎊", "🌟", "🚗", "☀️", "🌙"];
const waTime = (iso: string) => new Date(iso).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit", hour12: true }).toLowerCase();
const dayKey = (iso: string) => new Date(iso).toDateString();
const humanise = (name: string) => name.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
const DICTATION_LANG: Record<string, string> = { hi: "hi-IN", pa: "pa-IN" };

/** Who sent one of our messages: the company shares one number, so every sent bubble names its sender ("You" for your own). */
function senderLabel(m: WaMessage, meId?: string) {
  if (m.direction !== "outbound") return null;
  if (m.campaign) return <>Campaign · <span translate="no">{m.campaign.name}</span></>;
  if (!m.sender) return "Automation";
  if (m.sender.id === meId) return "You";
  return <span translate="no">{m.sender.name}</span>;
}

/** One chat bubble, drawn like WhatsApp: tail on the first of a run, clock time and ticks tucked in the bottom-right corner. */
function Bubble({ m, first, label, template, from }: { m: WaMessage; first: boolean; label: React.ReactNode; template?: WaTemplate; from?: string }) {
  const out = m.direction === "outbound";
  const isTemplate = !!m.template_name;
  const media = m.media;
  // A sticker floats on the wallpaper with no bubble, like WhatsApp; a photo with no caption has the time over its corner.
  const sticker = media?.type === "sticker" && media.status === "ready" && !m.body;
  const overPicture = !!media && media.status === "ready" && (media.type === "image" || media.type === "sticker") && !m.body && !m.error;
  // Room at the end of the last line for the time and ticks, which sit in the corner.
  const spacer = <span className={cn("wa-meta-space", out && "wa-meta-space-out")} aria-hidden />;
  return (
    <div data-msg={m.id} className={cn("flex flex-col", out ? "items-end" : "items-start", first ? "mt-3" : label ? "mt-1.5" : "mt-0.5")}>
      {/* The sender's name sits just above each of our bubbles, small and quiet. */}
      {label && <p className="wa-sender">{label}</p>}
      <div className={cn("wa-bubble", out ? "wa-out" : "wa-in", first && !sticker && "wa-tail", media && "wa-has-media", sticker && "wa-sticker")}>
        {media ? <WaMedia messageId={m.id} media={media} from={out ? undefined : from} mine={out} />
          : m.data?.filename && <p className="wa-doc"><FileText className="size-5 shrink-0" style={{ color: "var(--wa-meta)" }} /><span className="min-w-0 truncate">{m.data.filename}</span></p>}
        {isTemplate && <p translate="no" className="mb-1 font-semibold">{template?.header_text || humanise(m.template_name!)}</p>}
        {(m.body || (!isTemplate && !media)) && <p translate={m.body ? "no" : undefined} className={cn("whitespace-pre-wrap break-words", media && "mt-1")}>{m.body}{!isTemplate && spacer}</p>}
        {media && !m.body && !isTemplate && !overPicture && <p className="h-3.5" aria-hidden />}
        {isTemplate && <p translate="no" className="mt-1 text-[0.8125rem]" style={{ color: "var(--wa-meta)" }}>{template?.footer || "WhatsApp template"}{spacer}</p>}
        {m.error && <p className="mt-1 flex items-start gap-1 text-xs text-danger">{m.error_from_meta && <MetaIcon className="mt-px size-3.5 shrink-0" title="This message is from Meta (WhatsApp), not the CRM" />}<span>{m.error}</span></p>}
        <span className={cn("wa-meta", overPicture && "wa-meta-over")} title={formatDate(m.created_at, "datetime")}>{waTime(m.created_at)}<Ticks m={m} /></span>
      </div>
    </div>
  );
}

/** WhatsApp conversation with a lead or contact, drawn like WhatsApp itself: header, doodle wallpaper, bubbles, composer. */
export function WhatsAppTab({ entity, id, firstName, name, draft, popup, active = true, onPopOut }: {
  entity: "lead" | "contact"; id: string; firstName: string; name?: string;
  /** a message to put in the box (n changes each time, so the same text can be sent again) */ draft?: { text: string; n: number };
  /** Shown inside the floating WhatsApp window: fills it, and the header gets a button to open the lead's (or client's) page. */
  popup?: { onOpenRecord: () => void };
  /** False while this chat is hidden behind another one in the window: it stops checking for new messages until it is shown again. */
  active?: boolean;
  /** Called after the chat was popped out into the floating window (the page can then drop its own copy). */
  onPopOut?: () => void;
}) {
  const qc = useQueryClient(); const toast = useToast(); const { can, me } = useAccess(); const pop = useWaPopup();
  // The newest page, refreshed every few seconds while the chat is showing.
  const conv = useQuery({ queryKey: ["wa-conversation", entity, id, "latest"], refetchInterval: (q) => (q.state.status === "error" || !active ? false : 3_000), retry: 1, queryFn: () => api.get<Conversation>("/api/v1/whatsapp/conversation", { [`${entity}_id`]: id, limit: PAGE }) });
  const c = conv.data;
  // Every message loaded for this chat so far (the newest page, refreshed every few seconds, plus the older pages loaded by
  // scrolling up) is kept for the whole visit, so switching to Activity or Notes and back doesn't load them all again, and a
  // message that slides out of the newest page as replies arrive doesn't leave a gap. The newest copy of a message wins (ticks change).
  const chatKey = `${entity}:${id}`;
  const store = chatStore(chatKey);
  const [olderTick, setOlderTick] = React.useState(0);
  const messages = React.useMemo(() => {
    for (const m of c?.messages ?? []) store.byId.set(m.id, m);
    return [...store.byId.values()].sort(byTime);
  }, [c?.messages, store, olderTick]); // eslint-disable-line react-hooks/exhaustive-deps
  const hasOlder = (store.more !== null ? store.more : c?.has_more) ?? false;
  const [loadingOlder, setLoadingOlder] = React.useState(false);
  const loadOlder = React.useCallback(async () => {
    if (loadingOlder || !hasOlder || !messages.length) return;
    setLoadingOlder(true);
    try {
      const r = await api.get<{ messages: WaMessage[]; has_more: boolean }>("/api/v1/whatsapp/conversation", { [`${entity}_id`]: id, limit: PAGE, before: messages[0].id });
      for (const m of r.messages) if (!store.byId.has(m.id)) store.byId.set(m.id, m);
      store.more = r.has_more; setOlderTick((n) => n + 1);
    } catch (e) { toast.error("Couldn't load older messages", errText(e)); } finally { setLoadingOlder(false); }
  }, [loadingOlder, hasOlder, messages, entity, id, store, toast]);
  const loadOlderRef = React.useRef(loadOlder); loadOlderRef.current = loadOlder;
  const templates = useWaTemplates(!!c?.connected);
  const [text, setText] = React.useState(""); const [busy, setBusy] = React.useState(false); const [mode, setMode] = React.useState<"text" | "template" | "doc">("text");
  // Attach → Property document / From this device: the file waiting to be confirmed (null while picking from the list).
  const [doc, setDoc] = React.useState<DocChoice | null>(null);
  const devicePick = React.useRef<HTMLInputElement>(null);
  const uploadToRecord = useUploadToRecord(entity, id);
  const [search, setSearch] = React.useState<string | null>(null);
  const scroller = React.useRef<HTMLDivElement>(null); const box = React.useRef<HTMLTextAreaElement>(null);
  const dictation = useDictation((t) => setText((x) => (x ? `${x} ${t}` : t)));
  const [canRecord, setCanRecord] = React.useState(false);
  React.useEffect(() => setCanRecord(voiceSupported()), []);
  React.useEffect(() => { if (!draft?.text) return; setText(draft.text); setMode("text"); setTimeout(() => { box.current?.focus(); const l = box.current?.value.length ?? 0; box.current?.setSelectionRange(l, l); }, 150); }, [draft?.n]); // eslint-disable-line react-hooks/exhaustive-deps
  const sendVoiceRef = React.useRef<() => void>(() => undefined);
  const voice = useVoiceRecorder(() => sendVoiceRef.current());
  const lastId = messages[messages.length - 1]?.id;
  const content = React.useRef<HTMLDivElement>(null);
  // The chat opens hidden behind a spinner for a moment, while the newest page's photos load, and is shown already at the newest
  // message, so nothing shifts as it appears. A slow photo doesn't hold it up for more than a couple of seconds.
  const [revealed, setRevealed] = React.useState(false);
  // "Stuck" = the rep is at the newest message, so the chat follows whatever is added. Only the rep's own scrolling (wheel,
  // trackpad, touch, keys, dragging the scrollbar) can un-stick it; scrolls the browser makes by itself as content changes size
  // are ignored. When not stuck, the message at the top of the view is kept in place as photos above it load and older pages
  // are added above it (done here because Safari doesn't do this by itself).
  const stuck = React.useRef(true);
  const anchor = React.useRef<{ node: Element; top: number } | null>(null);
  const rememberRef = React.useRef<() => void>(() => undefined);
  // Where the chat last scrolled itself to. The browser reports that scroll a frame later, by when a photo may have changed the
  // layout again; that late report must not be taken as the rep scrolling, or as the place to keep.
  const selfTop = React.useRef(-1);
  const pin = React.useCallback((el: HTMLElement) => { el.scrollTop = el.scrollHeight; selfTop.current = el.scrollTop; }, []);
  const toBottom = React.useCallback(() => { const el = scroller.current; if (el) { stuck.current = true; pin(el); } }, [pin]);
  const chatShown = !!(c?.connected && c.phone);
  React.useEffect(() => {
    const el = scroller.current; const inner = content.current; if (!el || !inner) return;
    let touchedAt = 0; let raf = 0;
    // Pushing up against the top (wheel or finger) asks for older messages too: there's no scroll to report once at the very top.
    const touched = () => { touchedAt = Date.now(); if (el.scrollTop < 400) void loadOlderRef.current(); };
    const onKey = (e: KeyboardEvent) => { if (["ArrowUp", "ArrowDown", "PageUp", "PageDown", "Home", "End", " "].includes(e.key)) touched(); };
    const onDown = (e: PointerEvent) => { if (e.target === el) touched(); }; // the scrollbar itself
    const remember = () => {
      const top0 = el.getBoundingClientRect().top;
      // Only a message counts: the notices and the "Load older messages" row sit above every page, so holding one of them still
      // would leave the view at the top while a page is added below it.
      for (const n of Array.from(inner.querySelectorAll("[data-msg]"))) { const r = n.getBoundingClientRect(); if (r.bottom > top0) { anchor.current = { node: n, top: r.top - top0 }; return; } }
    };
    rememberRef.current = remember;
    const restore = () => {
      const a = anchor.current; if (!a || !a.node.isConnected) return;
      const now = a.node.getBoundingClientRect().top - el.getBoundingClientRect().top;
      if (Math.abs(now - a.top) >= 1) { el.scrollTop += now - a.top; selfTop.current = el.scrollTop; }
    };
    // A scroll within a moment of the rep touching the chat is theirs (trackpad and phone flings keep going after the finger lifts,
    // so each of their scrolls extends the moment); at the end it sticks again, anywhere above it doesn't. Near the top, the next
    // older page loads.
    const onScroll = () => {
      if (Math.abs(el.scrollTop - selfTop.current) < 1) return;
      if (Date.now() - touchedAt <= 1200) {
        touchedAt = Date.now(); stuck.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
        if (!stuck.current) remember();
      }
      if (el.scrollTop < 400 && el.clientHeight > 0) void loadOlderRef.current();
    };
    // Whenever the chat changes size (a photo lands, a message arrives, an older page is added, the box grows, the window resizes):
    // stay at the newest message if stuck, otherwise keep the rep's place. Again on the next frame for a photo that decodes late.
    const follow = () => {
      if (el.clientHeight === 0) return;
      const go = () => { if (stuck.current) pin(el); else restore(); };
      go(); cancelAnimationFrame(raf); raf = requestAnimationFrame(go);
    };
    el.addEventListener("scroll", onScroll, { passive: true });
    el.addEventListener("wheel", touched, { passive: true }); el.addEventListener("touchstart", touched, { passive: true }); el.addEventListener("touchmove", touched, { passive: true });
    el.addEventListener("keydown", onKey); el.addEventListener("pointerdown", onDown);
    el.addEventListener("load", follow, true); el.addEventListener("loadedmetadata", follow, true);
    const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(follow) : null;
    ro?.observe(inner); ro?.observe(el);
    follow();
    return () => {
      cancelAnimationFrame(raf); ro?.disconnect();
      el.removeEventListener("scroll", onScroll); el.removeEventListener("wheel", touched); el.removeEventListener("touchstart", touched); el.removeEventListener("touchmove", touched);
      el.removeEventListener("keydown", onKey); el.removeEventListener("pointerdown", onDown);
      el.removeEventListener("load", follow, true); el.removeEventListener("loadedmetadata", follow, true);
    };
  }, [chatShown, pin]);
  // A different chat opens fresh: hidden until ready, at its newest message.
  React.useEffect(() => { stuck.current = true; anchor.current = null; setRevealed(false); }, [entity, id]);
  // Show the chat once the photos in it have loaded (no spinners left, every picture decoded), or after 2.5 seconds at most.
  React.useEffect(() => {
    if (!chatShown || revealed) return;
    const started = Date.now();
    const t = setInterval(() => {
      const el = scroller.current; const inner = content.current; if (!el || !inner || el.clientHeight === 0) return;
      const ready = !inner.querySelector(".wa-media-load") && Array.from(inner.querySelectorAll("img")).every((i) => i.complete);
      if (ready || Date.now() - started > 2500) { clearInterval(t); toBottom(); setRevealed(true); requestAnimationFrame(toBottom); }
    }, 50);
    return () => clearInterval(t);
  }, [chatShown, revealed, toBottom]);
  // A new message at the bottom (or one you just sent) follows if stuck.
  React.useEffect(() => { if (stuck.current) toBottom(); }, [lastId, toBottom]);
  // Coming back to a chat that was hidden (popup tab, or the page's tab): catch up at once, and land on the newest message.
  const wasActive = React.useRef(active);
  React.useEffect(() => {
    if (active && !wasActive.current) { void qc.invalidateQueries({ queryKey: ["wa-conversation", entity, id] }); stuck.current = true; requestAnimationFrame(toBottom); }
    wasActive.current = active;
  }, [active, qc, entity, id, toBottom]);
  // A new reply also lands on the Activity timeline, so refresh it when the chat grows.
  React.useEffect(() => { if (lastId !== undefined) qc.invalidateQueries({ queryKey: ["timeline"] }); }, [lastId, qc]);
  // The message box grows with what you type, up to about six lines, like WhatsApp's.
  React.useEffect(() => { const el = box.current; if (el) { el.style.height = "auto"; el.style.height = `${Math.min(el.scrollHeight, 144)}px`; } }, [text]);
  const send = async (body: Record<string, unknown>) => {
    setBusy(true); stuck.current = true;
    // A sent template closes its panel, so the chat (and the message that just went) is visible again.
    try { await api.post("/api/v1/whatsapp/send", { [`${entity}_id`]: id, ...body }); setText(""); if (body.template) setMode("text"); qc.invalidateQueries({ queryKey: ["wa-conversation", entity, id] }); qc.invalidateQueries({ queryKey: ["timeline"] }); toast.success("Sent on WhatsApp"); return null; }
    catch (e) { toast.error("Couldn't send", errText(e)); return e; } finally { setBusy(false); }
  };
  const openDocs = () => { setDoc(null); setMode("doc"); };
  const closeDocs = () => { setDoc(null); setMode("text"); };
  const pickFromDevice = (f: File | undefined) => {
    if (devicePick.current) devicePick.current.value = "";
    if (!f) return;
    const problem = localFileProblem(f);
    if (problem) { toast.error(`Can't send ${f.name}`, problem); return; }
    setDoc({ local: f }); setMode("doc");
  };
  const sendDoc = async (caption: string) => {
    if (!doc || busy) return;
    setBusy(true); stuck.current = true;
    try {
      const fileId = doc.doc ? doc.doc.id : await uploadToRecord(doc.local);
      const m = await api.post<WaMessage>("/api/v1/whatsapp/send", { [`${entity}_id`]: id, file_id: fileId, ...(doc.doc?.unit ? { unit_id: doc.doc.unit.id } : {}), caption: caption.trim() || undefined });
      qc.invalidateQueries({ queryKey: ["wa-conversation", entity, id] }); qc.invalidateQueries({ queryKey: ["timeline"] });
      toast.success("Sent on WhatsApp", m.kind === "template" ? `${firstName} hasn't written in 24 hours, so it went inside your brochure template.` : undefined);
      closeDocs();
    } catch (e) {
      toast.error("Couldn't send", errText(e));
      if (e instanceof ApiError && e.code === "file_missing") qc.invalidateQueries({ queryKey: ["wa-property-docs", entity, id] });
    } finally { setBusy(false); }
  };
  const startVoice = async () => {
    if (dictation.on) dictation.stop();
    try { await voice.start(); }
    catch { toast.error("Couldn't use the microphone", "Allow microphone access for this site in your browser, then try again."); }
  };
  const sendVoice = async () => {
    if (busy) return;
    setBusy(true); stuck.current = true;
    try {
      const blob = await voice.finish();
      if (!blob) { toast.error("Nothing was recorded", "Hold the phone closer and try again."); return; }
      const ext = blob.type.includes("ogg") ? "ogg" : blob.type.includes("mp4") ? "m4a" : "webm";
      const fd = new FormData(); fd.append(`${entity}_id`, id); fd.append("file", blob, `voice-note.${ext}`);
      await api.upload("/api/v1/whatsapp/send-voice", fd);
      qc.invalidateQueries({ queryKey: ["wa-conversation", entity, id] }); qc.invalidateQueries({ queryKey: ["timeline"] }); toast.success("Voice note sent");
    } catch (e) { toast.error("Couldn't send the voice note", errText(e)); } finally { setBusy(false); }
  };
  sendVoiceRef.current = () => { void sendVoice(); };
  if (conv.isLoading) return <Skeleton className="h-60 w-full" />;
  // A failed request is not the same as "not connected": say what went wrong (a 404 here means the API is older than this screen).
  if (conv.isError) return <ErrorState compact title="Couldn't load WhatsApp" description={(conv.error as ApiError)?.status === 404 ? "The server doesn't have WhatsApp messaging yet. Restart the API and run database migrations, then try again." : errText(conv.error)} onRetry={() => conv.refetch()} />;
  if (!c?.connected) return <EmptyState compact icon={<WhatsAppIcon />} title="WhatsApp isn't connected" description="Connect your WhatsApp Business number to message clients from here." action={can("integrations.manage") ? <Button variant="secondary" size="sm" asChild><Link href="/app/integrations?connect=whatsapp">Connect WhatsApp</Link></Button> : undefined} />;
  if (!c.phone) return <EmptyState compact icon={<WhatsAppIcon />} title="No mobile number" description="Add a mobile number to this record to message them on WhatsApp." />;
  const windowOpen = c.window_open; // Outside the 24-hour window only a template can go, so the composer is a "Send a template" bar that opens the panel.
  const docsOk = windowOpen || !!c.doc_template; // after 24 hours a document can only go inside the brochure template
  const tab = mode === "template" ? "template" : mode === "doc" && docsOk ? "doc" : windowOpen ? "text" : "closed"; const canSend = can("emails.create");
  const q = search?.trim().toLowerCase() ?? "";
  const shown = q ? messages.filter((m) => [m.body, m.data?.filename, m.template_name, m.media?.filename, m.media && (m.media.type === "audio" && m.media.voice ? "voice note" : m.media.type === "image" ? "photo" : m.media.type)].some((v) => v?.toLowerCase().includes(q))) : messages;
  const tplByName = new Map((templates.data ?? []).map((t) => [t.name, t]));
  const sendText = () => { if (text.trim() && !busy) send({ text }); };
  const insert = (e: string) => {
    const el = box.current; const at = el?.selectionStart ?? text.length; const to = el?.selectionEnd ?? text.length;
    setText(text.slice(0, at) + e + text.slice(to));
    requestAnimationFrame(() => { el?.focus(); el?.setSelectionRange(at + e.length, at + e.length); });
  };
  const dictate = () => {
    if (dictation.on) return dictation.stop();
    const lang = typeof document !== "undefined" ? document.documentElement.lang : "en";
    dictation.start(DICTATION_LANG[lang] ?? "en-IN");
  };
  const title = name || firstName;
  const recordWord = entity === "lead" ? "lead" : "client";
  return (
    <div className={popup ? "flex h-full min-h-0 flex-col" : "space-y-3"}>
      {!popup && c.wa_marketing && <ConsentRow entity={entity} id={id} consent={c.wa_marketing} canEdit={can(entity === "lead" ? "leads.update" : "contacts.update")} />}
      <div className={cn("wa-chat flex flex-col overflow-hidden", popup ? "min-h-0 flex-1" : "h-[min(40rem,75dvh)] rounded-xl border border-border")}>
        {/* Header: who you're talking to, like the top bar of a WhatsApp chat. */}
        <div className="wa-bar flex h-14 shrink-0 items-center gap-3 px-3">
          {search === null ? <>
            <Avatar name={title} size={38} />
            <div className="min-w-0 flex-1 leading-tight">
              <p translate="no" className="truncate font-medium">{title}</p>
              <p className="truncate text-xs" style={{ color: "var(--wa-meta)" }}><span translate="no">{c.phone}</span> · {windowOpen ? "free messages open" : "templates only"}</p>
            </div>
            {popup && <button type="button" className="wa-icon" aria-label={`Open ${recordWord} details`} title={`Open ${recordWord} details`} onClick={popup.onOpenRecord}><ExternalLink className="size-5" /></button>}
            {!popup && pop && <button type="button" className="wa-icon" aria-label="Pop out chat" title="Pop out chat: keep it open while you use the rest of the CRM" onClick={() => { pop.open({ entity, id, name: title }); onPopOut?.(); }}><PictureInPicture2 className="size-5" /></button>}
            <button type="button" className="wa-icon" aria-label="Search this chat" onClick={() => setSearch("")}><Search className="size-5" /></button>
            <DropdownMenu><DropdownTrigger asChild><button type="button" className="wa-icon" aria-label="Chat menu"><EllipsisVertical className="size-5" /></button></DropdownTrigger><DropdownContent align="end">
              {popup && <DropdownItem onSelect={popup.onOpenRecord}>Open {recordWord} details</DropdownItem>}
              {!popup && pop && <DropdownItem onSelect={() => { pop.open({ entity, id, name: title }); onPopOut?.(); }}>Pop out chat</DropdownItem>}
              <DropdownItem onSelect={() => setSearch("")}>Search</DropdownItem>
              {canSend && (windowOpen || !c.practice) && <DropdownItem onSelect={() => setMode(tab === "template" ? "text" : "template")}>{tab === "template" ? (windowOpen ? "Type a message" : "Close template") : "Send a template"}</DropdownItem>}
              {canSend && docsOk && <DropdownItem onSelect={openDocs}>Share a property document</DropdownItem>}
              <DropdownItem onSelect={toBottom}>Go to latest</DropdownItem>
            </DropdownContent></DropdownMenu>
          </> : <>
            <button type="button" className="wa-icon" aria-label="Close search" onClick={() => setSearch(null)}><ArrowLeft className="size-5" /></button>
            <input autoFocus value={search} onChange={(e) => setSearch(e.target.value)} onKeyDown={(e) => e.key === "Escape" && setSearch(null)} placeholder="Search…" aria-label="Search this chat" className="wa-field h-9 min-w-0 flex-1 rounded-lg px-3 text-sm outline-none" />
          </>}
        </div>

        {/* The chat itself on WhatsApp's doodle wallpaper. */}
        <div className="relative flex min-h-0 flex-1 flex-col">
        <div ref={scroller} className={cn("wa-wall min-h-0 flex-1 overflow-y-auto px-3 pb-3 sm:px-[6%]", !revealed && "invisible")} aria-busy={!revealed}>
          <div ref={content}>
          <p className="wa-notice wa-notice-info">Messages here go from your company&apos;s WhatsApp Business number.</p>
          {c.practice && <p className="wa-notice">Practice: messages stay in the CRM. Nobody receives them.</p>}
          {/* Older messages load by themselves as you scroll up; the button is there for a chat too short to scroll. */}
          {hasOlder && <div className="flex justify-center pt-2">
            {loadingOlder ? <span className="wa-day inline-flex items-center gap-2"><Spinner className="size-3.5" /> Loading older messages…</span>
              : <button type="button" className="wa-day" onClick={() => { stuck.current = false; rememberRef.current(); void loadOlder(); }}>Load older messages</button>}
          </div>}
          {!messages.length ? <p className="wa-notice">No WhatsApp messages yet.</p> : !shown.length ? <p className="wa-notice">No messages match “{search}”.</p> : shown.map((m, i) => {
            const prev = shown[i - 1]; const newDay = !prev || dayKey(prev.created_at) !== dayKey(m.created_at);
            const who = (x: WaMessage) => (x.direction === "inbound" ? "them" : x.campaign ? `c:${x.campaign.id}` : `s:${x.sender?.id ?? ""}`);
            const first = newDay || who(prev) !== who(m);
            const label = senderLabel(m, me?.user.id);
            return (
              <React.Fragment key={m.id}>
                {newDay && <p className="wa-day">{dayLabel(m.created_at)}</p>}
                <Bubble m={m} first={first} label={label} template={m.template_name ? tplByName.get(m.template_name) : undefined} from={title} />
              </React.Fragment>
            );
          })}
          {!windowOpen && <p className="wa-notice">It&apos;s been over 24 hours since {firstName} last wrote, so WhatsApp only allows an approved template.</p>}
          </div>
        </div>
        {!revealed && <div className="wa-wall absolute inset-0 grid place-items-center" role="status" aria-label="Loading the chat"><Spinner className="size-6" /></div>}
        </div>

        {/* Composer: attach, emoji, message box and mic or send, like WhatsApp's bottom bar. */}
        {canSend && (
          <div className="wa-bar shrink-0 px-2 py-2">
            <input ref={devicePick} type="file" hidden accept="application/pdf,image/jpeg,image/png" onChange={(e) => pickFromDevice(e.target.files?.[0])} />
            {tab === "template" ? (
              <div className="wa-panel space-y-3 rounded-xl p-3">
                <div className="flex items-center gap-2"><p className="flex-1 text-sm font-medium">Send a template</p><button type="button" className="wa-icon" aria-label="Close" title="Close" onClick={() => setMode("text")}><X className="size-4" /></button></div>
                {templates.isLoading ? <Skeleton className="h-10 w-full" /> : templates.isError ? <p className="text-sm text-danger">{errText(templates.error)}</p> : (
                  <TemplateComposer templates={templates.data ?? []} defaults={[firstName]} busy={busy} entity={entity} id={id} stopped={c.wa_marketing?.status === "stopped"} onSend={(t, params, fileId) => send({ template: { name: t.name, language: t.language, params }, ...(fileId ? { file_id: fileId } : {}) })} />
                )}
              </div>
            ) : tab === "doc" ? (
              <div className="wa-panel rounded-xl p-3">
                {doc ? <DocConfirm key={doc.doc ? doc.doc.id : doc.local.name} choice={doc} firstName={firstName} windowOpen={windowOpen} busy={busy} onBack={doc.doc ? () => setDoc(null) : undefined} onClose={closeDocs} onSend={(cap) => void sendDoc(cap)} />
                  : <DocPicker entity={entity} id={id} firstName={firstName} onPick={(d) => setDoc({ doc: d })} onClose={closeDocs} />}
              </div>
            ) : tab === "closed" ? (
              <div className="flex items-center gap-2 px-1">
                <p className="min-w-0 flex-1 text-xs" style={{ color: "var(--wa-meta)" }}>Only an approved template can go until {firstName} writes back.{text.trim() && " Your message is kept in the box and can go once they reply."}</p>
                <div className="flex shrink-0 flex-wrap justify-end gap-2">
                  {c.doc_template && <Button size="sm" variant="secondary" onClick={openDocs}><Building2 /> Share a document</Button>}
                  {!c.practice && <Button size="sm" onClick={() => setMode("template")}><FileText /> Send a template</Button>}
                </div>
              </div>
            ) : voice.state === "recording" ? (
              <RecordingBar seconds={voice.seconds} busy={busy} onCancel={voice.cancel} onSend={() => void sendVoice()} />
            ) : (
              <div className="flex items-end gap-1">
                <DropdownMenu><DropdownTrigger asChild><button type="button" className="wa-icon mb-0.5" aria-label="Attach"><Paperclip className="size-5" /></button></DropdownTrigger><DropdownContent align="start">
                  <DropdownItem icon={<Building2 />} onSelect={openDocs}><span className="block">Property document</span><span className="block text-xs text-fg-subtle">Brochure, price list, floor plan</span></DropdownItem>
                  <DropdownItem icon={<Monitor />} onSelect={() => devicePick.current?.click()}><span className="block">From this device</span><span className="block text-xs text-fg-subtle">A PDF or photo on this phone or computer</span></DropdownItem>
                  {!c.practice && <DropdownItem icon={<FileText />} onSelect={() => setMode("template")}><span className="block">Template</span><span className="block text-xs text-fg-subtle">An approved WhatsApp message</span></DropdownItem>}
                </DropdownContent></DropdownMenu>
                <div className="wa-field flex min-h-10 min-w-0 flex-1 items-end gap-1 rounded-3xl py-1 pl-1 pr-3">
                  <Popover><PopoverTrigger asChild><button type="button" className="wa-icon" aria-label="Emoji"><Smile className="size-5" /></button></PopoverTrigger>
                    <PopoverContent side="top" className="grid w-72 grid-cols-8 gap-1 p-2">{EMOJIS.map((e) => <button key={e} type="button" onClick={() => insert(e)} className="flex size-8 items-center justify-center rounded-md text-xl hover:bg-surface-hover" aria-label={`Insert ${e}`}>{e}</button>)}</PopoverContent>
                  </Popover>
                  <textarea ref={box} rows={1} value={text} onChange={(e) => setText(e.target.value)} maxLength={4096} placeholder="Message" aria-label={`Message ${firstName}`}
                    onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); sendText(); } }}
                    className="max-h-36 min-w-0 flex-1 resize-none bg-transparent py-1.5 text-[0.9375rem] leading-5 outline-none placeholder:text-[var(--wa-meta)]" />
                  {dictation.supported && <button type="button" onClick={dictate} aria-pressed={dictation.on} aria-label={dictation.on ? "Stop voice typing" : "Voice typing"} title={dictation.error ?? (dictation.on ? "Listening… press to stop" : "Speak and it types your message")} className={cn("wa-icon -mr-2", dictation.on && "wa-listening")}><Speech className="size-5" /></button>}
                </div>
                {!text.trim() && canRecord ? (
                  <button type="button" onClick={() => void startVoice()} disabled={busy} aria-label="Record a voice note" title="Record a voice note" className="wa-send mb-0.5"><Mic className="size-5" /></button>
                ) : (
                  <button type="button" onPointerDown={(e) => e.preventDefault()} onMouseDown={(e) => e.preventDefault()} onClick={sendText} disabled={!text.trim() || busy} aria-label="Send" className="wa-send mb-0.5">{busy ? <Spinner className="size-4" /> : <SendHorizontal className="size-5" />}</button>
                )}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

/** Brochures, floor plans and price lists for a unit (its own plus its project's), each sendable on WhatsApp. */
export function UnitDocuments({ unit, canEdit, defaultLead }: { unit: { id: string; project_id: string }; canEdit: boolean; defaultLead?: { id: string; name: string | null } | null }) {
  const qc = useQueryClient(); const toast = useToast(); const { can, has } = useAccess();
  const docs = useQuery({ queryKey: ["unit-docs", unit.id], queryFn: () => api.get<UnitDoc[]>(`/api/v1/units/${unit.id}/documents`) });
  const [kind, setKind] = React.useState("floor_plan"); const [scope, setScope] = React.useState<"unit" | "project">("unit"); const [uploading, setUploading] = React.useState(false);
  const [sending, setSending] = React.useState<UnitDoc | null>(null); const [del, setDel] = React.useState<UnitDoc | null>(null);
  const input = React.useRef<HTMLInputElement>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ["unit-docs", unit.id] });
  const upload = async (f: File) => {
    setUploading(true);
    try {
      const fd = new FormData(); fd.append("file", f); fd.append("doc_kind", kind);
      if (scope === "project") fd.append("project_id", unit.project_id); else fd.append("unit_id", unit.id);
      await api.upload("/api/v1/files", fd); refresh(); toast.success(`${DOC_KINDS.find((k) => k[0] === kind)?.[1]} added`);
    } catch (e) { toast.error(`Couldn't upload ${f.name}`, errText(e)); } finally { setUploading(false); if (input.current) input.current.value = ""; }
  };
  const open = async (d: UnitDoc) => { const r = await api.get<{ url: string }>(`/api/v1/files/${d.id}/url`); window.open(r.url, "_blank"); };
  const wa = has("whatsapp_integration") && can("emails.create");
  return (
    <section aria-label="Brochures and floor plans">
      <h3 className="mb-2 flex items-center gap-1.5 text-sm font-semibold"><FileText className="size-4 text-fg-muted" /> Brochures & floor plans</h3>
      {docs.isLoading ? <Skeleton className="h-16 w-full" /> : !docs.data?.length ? <p className="mb-2 text-sm text-fg-muted">Nothing yet. Add a floor plan for this flat, or a brochure for the whole project.</p> : (
        <ul className="mb-3 divide-y divide-border rounded-xl border border-border">
          {docs.data.map((d) => (
            <li key={d.id} className="flex items-center gap-3 px-3 py-2.5">
              <FileText className="size-5 shrink-0 text-fg-subtle" />
              <div className="min-w-0 flex-1"><p className="truncate text-sm font-medium">{d.filename}</p><p className="text-xs text-fg-subtle">{DOC_KINDS.find((k) => k[0] === d.doc_kind)?.[1] ?? (d.doc_kind === "photo" ? "Society photo" : "Document")} · {d.scope === "unit" ? "this flat" : "whole project"}</p></div>
              <Button variant="ghost" size="icon-sm" aria-label={`Download ${d.filename}`} onClick={() => open(d)}><Download /></Button>
              {wa && <Button variant="secondary" size="sm" onClick={() => setSending(sending?.id === d.id ? null : d)} style={{ color: WA_GREEN }}><WhatsAppIcon /> Send</Button>}
              {canEdit && can("files.delete") && <Button variant="ghost" size="icon-sm" aria-label={`Delete ${d.filename}`} onClick={() => setDel(d)}><Trash2 /></Button>}
            </li>
          ))}
        </ul>
      )}
      {sending && <SendDocForm doc={sending} unitId={unit.id} defaultLead={defaultLead} onDone={() => setSending(null)} />}
      {canEdit && can("files.create") && (
        <div className="flex flex-wrap items-center gap-2">
          <NativeSelect value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Document type" className="h-8 w-auto text-[0.8125rem]">{DOC_KINDS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</NativeSelect>
          <NativeSelect value={scope} onChange={(e) => setScope(e.target.value as "unit" | "project")} aria-label="Applies to" className="h-8 w-auto text-[0.8125rem]"><option value="unit">This flat</option><option value="project">Whole project</option></NativeSelect>
          <Button variant="secondary" size="sm" loading={uploading} onClick={() => input.current?.click()}><UploadCloud /> Upload PDF</Button>
          <input ref={input} type="file" accept="application/pdf,image/jpeg,image/png" hidden onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
        </div>
      )}
      <ConfirmDialog open={!!del} onOpenChange={(o) => !o && setDel(null)} title={`Delete ${del?.filename}?`} description="It won't be available to send any more." confirmLabel="Delete" onConfirm={async () => { await api.delete(`/api/v1/files/${del!.id}`); refresh(); toast.success("Deleted"); }} />
    </section>
  );
}

function SendDocForm({ doc, unitId, defaultLead, onDone }: { doc: UnitDoc; unitId: string; defaultLead?: { id: string; name: string | null } | null; onDone: () => void }) {
  const qc = useQueryClient(); const toast = useToast();
  const [to, setTo] = React.useState<"lead" | "contact">("lead");
  const [rid, setRid] = React.useState<string | null>(defaultLead?.id ?? null);
  const [caption, setCaption] = React.useState(""); const [busy, setBusy] = React.useState(false);
  const send = async () => {
    setBusy(true);
    try {
      const m = await api.post<WaMessage>("/api/v1/whatsapp/send", { [`${to}_id`]: rid, file_id: doc.id, unit_id: unitId, caption: caption || undefined });
      toast.success("Sent on WhatsApp", m.kind === "template" ? "They haven't replied in 24 hours, so it went with your brochure template." : undefined);
      ["unit-history", "timeline", "wa-conversation"].forEach((k) => qc.invalidateQueries({ queryKey: [k] })); onDone();
    } catch (e) { toast.error("Couldn't send", errText(e)); } finally { setBusy(false); }
  };
  return (
    <div className="mb-3 space-y-3 rounded-xl border border-border bg-surface p-4">
      <p className="text-sm">Send <b>{doc.filename}</b> on WhatsApp</p>
      <div className="flex gap-1">{(["lead", "contact"] as const).map((k) => <button key={k} type="button" onClick={() => { setTo(k); setRid(null); }} aria-pressed={to === k} className={cn("h-8 rounded-full border px-3 text-[0.8125rem] font-medium", to === k ? "border-primary bg-primary-soft text-primary" : "border-border text-fg-muted hover:bg-surface-hover")}>{k === "lead" ? "Lead" : "Client"}</button>)}</div>
      <Field label="To"><AsyncSelect value={rid} onChange={setRid} endpoint={`/api/v1/${to}s`} initialLabel={to === "lead" && rid === defaultLead?.id ? defaultLead?.name : undefined} placeholder={to === "lead" ? "Search your leads…" : "Search your clients…"} /></Field>
      <Field label="Message (optional)" hint="Sent with the file when they've written to you in the last 24 hours."><Input value={caption} onChange={(e) => setCaption(e.target.value)} maxLength={1000} placeholder="Here's the floor plan we discussed" /></Field>
      <div className="flex justify-end gap-2"><Button variant="ghost" size="sm" onClick={onDone}>Cancel</Button><Button size="sm" loading={busy} disabled={!rid} onClick={send}><Send /> Send</Button></div>
    </div>
  );
}
