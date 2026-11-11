import { ArrowDown, ArrowUp, ChevronsUpDown } from "lucide-react";
import * as React from "react";
import { cn } from "../lib/cn";
import { useColumnShown } from "./columns";

export const Table = ({ className, ...p }: React.TableHTMLAttributes<HTMLTableElement>) => <table className={cn("w-full border-collapse text-sm", className)} {...p} />;
export const THead = ({ className, ...p }: React.HTMLAttributes<HTMLTableSectionElement>) => <thead className={cn("sticky top-0 z-[1] bg-surface-solid text-left", className)} {...p} />;
export const TBody = ({ className, ...p }: React.HTMLAttributes<HTMLTableSectionElement>) => <tbody className={className} {...p} />;
export const TR = ({ className, ...p }: React.HTMLAttributes<HTMLTableRowElement>) => <tr className={cn("border-b border-border transition-colors last:border-0", className)} {...p} />;
/** `col`: this cell's column key for the Columns picker; draws nothing while that column is hidden. */
export function TD({ className, col, ...p }: React.TdHTMLAttributes<HTMLTableCellElement> & { col?: string }) {
  if (!useColumnShown(col)) return null;
  return <td className={cn("px-3 py-2 align-middle first:pl-4 last:pr-4", className)} data-col={col} {...p} />;
}
export function TH({ className, children, sortable, sortDir: dir, onSort, col, ...p }: React.ThHTMLAttributes<HTMLTableCellElement> & { sortable?: boolean; sortDir?: "asc" | "desc" | null; onSort?: () => void; col?: string }) {
  if (!useColumnShown(col)) return null;
  return (
    <th data-col={col} className={cn("whitespace-nowrap border-b border-border px-3 py-2 text-xs first:pl-4 last:pr-4 font-medium uppercase tracking-wide text-fg-subtle", className)} aria-sort={dir ? (dir === "asc" ? "ascending" : "descending") : undefined} {...p}>
      {sortable ? (
        <button onClick={onSort} className="group -mx-1 inline-flex items-center gap-1 rounded-[2px] px-1 uppercase tracking-wide hover:text-fg">
          {children}
          {dir === "asc" ? <ArrowUp className="size-3 text-primary" /> : dir === "desc" ? <ArrowDown className="size-3 text-primary" /> : <ChevronsUpDown className="size-3 opacity-0 transition-opacity group-hover:opacity-60" />}
        </button>
      ) : children}
    </th>
  );
}
