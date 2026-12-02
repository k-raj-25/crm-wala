import { ListFilter } from "lucide-react";
import * as React from "react";
import { cn } from "../lib/cn";
import { useColumnShown } from "./columns";
import { Popover, PopoverContent, PopoverTrigger } from "./menus";

export const Table = ({ className, ...p }: React.TableHTMLAttributes<HTMLTableElement>) => <table className={cn("w-full border-collapse text-sm", className)} {...p} />;
export const THead = ({ className, ...p }: React.HTMLAttributes<HTMLTableSectionElement>) => <thead className={cn("sticky top-0 z-[1] bg-surface-solid text-left", className)} {...p} />;
export const TBody = ({ className, ...p }: React.HTMLAttributes<HTMLTableSectionElement>) => <tbody className={className} {...p} />;
export const TR = ({ className, ...p }: React.HTMLAttributes<HTMLTableRowElement>) => <tr className={cn("border-b border-border transition-colors last:border-0", className)} {...p} />;
/** A fixed column width for a `table-fixed` table. `col`: drawn only while that column is shown, so widths stay matched to the cells. */
export function Col({ col, width }: { col?: string; width: number }) {
  if (!useColumnShown(col)) return null;
  return <col data-col={col} style={{ width }} />;
}
/** `sticky`: the cell stays put while the table scrolls sideways (`left` px from the table's left edge; `edge` draws the divider on the last frozen column). */
export type StickyCell = { left: number; edge?: boolean };
const stickyProps = (sticky: StickyCell | undefined, className?: string, style?: React.CSSProperties) =>
  sticky ? { className: cn("sticky-cell", sticky.edge && "sticky-edge", className), style: { ...style, left: sticky.left } } : { className, style };
/** `col`: this cell's column key for the Columns picker; draws nothing while that column is hidden. */
export function TD({ className, col, sticky, style, ...p }: React.TdHTMLAttributes<HTMLTableCellElement> & { col?: string; sticky?: StickyCell }) {
  if (!useColumnShown(col)) return null;
  const sp = stickyProps(sticky, cn("px-3 py-2 align-middle first:pl-4 last:pr-4", className), style);
  return <td {...sp} data-col={col} {...p} />;
}
/** Header cell. `filter`: the column's filter controls; clicking the header opens them in a small popup.
 *  Column headings never sort: lists keep their set order (Kamal, 2026-11-29). */
export function TH({ className, children, filter, filterActive, onFilterClear, col, sticky, style, ...p }: React.ThHTMLAttributes<HTMLTableCellElement> & { filter?: React.ReactNode; filterActive?: boolean; onFilterClear?: () => void; col?: string; sticky?: StickyCell }) {
  if (!useColumnShown(col)) return null;
  const interactive = !!filter;
  const right = /\btext-right\b/.test(className ?? "");
  const label = <span className="min-w-0 truncate">{children}</span>;
  return (
    <th data-col={col} {...stickyProps(sticky, cn("whitespace-nowrap border-b border-border px-3 py-2 text-xs first:pl-4 last:pr-4 font-medium uppercase tracking-wide text-fg-subtle", interactive && "p-0 first:pl-0 last:pr-0", className), style)} {...p}>
      {interactive ? (
        <div className="flex items-stretch">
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
        </div>
      ) : children}
    </th>
  );
}
