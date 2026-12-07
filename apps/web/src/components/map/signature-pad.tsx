"use client";
import { Eraser } from "lucide-react";
import * as React from "react";
import { Button, cn } from "@crm/ui";

/** A finger or mouse signature box. Gives back a PNG data URL (or null when cleared). Drawn on white like paper, in light and dark. */
export function SignaturePad({ onChange, className, label = "Sign here" }: { onChange: (png: string | null) => void; className?: string; label?: string }) {
  const canvas = React.useRef<HTMLCanvasElement>(null);
  const drawing = React.useRef(false);
  const last = React.useRef<{ x: number; y: number } | null>(null);
  const [empty, setEmpty] = React.useState(true);

  // keep the canvas sharp on retina screens, and the same size as its box
  React.useEffect(() => {
    const c = canvas.current; if (!c) return;
    const fit = () => {
      const r = c.getBoundingClientRect(); const dpr = Math.min(2, window.devicePixelRatio || 1);
      if (c.width === Math.round(r.width * dpr) && c.height === Math.round(r.height * dpr)) return;
      c.width = Math.round(r.width * dpr); c.height = Math.round(r.height * dpr);
      const ctx = c.getContext("2d")!; ctx.scale(dpr, dpr); ctx.lineCap = "round"; ctx.lineJoin = "round"; ctx.strokeStyle = "#1f2430"; ctx.lineWidth = 2.4;
      setEmpty(true); onChange(null);
    };
    fit();
    const ro = new ResizeObserver(fit); ro.observe(c);
    return () => ro.disconnect();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const at = (e: React.PointerEvent) => { const r = canvas.current!.getBoundingClientRect(); return { x: e.clientX - r.left, y: e.clientY - r.top }; };
  const down = (e: React.PointerEvent) => {
    e.preventDefault(); canvas.current!.setPointerCapture(e.pointerId);
    drawing.current = true; last.current = at(e);
    const ctx = canvas.current!.getContext("2d")!; ctx.beginPath(); ctx.arc(last.current.x, last.current.y, 1.1, 0, Math.PI * 2); ctx.fillStyle = "#1f2430"; ctx.fill();
  };
  const move = (e: React.PointerEvent) => {
    if (!drawing.current || !last.current) return;
    const p = at(e); const ctx = canvas.current!.getContext("2d")!;
    // a little thinner when the finger moves fast, like ink
    const speed = Math.hypot(p.x - last.current.x, p.y - last.current.y);
    ctx.lineWidth = Math.max(1.6, 3 - speed / 18);
    ctx.beginPath(); ctx.moveTo(last.current.x, last.current.y); ctx.lineTo(p.x, p.y); ctx.stroke();
    last.current = p;
    if (empty) setEmpty(false);
  };
  const up = () => {
    if (!drawing.current) return;
    drawing.current = false; last.current = null; setEmpty(false);
    onChange(canvas.current!.toDataURL("image/png"));
  };
  const clear = () => {
    const c = canvas.current!; c.getContext("2d")!.clearRect(0, 0, c.width, c.height); setEmpty(true); onChange(null);
  };

  return (
    <div className={cn("relative overflow-hidden rounded-xl border-2 border-dashed border-border-strong bg-white", className)}>
      <canvas ref={canvas} className="block h-full w-full touch-none" aria-label={label} role="img"
        onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up} onPointerLeave={up} />
      {empty && <span className="pointer-events-none absolute inset-0 grid place-items-center text-sm text-[#8a90a0]">{label}</span>}
      <span aria-hidden className="pointer-events-none absolute inset-x-6 bottom-8 border-b border-[#cfd3dc]" />
      {!empty && <Button type="button" size="xs" variant="secondary" onClick={clear} className="absolute right-2 top-2 !bg-white !text-[#1f2430]"><Eraser /> Clear</Button>}
    </div>
  );
}
