"use client";
import { Monitor, Moon, Sun } from "lucide-react";
import * as React from "react";
import { Button } from "./button";
import { DropdownContent, DropdownItem, DropdownMenu, DropdownTrigger } from "./menus";

type Pref = "light" | "dark" | "system";

/** The app's colour, picked per person in Settings. It recolours buttons, highlights and the background glow in both themes
    (tokens in styles.css under `[data-accent]`). The landing page keeps its own colours. */
export const ACCENTS = [
  { value: "blue", label: "Blue", swatch: "#2a4fd6" },
  { value: "violet", label: "Violet", swatch: "#6d3fd9" },
  { value: "teal", label: "Teal", swatch: "#0f766e" },
  { value: "rose", label: "Rose", swatch: "#c42a55" },
  { value: "amber", label: "Amber", swatch: "#b84f0a" },
] as const;
export type Accent = (typeof ACCENTS)[number]["value"];
const isAccent = (v: unknown): v is Accent => ACCENTS.some((a) => a.value === v);

type ThemeCtx = { pref: Pref; resolved: "light" | "dark"; setPref: (p: Pref) => void; accent: Accent; setAccent: (a: Accent) => void };
const Ctx = React.createContext<ThemeCtx>({ pref: "system", resolved: "light", setPref: () => {}, accent: "blue", setAccent: () => {} });
export const useTheme = () => React.useContext(Ctx);

/** How the app looks, set by the owner for everyone (Settings → Appearance). Light/dark and the colour go through the
    provider below; the rest are `data-*` attributes on <html>, styled in styles.css, and only apply inside the app. */
export type Appearance = {
  look: "glass" | "simple" | "default"; mode: Pref; accent: Accent; text: "normal" | "large" | "xl";
  density: "normal" | "compact" | "roomy"; contrast: "normal" | "high"; bold: boolean; motion: "full" | "reduced";
};
export const APPEARANCE_DEFAULTS: Appearance = { look: "glass", mode: "system", accent: "blue", text: "normal", density: "normal", contrast: "normal", bold: false, motion: "full" };
const ATTRS = ["look", "text", "density", "contrast", "bold", "motion"] as const;

/** Puts the look on <html> (null takes it off, e.g. on the landing page) and remembers it for the next page load. */
export function applyAppearance(a: Partial<Appearance> | null, remember = true) {
  const root = document.documentElement; const saved: Record<string, string> = {};
  ATTRS.forEach((k) => {
    const v = a?.[k];
    if (v === undefined || v === APPEARANCE_DEFAULTS[k]) root.removeAttribute(`data-${k}`);
    else { const s = v === true ? "" : String(v); root.setAttribute(`data-${k}`, s); saved[k] = s; }
  });
  if (a && remember) try { localStorage.setItem("appearance", JSON.stringify(saved)); } catch { /* private mode */ }
}

/** Runs before hydration to avoid a flash of the wrong theme, colour or look. */
export const themeScript = `(function(){try{var p=localStorage.getItem('theme')||'system';var d=p==='dark'||(p==='system'&&matchMedia('(prefers-color-scheme: dark)').matches);var r=document.documentElement;r.classList.toggle('dark',d);r.style.colorScheme=d?'dark':'light';var a=localStorage.getItem('accent');if(a&&a!=='blue')r.dataset.accent=a;if(location.pathname.indexOf('/app')===0){var s=JSON.parse(localStorage.getItem('appearance')||'{}');${JSON.stringify(ATTRS)}.forEach(function(k){if(typeof s[k]==='string')r.setAttribute('data-'+k,s[k])})}}catch(e){}})()`;

function applyAccent(a: Accent) {
  if (a === "blue") delete document.documentElement.dataset.accent; else document.documentElement.dataset.accent = a;
}

export function ThemeProvider({ children, initial }: { children: React.ReactNode; initial?: Pref }) {
  const [pref, setPrefState] = React.useState<Pref>("system");
  const [resolved, setResolved] = React.useState<"light" | "dark">("light");
  const [accent, setAccentState] = React.useState<Accent>("blue");
  const apply = React.useCallback((p: Pref) => {
    const dark = p === "dark" || (p === "system" && matchMedia("(prefers-color-scheme: dark)").matches);
    document.documentElement.classList.toggle("dark", dark);
    document.documentElement.style.colorScheme = dark ? "dark" : "light";
    setResolved(dark ? "dark" : "light");
  }, []);
  React.useEffect(() => {
    const stored = (localStorage.getItem("theme") as Pref | null) ?? initial ?? "system";
    setPrefState(stored); apply(stored);
    const a = localStorage.getItem("accent"); if (isAccent(a)) { setAccentState(a); applyAccent(a); }
    const mq = matchMedia("(prefers-color-scheme: dark)");
    const on = () => { if ((localStorage.getItem("theme") ?? "system") === "system") apply("system"); };
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, [apply, initial]);
  const setPref = React.useCallback((p: Pref) => { localStorage.setItem("theme", p); setPrefState(p); apply(p); }, [apply]);
  const setAccent = React.useCallback((a: Accent) => { if (!isAccent(a)) return; localStorage.setItem("accent", a); setAccentState(a); applyAccent(a); }, []);
  return <Ctx.Provider value={{ pref, resolved, setPref, accent, setAccent }}>{children}</Ctx.Provider>;
}

/** Pins `resolved` for a subtree (e.g. a page that is always dark) without touching the user's saved preference. */
export function ForceTheme({ resolved, children }: { resolved: "light" | "dark"; children: React.ReactNode }) {
  const parent = useTheme();
  return <Ctx.Provider value={{ ...parent, resolved }}>{children}</Ctx.Provider>;
}

export function ThemeToggle({ onChange }: { onChange?: (p: Pref) => void }) {
  const { pref, resolved, setPref } = useTheme();
  const set = (p: Pref) => { setPref(p); onChange?.(p); };
  return (
    <DropdownMenu>
      <DropdownTrigger asChild><Button variant="ghost" size="icon" aria-label="Change theme">{resolved === "dark" ? <Moon /> : <Sun />}</Button></DropdownTrigger>
      <DropdownContent>
        {([["light", "Light", <Sun key="s" />], ["dark", "Dark", <Moon key="m" />], ["system", "System", <Monitor key="y" />]] as const).map(([v, l, i]) => (
          <DropdownItem key={v} icon={i} onSelect={() => set(v)}><span className={pref === v ? "font-semibold text-primary" : ""}>{l}</span></DropdownItem>
        ))}
      </DropdownContent>
    </DropdownMenu>
  );
}
