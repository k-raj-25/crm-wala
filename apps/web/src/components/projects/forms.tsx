"use client";
import { useQueryClient } from "@tanstack/react-query";
import { motion } from "framer-motion";
import { Plus, X } from "lucide-react";
import { useRouter } from "next/navigation";
import * as React from "react";
import { ApiError, Button, Checkbox, Dialog, DialogContent, DialogFooter, Field, Input, NativeSelect, PriceInput, cn, useToast, currencySymbol } from "@crm/ui";
import { api } from "@/lib/api";
import { BHK_OPTIONS, PROJECT_KINDS, PROJECT_STAGES, UNIT_KINDS } from "@/lib/realestate";
import type { Project } from "@/lib/realestate";
import type { DatabaseProject } from "@/lib/database";
import { DatabaseNameBox } from "@/components/database/name-box";
import { DetailsFields, draftFrom, emptyDetails, saveDetails } from "./details";
import type { DetailsDraft } from "./details";
import { PlaceInputs, ProjectCustomFields, customBody, emptyPlace, placeBody, placeOf, useUsualCountry } from "./place-fields";

const KIND_TO_UNIT: Record<string, string> = { residential: "apartment", commercial: "office", villa: "villa", plotted: "plot", mixed: "apartment" };

/** `odd`: floors that don't have the usual number of flats, e.g. floors 3 and 9 with only 2. */
type OddFloor = { floor: number; n: number };
type TowerForm = { name: string; floors: number; per_floor: number; ground: boolean; kind: string; bhk: string; area: string; price: string; odd: OddFloor[] };
const emptyTower = (name = "Tower A", kind = "apartment"): TowerForm => ({ name, floors: 10, per_floor: 4, ground: true, kind, bhk: kind === "apartment" ? "3 BHK" : "", area: "", price: "", odd: [] });
const floorList = (floors: number, ground: boolean) => [...(ground ? [0] : []), ...Array.from({ length: floors }, (_, i) => i + 1)];
/** Flats on each floor of the tower being drawn, bottom first. Odd floors outside the tower are ignored. */
const flatsByFloor = (v: Pick<TowerForm, "floors" | "per_floor" | "ground" | "odd">) => {
  const odd = new Map(v.odd.map((o) => [o.floor, o.n]));
  return floorList(v.floors, v.ground).map((f) => ({ floor: f, n: odd.get(f) ?? v.per_floor }));
};

/** The building you're about to create, drawn live as you change the numbers. */
export function GridPreview({ floors, perFloor, ground, odd = [] }: { floors: number; perFloor: number; ground: boolean; odd?: OddFloor[] }) {
  const all = flatsByFloor({ floors, per_floor: perFloor, ground, odd });
  const shown = all.slice(0, 16);
  const widest = Math.max(perFloor, ...all.map((f) => f.n));
  const cols = Math.min(widest, 10);
  const total = all.reduce((a, f) => a + f.n, 0);
  const uneven = all.some((f) => f.n !== perFloor);
  return (
    <div className="rounded-xl bg-bg-subtle p-4" aria-hidden>
      <div className="mx-auto flex w-full max-w-[260px] flex-col-reverse gap-[3px] rounded-md border border-border-strong bg-surface p-1.5">
        {shown.map((f, r) => (
          <motion.div key={f.floor} layout initial={{ opacity: 0, scaleY: 0.4 }} animate={{ opacity: 1, scaleY: 1 }} transition={{ delay: r * 0.02 }} className="grid min-h-3.5 gap-[3px]" style={{ gridTemplateColumns: `repeat(${cols}, 1fr)` }}>
            {Array.from({ length: Math.min(f.n, cols) }).map((__, c) => <span key={c} className={cn("h-3.5 rounded-[1.5px]", f.n !== perFloor ? "bg-primary/45" : "bg-[#dfe5ee] dark:bg-[#2b3140]")} />)}
          </motion.div>
        ))}
      </div>
      <p className="mt-3 text-center text-xs text-fg-muted">{all.length} floors{uneven ? ", mostly" : " ×"} {perFloor} flats{uneven ? " each" : ""} = <b className="text-fg">{total} flats</b>{(shown.length < all.length || cols < widest) && " (preview trimmed)"}</p>
    </div>
  );
}

/** "Floors with a different number of flats": each row is one floor and how many flats it has. */
function OddFloors({ v, onChange }: { v: TowerForm; onChange: (odd: OddFloor[]) => void }) {
  const floors = floorList(v.floors, v.ground);
  const used = new Set(v.odd.map((o) => o.floor));
  const next = floors.find((f) => f > 0 && !used.has(f)) ?? floors.find((f) => !used.has(f));
  const set = (i: number, o: Partial<OddFloor>) => onChange(v.odd.map((x, j) => (j === i ? { ...x, ...o } : x)));
  return (
    <div className="col-span-2 rounded-lg border border-border p-3">
      <div className="flex items-center justify-between gap-2">
        <div><p className="text-sm font-medium">Floors with a different number of flats</p><p className="text-xs text-fg-muted">E.g. floors 3 and 9 have only 2 flats. Every other floor gets {v.per_floor}.</p></div>
        {next != null && <Button size="sm" variant="secondary" onClick={() => onChange([...v.odd, { floor: next, n: Math.max(v.per_floor - 2, 1) }])}><Plus /> Add</Button>}
      </div>
      {v.odd.length > 0 && (
        <div className="mt-3 space-y-2">
          {v.odd.map((o, i) => (
            <div key={i} className="grid grid-cols-[1fr_1fr_auto] items-center gap-2">
              <NativeSelect aria-label="Floor" value={o.floor} onChange={(e) => set(i, { floor: Number(e.target.value) })}>
                {floors.filter((f) => f === o.floor || !used.has(f)).map((f) => <option key={f} value={f}>{f === 0 ? "Ground floor" : `Floor ${f}`}</option>)}
                {!floors.includes(o.floor) && <option value={o.floor}>Floor {o.floor} (not in this tower)</option>}
              </NativeSelect>
              <Input aria-label="Flats on this floor" type="number" min={0} max={24} value={o.n} onChange={(e) => set(i, { n: Math.min(Math.max(Number(e.target.value) || 0, 0), 24) })} />
              <Button size="icon" variant="ghost" aria-label="Remove this floor" onClick={() => onChange(v.odd.filter((_, j) => j !== i))}><X /></Button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function TowerFields({ v, onChange, errors }: { v: TowerForm; onChange: (v: TowerForm) => void; errors?: Record<string, string> }) {
  const set = <K extends keyof TowerForm>(k: K, val: TowerForm[K]) => onChange({ ...v, [k]: val });
  const n = (s: string, k: "floors" | "per_floor", max: number, min: number) => set(k, Math.min(Math.max(Number(s) || 0, min), max));
  return (
    <div className="grid gap-5 sm:grid-cols-[1fr_240px]">
      <div className="grid grid-cols-2 gap-3">
        <div className="col-span-2"><Field label="Tower / block name" error={errors?.name} required><Input value={v.name} onChange={(e) => set("name", e.target.value)} maxLength={80} placeholder="Tower D-13" /></Field></div>
        <Field label="Floors above ground" hint="Not counting the ground floor"><Input type="number" min={0} max={120} value={v.floors} onChange={(e) => n(e.target.value, "floors", 120, 0)} /></Field>
        <Field label="Flats on each floor"><Input type="number" min={1} max={24} value={v.per_floor} onChange={(e) => n(e.target.value, "per_floor", 24, 1)} /></Field>
        <div className="col-span-2"><label className="flex cursor-pointer items-center gap-2.5 text-sm"><Checkbox checked={v.ground} onCheckedChange={(c) => set("ground", c)} /> The tower has flats on the ground floor</label></div>
        <Field label="Type of unit"><NativeSelect value={v.kind} onChange={(e) => set("kind", e.target.value)}>{UNIT_KINDS.map(([a, b]) => <option key={a} value={a}>{b}</option>)}</NativeSelect></Field>
        <Field label="Usual size"><NativeSelect value={v.bhk} onChange={(e) => set("bhk", e.target.value)}><option value="">Mixed / not sure</option>{BHK_OPTIONS.map((b) => <option key={b}>{b}</option>)}</NativeSelect></Field>
        <Field label="Usual area (sq ft)" hint="You can change each flat later"><Input type="number" min={0} value={v.area} onChange={(e) => set("area", e.target.value)} placeholder="1800" /></Field>
        <Field label={`Usual price (${currencySymbol()})`}><PriceInput value={v.price} onValueChange={(x) => set("price", x)} placeholder="2,40,00,000" /></Field>
        <OddFloors v={v} onChange={(odd) => set("odd", odd)} />
      </div>
      <GridPreview floors={v.floors} perFloor={v.per_floor} ground={v.ground} odd={v.odd} />
    </div>
  );
}

const towerBody = (v: TowerForm) => ({ name: v.name.trim(), floors: v.floors, units_per_floor: v.per_floor,
  floor_units: Object.fromEntries(flatsByFloor(v).filter((f) => f.n !== v.per_floor).map((f) => [f.floor, f.n])), has_ground: v.ground, kind: v.kind, bhk: v.bhk || undefined, area_sqft: v.area ? Number(v.area) : undefined, sale_price: v.price ? Number(v.price) : undefined });

const emptyBasics = () => ({ name: "", developer: "", kind: "residential", stage: "ready", possession_date: null as string | null });

/** `from`: open already filled in with this project from the Database. */
export function NewProjectDialog({ open, onOpenChange, from }: { open: boolean; onOpenChange: (o: boolean) => void; from?: DatabaseProject }) {
  const router = useRouter(); const qc = useQueryClient(); const toast = useToast();
  const [step, setStep] = React.useState<1 | 2 | 3>(1);
  const [p, setP] = React.useState(emptyBasics);
  const [filled, setFilled] = React.useState(false); // from the Database
  const [place, setPlace] = React.useState(emptyPlace);
  const [custom, setCustom] = React.useState<Record<string, unknown>>({});
  const country = useUsualCountry();
  React.useEffect(() => { if (open) setPlace((x) => (x.country ? x : { ...x, country })); }, [open, country]);
  const [d, setD] = React.useState<DetailsDraft>(emptyDetails);
  const [t, setT] = React.useState<TowerForm>(emptyTower());
  const [busy, setBusy] = React.useState<string | null>(null);
  const [err, setErr] = React.useState<Record<string, string>>({});
  const fill = (x: DatabaseProject) => {
    const f = x.prefill; const kind = KIND_TO_UNIT[f.kind];
    setP({ name: f.name, developer: f.developer ?? "", kind: f.kind, stage: f.stage, possession_date: f.possession_date }); setPlace(placeOf(f));
    setD(draftFrom(f, { brochures: [], photos: [], floor_plans: [], max_photos: 0 })); setT(emptyTower("Tower A", kind)); setErr({}); setFilled(true);
  };
  const reset = () => { setP(emptyBasics()); setPlace({ ...emptyPlace(), country }); setD(emptyDetails()); setT(emptyTower()); setCustom({}); setFilled(false); };
  React.useEffect(() => { if (open) { setStep(1); setErr({}); if (from) fill(from); } }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  // The first size entered becomes the tower's usual size and area
  const toTower = () => {
    const z = d.sizes.find((x) => x.label.trim());
    if (z && t.kind === "apartment") setT({ ...t, bhk: BHK_OPTIONS.includes(z.label.trim()) ? z.label.trim() : t.bhk, area: t.area || z.area });
    setStep(3);
  };
  const kindChange = (kind: string) => { setP({ ...p, kind }); setT({ ...t, kind: KIND_TO_UNIT[kind] ?? "apartment", bhk: KIND_TO_UNIT[kind] === "apartment" ? t.bhk || "3 BHK" : "" }); };

  const create = async (withTower: boolean) => {
    setBusy("Creating…");
    try {
      const proj = await api.post<Project>("/api/v1/projects", { name: p.name.trim(), developer: p.developer || undefined, ...placeBody(place), kind: p.kind, stage: p.stage, possession_date: p.possession_date, custom: customBody(custom) });
      const failed = await saveDetails(proj.id, d, undefined, (n, total) => total && setBusy(`Uploading ${Math.min(n + 1, total)} of ${total}…`));
      if (failed.length) toast.error("Some files couldn't be uploaded", `${failed.join(", ")}. Add them again from Edit details on the project page.`);
      reset();
      let tid: string | undefined;
      if (withTower) tid = (await api.post<{ id: string }>(`/api/v1/projects/${proj.id}/towers`, towerBody(t))).id;
      qc.invalidateQueries({ queryKey: ["projects"] });
      toast.success(withTower ? `${proj.name} is ready — ${t.name} has been built` : `${proj.name} created`);
      onOpenChange(false);
      router.push(`/app/projects/${proj.id}${tid ? `?tower=${tid}` : ""}`);
    } catch (e) {
      if (e instanceof ApiError) {
        const details = (e.details ?? {}) as Record<string, string>;
        setErr(details);
        // Take them back to the step with the problem
        if (Object.keys(details).some((k) => k === "name" || k in place)) setStep(1); else if (Object.keys(details).some((k) => k.startsWith("custom."))) setStep(2);
        toast.error(e.message);
      } else toast.error("Something went wrong. Please try again.");
    } finally { setBusy(null); }
  };
  const titles = { 1: ["New project", "Where is it, and who is building it?"], 2: ["Project details", "What buyers ask about first. All optional, and you can add them later."], 3: ["Build the first tower", "Tell us how tall it is. We'll draw every flat for you — you can fine-tune them afterwards."] }[step];

  return (
    <Dialog open={open} onOpenChange={(o) => !busy && onOpenChange(o)}>
      <DialogContent size="lg" title={<span className="flex items-center gap-3">{titles[0]}<span className="text-xs font-normal tabular-nums text-fg-subtle">Step {step} of 3</span></span>} description={titles[1]}>
        {step === 1 ? (
          <>
            <div className="grid grid-cols-2 gap-3">
              <div className="col-span-2"><Field label="Project name" required error={err.name} hint={filled ? undefined : "Pick your project from the list as you type and we fill in its details, or type a new name."}>
                <DatabaseNameBox autoFocus value={p.name} onChange={(name) => setP({ ...p, name })} onPick={fill} placeholder="Ireo Victory Valley" maxLength={160} /></Field>
                {filled && <div role="status" className="mt-2 flex items-center justify-between gap-3 rounded-lg bg-primary-soft px-3 py-2 text-[0.8125rem] text-primary"><span>Details filled in from the Database. Check each step and change anything you like.</span><Button size="xs" variant="ghost" onClick={reset}>Clear all</Button></div>}</div>
              <div className="col-span-2"><Field label="Builder / developer"><Input value={p.developer} onChange={(e) => setP({ ...p, developer: e.target.value })} placeholder="Ireo" /></Field></div>
              <Field label="Kind"><NativeSelect value={p.kind} onChange={(e) => kindChange(e.target.value)}>{PROJECT_KINDS.map(([a, b]) => <option key={a} value={a}>{b}</option>)}</NativeSelect></Field>
              <Field label="Status"><NativeSelect value={p.stage} onChange={(e) => setP({ ...p, stage: e.target.value })}>{PROJECT_STAGES.map(([a, b]) => <option key={a} value={a}>{b}</option>)}</NativeSelect></Field>
            </div>
            <div className="mt-5"><h3 className="text-sm font-medium">Location</h3><p className="text-xs text-fg-muted">Used to filter projects, leads and flats by place. Fill in what you know.</p></div>
            <div className="mt-3 grid grid-cols-2 gap-3"><PlaceInputs v={place} onChange={setPlace} errors={err} /></div>
            <DialogFooter><Button variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button><Button disabled={!p.name.trim()} onClick={() => setStep(2)}>Next: details</Button></DialogFooter>
          </>
        ) : step === 2 ? (
          <>
            <DetailsFields v={d} onChange={setD} />
            <ProjectCustomFields values={custom} onChange={setCustom} errors={err} className="mt-6" />
            <DialogFooter><Button variant="ghost" disabled={!!busy} onClick={() => setStep(1)}>Back</Button><Button variant="secondary" loading={!!busy} onClick={() => create(false)}>{busy ?? "Create without towers"}</Button><Button disabled={!!busy} onClick={toTower}>Next: build a tower</Button></DialogFooter>
          </>
        ) : (
          <>
            <TowerFields v={t} onChange={setT} errors={err} />
            <DialogFooter><Button variant="ghost" disabled={!!busy} onClick={() => setStep(2)}>Back</Button><Button loading={!!busy} disabled={!t.name.trim()} onClick={() => create(true)}>{busy ?? <>Create project &amp; tower</>}</Button></DialogFooter>
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}

export function AddTowerDialog({ open, onOpenChange, projectId, projectKind, onCreated }: { open: boolean; onOpenChange: (o: boolean) => void; projectId: string; projectKind?: string; onCreated: (towerId: string) => void }) {
  const qc = useQueryClient(); const toast = useToast();
  const [t, setT] = React.useState<TowerForm>(emptyTower("Tower B", KIND_TO_UNIT[projectKind ?? "residential"]));
  const [busy, setBusy] = React.useState(false);
  const [err, setErr] = React.useState<Record<string, string>>({});
  const save = async () => {
    setBusy(true); setErr({});
    try {
      const r = await api.post<{ id: string }>(`/api/v1/projects/${projectId}/towers`, towerBody(t));
      ["project", "projects", "building"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
      toast.success(`${t.name} built`); onOpenChange(false); onCreated(r.id);
    } catch (e) { if (e instanceof ApiError) { setErr({ name: e.status === 409 ? e.message : "" }); toast.error(e.message); } } finally { setBusy(false); }
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent size="lg" title="Add a tower" description="We'll create every flat on every floor. You can edit them one by one afterwards.">
        <TowerFields v={t} onChange={setT} errors={err} />
        <DialogFooter><Button variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button><Button loading={busy} disabled={!t.name.trim()} onClick={save}>Build tower</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export function AddFloorsDialog({ open, onOpenChange, projectId, towerId, perFloor }: { open: boolean; onOpenChange: (o: boolean) => void; projectId: string; towerId: string; perFloor: number }) {
  const qc = useQueryClient(); const toast = useToast();
  const [count, setCount] = React.useState(1); const [per, setPer] = React.useState(perFloor);
  const [busy, setBusy] = React.useState(false);
  React.useEffect(() => { if (open) setPer(perFloor || 4); }, [open, perFloor]);
  const save = async () => {
    setBusy(true);
    try {
      await api.post(`/api/v1/projects/${projectId}/towers/${towerId}/floors`, { count, units_per_floor: per });
      ["project", "projects", "building"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
      toast.success(`${count} floor${count > 1 ? "s" : ""} added on top`); onOpenChange(false);
    } catch (e) { toast.error(e instanceof ApiError ? e.message : "Couldn't add floors"); } finally { setBusy(false); }
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent size="sm" title="Add floors" description="New floors are built on top and copy the size and price of the current top floor.">
        <div className="grid grid-cols-2 gap-3">
          <Field label="How many floors?"><Input type="number" min={1} max={20} value={count} onChange={(e) => setCount(Math.min(Math.max(Number(e.target.value) || 1, 1), 20))} /></Field>
          <Field label="Flats on each floor"><Input type="number" min={1} max={24} value={per} onChange={(e) => setPer(Math.min(Math.max(Number(e.target.value) || 1, 1), 24))} /></Field>
        </div>
        <DialogFooter><Button variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button><Button loading={busy} onClick={save}>Add floors</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export function AddUnitDialog({ open, onOpenChange, towerId, floors, hasGround, defaultFloor }: { open: boolean; onOpenChange: (o: boolean) => void; towerId: string; floors: number; hasGround: boolean; defaultFloor?: number }) {
  const qc = useQueryClient(); const toast = useToast();
  const [f, setF] = React.useState({ floor: defaultFloor ?? 1, number: "", bhk: "", area: "", price: "" });
  const [busy, setBusy] = React.useState(false);
  const [err, setErr] = React.useState<string>("");
  React.useEffect(() => { if (open) { setErr(""); setF((x) => ({ ...x, number: "", floor: defaultFloor ?? x.floor })); } }, [open, defaultFloor]);
  const save = async () => {
    setBusy(true); setErr("");
    try {
      await api.post("/api/v1/units", { tower_id: towerId, floor: f.floor, number: f.number.trim(), bhk: f.bhk || undefined, area_sqft: f.area ? Number(f.area) : undefined, sale_price: f.price ? Number(f.price) : undefined });
      ["building", "project", "projects"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
      toast.success(`Unit ${f.number} added`); onOpenChange(false);
    } catch (e) { setErr(e instanceof ApiError ? e.message : "Couldn't add the unit"); } finally { setBusy(false); }
  };
  const floorOptions = Array.from({ length: floors + (hasGround ? 1 : 0) }, (_, i) => (hasGround ? i : i + 1));
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent size="md" title="Add a flat" description="For a flat that isn't part of the regular layout, like a penthouse or a shop.">
        <div className="grid grid-cols-2 gap-3">
          <Field label="Floor"><NativeSelect value={f.floor} onChange={(e) => setF({ ...f, floor: Number(e.target.value) })}>{floorOptions.map((n) => <option key={n} value={n}>{n === 0 ? "Ground floor" : `Floor ${n}`}</option>)}</NativeSelect></Field>
          <Field label="Flat number" required error={err}><Input autoFocus value={f.number} onChange={(e) => setF({ ...f, number: e.target.value })} placeholder="1005" maxLength={20} /></Field>
          <Field label="Size"><NativeSelect value={f.bhk} onChange={(e) => setF({ ...f, bhk: e.target.value })}><option value="">—</option>{BHK_OPTIONS.map((b) => <option key={b}>{b}</option>)}</NativeSelect></Field>
          <Field label="Area (sq ft)"><Input type="number" min={0} value={f.area} onChange={(e) => setF({ ...f, area: e.target.value })} /></Field>
          <div className="col-span-2"><Field label={`Price (${currencySymbol()})`}><PriceInput value={f.price} onValueChange={(x) => setF({ ...f, price: x })} /></Field></div>
        </div>
        <DialogFooter><Button variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button><Button loading={busy} disabled={!f.number.trim()} onClick={save}>Add flat</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

