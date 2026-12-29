"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BadgeCheck, Building2, ChevronLeft, ChevronRight, Download, FileText, ImagePlus, Info, LayoutTemplate, MapPin, Pencil, Plus, Ruler, Sparkles, Star, Upload, Video, X } from "lucide-react";
import * as React from "react";
import { ApiError, Button, Card, Dialog, DialogContent, DialogFooter, Field, Input, NativeSelect, Skeleton, Textarea, cn, useToast, formatMoney } from "@crm/ui";
import { api } from "@/lib/api";
import { useAccess, useCustomFields } from "@/lib/queries";
import { BHK_OPTIONS, money, sizeMatches } from "@/lib/realestate";
import { parseLatLng, placeUrl } from "@/lib/map";
import { FlatFieldInput } from "@/components/forms/record-form";
import { PLACE_KINDS, TARGET_MARKETS } from "@/lib/realestate";
import type { NearbyPlace, Project, ProjectFacts, ProjectMedia, ProjectSize, StoredFile } from "@/lib/realestate";
import { PlaceInputs, ProjectCustomFields, customBody, placeBody, placeOf } from "./place-fields";
import type { PlaceDraft } from "./place-fields";

export const MAX_PHOTOS = 10;
const MAX_MB = 25;
const AMENITY_IDEAS = ["Clubhouse", "Swimming pool", "Gym", "Kids' play area", "Landscaped garden", "Jogging track", "Power backup", "24x7 security", "Covered parking", "Lifts", "Indoor games", "Party hall"];

/** A file picked on this screen (not uploaded yet), or one the project already has. */
type Picked = { key: string; file?: File; stored?: StoredFile; preview?: string };
type SizeDraft = { key: string; label: string; area: string; carpet: string; builtup: string; plan: Picked | null; defaults: Record<string, unknown> };
type PlaceDraft2 = { key: string; kind: NearbyPlace["kind"]; name: string; km: string };
/** Comparison details as typed (numbers stay text until saved). */
type FactsDraft = { target: string; land: string; units: string; perFloor: string; ceiling: string; lifts: string; club: string; nearby: PlaceDraft2[];
  sb: string; si: string; sl: string; sp: string; bestFor: string; strengths: string; watchOuts: string };
export type DetailsDraft = { rera: string; video: string; pin: string; amenities: string[]; sizes: SizeDraft[]; brochure: Picked | null; photos: Picked[]; logo: Picked | null; facts: FactsDraft };

const uid = () => Math.random().toString(36).slice(2, 10);
const picked = (file: File): Picked => ({ key: uid(), file, preview: file.type.startsWith("image/") ? URL.createObjectURL(file) : undefined });
const stored = (f: StoredFile): Picked => ({ key: f.id, stored: f, preview: f.mime_type.startsWith("image/") ? f.url : undefined });
const nameOf = (p: Picked) => p.file?.name ?? p.stored?.filename ?? "";
const str = (v: unknown) => (v == null ? "" : String(v));
const factsDraft = (f: ProjectFacts = {}): FactsDraft => ({
  target: f.target_market ?? "", land: str(f.land_acres), units: str(f.total_units), perFloor: f.flats_per_floor ?? "", ceiling: str(f.ceiling_ft), lifts: f.lifts ?? "", club: str(f.club_sqft),
  nearby: (f.nearby ?? []).map((x) => ({ key: uid(), kind: x.kind, name: x.name, km: str(x.km) })),
  sb: str(f.score_builder), si: str(f.score_investment), sl: str(f.score_location), sp: str(f.score_product), bestFor: f.best_for ?? "", strengths: f.strengths ?? "", watchOuts: f.watch_outs ?? "",
});
const numOrNull = (v: string, int = false) => { const t = v.replace(/,/g, "").trim(); if (!t) return null; const n = Number(t); return Number.isFinite(n) ? (int ? Math.round(n) : n) : null; };
/** The facts as the API takes them: blanks dropped, numbers as numbers. */
const factsBody = (f: FactsDraft): ProjectFacts => {
  const out: Record<string, unknown> = {
    target_market: f.target || null, land_acres: numOrNull(f.land), total_units: numOrNull(f.units, true), flats_per_floor: f.perFloor.trim() || null, ceiling_ft: numOrNull(f.ceiling),
    lifts: f.lifts.trim() || null, club_sqft: numOrNull(f.club, true), score_builder: numOrNull(f.sb, true), score_investment: numOrNull(f.si, true), score_location: numOrNull(f.sl, true),
    score_product: numOrNull(f.sp, true), best_for: f.bestFor.trim() || null, strengths: f.strengths.trim() || null, watch_outs: f.watchOuts.trim() || null,
    nearby: f.nearby.filter((x) => x.name.trim() && numOrNull(x.km) != null).map((x) => ({ kind: x.kind, name: x.name.trim(), km: numOrNull(x.km)! })),
  };
  return Object.fromEntries(Object.entries(out).filter(([, v]) => v != null && !(Array.isArray(v) && !v.length))) as ProjectFacts;
};
export const emptyDetails = (): DetailsDraft => ({ rera: "", video: "", pin: "", amenities: [], sizes: [], brochure: null, photos: [], logo: null, facts: factsDraft() });
const tooBig = (f: File) => f.size > MAX_MB * 1024 * 1024;

export function draftFrom(p: Project, m: ProjectMedia): DetailsDraft {
  const plans = new Map(m.floor_plans.map((f) => [f.id, f]));
  return {
    rera: p.rera_id ?? "", video: p.video_url ?? "", pin: p.latitude != null && p.longitude != null ? `${p.latitude}, ${p.longitude}` : "", amenities: p.amenities ?? [], brochure: m.brochures.length ? stored(m.brochures[m.brochures.length - 1]) : null, photos: m.photos.map(stored), logo: m.logo ? stored(m.logo) : null,
    facts: factsDraft(p.facts),
    sizes: (p.sizes ?? []).map((z) => ({ key: uid(), label: z.label, area: z.area_sqft != null ? String(z.area_sqft) : "", carpet: str(z.carpet_sqft), builtup: str(z.builtup_sqft), plan: z.floor_plan_file_id && plans.get(z.floor_plan_file_id) ? stored(plans.get(z.floor_plan_file_id)!) : null, defaults: z.defaults ?? {} })),
  };
}

/** RERA number, amenities, flat sizes with floor plans, brochure and society photos. Used when creating a project and when editing its details. */
export function DetailsFields({ v, onChange }: { v: DetailsDraft; onChange: (v: DetailsDraft) => void }) {
  const toast = useToast();
  const set = <K extends keyof DetailsDraft>(k: K, val: DetailsDraft[K]) => onChange({ ...v, [k]: val });
  const photoInput = React.useRef<HTMLInputElement>(null);
  const brochureInput = React.useRef<HTMLInputElement>(null);
  const logoInput = React.useRef<HTMLInputElement>(null);
  const [amenity, setAmenity] = React.useState("");

  const addAmenity = (raw: string) => { const a = raw.trim().replace(/,$/, "").slice(0, 60); if (a && !v.amenities.some((x) => x.toLowerCase() === a.toLowerCase())) set("amenities", [...v.amenities, a]); setAmenity(""); };
  const addPhotos = (files: FileList | null) => {
    if (!files) return;
    const imgs = Array.from(files).filter((f) => f.type.startsWith("image/") && !tooBig(f));
    if (imgs.length < files.length) toast.error("Some files were skipped", `Photos must be JPG, PNG or WebP images under ${MAX_MB} MB.`);
    const room = MAX_PHOTOS - v.photos.length;
    if (imgs.length > room) toast.error(`You can add up to ${MAX_PHOTOS} society photos`, room > 0 ? `Only the first ${room} were added.` : "Remove one to add another.");
    set("photos", [...v.photos, ...imgs.slice(0, Math.max(room, 0)).map(picked)]);
    if (photoInput.current) photoInput.current.value = "";
  };
  const pickBrochure = (f?: File) => {
    if (!f) return;
    if (f.type !== "application/pdf" || tooBig(f)) { toast.error("Upload the brochure as a PDF", `Up to ${MAX_MB} MB.`); return; }
    set("brochure", picked(f));
    if (brochureInput.current) brochureInput.current.value = "";
  };
  const pickLogo = async (f?: File) => {
    if (logoInput.current) logoInput.current.value = "";
    if (!f) return;
    if (!/^image\/(jpeg|png|webp)$/.test(f.type) || tooBig(f)) { toast.error("Upload the logo as a JPG, PNG or WebP image", `Up to ${MAX_MB} MB.`); return; }
    const small = await squareLogo(f).catch(() => null);
    if (!small) { toast.error("Couldn't read that image", "Try another file."); return; }
    set("logo", picked(small));
  };
  const setSize = (i: number, patch: Partial<SizeDraft>) => set("sizes", v.sizes.map((z, j) => (j === i ? { ...z, ...patch } : z)));
  const addSize = () => { const used = new Set(v.sizes.map((z) => z.label)); set("sizes", [...v.sizes, { key: uid(), label: BHK_OPTIONS.find((b) => !used.has(b)) ?? "", area: "", carpet: "", builtup: "", plan: null, defaults: {} }]); };

  return (
    <div className="space-y-6">
      <section className="grid gap-3 sm:grid-cols-2">
        <Field label="RERA No." hint="Shown on the project page, comparisons and booking forms"><Input value={v.rera} onChange={(e) => set("rera", e.target.value)} maxLength={80} placeholder="RC/REP/HARERA/GGM/2024/12" /></Field>
        <Field label="Brochure" hint={`PDF, up to ${MAX_MB} MB`}>
          <div>
            {v.brochure ? (
              <div className="flex h-9 items-center gap-2 rounded-md border border-border bg-surface px-2.5 text-sm shadow-xs">
                <FileText className="size-4 shrink-0 text-primary" /><span className="min-w-0 flex-1 truncate">{nameOf(v.brochure)}</span>
                <button type="button" onClick={() => brochureInput.current?.click()} className="text-xs font-medium text-primary hover:underline">Replace</button>
                <button type="button" aria-label="Remove brochure" onClick={() => set("brochure", null)} className="rounded-[2px] p-0.5 text-fg-subtle hover:bg-surface-hover hover:text-fg"><X className="size-3.5" /></button>
              </div>
            ) : <Button type="button" variant="secondary" className="w-full justify-start" onClick={() => brochureInput.current?.click()}><Upload /> Upload brochure</Button>}
            <input ref={brochureInput} type="file" accept="application/pdf" hidden onChange={(e) => pickBrochure(e.target.files?.[0])} />
          </div>
        </Field>
        <Field label="Society logo" hint="Shown on the society's pin on Properties › Map">
          <div className="flex h-9 items-center gap-2">
            {v.logo?.preview ? <img src={v.logo.preview} alt="" className="size-9 shrink-0 rounded-lg border border-border bg-white object-contain p-0.5" /> : null}
            {v.logo ? <>
              <Button type="button" variant="secondary" size="sm" onClick={() => logoInput.current?.click()}>Replace</Button>
              <Button type="button" variant="ghost" size="sm" aria-label="Remove logo" onClick={() => set("logo", null)}><X /> Remove</Button>
            </> : <Button type="button" variant="secondary" className="w-full justify-start" onClick={() => logoInput.current?.click()}><ImagePlus /> Upload logo</Button>}
            <input ref={logoInput} type="file" accept="image/jpeg,image/png,image/webp" hidden onChange={(e) => pickLogo(e.target.files?.[0])} />
          </div>
        </Field>
        <div><Field label="Video link" hint="A walkthrough or drone video on YouTube, Google Drive or Instagram"><Input icon={<Video />} type="url" inputMode="url" value={v.video} onChange={(e) => set("video", e.target.value)} onBlur={() => { const t = v.video.trim(); if (t && !/^https?:\/\//i.test(t)) set("video", `https://${t}`); }} maxLength={500} placeholder="https://youtu.be/…" /></Field></div>
        <div className="sm:col-span-2"><PinField value={v.pin} onChange={(pin) => set("pin", pin)} /></div>
      </section>

      <section>
        <div className="mb-2 flex items-end justify-between gap-3">
          <div><h3 className="text-sm font-medium">Society images</h3><p className="text-xs text-fg-muted">Elevation, entrance, clubhouse, pool. Up to {MAX_PHOTOS}. The cover is always shown on the project page.</p></div>
          <span className="shrink-0 text-xs tabular-nums text-fg-subtle">{v.photos.length}/{MAX_PHOTOS}</span>
        </div>
        <div className="grid grid-cols-3 gap-2 sm:grid-cols-5">
          {v.photos.map((p, i) => (
            <div key={p.key} className="group relative aspect-[4/3] overflow-hidden rounded-lg border border-border bg-bg-subtle">
              {p.preview && <img src={p.preview} alt={nameOf(p)} className="size-full object-cover" />}
              {i === 0 ? <span className="absolute bottom-1 left-1 rounded-full bg-black/55 px-1.5 py-0.5 text-[0.625rem] font-medium text-white backdrop-blur">Cover</span>
                : <button type="button" onClick={() => set("photos", [p, ...v.photos.filter((x) => x.key !== p.key)])} className="absolute bottom-1 left-1 inline-flex items-center gap-1 rounded-full bg-black/55 px-1.5 py-0.5 text-[0.625rem] font-medium text-white backdrop-blur transition-opacity hover:bg-black/75 sm:opacity-0 sm:group-hover:opacity-100 sm:focus-visible:opacity-100"><Star className="size-2.5" />Make cover</button>}
              <button type="button" aria-label={`Remove ${nameOf(p)}`} onClick={() => set("photos", v.photos.filter((x) => x.key !== p.key))} className="absolute right-1 top-1 rounded-full bg-black/55 p-1 text-white backdrop-blur transition-opacity hover:bg-black/75 sm:opacity-0 sm:group-hover:opacity-100 sm:focus-visible:opacity-100"><X className="size-3" /></button>
            </div>
          ))}
          {v.photos.length < MAX_PHOTOS && (
            <button type="button" onClick={() => photoInput.current?.click()} onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); addPhotos(e.dataTransfer.files); }}
              className="flex aspect-[4/3] flex-col items-center justify-center gap-1 rounded-lg border-2 border-dashed border-border text-xs text-fg-muted transition-colors hover:border-primary hover:bg-primary-soft/40 hover:text-primary">
              <ImagePlus className="size-5" />Add photos
            </button>
          )}
        </div>
        <input ref={photoInput} type="file" accept="image/jpeg,image/png,image/webp" multiple hidden onChange={(e) => addPhotos(e.target.files)} />
      </section>

      <section>
        <h3 className="text-sm font-medium">Amenities</h3>
        <div className="mt-2 flex min-h-9 flex-wrap items-center gap-1.5 rounded-md border border-border bg-surface px-2 py-1.5 shadow-xs focus-within:border-primary focus-within:ring-4 focus-within:ring-[var(--ring)]">
          {v.amenities.map((a) => <span key={a} className="inline-flex items-center gap-1 rounded-full bg-primary-soft py-0.5 pl-2.5 pr-1 text-xs font-medium text-primary">{a}<button type="button" aria-label={`Remove ${a}`} onClick={() => set("amenities", v.amenities.filter((x) => x !== a))} className="rounded-full p-0.5 hover:bg-black/10"><X className="size-3" /></button></span>)}
          <input aria-label="Add an amenity" value={amenity} onChange={(e) => setAmenity(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" || e.key === ",") { e.preventDefault(); addAmenity(amenity); } else if (e.key === "Backspace" && !amenity && v.amenities.length) set("amenities", v.amenities.slice(0, -1)); }} onBlur={() => amenity && addAmenity(amenity)}
            placeholder={v.amenities.length ? "Add more…" : "Type an amenity and press Enter"} className="min-w-[140px] flex-1 bg-transparent text-sm outline-none placeholder:text-fg-subtle" />
        </div>
        <div className="mt-2 flex flex-wrap gap-1.5">
          {AMENITY_IDEAS.filter((a) => !v.amenities.some((x) => x.toLowerCase() === a.toLowerCase())).slice(0, 8).map((a) => <button key={a} type="button" onClick={() => addAmenity(a)} className="inline-flex items-center gap-1 rounded-full border border-border px-2.5 py-0.5 text-xs text-fg-muted transition-colors hover:border-border-strong hover:bg-surface-hover hover:text-fg"><Plus className="size-3" />{a}</button>)}
        </div>
      </section>

      <section>
        <div className="mb-2"><h3 className="text-sm font-medium">Sizes and floor plans</h3><p className="text-xs text-fg-muted">Each flat size on offer: super area, then carpet and built-up area (for carpet efficiency on comparisons), and its floor plan (PDF or image).</p></div>
        <datalist id="size-options">{BHK_OPTIONS.map((b) => <option key={b} value={b} />)}</datalist>
        <div className="space-y-2">
          {v.sizes.map((z, i) => <SizeRow key={z.key} z={z} onChange={(patch) => setSize(i, patch)} onRemove={() => set("sizes", v.sizes.filter((x) => x.key !== z.key))} />)}
        </div>
        {v.sizes.length < 40 && <Button type="button" variant="secondary" size="sm" className="mt-2" onClick={addSize}><Plus /> Add a size</Button>}
      </section>

      <FactsFields v={v.facts} onChange={(f) => set("facts", f)} />
    </div>
  );
}

/** What the society comparison lines up beyond the basics. Folded away by default: none of it is needed to sell. */
function FactsFields({ v, onChange }: { v: FactsDraft; onChange: (v: FactsDraft) => void }) {
  const filled = [v.target, v.land, v.units, v.perFloor, v.ceiling, v.lifts, v.club, v.sb, v.si, v.sl, v.sp, v.bestFor, v.strengths, v.watchOuts].filter((x) => x.trim()).length + v.nearby.length;
  const [open, setOpen] = React.useState(false);
  const set = <K extends keyof FactsDraft>(k: K, val: FactsDraft[K]) => onChange({ ...v, [k]: val });
  const setPlace = (key: string, patch: Partial<PlaceDraft2>) => set("nearby", v.nearby.map((x) => (x.key === key ? { ...x, ...patch } : x)));
  const score = (k: "sb" | "si" | "sl" | "sp", label: string) => (
    <Field label={label} hint="0 to 25"><Input type="number" min={0} max={25} value={v[k]} onChange={(e) => set(k, e.target.value === "" ? "" : String(Math.min(25, Math.max(0, Math.round(Number(e.target.value) || 0)))))} placeholder="—" /></Field>
  );
  return (
    <section className="rounded-xl border border-border">
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="flex w-full items-center justify-between gap-3 px-3 py-2.5 text-left">
        <span><span className="block text-sm font-medium">Comparison details</span><span className="block text-xs text-fg-muted">Target market, land, ceiling, lifts, clubhouse, nearby places, your scores and verdict. Shown on Compare › Societies and its PDF.</span></span>
        <span className="flex shrink-0 items-center gap-2 text-xs text-fg-subtle">{filled ? `${filled} filled` : "Optional"}<ChevronRight className={cn("size-4 transition-transform", open && "rotate-90")} /></span>
      </button>
      {open && (
        <div className="space-y-5 border-t border-border p-3">
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="Target market"><NativeSelect value={v.target} onChange={(e) => set("target", e.target.value)}><option value="">—</option>{TARGET_MARKETS.map(([a, b]) => <option key={a} value={a}>{b}</option>)}</NativeSelect></Field>
            <Field label="Land area (acres)"><Input type="number" min={0} step="0.01" value={v.land} onChange={(e) => set("land", e.target.value)} placeholder="4.84" /></Field>
            <Field label="Total homes" hint="Leave blank to count the flats in the CRM"><Input type="number" min={1} value={v.units} onChange={(e) => set("units", e.target.value)} placeholder="240" /></Field>
            <Field label="Flats per floor" hint="Blank = counted from the towers"><Input value={v.perFloor} onChange={(e) => set("perFloor", e.target.value)} maxLength={40} placeholder="2–4" /></Field>
            <Field label="Ceiling height (ft)"><Input type="number" min={0} step="0.1" value={v.ceiling} onChange={(e) => set("ceiling", e.target.value)} placeholder="10.6" /></Field>
            <Field label="Lifts"><Input value={v.lifts} onChange={(e) => set("lifts", e.target.value)} maxLength={60} placeholder="3 per tower + 1 service" /></Field>
            <Field label="Clubhouse (sq ft)"><Input type="number" min={0} value={v.club} onChange={(e) => set("club", e.target.value)} placeholder="50000" /></Field>
          </div>

          <div>
            <h4 className="text-sm font-medium">Nearby places</h4>
            <p className="text-xs text-fg-muted">City landmarks (airport, metro, big hospitals) line up by name across societies; for the other kinds the nearest one is shown.</p>
            <div className="mt-2 space-y-2">
              {v.nearby.map((x) => (
                <div key={x.key} className="grid grid-cols-[1fr_auto] gap-2 sm:grid-cols-[170px_minmax(0,1fr)_100px_auto]">
                  <NativeSelect aria-label="Kind of place" value={x.kind} onChange={(e) => setPlace(x.key, { kind: e.target.value as NearbyPlace["kind"] })}>{PLACE_KINDS.map(([a, b]) => <option key={a} value={a}>{b}</option>)}</NativeSelect>
                  <button type="button" aria-label={`Remove ${x.name || "place"}`} onClick={() => set("nearby", v.nearby.filter((y) => y.key !== x.key))} className="grid size-9 place-items-center rounded-md text-fg-subtle hover:bg-surface-hover hover:text-fg sm:order-last"><X className="size-4" /></button>
                  <Input aria-label="Place name" value={x.name} onChange={(e) => setPlace(x.key, { name: e.target.value })} maxLength={80} placeholder="IGI Airport" />
                  <div className="relative"><Input aria-label="Distance in km" type="number" min={0} step="0.1" value={x.km} onChange={(e) => setPlace(x.key, { km: e.target.value })} placeholder="20" className="pr-9" /><span className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-xs text-fg-subtle">km</span></div>
                </div>
              ))}
            </div>
            {v.nearby.length < 30 && <Button type="button" variant="secondary" size="sm" className="mt-2" onClick={() => set("nearby", [...v.nearby, { key: uid(), kind: v.nearby.length ? "healthcare" : "landmark", name: "", km: "" }])}><Plus /> Add a place</Button>}
          </div>

          <div>
            <h4 className="text-sm font-medium">Your team&apos;s scores</h4>
            <p className="text-xs text-fg-muted">Each out of 25, 100 in all. The highest total becomes the comparison&apos;s best overall pick.</p>
            <div className="mt-2 grid grid-cols-2 gap-3 sm:grid-cols-4">{score("sb", "Builder credibility")}{score("si", "Investment potential")}{score("sl", "Location")}{score("sp", "Product quality")}</div>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <div className="sm:col-span-2"><Field label="Best for"><Input value={v.bestFor} onChange={(e) => set("bestFor", e.target.value)} maxLength={200} placeholder="Families who want a big club and low density" /></Field></div>
            <Field label="Strengths" hint="One per line"><Textarea rows={3} value={v.strengths} onChange={(e) => set("strengths", e.target.value)} maxLength={1000} placeholder={"Large clubhouse\nLow density"} /></Field>
            <Field label="Watch out for" hint="One per line"><Textarea rows={3} value={v.watchOuts} onChange={(e) => set("watchOuts", e.target.value)} maxLength={1000} placeholder={"Possession in 2029"} /></Field>
          </div>
        </div>
      )}
    </section>
  );
}

function SizeRow({ z, onChange, onRemove }: { z: SizeDraft; onChange: (patch: Partial<SizeDraft>) => void; onRemove: () => void }) {
  const toast = useToast();
  const input = React.useRef<HTMLInputElement>(null);
  const pick = (f?: File) => {
    if (!f) return;
    if (!["application/pdf", "image/jpeg", "image/png", "image/webp"].includes(f.type) || tooBig(f)) { toast.error("Upload the floor plan as a PDF or image", `Up to ${MAX_MB} MB.`); return; }
    onChange({ plan: picked(f) });
    if (input.current) input.current.value = "";
  };
  const { has, me } = useAccess();
  const flatDefs = useCustomFields("unit").data ?? [];
  // The owner's flat fields that show for this size: their default answers fill every flat of this size that has no answer yet.
  const fields = has("custom_fields") && z.label.trim() ? flatDefs.filter((d) => !d.applies_sizes?.length || d.applies_sizes.some((s) => s.toLowerCase() === z.label.trim().toLowerCase() || sizeMatches(z.label, s))) : [];
  const set = Object.values(z.defaults).filter((x) => x !== null && x !== undefined && x !== "" && !(Array.isArray(x) && !x.length)).length;
  const [open, setOpen] = React.useState(false);
  return (
    <div className="rounded-xl border border-border bg-surface-2/60 p-2">
    <div className="grid grid-cols-[1fr_auto] gap-2 sm:grid-cols-[minmax(0,1fr)_120px_minmax(0,1.2fr)_auto] sm:items-center">
      <Input aria-label="Size" list="size-options" value={z.label} onChange={(e) => onChange({ label: e.target.value })} maxLength={40} placeholder="3 BHK" />
      <button type="button" aria-label={`Remove ${z.label || "size"}`} onClick={onRemove} className="grid size-9 place-items-center rounded-md text-fg-subtle hover:bg-surface-hover hover:text-fg sm:order-last"><X className="size-4" /></button>
      <div className="relative"><Input aria-label="Super area in sq ft" title="Super area" type="number" min={0} value={z.area} onChange={(e) => onChange({ area: e.target.value })} placeholder="1800" className="pr-12" /><span className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-xs text-fg-subtle">sq ft</span></div>
      <div className="col-span-2 sm:col-span-1">
        {z.plan ? (
          <div className="flex h-9 items-center gap-2 rounded-md border border-border bg-surface px-2.5 text-sm shadow-xs">
            {z.plan.preview ? <img src={z.plan.preview} alt="" className="size-6 rounded-[2px] object-cover" /> : <LayoutTemplate className="size-4 shrink-0 text-primary" />}
            <span className="min-w-0 flex-1 truncate text-[0.8125rem]">{nameOf(z.plan)}</span>
            <button type="button" aria-label="Remove floor plan" onClick={() => onChange({ plan: null })} className="rounded-[2px] p-0.5 text-fg-subtle hover:bg-surface-hover hover:text-fg"><X className="size-3.5" /></button>
          </div>
        ) : <Button type="button" variant="ghost" className="w-full justify-start border border-dashed border-border" onClick={() => input.current?.click()}><Upload /> Floor plan</Button>}
        <input ref={input} type="file" accept="application/pdf,image/jpeg,image/png,image/webp" hidden onChange={(e) => pick(e.target.files?.[0])} />
      </div>
    </div>
    <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-[minmax(0,1fr)_120px_120px_minmax(0,1fr)] sm:items-center">
      <span className="col-span-2 text-xs text-fg-muted sm:col-span-1 sm:text-right">Carpet and built-up area</span>
      <div className="relative"><Input aria-label="Carpet area in sq ft" type="number" min={0} value={z.carpet} onChange={(e) => onChange({ carpet: e.target.value })} placeholder="Carpet" className="pr-12" /><span className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-xs text-fg-subtle">sq ft</span></div>
      <div className="relative"><Input aria-label="Built-up area in sq ft" type="number" min={0} value={z.builtup} onChange={(e) => onChange({ builtup: e.target.value })} placeholder="Built-up" className="pr-12" /><span className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-xs text-fg-subtle">sq ft</span></div>
    </div>
    {!fields.length && z.label.trim() && has("custom_fields") && me?.role?.key === "owner" && (
      <a href={`/app/settings/custom-fields?type=unit&size=${encodeURIComponent(z.label.trim())}`} target="_blank" rel="noopener" className="mt-2 inline-flex items-center gap-1 rounded-md px-1.5 py-1 text-xs font-medium text-primary hover:bg-surface-hover">
        <Plus className="size-3.5" />Add extras for {z.label.trim()} flats (Servant room, Terrace…)
      </a>
    )}
    {fields.length > 0 && (
      <div className="mt-2">
        <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="inline-flex items-center gap-1 rounded-md px-1.5 py-1 text-xs font-medium text-primary hover:bg-surface-hover">
          <ChevronRight className={cn("size-3.5 transition-transform", open && "rotate-90")} />Default extras for {z.label.trim()}{set ? ` · ${set} set` : ""}
        </button>
        {open && (
          <div className="mt-2 grid gap-3 rounded-lg bg-bg-subtle p-3 sm:grid-cols-2" aria-label={`Default extras for ${z.label}`}>
            <p className="col-span-full text-xs text-fg-muted">Every {z.label.trim()} flat in this project starts with these answers. A flat&apos;s own answer always wins.</p>
            {fields.map((d) => (
              <Field key={d.id} label={d.label} className={cn(["multi_select", "radio"].includes(d.field_type) && "sm:col-span-2")}>
                <FlatFieldInput def={d} value={z.defaults[d.key]} onChange={(x) => onChange({ defaults: { ...z.defaults, [d.key]: x } })} />
              </Field>
            ))}
          </div>
        )}
      </div>
    )}
    </div>
  );
}

/** Where the society's gate is, for Properties › Map: a pasted Google Maps link (short share links are opened by the server) or plain numbers. */
function PinField({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const at = parseLatLng(value);
  const [busy, setBusy] = React.useState(false);
  const [err, setErr] = React.useState<string | null>(null);
  const resolve = async () => {
    const t = value.trim();
    if (!t || at || !/^https?:\/\//i.test(t)) return;
    setBusy(true); setErr(null);
    try { const r = await api.post<{ latitude: number; longitude: number }>("/api/v1/site-visits/resolve-link", { url: t }); onChange(`${r.latitude}, ${r.longitude}`); }
    catch (e) { setErr(e instanceof ApiError ? e.message : "We couldn't open that link."); } finally { setBusy(false); }
  };
  const bad = !!value.trim() && !at && !busy && !/^https?:\/\//i.test(value.trim());
  return (
    <Field label="Map location" error={err ?? (bad ? "Paste a Google Maps link, or numbers like 28.3897, 77.0617" : undefined)}
      hint={busy ? "Finding the place in that link…" : at ? <span>Pinned at {at.lat.toFixed(5)}, {at.lng.toFixed(5)} · <a href={placeUrl(at)} target="_blank" rel="noopener noreferrer" className="font-medium text-primary hover:underline">Check in Google Maps</a></span>
        : "Leave empty and the society is found on the map from its name and address. To set it yourself, paste its Google Maps link here."}>
      <Input icon={<MapPin />} value={value} onChange={(e) => { setErr(null); onChange(e.target.value); }} onBlur={resolve}
        maxLength={1000} placeholder="https://maps.app.goo.gl/… or 28.3897, 77.0617" />
    </Field>
  );
}

/** A logo made small for the map: fitted into a 256 px square PNG (transparent edges kept), so 300+ pins stay light. */
function squareLogo(f: File): Promise<File> {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(f); const img = new Image();
    img.onload = () => {
      const S = 256; const c = document.createElement("canvas"); c.width = c.height = S;
      const k = Math.min(S / img.width, S / img.height, 1) || 1; const w = img.width * k, h = img.height * k;
      c.getContext("2d")!.drawImage(img, (S - w) / 2, (S - h) / 2, w, h);
      URL.revokeObjectURL(url);
      c.toBlob((b) => (b ? resolve(new File([b], f.name.replace(/\.[^.]+$/, "") + "-logo.png", { type: "image/png" })) : reject(new Error("no image"))), "image/png");
    };
    img.onerror = () => { URL.revokeObjectURL(url); reject(new Error("bad image")); };
    img.src = url;
  });
}

/** Uploads new files, removes dropped ones and saves RERA, amenities and sizes. Returns the names of files that couldn't be uploaded. */
export async function saveDetails(projectId: string, v: DetailsDraft, before?: DetailsDraft, onProgress?: (done: number, total: number) => void, extra?: Record<string, unknown>): Promise<string[]> {
  const failed: string[] = [];
  const keep = new Set([v.brochure, v.logo, ...v.photos, ...v.sizes.map((z) => z.plan)].filter(Boolean).map((p) => p!.stored?.id).filter(Boolean));
  const dropped = before ? [before.brochure, before.logo, ...before.photos, ...before.sizes.map((z) => z.plan)].filter((p) => p?.stored && !keep.has(p.stored.id)) : [];
  // Delete first so a full set of photos can be swapped for new ones
  await Promise.all(dropped.map((p) => api.delete(`/api/v1/files/${p!.stored!.id}`).catch(() => undefined)));

  const uploads: [Picked, string][] = [...(v.brochure?.file ? [[v.brochure, "brochure"] as [Picked, string]] : []), ...(v.logo?.file ? [[v.logo, "logo"] as [Picked, string]] : []), ...v.photos.filter((p) => p.file).map((p) => [p, "photo"] as [Picked, string]),
    ...v.sizes.filter((z) => z.plan?.file).map((z) => [z.plan!, "floor_plan"] as [Picked, string])];
  const ids = new Map<string, string>();
  let done = 0;
  onProgress?.(0, uploads.length);
  for (const [p, kind] of uploads) {
    const fd = new FormData(); fd.append("file", p.file!); fd.append("project_id", projectId); fd.append("doc_kind", kind);
    try { ids.set(p.key, (await api.upload<{ id: string }>("/api/v1/files", fd)).id); } catch (e) { failed.push(e instanceof ApiError && e.message ? `${p.file!.name} (${e.message})` : p.file!.name); }
    onProgress?.(++done, uploads.length);
  }
  // The cover is the first photo. Tell the server when the owner picked a different one.
  const cover = v.photos[0] && (v.photos[0].stored?.id ?? ids.get(v.photos[0].key));
  if (cover && v.photos.length > 1 && cover !== before?.photos[0]?.stored?.id) await api.post(`/api/v1/projects/${projectId}/cover`, { file_id: cover }).catch(() => undefined);
  const sizes: ProjectSize[] = v.sizes.filter((z) => z.label.trim()).map((z) => ({ label: z.label.trim(), area_sqft: z.area ? Number(z.area) : null, carpet_sqft: numOrNull(z.carpet), builtup_sqft: numOrNull(z.builtup), floor_plan_file_id: z.plan ? (z.plan.stored?.id ?? ids.get(z.plan.key) ?? null) : null,
    defaults: Object.fromEntries(Object.entries(z.defaults).filter(([, x]) => x !== null && x !== undefined && x !== "" && !(Array.isArray(x) && !x.length))) }));
  let pin = parseLatLng(v.pin);
  if (!pin && /^https?:\/\//i.test(v.pin.trim())) {
    const r = await api.post<{ latitude: number; longitude: number }>("/api/v1/site-visits/resolve-link", { url: v.pin.trim() }).catch(() => null);
    pin = r ? { lat: r.latitude, lng: r.longitude } : null;
  }
  if (v.pin.trim() && !pin) throw new Error("We couldn't read the map location. Paste a Google Maps link or numbers like 28.3897, 77.0617.");
  // Only a changed map location is sent: an untouched one stays as it was (a pin found from the address keeps updating with it).
  const pinChanged = !before || v.pin.trim() !== before.pin.trim();
  const saved = await api.patch<Project>(`/api/v1/projects/${projectId}`, { ...extra, rera_id: v.rera.trim() || null, video_url: v.video.trim() || null, amenities: v.amenities, sizes, facts: factsBody(v.facts),
    ...(pinChanged && (pin || before) ? { latitude: pin?.lat ?? null, longitude: pin?.lng ?? null } : {}) });
  // An API that predates size defaults drops them without an error: say so instead of looking saved.
  if (sizes.some((z) => Object.keys(z.defaults ?? {}).length) && !(saved?.sizes ?? []).some((z) => z.defaults && Object.keys(z.defaults).length))
    throw new Error("The server didn't keep the default extras. It may be running an older version: restart it and try again.");
  return failed;
}

export const useProjectMedia = (projectId?: string) =>
  useQuery({ queryKey: ["project", projectId, "media"], enabled: !!projectId, staleTime: 30 * 60_000, queryFn: () => api.get<ProjectMedia>(`/api/v1/projects/${projectId}/media`) });

export function EditDetailsDialog({ open, onOpenChange, project }: { open: boolean; onOpenChange: (o: boolean) => void; project: Project }) {
  const qc = useQueryClient(); const toast = useToast();
  const media = useProjectMedia(open ? project.id : undefined);
  const [v, setV] = React.useState<DetailsDraft | null>(null);
  const [before, setBefore] = React.useState<DetailsDraft | null>(null);
  const [basics, setBasics] = React.useState({ name: project.name, developer: project.developer ?? "" });
  const [place, setPlace] = React.useState<PlaceDraft>(() => placeOf(project));
  const [custom, setCustom] = React.useState<Record<string, unknown>>(project.custom ?? {});
  const [err, setErr] = React.useState<Record<string, string>>({});
  const [busy, setBusy] = React.useState<string | null>(null);
  React.useEffect(() => { if (!open) { setV(null); setBefore(null); } else if (media.data && !v) { const d = draftFrom(project, media.data); setV(d); setBefore(d); } }, [open, media.data, project, v]);
  React.useEffect(() => { if (open) { setBasics({ name: project.name, developer: project.developer ?? "" }); setPlace(placeOf(project)); setCustom(project.custom ?? {}); setErr({}); } }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  // Changed default extras on a size whose flats have answers set by hand: ask whether to update those too.
  const [ask, setAsk] = React.useState<{ label: string; flats: number; by_hand: number }[] | null>(null);
  const save = async (apply?: "all" | "keep_manual") => {
    if (!v || !basics.name.trim()) return;
    setErr({});
    if (!apply) {
      const was = new Map((before?.sizes ?? []).map((z) => [z.label.trim(), JSON.stringify(clean(z.defaults))]));
      const changed = v.sizes.filter((z) => z.label.trim() && (was.get(z.label.trim()) ?? "{}") !== JSON.stringify(clean(z.defaults))).map((z) => z.label.trim());
      if (changed.length) {
        const counts = await api.get<Record<string, { flats: number; by_hand: number }>>(`/api/v1/projects/${project.id}/size-flats`).catch(() => ({} as Record<string, { flats: number; by_hand: number }>));
        const hit = changed.map((label) => ({ label, ...(counts[label] ?? { flats: 0, by_hand: 0 }) })).filter((c) => c.by_hand > 0);
        if (hit.length) { setAsk(hit); return; }
      }
    }
    setAsk(null); setBusy("Saving…");
    try {
      const failed = await saveDetails(project.id, v, before ?? undefined, (d, t) => t && setBusy(`Uploading ${Math.min(d + 1, t)} of ${t}…`),
        { name: basics.name.trim(), developer: basics.developer.trim() || null, ...placeBody(place), custom: customBody(custom), ...(apply ? { apply_defaults: apply } : {}) });
      qc.invalidateQueries({ queryKey: ["unit"] }); qc.invalidateQueries({ queryKey: ["units"] });
      qc.invalidateQueries({ queryKey: ["project", project.id] }); qc.invalidateQueries({ queryKey: ["projects"] });
      if (failed.length) toast.error("Some files couldn't be uploaded", failed.join(", ")); else toast.success("Project details saved");
      onOpenChange(false);
    } catch (e) {
      if (e instanceof ApiError) setErr((e.details ?? {}) as Record<string, string>);
      toast.error(e instanceof ApiError ? e.message : "Couldn't save the details");
    } finally { setBusy(null); }
  };
  return (
    <Dialog open={open} onOpenChange={(o) => !busy && onOpenChange(o)}>
      <DialogContent size="lg" title="Project details" description="Name and location, then what buyers ask about first: RERA, sizes, floor plans, photos, a video and the brochure.">
        {!v ? <div className="space-y-3"><Skeleton className="h-9" /><Skeleton className="h-28" /><Skeleton className="h-20" /></div> : (
          <div className="space-y-6">
            <section className="grid grid-cols-2 gap-3">
              <Field label="Project name" required error={err.name}><Input value={basics.name} onChange={(e) => setBasics({ ...basics, name: e.target.value })} maxLength={160} /></Field>
              <Field label="Builder / developer"><Input value={basics.developer} onChange={(e) => setBasics({ ...basics, developer: e.target.value })} maxLength={160} /></Field>
              <PlaceInputs v={place} onChange={setPlace} errors={err} />
            </section>
            <DetailsFields v={v} onChange={setV} />
            <ProjectCustomFields values={custom} onChange={setCustom} errors={err} />
          </div>
        )}
        <DialogFooter><Button variant="ghost" disabled={!!busy} onClick={() => onOpenChange(false)}>Cancel</Button><Button loading={!!busy} disabled={!v || !basics.name.trim()} onClick={() => save()}>{busy ?? "Save details"}</Button></DialogFooter>
      </DialogContent>
      <Dialog open={!!ask} onOpenChange={(o) => !o && setAsk(null)}>
        <DialogContent size="sm" title="Update flats with the new defaults?" description="You changed the default extras of a size that already has flats.">
          <ul className="space-y-1 text-sm">{ask?.map((c) => <li key={c.label}><b>{c.label}</b>: {c.flats} flat{c.flats === 1 ? "" : "s"}, {c.by_hand} with answers changed by hand</li>)}</ul>
          <p className="mt-3 text-xs text-fg-muted">Flats that still follow the defaults are always updated. Choose what happens to answers someone changed on a flat.</p>
          <div className="mt-5 grid gap-2">
            <Button className="w-full" onClick={() => save("keep_manual")}>Keep hand-changed answers</Button>
            <Button className="w-full" variant="secondary" onClick={() => save("all")}>Update all flats</Button>
            <Button className="w-full" variant="ghost" onClick={() => setAsk(null)}>Cancel</Button>
          </div>
        </DialogContent>
      </Dialog>
    </Dialog>
  );
}

const clean = (d: Record<string, unknown>) => Object.fromEntries(Object.entries(d ?? {}).filter(([, x]) => x !== null && x !== undefined && x !== "" && !(Array.isArray(x) && !x.length)).sort(([a], [b]) => a.localeCompare(b)));

/** A custom field's value as words: ticks become Yes, several options are joined, money is in lakh/crore. Blank stays blank. */
const customText = (type: string, v: unknown): string => {
  if (v == null || v === "" || (Array.isArray(v) && !v.length)) return "";
  if (type === "checkbox") return v ? "Yes" : "";
  if (type === "currency") return Number(v) >= 1000 ? money(Number(v)) : formatMoney(Number(v), undefined, { decimals: Number.isInteger(Number(v)) ? 0 : 2 });
  if (Array.isArray(v)) return v.join(", ");
  return String(v);
};

const fmtArea = (n: number | null) => (n ? `${Math.round(n).toLocaleString("en-IN")} sq ft` : null);

/** The project's cover: its first society photo. Sits under the small tower so a rep can tell at a glance which society this is. */
export function ProjectCover({ project, canEdit, onOpen, onEdit, className, thumb }: { project: Project; canEdit: boolean; onOpen: () => void; onEdit: () => void; className?: string; thumb?: boolean }) {
  const media = useProjectMedia(project.id);
  const cover = media.data?.photos[0];
  // Phones: a small picture beside the name, since the tower column sits below the building there
  if (thumb) return cover ? <button type="button" onClick={onOpen} aria-label={`Open ${project.name} details`} className={cn("size-14 shrink-0 overflow-hidden rounded-xl border border-border bg-bg-subtle", className)}><img src={cover.url} alt="" className="size-full object-cover" /></button> : null;
  if (media.isLoading) return <Skeleton className={cn("aspect-[4/3] w-full rounded-2xl", className)} />;
  if (!cover) {
    return (
      <Card className={cn("flex aspect-[4/3] flex-col items-center justify-center gap-2 p-4 text-center", className)}>
        <span className="grid size-10 place-items-center rounded-full bg-primary-soft text-primary"><Building2 className="size-5" /></span>
        <p className="text-sm font-medium">No cover photo yet</p>
        {canEdit ? <Button variant="secondary" size="sm" onClick={onEdit}><ImagePlus /> Add photos</Button> : <p className="text-xs text-fg-muted">The owner can add society photos.</p>}
      </Card>
    );
  }
  return (
    <button type="button" onClick={onOpen} aria-label={`Open ${project.name} details`} className={cn("group relative block aspect-[4/3] w-full overflow-hidden rounded-2xl border border-border bg-bg-subtle shadow-sm outline-none focus-visible:ring-4 focus-visible:ring-[var(--ring)]", className)}>
      <img src={cover.url} alt={`${project.name} cover`} className="size-full object-cover transition-transform duration-500 group-hover:scale-[1.04]" />
      <span className="absolute bottom-2 right-2 inline-flex items-center gap-1 rounded-full bg-black/55 px-2.5 py-1 text-xs font-medium text-white backdrop-blur"><Info className="size-3.5" />Details</span>
    </button>
  );
}

/** The project's details in a popup: photos, RERA, brochure, video, sizes with their floor plans and amenities. */
export function ProjectDetailsDialog({ open, onOpenChange, project, canEdit, onEdit }: { open: boolean; onOpenChange: (o: boolean) => void; project: Project; canEdit: boolean; onEdit: () => void }) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent size="xl" title={project.name} description="Photos, RERA, brochure, sizes, floor plans and amenities.">
        <ProjectDetailsBody project={project} canEdit={canEdit} onEdit={() => { onOpenChange(false); onEdit(); }} />
      </DialogContent>
    </Dialog>
  );
}

function ProjectDetailsBody({ project, canEdit, onEdit }: { project: Project; canEdit: boolean; onEdit: () => void }) {
  const media = useProjectMedia(project.id);
  const [view, setView] = React.useState<{ items: StoredFile[]; i: number } | null>(null);
  const m = media.data;
  const photos = m?.photos ?? [];
  const brochure = m?.brochures[m.brochures.length - 1];
  const plans = new Map((m?.floor_plans ?? []).map((f) => [f.id, f]));
  const sizes = project.sizes ?? [];
  const { has } = useAccess();
  const defs = (useCustomFields("project").data ?? []).filter((d) => has("custom_fields") && customText(d.field_type, project.custom?.[d.key]));
  const place = [project.sector, project.locality, project.region, project.city, project.state, project.country]
    .filter((x, i, all): x is string => !!x && all.findIndex((y) => y?.toLowerCase() === x.toLowerCase()) === i).join(" · ");
  const empty = !project.rera_id && !project.video_url && !project.amenities?.length && !sizes.length && !photos.length && !brochure && !defs.length;
  const openFile = (f: StoredFile, set: StoredFile[] = [f]) => { if (f.mime_type.startsWith("image/")) setView({ items: set, i: Math.max(set.indexOf(f), 0) }); else window.open(f.url, "_blank", "noopener"); };

  if (media.isLoading) return <div className="space-y-3"><Skeleton className="h-56" /><Skeleton className="h-20" /></div>;
  if (empty) {
    return (
      <div className="flex flex-col items-center gap-3 py-8 text-center">
        <span className="grid size-10 place-items-center rounded-lg bg-primary-soft text-primary"><Sparkles className="size-5" /></span>
        <div><p className="text-sm font-medium">{canEdit ? "Add the details buyers ask for" : "No details added yet"}</p><p className="text-xs text-fg-muted">Brochure, society photos, a video link, RERA No., amenities, sizes and floor plans.</p></div>
        {canEdit && <Button variant="secondary" onClick={onEdit}><Plus /> Add details</Button>}
      </div>
    );
  }
  const planImages = sizes.map((z) => (z.floor_plan_file_id ? plans.get(z.floor_plan_file_id) : undefined)).filter((f): f is StoredFile => !!f && f.mime_type.startsWith("image/"));
  return (
    <div className="space-y-5">
      {photos.length > 0 && (
        <div className="grid h-48 grid-cols-4 grid-rows-2 gap-1 overflow-hidden rounded-xl sm:h-72">
          {photos.slice(0, 5).map((f, i) => (
            <button key={f.id} type="button" onClick={() => openFile(f, photos)} aria-label={`Open photo ${i + 1} of ${photos.length}`}
              className={cn("group relative overflow-hidden rounded-md bg-bg-subtle", i === 0 ? (photos.length === 1 ? "col-span-4 row-span-2" : "col-span-2 row-span-2") : photos.length === 2 ? "col-span-2 row-span-2" : photos.length === 3 ? "col-span-2" : "")}>
              <img src={f.url} alt="" className="size-full object-cover transition-transform duration-500 group-hover:scale-[1.04]" />
              {i === 4 && photos.length > 5 && <span className="absolute inset-0 grid place-items-center bg-black/45 text-sm font-semibold text-white">+{photos.length - 5} more</span>}
            </button>
          ))}
        </div>
      )}
      <div className="flex items-start gap-2">
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2">
          {project.rera_id && <span className="inline-flex items-center gap-1.5 rounded-full border border-border bg-surface px-2.5 py-1 text-xs font-medium"><BadgeCheck className="size-3.5 text-success" />RERA {project.rera_id}</span>}
          {brochure && <Button variant="soft" size="sm" onClick={() => openFile(brochure)}><Download /> Brochure</Button>}
          {project.video_url && <Button asChild variant="soft" size="sm"><a href={project.video_url} target="_blank" rel="noopener noreferrer"><Video /> Watch video</a></Button>}
        </div>
        {canEdit && <Button variant="ghost" size="sm" className="shrink-0" onClick={onEdit} aria-label="Edit details"><Pencil /> <span className="hidden sm:inline">Edit details</span></Button>}
      </div>
      {sizes.length > 0 && (
        <div>
          <h2 className="mb-2 text-xs font-medium uppercase tracking-wide text-fg-muted">Sizes</h2>
          <ul className="grid gap-2 sm:grid-cols-2">
            {sizes.map((z, i) => { const plan = z.floor_plan_file_id ? plans.get(z.floor_plan_file_id) : undefined; return (
              <li key={`${z.label}-${i}`} className="flex items-center gap-3 rounded-xl border border-border bg-surface-2/60 px-3 py-2">
                <Ruler className="size-4 shrink-0 text-fg-subtle" />
                <div className="min-w-0 flex-1"><p className="text-sm font-semibold leading-snug">{z.label}</p>{fmtArea(z.area_sqft) && <p className="text-xs tabular-nums text-fg-muted">{fmtArea(z.area_sqft)}</p>}</div>
                {plan && <Button variant="secondary" size="xs" onClick={() => openFile(plan, plan.mime_type.startsWith("image/") ? planImages : [plan])}><LayoutTemplate /> Floor plan</Button>}
              </li>); })}
          </ul>
        </div>
      )}
      {project.amenities?.length > 0 && (
        <div>
          <h2 className="mb-2 text-xs font-medium uppercase tracking-wide text-fg-muted">Amenities</h2>
          <div className="flex flex-wrap gap-1.5">{project.amenities.map((a) => <span key={a} className="rounded-full bg-primary-soft px-2.5 py-0.5 text-xs font-medium text-primary">{a}</span>)}</div>
        </div>
      )}
      {place && (
        <div>
          <h2 className="mb-2 text-xs font-medium uppercase tracking-wide text-fg-muted">Location</h2>
          <p className="flex items-start gap-1.5 text-sm"><MapPin className="mt-0.5 size-4 shrink-0 text-fg-subtle" />{place}</p>
        </div>
      )}
      {defs.length > 0 && (
        <div>
          <h2 className="mb-2 text-xs font-medium uppercase tracking-wide text-fg-muted">More details</h2>
          <dl className="grid gap-x-6 gap-y-2 sm:grid-cols-2">
            {defs.map((d) => <div key={d.id} className="flex items-baseline justify-between gap-3 border-b border-border/60 pb-1.5 text-sm"><dt className="text-fg-muted">{d.label}</dt><dd className="text-right font-medium" translate="no">{customText(d.field_type, project.custom?.[d.key])}</dd></div>)}
          </dl>
        </div>
      )}
      <Lightbox view={view} onClose={() => setView(null)} onMove={(i) => setView((x) => (x ? { ...x, i } : x))} />
    </div>
  );
}

function Lightbox({ view, onClose, onMove }: { view: { items: StoredFile[]; i: number } | null; onClose: () => void; onMove: (i: number) => void }) {
  const n = view?.items.length ?? 0;
  const f = view?.items[view.i];
  const go = React.useCallback((d: number) => view && onMove((view.i + d + n) % n), [view, n, onMove]);
  React.useEffect(() => {
    if (!view || n < 2) return;
    const k = (e: KeyboardEvent) => { if (e.key === "ArrowRight") go(1); if (e.key === "ArrowLeft") go(-1); };
    window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k);
  }, [view, n, go]);
  return (
    <Dialog open={!!view} onOpenChange={(o) => !o && onClose()}>
      <DialogContent size="xl" title={f?.doc_kind === "floor_plan" ? "Floor plan" : "Society photos"} description={n > 1 ? `${(view?.i ?? 0) + 1} of ${n}` : undefined}>
        {f && (
          <div className="relative">
            <img src={f.url} alt={f.filename} className="mx-auto max-h-[64vh] w-auto rounded-lg object-contain" />
            {n > 1 && <>
              <Button variant="secondary" size="icon" aria-label="Previous" onClick={() => go(-1)} className="absolute left-2 top-1/2 -translate-y-1/2 rounded-full"><ChevronLeft /></Button>
              <Button variant="secondary" size="icon" aria-label="Next" onClick={() => go(1)} className="absolute right-2 top-1/2 -translate-y-1/2 rounded-full"><ChevronRight /></Button>
            </>}
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
