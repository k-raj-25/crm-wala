import * as React from "react";

/**
 * Meta's blue infinity mark. The CRM puts it in front of an error that came word for word from Meta (WhatsApp's
 * Cloud API), so people can tell it apart from the CRM's own wording. `title` is the hover/screen-reader text.
 */
export function MetaIcon({ className, title = "From Meta" }: { className?: string; title?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} role="img" aria-label={title}>
      <title>{title}</title>
      <path fill="none" stroke="#0866FF" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round"
        d="M12 12c2-3 3.700-5 6-5a5 5 0 0 1 0 10c-2.300 0-4-2-6-5s-3.700-5-6-5a5 5 0 0 0 0 10c2.300 0 4-2 6-5z" />
    </svg>
  );
}
