import type * as React from "react";

export type Row = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
export type Column = { key: string; label: string; /** Starter mode: only shown when the workspace has this add-on */ feature?: string; sort?: string; /** filter params (from `filters`) shown in this column's header popup */ filter?: string[]; render: (r: Row, ctx: { update: (id: string, patch: Record<string, unknown>) => void; canEdit: boolean }) => React.ReactNode; defaultVisible?: boolean; className?: string; align?: "right"; /** Fixed width in px, so columns never shift when filters change the rows (default 150). */ width?: number };
export type FilterDef =
  | { kind: "multi"; param: string; label: string; options?: { value: string; label: string }[]; from?: "members" | "tags" | "statuses" | "sources" | "stages" | "builder_industries" | "builder_sizes" | "builder_locations" }
  | { kind: "range"; param: string; label: string; unit?: string; money?: boolean }
  | { kind: "date"; param: string; label: string }
  | { kind: "select"; param: string; label: string; options: { value: string; label: string }[] }
  | { kind: "place"; param: "place"; label: string }; // country → sector boxes + project (see lib/places)
export type DefaultView = { id: string; name: string; params: Record<string, string> };
export type BulkAction = "assign" | "tags" | "delete" | "status" | "priority" | "consent";
export type EntityConfig = {
  key: "leads" | "contacts" | "companies" | "deals";
  title: string; singular: string; entityType: "lead" | "contact" | "company" | "deal"; endpoint: string; perm: string; createKind: "lead" | "contact" | "company" | "deal";
  columns: Column[]; filters: FilterDef[]; defaultViews: DefaultView[]; defaultSort: string; bulk: BulkAction[]; href: (r: Row) => string;
  empty: { title: string; description: string }; importAs: "leads" | "contacts" | "companies" | "deals"; searchPlaceholder: string; mobile: (r: Row) => { title: React.ReactNode; subtitle?: React.ReactNode; meta?: React.ReactNode };
};
