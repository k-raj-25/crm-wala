"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Download, Eye, FileText, ImageOff, Share2 } from "lucide-react";
import { useRouter } from "next/navigation";
import * as React from "react";
import { ApiError, Button, Checkbox, Dialog, DialogContent, DialogFooter, Field, Input, Skeleton, Textarea, cn, useToast, WhatsAppIcon } from "@crm/ui";
import { isMasked } from "@/components/records/phone-field";
import { api } from "@/lib/api";
import type { Signoff } from "./signed-visits";

const MAX_PHOTOS = 6;
type Options = { project_id: string; name: string; photos: { id: string; url: string }[] }[];
type Body = { photo_ids: string[]; include_signature: boolean };

/** The report PDF as a file, for preview, download and the phone's own share sheet. */
async function reportPdf(id: string, body: Body, download = false): Promise<File> {
  const res = await api.raw("POST", `/api/v1/site-visits/signoffs/${id}/report.pdf${download ? "?download=1" : ""}`, body);
  if (!res.ok) {
    const e = (await res.json().catch(() => null))?.error ?? {};
    throw new ApiError(res.status, e.code ?? "error", e.message ?? "Couldn't make the report. Please try again.");
  }
  const cd = res.headers.get("Content-Disposition") ?? "";
  const utf = /filename\*=UTF-8''([^;]+)/.exec(cd)?.[1];
  const name = (utf ? decodeURIComponent(utf) : /filename="([^"]+)"/.exec(cd)?.[1]) ?? "Site visit report.pdf";
  return new File([await res.blob()], name, { type: "application/pdf" });
}

/** Share report: a branded PDF of the signed visit (logo, ratings, favourite, chosen photos, signature if ticked), previewed, downloaded or sent on WhatsApp. */
export function ShareVisitReport({ signoff, open, onOpenChange }: { signoff: Signoff; open: boolean; onOpenChange: (o: boolean) => void }) {
  const router = useRouter(); const toast = useToast(); const qc = useQueryClient();
  const opts = useQuery({ queryKey: ["signoff", signoff.id, "report-photos"], enabled: open, queryFn: () => api.get<Options>(`/api/v1/site-visits/signoffs/${signoff.id}/report-photos`) });
  const [photos, setPhotos] = React.useState<string[] | null>(null);
  const [signature, setSignature] = React.useState(false);
  const [phone, setPhone] = React.useState("");
  const [message, setMessage] = React.useState("");
  const [preview, setPreview] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState<null | "preview" | "download" | "send" | "file">(null);
  const [err, setErr] = React.useState<string | null>(null);
  const [canShareFile, setCanShareFile] = React.useState(false);
  const first = signoff.client_name.trim().split(/\s+/)[0] || "there";

  React.useEffect(() => {
    if (!open) return;
    setPhotos(null); setSignature(false); setErr(null); setPreview(null);
    setPhone(isMasked(signoff.client_phone) ? "" : signoff.client_phone ?? "");
    setMessage(`Hi ${first}, here is the report of your site visit. Thank you for your time!`);
    try { setCanShareFile(!!navigator.canShare?.({ files: [new File([""], "x.pdf", { type: "application/pdf" })] })); } catch { setCanShareFile(false); }
  }, [open, signoff.id]); // eslint-disable-line react-hooks/exhaustive-deps
  React.useEffect(() => () => { if (preview) URL.revokeObjectURL(preview); }, [preview]);

  // until the rep chooses: the first photo of each society
  const chosen = photos ?? (opts.data ?? []).flatMap((s) => s.photos.slice(0, 1).map((p) => p.id)).slice(0, MAX_PHOTOS);
  const toggle = (id: string) => { setPreview(null); setPhotos(chosen.includes(id) ? chosen.filter((x) => x !== id) : chosen.length >= MAX_PHOTOS ? chosen : [...chosen, id]); };
  const body: Body = { photo_ids: chosen, include_signature: signature };
  const fail = (e: unknown) => setErr(e instanceof ApiError ? (e.details ? String(Object.values(e.details)[0]) : e.message) : (e as Error).message || "Something went wrong. Please try again.");

  const showPreview = async () => {
    setBusy("preview"); setErr(null);
    try {
      const url = URL.createObjectURL(await reportPdf(signoff.id, body));
      if (window.matchMedia("(min-width: 640px)").matches) setPreview(url);
      else window.open(url, "_blank"); // phones show PDFs in their own viewer
    } catch (e) { fail(e); } finally { setBusy(null); }
  };
  const download = async () => {
    setBusy("download"); setErr(null);
    try {
      const file = await reportPdf(signoff.id, body, true);
      const a = document.createElement("a"); a.href = URL.createObjectURL(file); a.download = file.name; a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 10_000);
    } catch (e) { fail(e); } finally { setBusy(null); }
  };
  const shareFile = async () => {
    setBusy("file"); setErr(null);
    try { await navigator.share({ files: [await reportPdf(signoff.id, body)], text: message }); }
    catch (e) { if ((e as Error).name !== "AbortError") fail(e); } finally { setBusy(null); }
  };
  const send = async () => {
    setBusy("send"); setErr(null);
    try {
      const r = await api.post<{ chat_url?: string | null; whatsapp_url: string }>(`/api/v1/site-visits/signoffs/${signoff.id}/share`,
        { ...body, channel: "whatsapp", phone: phone.trim() || undefined, message: message.trim() || undefined });
      qc.invalidateQueries({ queryKey: ["timeline"] });
      if (r.chat_url) { router.push(r.chat_url); toast.success("WhatsApp chat is open with your message and the report link"); }
      else { window.open(r.whatsapp_url, "_blank", "noopener"); toast.success("Report saved. WhatsApp is opening with the link"); }
      onOpenChange(false);
    } catch (e) { fail(e); } finally { setBusy(null); }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent size={preview ? "xl" : "lg"} title="Share site visit report" description={`A PDF with your company's logo and ${first}'s ratings, favourite and remarks. Your team's notes never go in it.`}>
        <div className={cn("grid gap-5", preview && "sm:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]")}>
          <div className="space-y-4">
            <Field label="Photos" hint={`Up to ${MAX_PHOTOS}. Tap to add or remove.`}>
              {opts.isLoading ? <div className="grid grid-cols-3 gap-1.5">{[0, 1, 2].map((i) => <Skeleton key={i} className="aspect-[4/3]" />)}</div>
                : !(opts.data ?? []).some((s) => s.photos.length) ? <p className="flex items-center gap-1.5 text-xs text-fg-subtle"><ImageOff className="size-3.5" /> These societies have no photos yet.</p>
                : <div className="space-y-3">
                    {(opts.data ?? []).filter((s) => s.photos.length).map((s) => (
                      <div key={s.project_id}>
                        <p className="mb-1 truncate text-xs font-medium text-fg-muted">{s.name}</p>
                        <div className="grid grid-cols-3 gap-1.5 sm:grid-cols-4">
                          {s.photos.map((f, i) => {
                            const on = chosen.includes(f.id);
                            return (
                              <button key={f.id} type="button" onClick={() => toggle(f.id)} aria-pressed={on} aria-label={`${s.name} photo ${i + 1}`}
                                disabled={!on && chosen.length >= MAX_PHOTOS}
                                className={cn("relative aspect-[4/3] overflow-hidden rounded-md ring-2 ring-offset-1 ring-offset-surface transition disabled:cursor-not-allowed", on ? "ring-primary" : "ring-transparent opacity-60 hover:opacity-100")}>
                                <img src={f.url} alt="" className="size-full object-cover" />
                                <span className={cn("absolute right-1 top-1 grid size-5 place-items-center rounded-full border text-white", on ? "border-primary bg-primary" : "border-white/80 bg-black/30")}>{on && <Check className="size-3" />}</span>
                              </button>
                            );
                          })}
                        </div>
                      </div>
                    ))}
                    <p className="text-xs text-fg-subtle">{chosen.length} of {MAX_PHOTOS} chosen</p>
                  </div>}
            </Field>
            <label className="flex items-start gap-2.5 rounded-lg border border-border p-3 text-sm">
              <Checkbox checked={signature} onCheckedChange={(x) => { setSignature(x); setPreview(null); }} className="mt-0.5" />
              <span><span className="font-medium">Include {first}&apos;s signature</span><span className="block text-xs text-fg-muted">Only if the client agreed to it being in the report.</span></span>
            </label>
            {!signoff.lead_id && <Field label="WhatsApp number" hint="Leave empty to pick the chat in WhatsApp"><Input type="tel" value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="98765 43210" /></Field>}
            <Field label="Message" hint="A link to the PDF is added at the end."><Textarea rows={3} value={message} onChange={(e) => setMessage(e.target.value)} maxLength={5000} /></Field>
            {err && <p role="alert" className="text-sm text-danger">{err}</p>}
          </div>
          {preview && <iframe src={preview} title="Report preview" className="hidden h-[65vh] w-full rounded-lg border border-border bg-white sm:block" />}
        </div>
        <DialogFooter className="flex-wrap sm:items-center">
          <div className="flex gap-2 sm:mr-auto">
            <Button variant="secondary" onClick={showPreview} loading={busy === "preview"} disabled={!!busy}><Eye /> Preview</Button>
            <Button variant="secondary" onClick={download} loading={busy === "download"} disabled={!!busy}><Download /> <span className="hidden sm:inline">Download</span> PDF</Button>
            {canShareFile && <Button variant="secondary" onClick={shareFile} loading={busy === "file"} disabled={!!busy} aria-label="Send the PDF file"><Share2 /></Button>}
          </div>
          <Button onClick={send} loading={busy === "send"} disabled={!!busy}><WhatsAppIcon mono /> Send on WhatsApp</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** "Share report" on a signed visit in the lead's timeline: loads the sheet when pressed. */
export function SignoffReportButton({ id }: { id: string }) {
  const [open, setOpen] = React.useState(false);
  const q = useQuery({ queryKey: ["signoff", id], enabled: open, queryFn: () => api.get<Signoff>(`/api/v1/site-visits/signoffs/${id}`) });
  return (
    <>
      <Button variant="secondary" size="sm" className="mt-2" onClick={() => setOpen(true)} loading={open && q.isLoading}><FileText /> Share report</Button>
      {q.data && <ShareVisitReport signoff={q.data} open={open} onOpenChange={setOpen} />}
    </>
  );
}
