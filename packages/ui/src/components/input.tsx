"use client";
import * as React from "react";
import { cn } from "../lib/cn";
import { Select } from "./menus";
import type { Option } from "./menus";
import { InfoTip } from "./tooltip";
import { amountInWords, cleanAmount, getCurrency, groupAmount } from "../lib/format";

const base =
  "w-full rounded-md border border-border bg-surface px-3 text-sm text-fg shadow-xs transition-[border-color,box-shadow] duration-150 placeholder:text-fg-subtle hover:border-border-strong focus:border-primary focus:outline-none focus:ring-4 focus:ring-[var(--ring)] disabled:cursor-not-allowed disabled:bg-bg-subtle disabled:opacity-70 aria-[invalid=true]:border-danger aria-[invalid=true]:focus:ring-[color-mix(in_srgb,var(--danger)_25%,transparent)]";

/** What a phone box accepts: digits, spaces and dashes, with one optional + at the start. `"Ph: +91 (98765) 43210"` -> `"+91 98765 43210"`. */
export const cleanPhone = (v: string): string => v.replace(/[^\d\s+-]/g, "").replace(/^\s+/, "").replace(/(?!^)\+/g, "");

/** Strips what a phone can't hold as it's typed or pasted, keeping the caret where the user was. */
function cleanTelInput(e: React.ChangeEvent<HTMLInputElement>) {
  const el = e.target;
  const clean = cleanPhone(el.value);
  if (clean === el.value) return;
  const caret = cleanPhone(el.value.slice(0, el.selectionStart ?? el.value.length)).length;
  el.value = clean;
  try { el.setSelectionRange(caret, caret); } catch { /* not focused */ }
}

export const Input = React.forwardRef<HTMLInputElement, React.InputHTMLAttributes<HTMLInputElement> & { icon?: React.ReactNode; invalid?: boolean }>(
  ({ className, icon, invalid, ...props }, ref) => {
    const tel = props.type === "tel";
    const onChange = tel ? (e: React.ChangeEvent<HTMLInputElement>) => { cleanTelInput(e); props.onChange?.(e); } : props.onChange;
    return (
      <div className="relative w-full">
        {icon && <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-fg-subtle [&_svg]:size-4">{icon}</span>}
        <input ref={ref} aria-invalid={invalid || undefined} className={cn(base, "h-9", icon && "pl-9", className)} inputMode={tel ? "tel" : undefined} {...props} onChange={onChange} />
      </div>
    );
  },
);
Input.displayName = "Input";

type PriceInputProps = Omit<React.InputHTMLAttributes<HTMLInputElement>, "value" | "onChange" | "type" | "defaultValue"> & {
  /** The exact amount as a plain string, e.g. "1234567.5" (what you save). */
  value: string | number | null | undefined;
  onValueChange: (raw: string) => void;
  icon?: React.ReactNode; invalid?: boolean;
  /** Which currency the amount is in; the workspace currency when left out. Sets the commas and the words. */
  currency?: string;
  /** Shows the amount in words under the box ("Twenty-Five Lakh Rupees Only"). On by default; filters turn it off. */
  words?: boolean;
};

/** Money box that shows commas while you type (12,34,567 for INR, 1,234,567 for other currencies) but hands back the exact plain number,
 *  with the live amount in words under it. Never rounds; 2 decimals max. */
export const PriceInput = React.forwardRef<HTMLInputElement, PriceInputProps>(({ value, onValueChange, onBlur, currency, words = true, ...props }, ref) => {
  const inner = React.useRef<HTMLInputElement | null>(null);
  const raw = value == null ? "" : cleanAmount(String(value));
  const caretDigits = React.useRef<number | null>(null);
  const setRefs = (el: HTMLInputElement | null) => { inner.current = el; if (typeof ref === "function") ref(el); else if (ref) (ref as React.MutableRefObject<HTMLInputElement | null>).current = el; };
  React.useLayoutEffect(() => {
    const el = inner.current, n = caretDigits.current;
    caretDigits.current = null;
    if (!el || n == null || document.activeElement !== el) return;
    let seen = 0, pos = 0;
    while (pos < el.value.length && seen < n) { if (/[\d.]/.test(el.value[pos])) seen++; pos++; }
    try { el.setSelectionRange(pos, pos); } catch { /* not focused */ }
  });
  const cur = currency || getCurrency();
  const autoId = React.useId();
  const wordsId = `${props.id ?? autoId}-words`;
  const text = words ? amountInWords(raw, cur) : "";
  const box = (
    <Input
      {...props} ref={setRefs} type="text" inputMode="decimal" autoComplete="off" value={groupAmount(raw, cur)}
      aria-describedby={text ? [props["aria-describedby"], wordsId].filter(Boolean).join(" ") : props["aria-describedby"]}
      onChange={(e) => {
        const el = e.target;
        caretDigits.current = cleanAmount(el.value.slice(0, el.selectionStart ?? el.value.length)).length;
        onValueChange(cleanAmount(el.value));
      }}
      onBlur={(e) => { if (raw.endsWith(".")) onValueChange(raw.slice(0, -1)); onBlur?.(e); }}
    />
  );
  if (!words) return box;
  return (
    <div className="w-full min-w-0">
      {box}
      {text && <p id={wordsId} aria-live="polite" className="mt-1 text-xs leading-snug text-fg-muted" data-amount-words>{text}</p>}
    </div>
  );
});
PriceInput.displayName = "PriceInput";

export const Textarea = React.forwardRef<HTMLTextAreaElement, React.TextareaHTMLAttributes<HTMLTextAreaElement> & { invalid?: boolean }>(({ className, invalid, ...props }, ref) => (
  <textarea ref={ref} aria-invalid={invalid || undefined} className={cn(base, "min-h-[84px] resize-y py-2 leading-relaxed", className)} {...props} />
));
Textarea.displayName = "Textarea";

const EMPTY = "__empty__"; // Radix Select forbids an empty-string item value

function flattenOptions(children: React.ReactNode): Option[] {
  const out: Option[] = [];
  const walk = (nodes: React.ReactNode) => React.Children.forEach(nodes, (c) => {
    if (!React.isValidElement(c)) return;
    const props = c.props as { value?: string | number; disabled?: boolean; children?: React.ReactNode };
    if (c.type === "option") {
      const label = props.children;
      out.push({ value: String(props.value ?? (typeof label === "string" ? label : React.Children.toArray(label).join(""))), label, disabled: props.disabled });
    } else walk(props.children); // fragments, groups, mapped arrays
  });
  walk(children);
  return out;
}

type NativeSelectProps = Omit<React.SelectHTMLAttributes<HTMLSelectElement>, "size" | "onChange" | "value" | "defaultValue"> & {
  invalid?: boolean; size?: "sm" | "md"; defaultOpen?: boolean; value?: string | number | null; defaultValue?: string | number; onChange?: (e: React.ChangeEvent<HTMLSelectElement>) => void;
};

/** Drop-in for a native <select> (same <option> children, same onChange(e.target.value)) that renders the app's own dropdown,
 *  so every select looks and behaves the same, in light and dark. Works controlled, uncontrolled and with react-hook-form's register(). */
export const NativeSelect = React.forwardRef<HTMLInputElement, NativeSelectProps>(function NativeSelect(
  { className, invalid, children, value, defaultValue, onChange, name, disabled, id, autoFocus, size, onKeyDown, defaultOpen, ...rest }, ref) {
  const options = flattenOptions(children);
  const [inner, setInner] = React.useState(String(defaultValue ?? ""));
  const current = value !== undefined ? String(value ?? "") : inner;
  const known = options.some((o) => o.value === current);
  const emit = (v: string) => {
    if (value === undefined) setInner(v);
    onChange?.({ target: { value: v, name: name ?? "" }, currentTarget: { value: v, name: name ?? "" } } as unknown as React.ChangeEvent<HTMLSelectElement>);
  };
  return (
    <>
      <Select id={id} className={className} invalid={invalid} disabled={disabled} autoFocus={autoFocus} defaultOpen={defaultOpen} size={size} ariaLabel={rest["aria-label"]}
        onKeyDown={onKeyDown as React.KeyboardEventHandler<HTMLButtonElement> | undefined}
        value={known ? (current === "" ? EMPTY : current) : undefined} onValueChange={(v) => emit(v === EMPTY ? "" : v)}
        options={options.map((o) => ({ ...o, value: o.value === "" ? EMPTY : o.value }))} />
      {(name || ref) && <input type="hidden" ref={ref} name={name} value={current} readOnly />}
    </>
  );
});
NativeSelect.displayName = "NativeSelect";

export function Label({ className, children, ...props }: React.LabelHTMLAttributes<HTMLLabelElement>) {
  return <label className={cn("mb-1.5 block text-[0.8125rem] font-medium text-fg", className)} {...props}>{children}</label>;
}

/** Label + control + hint/error, wired for a11y via aria-describedby. */
export function Field({ label, hint, info, error, required, children, className, htmlFor }: {
  label?: React.ReactNode; hint?: React.ReactNode; info?: React.ReactNode; error?: string; required?: boolean; children: React.ReactNode; className?: string; htmlFor?: string;
}) {
  const id = React.useId();
  const fid = htmlFor ?? id;
  const child = React.isValidElement(children)
    ? React.cloneElement(children as React.ReactElement<Record<string, unknown>>, { id: fid, invalid: !!error || undefined, "aria-describedby": error ? `${fid}-err` : hint ? `${fid}-hint` : undefined })
    : children;
  return (
    <div className={className}>
      {label && (info
        ? <div className="mb-1.5 flex items-center gap-1"><Label className="mb-0" htmlFor={fid}>{label}{required && <span className="ml-0.5 text-danger" aria-hidden>*</span>}</Label><InfoTip label={typeof label === "string" ? `Where to find: ${label}` : undefined}>{info}</InfoTip></div>
        : <Label htmlFor={fid}>{label}{required && <span className="ml-0.5 text-danger" aria-hidden>*</span>}</Label>)}
      {child}
      {error ? <p id={`${fid}-err`} role="alert" className="mt-1.5 text-xs text-danger">{error}</p> : hint ? <p id={`${fid}-hint`} className="mt-1.5 text-xs text-fg-subtle">{hint}</p> : null}
    </div>
  );
}
