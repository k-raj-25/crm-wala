import * as React from "react";
import { cn } from "../lib/cn";

// RealtyXpo brand files, served from each app's public/brand folder (apps/web and apps/admin).
// The square mark goes where only a small square fits (collapsed sidebar, phone header, icons); the long logo everywhere else.
export const LOGO_MARK_SRC = "/brand/realtyxpo-mark.svg";
export const LOGO_LONG_SRC = "/brand/realtyxpo-logo.svg";
const LONG_RATIO = 709 / 228;

export function LogoMark({ className, size = 28 }: { className?: string; size?: number }) {
  // eslint-disable-next-line @next/next/no-img-element
  return <img src={LOGO_MARK_SRC} width={size} height={size} alt="" aria-hidden className={cn("shrink-0 rounded-[7px]", className)} draggable={false} />;
}

/** The long RealtyXpo logo; `collapsed` shows the square mark instead. `height` is in pixels (default 36). */
export function Logo({ className, collapsed, name = "RealtyXpo", height = 36 }: { className?: string; collapsed?: boolean; name?: string; height?: number }) {
  return (
    <span className={cn("inline-flex items-center", className)}>
      {collapsed
        ? <LogoMark />
        // eslint-disable-next-line @next/next/no-img-element
        : <img src={LOGO_LONG_SRC} height={height} width={Math.round(height * LONG_RATIO)} alt={name} className="shrink-0" draggable={false} />}
    </span>
  );
}
