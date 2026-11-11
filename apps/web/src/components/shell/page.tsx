"use client";
import { motion } from "framer-motion";
import { cn } from "@crm/ui";

export function PageHeader({ title, description, actions, tabs, className, back }: { title: React.ReactNode; description?: React.ReactNode; actions?: React.ReactNode; tabs?: React.ReactNode; className?: string; back?: React.ReactNode }) {
  return (
    <div className={cn("relative isolate mb-6", className)}>
      {/* the page's name again, huge and faint behind the header, like the reference's watermark headings */}
      {typeof title === "string" && <span aria-hidden className="display-word absolute -left-1 -top-12 -z-10 hidden max-w-full overflow-hidden text-[104px] [mask-image:linear-gradient(180deg,#000_35%,transparent_92%)] sm:block">{title}</span>}
      {back}
      <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
        <div className="min-w-0"><h1 className="truncate text-2xl font-semibold tracking-tight sm:text-[28px]">{title}</h1>{description && <p className="mt-1 text-[0.9375rem] text-fg-muted">{description}</p>}</div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
      {tabs && <div className="mt-5">{tabs}</div>}
    </div>
  );
}

/** `full`: no width cap, for pages whose main content is a table, so the table uses the whole screen. */
export function PageContainer({ children, className, wide, full }: { children: React.ReactNode; className?: string; wide?: boolean; full?: boolean }) {
  return <div data-page-width={full ? "full" : wide ? "wide" : "normal"} className={cn("mx-auto w-full px-4 py-6 sm:px-8 sm:py-8", full ? "max-w-none" : wide ? "max-w-[1600px]" : "max-w-[1280px]", className)}>{children}</div>;
}

export function Stagger({ children, className }: { children: React.ReactNode; className?: string }) {
  return <motion.div className={className} initial="hidden" animate="show" variants={{ show: { transition: { staggerChildren: 0.05 } } }}>{children}</motion.div>;
}
export const StaggerItem = ({ children, className }: { children: React.ReactNode; className?: string }) => (
  <motion.div className={className} variants={{ hidden: { opacity: 0, y: 10 }, show: { opacity: 1, y: 0, transition: { duration: 0.3, ease: [0.16, 1, 0.3, 1] } } }}>{children}</motion.div>
);
