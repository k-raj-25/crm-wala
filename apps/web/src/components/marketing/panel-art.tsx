"use client";
/* Product scenes for the benefit panels: each one is a small piece of the real app with believable data, centred so a folded
   (narrow) panel still shows the middle of it. Colours are the flats' real status colours; everything else uses page tokens. */
import { useTheme } from "@crm/ui";
import { STATUS } from "@/lib/realestate";
import type { UnitStatus } from "@/lib/realestate";
import { UnitTile } from "./primitives";

function useTile() {
  const { resolved } = useTheme();
  const dark = resolved === "dark";
  return (s: UnitStatus) => ({ bg: dark ? STATUS[s].bgDark : STATUS[s].bg, ink: dark ? STATUS[s].inkDark : STATUS[s].ink });
}
const Scene = ({ children }: { children: React.ReactNode }) => <div className="absolute inset-0 flex items-center justify-center p-6"><div className="w-[300px] shrink-0">{children}</div></div>;
const Card = ({ children, className = "" }: { children: React.ReactNode; className?: string }) => <div className={`rounded-[12px] border border-border bg-bg p-4 ${className}`}>{children}</div>;

/** 01 — one tower, every flat in its status colour */
export function TowerArt() {
  const t = useTile();
  const rows = ["vsvr", "rvhv", "vbsv", "svvr", "vrvs", "ovvb"];
  const map: Record<string, UnitStatus> = { v: "vacant", s: "for_sale", r: "rented", h: "on_hold", b: "booked", o: "self_occupied" };
  return (
    <Scene>
      <div className="mx-auto w-[220px] rounded-[8px] border border-border bg-bg p-2">
        {rows.map((r, ri) => (
          <div key={ri} className="grid grid-cols-4 gap-1 py-0.5">
            {r.split("").map((c, i) => { const s = map[c]; const n = `${rows.length - ri}0${i + 1}`; return <UnitTile key={n} n={n} bg={t(s).bg} ink={t(s).ink} className="w-full min-w-0" />; })}
          </div>
        ))}
      </div>
    </Scene>
  );
}

/** 02 — a client's brief and the flats that fit it */
export function MatchArt() {
  const t = useTile();
  return (
    <Scene>
      <Card>
        <p className="text-sm font-medium text-fg">Lakshmi Pillai</p>
        <p className="mt-1 text-[13px] text-fg-muted">Buying · 3 BHK · up to ₹3 Cr</p>
        <p className="mt-4 text-[12px] text-fg-subtle">3 flats fit</p>
        <ul className="mt-2 space-y-2">
          {[["804", "Tower D-13", "₹2.41 Cr", "for_sale"], ["403", "Tower D-13", "₹2.38 Cr", "vacant"], ["1102", "Tower D-12", "₹2.45 Cr", "for_sale"]].map(([n, tw, p, s]) => (
            <li key={n} className="flex items-center gap-3 text-[13px]"><UnitTile n={n} bg={t(s as UnitStatus).bg} ink={t(s as UnitStatus).ink} /><span className="flex-1 text-fg-muted">{tw}</span><span className="tabular text-fg">{p}</span></li>
          ))}
        </ul>
      </Card>
    </Scene>
  );
}

/** 03 — a flat on hold, counting down */
export function HoldArt() {
  const t = useTile();
  return (
    <Scene>
      <Card>
        <div className="flex items-center gap-3"><UnitTile n="603" bg={t("on_hold").bg} ink={t("on_hold").ink} /><span className="text-[13px] text-fg-muted">On hold for the Mehta family</span></div>
        <p className="mt-5 font-mono text-[32px] leading-none tabular text-fg">05:42:18</p>
        <p className="mt-2 text-[12px] text-fg-subtle">left of 24 hours, then back on sale</p>
        <div className="mt-4 h-1.5 overflow-hidden rounded-full bg-bg-subtle"><div className="h-full w-[24%] rounded-full" style={{ background: t("on_hold").bg }} /></div>
      </Card>
    </Scene>
  );
}

/** 04 — today's visits, each against a flat */
export function VisitArt() {
  const t = useTile();
  return (
    <Scene>
      <Card className="p-0">
        <p className="border-b border-border px-4 py-3 text-[13px] text-fg">Today, site visits</p>
        <ul>
          {[["11:00", "Gautam Bhatt", "802", "for_sale"], ["16:00", "Aarti Desai", "1004", "on_hold"], ["18:30", "Rohan Bose", "404", "vacant"]].map(([h, who, n, s], i) => (
            <li key={n} className={`flex items-center gap-3 px-4 py-3 text-[13px] ${i ? "border-t border-border" : ""}`}><span className="w-10 font-mono text-[12px] tabular text-fg-subtle">{h}</span><span className="flex-1 text-fg">{who}</span><UnitTile n={n} bg={t(s as UnitStatus).bg} ink={t(s as UnitStatus).ink} /></li>
          ))}
        </ul>
      </Card>
    </Scene>
  );
}

/** 05 — a deal dropped into Closed, and its flat turned sold */
export function CloseArt() {
  const t = useTile();
  return (
    <Scene>
      <div className="grid grid-cols-2 gap-2">
        <div className="rounded-[12px] bg-bg-subtle p-2"><p className="px-1 pb-2 text-[12px] text-fg-subtle">Token paid</p><div className="h-[76px] rounded-[8px] border border-dashed border-border-strong" /></div>
        <div className="rounded-[12px] bg-bg-subtle p-2">
          <p className="px-1 pb-2 text-[12px] text-fg-subtle">Closed</p>
          <div className="rounded-[8px] border border-border bg-bg p-3 shadow-md">
            <p className="text-[13px] text-fg">Siddharth Rao</p>
            <div className="mt-2 flex items-center justify-between"><UnitTile n="401" bg={t("sold").bg} ink={t("sold").ink} /><span className="text-[13px] tabular text-fg">₹2.53 Cr</span></div>
          </div>
        </div>
      </div>
    </Scene>
  );
}
