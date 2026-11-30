"use client";
import { cn } from "@crm/ui";

export const Container = ({ className, ...p }: React.HTMLAttributes<HTMLDivElement>) => <div className={cn("mx-auto w-full max-w-6xl px-4 sm:px-8", className)} {...p} />;

/** A landing section: a left-aligned heading with an optional short line under it, then the content. */
export function Section({ id, title, subtitle, children, className, aside }: { id?: string; title: React.ReactNode; subtitle?: React.ReactNode; children?: React.ReactNode; className?: string; aside?: React.ReactNode }) {
  return (
    <section id={id} className={cn("scroll-mt-20 border-t border-border py-20 sm:py-28", className)}>
      <Container>
        <div className="flex flex-col gap-6 sm:flex-row sm:items-end sm:justify-between">
          <div className="max-w-2xl">
            <h2 className="text-balance text-[28px] font-medium leading-[1.15] tracking-[-0.01em] sm:text-[40px] sm:tracking-[-0.02em]">{title}</h2>
            {subtitle && <p className="mt-4 max-w-xl text-pretty text-base leading-relaxed text-fg-muted">{subtitle}</p>}
          </div>
          {aside}
        </div>
        {children && <div className="mt-12 sm:mt-16">{children}</div>}
      </Container>
    </section>
  );
}

/** Kept as a plain wrapper so sections read the same; nothing animates in on scroll. */
export function Reveal({ children, className }: { children: React.ReactNode; className?: string; delay?: number; y?: number }) {
  return <div className={className}>{children}</div>;
}

/** A flat number as a small mono tile in its status colour: the page's signature, used wherever a flat is named. */
export function UnitTile({ n, bg, ink = "#fff", className }: { n: string; bg: string; ink?: string; className?: string }) {
  return <span className={cn("inline-flex h-5 min-w-9 items-center justify-center rounded-[4px] px-1.5 font-mono text-[11px] font-medium tabular", className)} style={{ background: bg, color: ink }}>{n}</span>;
}

/** Window frame for product mockups: an address bar and a hairline, nothing else. */
export function Window({ children, className, title = "app.crmwala.com" }: { children: React.ReactNode; className?: string; title?: string }) {
  return (
    <div className={cn("overflow-hidden rounded-[16px] border border-border bg-surface shadow-md", className)}>
      <div className="flex h-10 items-center border-b border-border bg-surface-2 px-4">
        <span className="min-w-0 truncate font-mono text-[12px] text-fg-subtle">{title}</span>
      </div>
      {children}
    </div>
  );
}
