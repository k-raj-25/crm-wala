"use client";
import { ChevronDown, MapPin, X } from "lucide-react";
import { Button, NativeSelect, Popover, PopoverContent, PopoverTrigger, Select, cn } from "@crm/ui";
import { PLACE_ALL, PLACE_LABEL, PLACE_LEVELS, pickPlace, usePlaces } from "@/lib/places";
import type { PlaceFacets, PlaceLevel, PlaceSelection } from "@/lib/places";

const ALL = "all"; // a Radix Select can't hold "", so "any" is spelled out

/** A rounded-[2px] filter dropdown for a row of filters. It turns blue once something is picked. */
export function FilterPill({ label, value, onChange, options, all, className }: { label: string; value: string; onChange: (v: string) => void; options: { value: string; label: string; hint?: string }[]; all: string; className?: string }) {
  return (
    <Select size="sm" ariaLabel={label} value={value || ALL} onValueChange={(v) => onChange(v === ALL ? "" : v)} options={[{ value: ALL, label: all }, ...options]}
      className={cn("w-auto max-w-[14rem] shrink-0 gap-1.5 rounded-full [&>span]:truncate", value && "border-primary/40 bg-primary-soft text-primary", className)} />
  );
}

/** Which place boxes are worth showing: a level with one choice can't narrow anything, unless it's already picked. */
const shown = (f: PlaceFacets | undefined, sel: PlaceSelection, level: PlaceLevel) => !!sel[level] || (f?.[level]?.length ?? 0) > 1;
const projectsShown = (f: PlaceFacets | undefined, sel: PlaceSelection) => !!sel.project_id || (f?.projects.length ?? 0) > 1;

/** One "Location" pill for a filter row. It opens the place boxes (country → state → city → region → locality → sector → project),
 *  and once something is picked it reads like "Sector 67, Gurgaon · Ireo Victory Valley". */
export function LocationPill({ sel, onChange, bhks }: { sel: PlaceSelection; onChange: (next: PlaceSelection) => void; bhks?: boolean }) {
  const f = usePlaces(sel, { bhks }).data;
  const picked = PLACE_LEVELS.filter((l) => sel[l]).reverse().slice(0, 2).map((l) => sel[l]!);
  const project = sel.project_id ? f?.projects.find((p) => p.id === sel.project_id)?.name : undefined;
  const label = [picked.join(", "), project].filter(Boolean).join(" · ");
  const on = !!label || !!sel.project_id;
  return (
    <Popover>
      <PopoverTrigger asChild>
        <button type="button" aria-label="Filter by location or project"
          className={cn("inline-flex h-8 max-w-[16rem] shrink-0 items-center gap-1.5 rounded-full border px-3 text-[0.8125rem] shadow-xs transition-colors",
            on ? "border-primary/40 bg-primary-soft text-primary" : "border-border bg-surface text-fg hover:border-border-strong")}>
          <MapPin className="size-3.5 shrink-0" /><span className="truncate" translate={on ? "no" : undefined}>{label || "Location"}</span><ChevronDown className="size-4 shrink-0 opacity-60" />
        </button>
      </PopoverTrigger>
      <PopoverContent align="start" className="w-[340px] max-w-[calc(100vw-24px)] space-y-3">
        <PlaceFields sel={sel} onChange={onChange} bhks={bhks} />
        {on && <div className="flex justify-end border-t border-border pt-2.5"><Button size="sm" variant="ghost" onClick={() => onChange({})}><X /> Clear location</Button></div>}
      </PopoverContent>
    </Popover>
  );
}

/** The same choices as labelled boxes, two to a row, for a Filters popover. */
export function PlaceFields({ sel, onChange, bhks }: { sel: PlaceSelection; onChange: (next: PlaceSelection) => void; bhks?: boolean }) {
  const q = usePlaces(sel, { bhks });
  const f = q.data;
  const set = (level: PlaceLevel | "project_id") => (v: string) => onChange(pickPlace(sel, level, v));
  const levels = PLACE_LEVELS.filter((l) => shown(f, sel, l));
  if (q.isError) return null; // no access to projects: there's nothing to pick from
  return (
    <div>
      <p className="mb-1.5 flex items-center gap-1 text-xs font-medium text-fg-muted"><MapPin className="size-3.5" />Location and project</p>
      {f && !levels.length && !projectsShown(f, sel) ? <p className="text-xs text-fg-subtle">Add a city or state to your projects to filter by place.</p> : (
        <div className="grid grid-cols-2 gap-2">
          {levels.map((l) => (
            <NativeSelect key={l} aria-label={PLACE_LABEL[l]} value={sel[l] ?? ""} onChange={(e) => set(l)(e.target.value)}>
              <option value="">{PLACE_ALL[l]}</option>
              {(f?.[l] ?? []).map((o) => <option key={o.value} value={o.value}>{o.value}</option>)}
            </NativeSelect>
          ))}
          {projectsShown(f, sel) && (
            <NativeSelect aria-label="Project" value={sel.project_id ?? ""} onChange={(e) => set("project_id")(e.target.value)} className={cn(levels.length % 2 === 0 && "col-span-2")}>
              <option value="">All projects</option>
              {(f?.projects ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </NativeSelect>
          )}
        </div>
      )}
    </div>
  );
}
