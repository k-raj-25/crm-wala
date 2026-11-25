"use client";
import * as React from "react";
import { FilterX } from "lucide-react";
import { useToast } from "@crm/ui";

/**
 * Confirms filter changes with a toast: "Filter applied successfully" or "Filter removed successfully".
 * Pass what is filtered right now as `key=value` tokens (leave out sorting and paging). It waits a moment so
 * typing or a quick run of clicks gives one toast, and compares with the last settled state, so a change that
 * is undone straight away says nothing. Changing `scope` (for example switching tower) re-bases without a toast.
 */
export function useFilterToast(tokens: string[], scope = "") {
  const toast = useToast();
  const sig = tokens.slice().sort().join("\u0001");
  const base = React.useRef<{ scope: string; sig: string }>({ scope, sig });
  const toastRef = React.useRef(toast); toastRef.current = toast;
  React.useEffect(() => {
    if (base.current.scope !== scope) { base.current = { scope, sig }; return; }
    if (base.current.sig === sig) return;
    const h = setTimeout(() => {
      const before = new Set(base.current.sig ? base.current.sig.split("\u0001") : []);
      const now = new Set(sig ? sig.split("\u0001") : []);
      base.current = { scope, sig };
      const added = [...now].some((t) => !before.has(t));
      const removed = [...before].some((t) => !now.has(t));
      if (added) toastRef.current.success("Filter applied successfully");
      else if (removed) toastRef.current.toast({ tone: "info", icon: React.createElement(FilterX, { className: "size-5 text-fg-muted", "aria-hidden": true }), title: "Filter removed successfully" });
    }, 400);
    return () => clearTimeout(h);
  }, [sig, scope]);
}
