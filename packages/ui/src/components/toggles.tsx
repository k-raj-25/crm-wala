"use client";
import { Check, Minus } from "lucide-react";
import { Checkbox as C, Switch as S } from "radix-ui";
import * as React from "react";
import { cn } from "../lib/cn";

export function Checkbox({ checked, onCheckedChange, className, ...p }: { checked: boolean | "indeterminate"; onCheckedChange?: (c: boolean) => void; className?: string; "aria-label"?: string; disabled?: boolean; id?: string }) {
  return (
    <C.Root checked={checked} onCheckedChange={(v) => onCheckedChange?.(v === true)} className={cn("flex size-[1.125rem] shrink-0 items-center justify-center rounded-[0.15625rem] border border-border-strong bg-surface transition-all hover:border-toggle data-[state=checked]:border-toggle data-[state=checked]:bg-toggle data-[state=indeterminate]:border-toggle data-[state=indeterminate]:bg-toggle", className)} {...p}>
      <C.Indicator className="text-white">{checked === "indeterminate" ? <Minus className="size-[0.75rem]" strokeWidth={3} /> : <Check className="size-[0.75rem]" strokeWidth={3} />}</C.Indicator>
    </C.Root>
  );
}

// Sizes are rem, never the spacing scale: the knob travel must not change with the Spacing setting, and it grows with Text size.
export function Switch({ checked, onCheckedChange, ...p }: { checked: boolean; onCheckedChange: (c: boolean) => void; disabled?: boolean; "aria-label"?: string; id?: string }) {
  return (
    <S.Root checked={checked} onCheckedChange={onCheckedChange} className="relative inline-flex h-[1.25rem] w-[2.25rem] shrink-0 items-center rounded-full bg-border-strong transition-colors data-[state=checked]:bg-toggle disabled:opacity-50" {...p}>
      <S.Thumb className="pointer-events-none block size-[1rem] translate-x-[0.125rem] rounded-full bg-white shadow-sm transition-transform duration-150 data-[state=checked]:translate-x-[1.125rem]" />
    </S.Root>
  );
}

/** Round radio button. Real <input type="radio">, so groups, arrow keys and labels work; the look is ours so it matches Switch/Checkbox in every theme and text size. */
export function Radio({ className, ...p }: Omit<React.InputHTMLAttributes<HTMLInputElement>, "type" | "size">) {
  return (
    <input type="radio" className={cn("m-0 size-[1.125rem] shrink-0 cursor-pointer appearance-none rounded-full border border-border-strong bg-surface transition-colors hover:border-toggle checked:border-toggle checked:bg-toggle checked:[background-image:radial-gradient(circle,#fff_0_0.2rem,transparent_0.2rem)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring disabled:cursor-default disabled:opacity-50", className)} {...p} />
  );
}
