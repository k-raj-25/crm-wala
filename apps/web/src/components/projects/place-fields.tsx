"use client";
import * as React from "react";
import { Field, Input, cn, useDebounce } from "@crm/ui";
import { CustomInput } from "@/components/forms/record-form";
import { PLACE_LABEL, PLACE_LEVELS, usePlaces } from "@/lib/places";
import type { PlaceLevel } from "@/lib/places";
import { useAccess, useCustomFields } from "@/lib/queries";
import type { Project } from "@/lib/realestate";

export type PlaceDraft = Record<PlaceLevel, string>;
export const emptyPlace = (): PlaceDraft => ({ country: "", state: "", city: "", region: "", locality: "", sector: "" });
export const placeOf = (p: Project): PlaceDraft => Object.fromEntries(PLACE_LEVELS.map((l) => [l, p[l] ?? ""])) as PlaceDraft;
/** For the API: blanks become null so a cleared box clears the field. */
export const placeBody = (v: PlaceDraft) => Object.fromEntries(PLACE_LEVELS.map((l) => [l, v[l].trim() || null]));

const HINT: Record<PlaceLevel, { placeholder: string; hint?: string }> = {
  country: { placeholder: "India" }, state: { placeholder: "Haryana" }, city: { placeholder: "Gurgaon" },
  region: { placeholder: "New Gurgaon", hint: "A wider zone, like Dwarka Expressway" }, locality: { placeholder: "Golf Course Ext. Road", hint: "Road or neighbourhood" }, sector: { placeholder: "Sector 67" },
};

/** The country most projects are in (India when there are none yet), to start a new project with. */
export function useUsualCountry() {
  const f = usePlaces().data;
  return React.useMemo(() => [...(f?.country ?? [])].sort((a, b) => b.count - a.count)[0]?.value ?? "India", [f]);
}

/** Country, state, city, region, locality and sector. Each box suggests the names already used in the place above it,
 *  so "Gurgaon" isn't typed three different ways and the filters stay tidy. */
export function PlaceInputs({ v, onChange, errors }: { v: PlaceDraft; onChange: (v: PlaceDraft) => void; errors?: Record<string, string> }) {
  const typed = useDebounce(v, 300);
  const f = usePlaces({ country: typed.country || undefined, state: typed.state || undefined, city: typed.city || undefined }).data;
  const id = React.useId();
  return (
    <>
      {PLACE_LEVELS.map((l) => (
        <Field key={l} label={PLACE_LABEL[l]} hint={HINT[l].hint} error={errors?.[l]}>
          <Input value={v[l]} onChange={(e) => onChange({ ...v, [l]: e.target.value })} list={`${id}-${l}`} maxLength={l === "country" || l === "state" || l === "city" ? 80 : 120}
            placeholder={HINT[l].placeholder} autoComplete="off" />
          <datalist id={`${id}-${l}`}>{(f?.[l] ?? []).filter((o) => o.value.toLowerCase() !== v[l].trim().toLowerCase()).slice(0, 50).map((o) => <option key={o.value} value={o.value} />)}</datalist>
        </Field>
      ))}
    </>
  );
}

/** The owner's custom project fields (Settings > Custom fields > Projects), for the project form. Nothing when there are none. */
export function ProjectCustomFields({ values, onChange, errors, className }: { values: Record<string, unknown>; onChange: (v: Record<string, unknown>) => void; errors?: Record<string, string>; className?: string }) {
  const { has } = useAccess();
  const defs = useCustomFields("project").data ?? [];
  if (!has("custom_fields") || !defs.length) return null;
  return (
    <section className={className}>
      <h3 className="text-sm font-medium">More about this project</h3>
      <p className="mb-2 text-xs text-fg-muted">Fields your owner added in Settings › Custom fields.</p>
      <div className="grid gap-3 sm:grid-cols-2">
        {defs.map((d) => (
          <Field key={d.id} label={d.label} required={d.required} error={errors?.[`custom.${d.key}`]} className={cn(d.field_type === "multi_select" && "sm:col-span-2")}>
            <CustomInput def={d} value={values[d.key]} onChange={(x) => onChange({ ...values, [d.key]: x })} />
          </Field>
        ))}
      </div>
    </section>
  );
}

/** Custom values ready to send: blanks are sent as null so a cleared field is removed. */
export const customBody = (values: Record<string, unknown>) => Object.fromEntries(Object.entries(values).map(([k, x]) => [k, x === "" || x === undefined || (Array.isArray(x) && !x.length) ? null : x]));
