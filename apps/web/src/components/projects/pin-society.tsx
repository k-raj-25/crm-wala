"use client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, MapPin, Pin, PinOff, X } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { Button, DropdownContent, DropdownItem, DropdownLabel, DropdownMenu, DropdownSeparator, DropdownTrigger, cn, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { where } from "@/lib/realestate";
import type { Project } from "@/lib/realestate";

/** Personal pins: each person keeps up to 8 societies at the top of Projects for 7 days, 1 month or forever. */
type Duration = "7d" | "1m" | "forever";
const DURATIONS: { value: Duration; label: string }[] = [{ value: "7d", label: "7 days" }, { value: "1m", label: "1 month" }, { value: "forever", label: "Forever" }];
type Pinned = Project & { pinned?: boolean; pinned_until?: string | null };
type Pins = { items: Pinned[]; max: number };

export const pinnedTill = (until: string | null | undefined) =>
  until ? `till ${new Date(until).toLocaleDateString(undefined, { day: "numeric", month: "short" })}` : "forever";

export function usePins() {
  return useQuery({ queryKey: ["projects", "pins"], queryFn: () => api.get<Pins>("/api/v1/projects/pins"), staleTime: 30_000 });
}

function usePinActions(p: Pinned) {
  const qc = useQueryClient(); const toast = useToast();
  const done = () => { qc.invalidateQueries({ queryKey: ["projects"] }); qc.invalidateQueries({ queryKey: ["project", p.id] }); };
  const pin = useMutation({
    mutationFn: (duration: Duration) => api.put<{ pinned_until: string | null }>(`/api/v1/projects/${p.id}/pin`, { duration }),
    onSuccess: (r) => { toast.success(`${p.name} pinned ${pinnedTill(r.pinned_until)}`, "It stays at the top of Projects for you."); done(); },
    onError: (e) => toast.error("Couldn't pin this society", (e as Error).message),
  });
  const unpin = useMutation({
    mutationFn: () => api.delete(`/api/v1/projects/${p.id}/pin`),
    onSuccess: () => { toast.success(`${p.name} unpinned`); done(); },
    onError: (e) => toast.error("Couldn't unpin", (e as Error).message),
  });
  return { pin, unpin };
}

function PinMenuItems({ p }: { p: Pinned }) {
  const { pin, unpin } = usePinActions(p);
  const pins = usePins().data;
  return (
    <>
      <DropdownLabel>{p.pinned ? `Pinned ${pinnedTill(p.pinned_until)} · change to` : "Pin to the top for"}</DropdownLabel>
      {DURATIONS.map((d) => <DropdownItem key={d.value} icon={<Pin />} onSelect={() => pin.mutate(d.value)}>{d.label}</DropdownItem>)}
      {p.pinned && <><DropdownSeparator /><DropdownItem icon={<PinOff />} onSelect={() => unpin.mutate()}>Unpin</DropdownItem></>}
      {pins && <p className="px-2.5 pb-1 pt-1.5 text-[0.6875rem] text-fg-subtle">{pins.items.length} of {pins.max} pins used · only you see your pins</p>}
    </>
  );
}

/** "Pin" button on the society page header; shows "Pinned till 14 Dec" once pinned. */
export function PinSocietyButton({ p }: { p: Pinned }) {
  return (
    <DropdownMenu>
      <DropdownTrigger asChild>
        <Button variant="secondary" aria-label={p.pinned ? `Pinned ${pinnedTill(p.pinned_until)}` : "Pin society"} className={cn(p.pinned && "border-primary/40 text-primary")}>
          <Pin className={cn(p.pinned && "fill-current")} /> <span className="hidden sm:inline">{p.pinned ? `Pinned ${p.pinned_until ? pinnedTill(p.pinned_until) : ""}`.trim() : "Pin"}</span>
        </Button>
      </DropdownTrigger>
      <DropdownContent align="end"><PinMenuItems p={p} /></DropdownContent>
    </DropdownMenu>
  );
}

/** Small round pin button for a card corner or a list row. It sits beside the link (not inside it), so tapping it never opens the society. */
export function PinIconButton({ p, onDark, className }: { p: Pinned; onDark?: boolean; className?: string }) {
  return (
    <DropdownMenu>
      <DropdownTrigger asChild>
        <button type="button" aria-label={p.pinned ? `${p.name}: pinned ${pinnedTill(p.pinned_until)}` : `Pin ${p.name}`} title={p.pinned ? `Pinned ${pinnedTill(p.pinned_until)}` : "Pin to the top"}
          className={cn("grid size-8 place-items-center rounded-full transition-colors focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-[var(--ring)] [&_svg]:size-4",
            onDark ? "border border-border bg-surface text-fg-muted shadow-xs hover:text-fg" : "text-fg-subtle hover:bg-surface-hover hover:text-fg",
            p.pinned && "text-primary hover:text-primary", className)}>
          <Pin className={cn(p.pinned && "fill-current")} />
        </button>
      </DropdownTrigger>
      <DropdownContent align="end"><PinMenuItems p={p} /></DropdownContent>
    </DropdownMenu>
  );
}

/** "Pinned" strip at the top of Projects: always the person's own pins, whatever the search, filters or sort. */
export function PinnedStrip() {
  const pins = usePins().data;
  if (!pins?.items.length) return null;
  return (
    <section aria-label="Pinned societies" className="mb-5">
      <h2 className="mb-2 flex items-center gap-1.5 text-[0.8125rem] font-semibold text-fg"><Pin className="size-3.5 fill-current text-primary" /> Pinned <span className="font-normal text-fg-muted">· {pins.items.length} of {pins.max}</span></h2>
      <div className="hide-scrollbar -mx-4 flex gap-2.5 overflow-x-auto px-4 pb-1 sm:mx-0 sm:flex-wrap sm:overflow-visible sm:px-0">
        {pins.items.map((p) => <PinnedChip key={p.id} p={p} />)}
      </div>
    </section>
  );
}

function PinnedChip({ p }: { p: Pinned }) {
  const { unpin } = usePinActions(p);
  const s = p.summary;
  return (
    <div className="group relative flex w-60 shrink-0 items-center gap-3 rounded-xl border border-border bg-surface py-2 pl-2 pr-9 shadow-xs transition-colors hover:border-border-strong">
      <Link href={`/app/projects/${p.id}`} className="flex min-w-0 flex-1 items-center gap-3 focus-visible:outline-none after:absolute after:inset-0 after:rounded-xl focus-visible:after:ring-4 focus-visible:after:ring-[var(--ring)]">
        <span aria-hidden className="grid size-10 shrink-0 place-items-center overflow-hidden rounded-lg bg-primary-soft text-sm font-semibold text-primary">
          {p.cover_url ? <img src={p.cover_url} alt="" className="size-full object-cover" /> : p.name.slice(0, 2).toUpperCase()}
        </span>
        <span className="min-w-0">
          <span className="block truncate text-sm font-semibold">{p.name}</span>
          <span className="flex items-center gap-1 truncate text-xs text-fg-muted"><MapPin className="size-3 shrink-0" /><span className="truncate">{where(p) || "No address yet"}</span></span>
          <span className="mt-0.5 flex items-center gap-1.5 text-[0.6875rem] text-fg-muted"><span><b className="font-semibold text-success tabular-nums">{s.available}</b>/{s.total} free</span><span aria-hidden>·</span><Check className="size-3 text-primary" />{pinnedTill(p.pinned_until)}</span>
        </span>
      </Link>
      <button type="button" aria-label={`Unpin ${p.name}`} title="Unpin" onClick={() => unpin.mutate()}
        className="absolute right-1.5 top-1.5 z-10 grid size-6 place-items-center rounded-full text-fg-subtle hover:bg-surface-hover hover:text-fg focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-[var(--ring)]"><X className="size-3.5" /></button>
    </div>
  );
}
