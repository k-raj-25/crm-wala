import { ArrowDown, ArrowUp, ChevronsUpDown, ListFilter } from "lucide-react";
import * as React from "react";
import { cn } from "../lib/cn";
import { useColumnShown } from "./columns";
import { Popover, PopoverContent, PopoverTrigger } from "./menus";

export const Table = ({ className, ...p }: React.TableHTMLAttributes<HTMLTableElement>) => <table className={cn("w-full border-collapse text-sm", className)} {...p} />;
export const THead = ({ className, ...p }: React.HTMLAttributes<HTMLTableSectionElement>) => <thead className={cn("sticky top-0 z-[1] bg-surface-solid text-left", className)} {...p} />;
export const TBody = ({ className, ...p }: React.HTMLAttributes<HTMLTableSectionElement>) => <tbody className={className} {...p} />;
export const TR = ({ className, ...p }: React.HTMLAttributes<HTMLTableRowElement>) => <tr className={cn("border-b border-border transition-colors last:border-0", className)} {...p} />;
/** `col`: this cell's column key for the Columns picker; draws nothing while that column is hidden. */
export function TD({ className, col, ...p }: React.TdHTMLAttributes<HTMLTableCellElement> & { col?: string }) {
  if (!useColumnShown(col)) return null;
  return <td className={cn("px-3 py-2 align-middle first:pl-4 last:pr-4", className)} data-col={col} {...p} />;
}
/** Header cell. `filter`: the column's filter controls; clicking the header opens them in a small popup.
 *  `sortable`: a separate sort button sits at the far right and only sorts (it never opens the popup). */
export function TH({ className, children, sortable, sortDir: dir, onSort, filter, filterActive, onFilterClear, col, ...p }: React.ThHTMLAttributes<HTMLTableCellElement> & { sortable?: boolean; sortDir?: "asc" | "desc" | null; onSort?: () => void; filter?: React.ReactNode; filterActive?: boolean; onFilterClear?: () => void; col?: string }) {
  if (!useColumnShown(col)) return null;
  const interactive = !!filter || !!sortable;
  const right = /\btext-right\b/.test(className ?? "");
  const label = <span className="min-w-0 truncate">{children}</span>;
  return (
    <th data-col={col} className={cn("whitespace-nowrap border-b border-border px-3 py-2 text-xs first:pl-4 last:pr-4 font-medium uppercase tracking-wide text-fg-subtle", interactive && "p-0 first:pl-0 last:pr-0", className)} aria-sort={dir ? (dir === "asc" ? "ascending" : "descending") : undefined} {...p}>
      {interactive ? (
        <div className="flex items-stretch">
          {filter ? (
            <Popover>
              <PopoverTrigger asChild>
                <button type="button" title="Filter this column" aria-label="Filter this column" data-filter-trigger className={cn("group flex min-w-0 flex-1 items-center gap-1.5 px-3 py-2 uppercase tracking-wide transition-colors hover:bg-surface-hover hover:text-fg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ring)] data-[state=open]:text-fg", right && "justify-end")}>
                  {label}
                  <ListFilter className={cn("size-3 shrink-0", filterActive ? "text-primary" : "opacity-40 group-hover:opacity-80")} />
                  {filterActive && <span className="size-1.5 shrink-0 rounded-full bg-primary" aria-hidden />}
                </button>
              </PopoverTrigger>
              <PopoverContent align="start" collisionPadding={12} style={{ backgroundColor: "var(--surface-solid)" }} className="w-[360px] max-w-[calc(100vw-24px)] border-border-strong p-0 text-left normal-case tracking-normal text-fg shadow-xl ring-1 ring-border-strong">
                <div className="flex items-center justify-between border-b border-border px-4 py-2.5">
                  <span className="text-[0.9375rem] font-semibold">{children}</span>
                  {filterActive && onFilterClear && <button type="button" onClick={onFilterClear} className="rounded-md px-2 py-1 text-sm font-semibold text-primary hover:bg-primary-soft">Clear</button>}
                </div>
                <div className="@container space-y-4 p-4 [&_[aria-pressed]]:text-sm! [&_[aria-pressed]]:font-semibold! [&_input]:text-[0.9375rem]! [&_label]:text-[0.9375rem]! [&_label]:font-semibold! [&_label]:text-fg! [&_select]:text-[0.9375rem]!">{filter}</div>
              </PopoverContent>
            </Popover>
          ) : <span className={cn("flex min-w-0 flex-1 items-center px-3 py-2", right && "justify-end")}>{label}</span>}
          {sortable && (
            <button type="button" onClick={onSort} title="Sort this column" aria-label="Sort this column" data-sort-button className={cn("flex shrink-0 items-center px-2 transition-colors hover:bg-surface-hover hover:text-fg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ring)]", dir && "text-primary")}>
              {dir === "asc" ? <ArrowUp className="size-3.5" /> : dir === "desc" ? <ArrowDown className="size-3.5" /> : <ChevronsUpDown className="size-3.5 opacity-60" />}
            </button>
          )}
        </div>
      ) : children}
    </th>
  );
}
