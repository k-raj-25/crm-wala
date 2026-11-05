"use client";
import * as React from "react";
import { Field, Input, cn, useDebounce } from "@crm/ui";
import { CustomInput } from "@/components/forms/record-form";
import { SearchSelect } from "@/components/places/search-select";
import type { SearchOption } from "@/components/places/search-select";
import { COUNTRIES, aliasesOf, statesOf } from "@/lib/geo";
import { PLACE_LABEL, PLACE_LEVELS, usePlaces } from "@/lib/places";
import type { PlaceLevel } from "@/lib/places";
import { useAccess, useCustomFields } from "@/lib/queries";
import type { Project } from "@/lib/realestate";

export type PlaceDraft = Record<PlaceLevel, string>;
export const emptyPlace = (): PlaceDraft => ({ country: "", state: "", city: "", region: "", locality: "", sector: "" });
export const placeOf = (p: Project): PlaceDraft => Object.fromEntries(PLACE_LEVELS.map((l) => [l, p[l] ?? ""])) as PlaceDraft;
/** For the API: blanks become null so a cleared box clears the field. */
export const placeBody = (v: PlaceDraft) => Object.fromEntries(PLACE_LEVELS.map((l) => [l, v[l].trim() || null]));

const HINT: Record<Exclude<PlaceLevel, "country" | "state">, { placeholder: string; hint?: string }> = {
  city: { placeholder: "Gurgaon" },
  region: { placeholder: "New Gurgaon", hint: "A wider zone, like Dwarka Expressway" }, locality: { placeholder: "Golf Course Ext. Road", hint: "Road or neighbourhood" }, sector: { placeholder: "Sector 67" },
};

/** The country most projects are in (India when there are none yet), to start a new project with. */
export function useUsualCountry() {
  const f = usePlaces().data;
  return React.useMemo(() => [...(f?.country ?? [])].sort((a, b) => b.count - a.count)[0]?.value ?? "India", [f]);
}

const used = (opts: { value: string; count: number }[] | undefined): SearchOption[] =>
  [...(opts ?? [])].sort((a, b) => b.count - a.count).slice(0, 6).map((o) => ({ value: o.value, hint: `${o.count} project${o.count === 1 ? "" : "s"}` }));
const ALL_COUNTRIES: SearchOption[] = COUNTRIES.map((c) => ({ value: c, also: aliasesOf("country", c) }));

/** Country, state, city, region, locality and sector. Country and state are searchable dropdowns (every country, and the states
 *  of India, the UAE, the USA, the UK, Canada and Australia), with the ones the company already uses at the top. The smaller places
 *  are typed, and each box suggests the names already used in the place above it, so "Gurgaon" isn't typed three different ways. */
export function PlaceInputs({ v, onChange, errors }: { v: PlaceDraft; onChange: (v: PlaceDraft) => void; errors?: Record<string, string> }) {
  const typed = useDebounce(v, 300);
  const f = usePlaces({ country: typed.country || undefined, state: typed.state || undefined, city: typed.city || undefined }).data;
  const countries = usePlaces().data?.country; // every country used, not just the picked one
  const id = React.useId();
  const states = React.useMemo(() => statesOf(v.country).map((s) => ({ value: s, also: aliasesOf("state", s) })), [v.country]);
  const usedStates = React.useMemo(() => used(f?.state), [f?.state]);
  const usedCountries = React.useMemo(() => used(countries), [countries]);
  const setCountry = (c: string) => {
    const list = statesOf(c);
    // A state from another country doesn't carry over.
    const keep = c.toLowerCase() === v.country.trim().toLowerCase() || !list.length || list.some((s) => s.toLowerCase() === v.state.trim().toLowerCase());
    onChange({ ...v, country: c, state: keep ? v.state : "" });
  };
  return (
    <>
      <Field label={PLACE_LABEL.country} error={errors?.country} htmlFor={`${id}-country`}>
        <SearchSelect id={`${id}-country`} ariaLabel={PLACE_LABEL.country} value={v.country} onChange={setCountry} options={ALL_COUNTRIES} top={usedCountries}
          placeholder="Pick a country" searchPlaceholder="Search countries" topLabel="Used in your projects" allLabel="All countries" allowNew invalid={!!errors?.country} />
      </Field>
      <Field label={PLACE_LABEL.state} error={errors?.state} htmlFor={`${id}-state`}>
        <SearchSelect id={`${id}-state`} ariaLabel={PLACE_LABEL.state} value={v.state} onChange={(s) => onChange({ ...v, state: s })} options={states} top={usedStates}
          placeholder={states.length || usedStates.length ? "Pick a state" : "Type a state"} searchPlaceholder={states.length ? "Search states" : "Type the state"}
          topLabel="Used in your projects" allLabel={v.country ? `All states` : undefined} allowNew invalid={!!errors?.state} />
      </Field>
      {PLACE_LEVELS.filter((l) => l !== "country" && l !== "state").map((l) => (
        <Field key={l} label={PLACE_LABEL[l]} hint={HINT[l].hint} error={errors?.[l]}>
          <Input value={v[l]} onChange={(e) => onChange({ ...v, [l]: e.target.value })} list={`${id}-${l}`} maxLength={l === "city" ? 80 : 120}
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
