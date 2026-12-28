"use client";
import { useQueryClient } from "@tanstack/react-query";
import { Check, Lock, RotateCcw, Sun } from "lucide-react";
import * as React from "react";
import { ACCENTS, APPEARANCE_DEFAULTS, Badge, Button, Segmented, Skeleton, Switch, cn, useToast, type Appearance } from "@crm/ui";
import { api } from "@/lib/api";
import { beginAppearanceWrite, keys, setAppearanceView, useAppearance, useMe } from "@/lib/queries";
import { LanguageCards, usePickLanguage } from "@/components/i18n/language-picker";
import type { Lang } from "@/lib/i18n";
import type { AppearanceView, LanguageView, Me } from "@/lib/types";
import { Divided, FieldRow, SettingsSection } from "./ui";

type Key = keyof Appearance;
type Change = { [K in Key]?: Appearance[K] | null };

/** One tap for people who work outdoors: big, bold, high-contrast text on solid light panels with roomy buttons. */
const FIELD: Partial<Appearance> = { look: "simple", mode: "light", text: "large", contrast: "high", bold: true, density: "roomy", motion: "reduced" };

const LABELS: { [K in Key]: (v: Appearance[K]) => string } = {
  look: (v) => ({ glass: "Liquid glass", simple: "Simple", ai: "AI Designed" })[v], mode: (v) => ({ system: "Match device", light: "Light", dark: "Dark" })[v],
  accent: (v) => ACCENTS.find((a) => a.value === v)?.label ?? v, text: (v) => ({ normal: "Normal", large: "Large", xl: "Extra large" })[v],
  density: (v) => ({ compact: "Compact", normal: "Normal", roomy: "Roomy" })[v], contrast: (v) => (v === "high" ? "On" : "Off"),
  bold: (v) => (v ? "On" : "Off"), motion: (v) => (v === "reduced" ? "On" : "Off"),
};
const NAMES: Record<Key, string> = { look: "Style", mode: "Light or dark", accent: "Colour", text: "Text size", density: "Spacing", contrast: "Sunlight mode", bold: "Bold text", motion: "Less motion" };

/** The look as it would be after `ch`, so the screen changes at once while the save is on its way. */
function predict(v: AppearanceView, ch: Change, target: "company" | "mine"): AppearanceView {
  const strip = (o: Record<string, unknown>) => Object.fromEntries(Object.entries(o).filter(([, x]) => x !== null && x !== undefined));
  const company = target === "company" ? { ...v.company, ...strip(ch) } : v.company;
  // what the owner sets for everyone also replaces their own earlier pick, so they see it change
  const mine = strip({ ...v.mine, ...(target === "mine" ? ch : Object.fromEntries(Object.keys(ch).map((k) => [k, null]))) }) as Partial<Appearance>;
  const own = v.can_edit || company.allow_personal ? mine : (mine.mode ? { mode: mine.mode } : {});
  const base = Object.fromEntries((Object.keys(APPEARANCE_DEFAULTS) as Key[]).map((k) => [k, company[k]])) as Appearance;
  return { ...v, company, mine, effective: { ...base, ...own } };
}

function useSave() {
  const qc = useQueryClient(); const toast = useToast(); const view = useAppearance();
  return React.useCallback(async (target: "company" | "mine" | "reset", ch: Change & { allow_personal?: boolean } = {}) => {
    if (!view) return;
    const before = view; const w = beginAppearanceWrite();
    if (target !== "reset") setAppearanceView(qc, predict(view, ch, target));
    try {
      const url = target === "company" ? "/api/v1/appearance" : "/api/v1/appearance/me";
      const v = target === "reset" ? (await api.delete(url)) as unknown as AppearanceView : await api.put<AppearanceView>(url, ch);
      if (w.latest()) setAppearanceView(qc, v);
    } catch (e) { if (w.latest()) setAppearanceView(qc, before); toast.error("Couldn't save", (e as Error).message); }
    finally { w.done(); }
  }, [view, qc, toast]);
}

function Choice({ on, onClick, children, className, label }: { on: boolean; onClick: () => void; children: React.ReactNode; className?: string; label?: string }) {
  return (
    <button type="button" role="radio" aria-checked={on} aria-label={label} onClick={onClick}
      className={cn("relative rounded-2xl border p-2 text-left transition-colors", on ? "border-primary bg-primary-soft ring-1 ring-primary" : "border-border hover:border-border-strong hover:bg-surface-hover", className)}>
      {children}
      {on && <span className="absolute right-2 top-2 grid size-5 place-items-center rounded-full bg-toggle text-white"><Check className="size-3" strokeWidth={3} /></span>}
    </button>
  );
}

/** A tiny picture of each style, drawn the same way in light and dark. */
function StylePreview({ look }: { look: Appearance["look"] }) {
  if (look === "ai") return (
    <div aria-hidden className="relative flex h-20 overflow-hidden rounded-xl border border-border bg-[#fafaf9] bg-[linear-gradient(rgba(0,0,0,0.06)_1px,transparent_1px),linear-gradient(90deg,rgba(0,0,0,0.06)_1px,transparent_1px)] bg-[length:10px_10px] dark:bg-[#08080a] dark:bg-[linear-gradient(rgba(255,255,255,0.06)_1px,transparent_1px),linear-gradient(90deg,rgba(255,255,255,0.06)_1px,transparent_1px)]">
      <div className="flex w-6 flex-col items-center gap-1.5 border-r border-black/10 bg-white py-2 dark:border-white/10 dark:bg-[#0e0e11]">{[0, 1, 2, 3].map((i) => <span key={i} className={cn("size-2.5 rounded-[2px]", i === 1 ? "bg-[#65a30d] dark:bg-[#d4ff3f]" : "bg-black/15 dark:bg-white/15")} />)}</div>
      <div className="flex-1">
        <div className="flex h-4 items-center gap-1 border-b border-black/10 bg-white px-1.5 dark:border-white/10 dark:bg-[#0e0e11]"><span className="h-1 w-6 rounded-full bg-black/20 dark:bg-white/20" /><span className="ml-auto h-2 w-5 rounded-[2px] bg-black dark:bg-[#d4ff3f]" /></div>
        <div className="grid grid-cols-2 gap-1.5 p-2">{[0, 1].map((i) => <div key={i} className="h-8 rounded-[3px] border border-black/15 bg-white p-1 font-mono text-[9px] leading-none text-black dark:border-white/15 dark:bg-[#0e0e11] dark:text-white">{i ? "71" : "₹34Cr"}</div>)}</div>
      </div>
    </div>
  );
  const glass = look === "glass";
  return (
    <div aria-hidden className={cn("relative h-20 overflow-hidden rounded-xl border border-border", glass ? "bg-[radial-gradient(60%_70%_at_20%_10%,rgba(96,135,255,0.55),transparent_70%),radial-gradient(50%_60%_at_90%_90%,rgba(170,120,255,0.45),transparent_70%)]" : "bg-bg")}>
      <div className={cn("absolute inset-x-3 top-3 h-4 rounded-full border", glass ? "border-white/40 bg-white/30 backdrop-blur-sm dark:border-white/15 dark:bg-white/10" : "border-border bg-surface")} />
      <div className={cn("absolute bottom-3 left-3 right-10 h-8 rounded-lg border", glass ? "border-white/40 bg-white/30 backdrop-blur-sm dark:border-white/15 dark:bg-white/10" : "border-border bg-surface shadow-xs")} />
    </div>
  );
}

const LOOK_NOTE: Record<Appearance["look"], string> = {
  glass: "Frosted panels over a soft glow", simple: "Solid panels, no blur", ai: "Command center: icon rail, command bar, grid, mono numbers",
};

function ModeChoice({ value, onChange }: { value: Appearance["mode"]; onChange: (m: Appearance["mode"]) => void }) {
  return <Segmented value={value} onChange={onChange} options={(["system", "light", "dark"] as const).map((m) => ({ value: m, label: LABELS.mode(m) }))} />;
}

/** "Changed by you · use company's (…)" under a setting the person picked for themselves. */
function useMineNote(view: AppearanceView) {
  const save = useSave();
  return (k: Key) => k in view.mine
    ? <button type="button" onClick={() => save("mine", { [k]: null })} className="mt-1.5 block text-xs font-medium text-primary hover:underline">Changed by you · use company's ({(LABELS[k] as (v: unknown) => string)(view.company[k])})</button>
    : null;
}

function LookForm({ value, onChange, note, modeHint }: { value: Appearance; onChange: (ch: Change) => void; note?: (k: Key) => React.ReactNode; modeHint?: string }) {
  const row = (k: Key, hint: string, control: React.ReactNode) => <FieldRow label={NAMES[k]} hint={hint}>{control}{note?.(k)}</FieldRow>;
  return (
    <Divided>
      {row("look", "Simple has no see-through glass or blur: clearer to read and lighter on older phones. AI Designed changes the whole layout: an icon rail, a command bar and a grid.",
        <div role="radiogroup" aria-label="Style" className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          {(["glass", "simple", "ai"] as const).map((l) => (
            <Choice key={l} on={value.look === l} onClick={() => onChange({ look: l })}>
              <StylePreview look={l} />
              <p className="mt-2 px-1 text-sm font-semibold">{LABELS.look(l)}</p>
              <p className="px-1 pb-1 text-xs text-fg-muted">{LOOK_NOTE[l]}</p>
            </Choice>
          ))}
        </div>)}
      {row("text", "Makes the words bigger on every page, on phones and computers.",
        <div role="radiogroup" aria-label="Text size" className="grid grid-cols-3 gap-2">
          {(["normal", "large", "xl"] as const).map((t, i) => (
            <Choice key={t} on={value.text === t} onClick={() => onChange({ text: t })} className="px-3 py-2.5">
              <span className="block font-semibold leading-none" style={{ fontSize: [16, 19, 22][i] }}>Aa</span>
              <span className="mt-1.5 block text-xs font-medium text-fg-muted">{LABELS.text(t)}</span>
            </Choice>
          ))}
        </div>)}
      {row("contrast", "Darker text and solid cards, so screens stay readable outdoors.", <Switch checked={value.contrast === "high"} onCheckedChange={(c) => onChange({ contrast: c ? "high" : "normal" })} aria-label="Sunlight mode" />)}
      {row("bold", "Makes all text a little heavier.", <Switch checked={value.bold} onCheckedChange={(c) => onChange({ bold: c })} aria-label="Bold text" />)}
      {row("mode", modeHint ?? "Light is the easiest to read in bright sun.", <ModeChoice value={value.mode} onChange={(m) => onChange({ mode: m })} />)}
      {row("density", "Roomy makes buttons and rows bigger and easier to tap. Compact fits more on a screen.",
        <Segmented value={value.density} onChange={(d) => onChange({ density: d })} options={(["compact", "normal", "roomy"] as const).map((d) => ({ value: d, label: LABELS.density(d) }))} />)}
      {row("accent", value.look === "ai" ? "AI Designed keeps its own colours (lime and ink), so this applies only with Liquid glass or Simple." : "Buttons, highlights and the background glow.",
        <div role="radiogroup" aria-label="Colour" className="flex flex-wrap gap-2">
          {ACCENTS.map((a) => (
            <button key={a.value} type="button" role="radio" aria-checked={value.accent === a.value} onClick={() => onChange({ accent: a.value })}
              className={cn("flex h-9 items-center gap-2 rounded-full border pl-1.5 pr-3.5 text-[0.8125rem] font-medium transition-colors", value.accent === a.value ? "border-fg/30 bg-surface-hover text-fg" : "border-border text-fg-muted hover:bg-surface-hover hover:text-fg")}>
              <span className="grid size-6 place-items-center rounded-full text-white shadow-[inset_0_0_0_1px_rgba(255,255,255,0.25)]" style={{ background: a.swatch }}>{value.accent === a.value && <Check className="size-3.5" strokeWidth={3} />}</span>
              {a.label}
            </button>
          ))}
        </div>)}
      {row("motion", "Holds the project tower still: its sky, clouds, cars and sweeping light stop. Nothing else is affected.", <Switch checked={value.motion === "reduced"} onCheckedChange={(c) => onChange({ motion: c ? "reduced" : "full" })} aria-label="Less motion" />)}
    </Divided>
  );
}

function Presets({ value, onChange }: { value: Appearance; onChange: (ch: Change) => void }) {
  const isField = (Object.keys(FIELD) as Key[]).every((k) => value[k] === FIELD[k]);
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Button size="sm" variant={isField ? "soft" : "secondary"} onClick={() => onChange(FIELD)}><Sun /> Outdoor &amp; site visits</Button>
      <Button size="sm" variant="ghost" onClick={() => onChange({ ...APPEARANCE_DEFAULTS, accent: value.accent })}><RotateCcw /> Back to standard</Button>
    </div>
  );
}

function CompanyAppearance({ view }: { view: AppearanceView }) {
  const save = useSave(); const ws = useMe().data?.workspace;
  const c = view.company;
  const own = Object.keys(view.mine) as Key[];
  return (
    <div className="space-y-6">
      <SettingsSection title="Appearance for everyone" description={`You choose how CRM Wala looks for the whole team at ${ws?.name ?? "your company"}. Changes reach every phone and computer straight away.`}>
        <div className="mb-2"><Presets value={c} onChange={(ch) => save("company", ch)} /></div>
        <LookForm value={c} onChange={(ch) => save("company", ch)} modeHint="Where everyone starts. Each person can still switch between light and dark for themselves, even when the switch below is off." />
      </SettingsSection>
      <SettingsSection title="Team's own changes">
        <FieldRow label="Let employees change their own view" hint="When on, each person can change these settings just for themselves in Settings → Appearance. When off, everyone sees exactly what you set above, except light or dark, which each person always picks for themselves.">
          <Switch checked={c.allow_personal} onCheckedChange={(on) => save("company", { allow_personal: on })} aria-label="Let employees change their own view" />
        </FieldRow>
        {own.length > 0 && (
          <div className="mt-2 flex flex-wrap items-center gap-3 rounded-xl border border-border bg-bg-subtle p-3 text-sm">
            <span className="min-w-0 flex-1 text-fg-muted">On your own account you've also picked {own.map((k) => `${NAMES[k].toLowerCase()}: ${(LABELS[k] as (v: unknown) => string)(view.mine[k])}`).join(", ")}. Your team doesn't see this.</span>
            <Button size="sm" variant="secondary" onClick={() => save("reset")}>Use the company look</Button>
          </div>
        )}
      </SettingsSection>
    </div>
  );
}

function MyAppearance({ view }: { view: AppearanceView }) {
  const save = useSave(); const mine = view.mine; const note = useMineNote(view);
  return (
    <SettingsSection title="Appearance" description="Your owner lets you change how CRM Wala looks for you. Anything you don't change follows the company look."
      actions={Object.keys(mine).length > 0 ? <Button variant="secondary" onClick={() => save("reset")}><RotateCcw /> Use company look</Button> : undefined}>
      <div className="mb-2"><Presets value={view.effective} onChange={(ch) => save("mine", ch)} /></div>
      <LookForm value={view.effective} onChange={(ch) => save("mine", ch)} note={note} />
    </SettingsSection>
  );
}

function LockedAppearance({ view }: { view: AppearanceView }) {
  const e = view.effective; const save = useSave(); const note = useMineNote(view);
  return (
    <div className="space-y-6">
      <SettingsSection title="Light or dark" description="This is always your own choice. It changes only your screens.">
        <FieldRow label={NAMES.mode} hint="Light is the easiest to read in bright sun.">
          <ModeChoice value={e.mode} onChange={(m) => save("mine", { mode: m })} />{note("mode")}
        </FieldRow>
      </SettingsSection>
      <SettingsSection title="Everything else" description="Your owner sets the rest of how CRM Wala looks for everyone.">
        <p className="mb-3 flex items-center gap-2 text-sm text-fg-muted"><Lock className="size-4 shrink-0" /> Ask your owner if something is hard to read. They can make text bigger or turn on sunlight mode for the team.</p>
        <dl className="divide-y divide-border">
          {(Object.keys(NAMES) as Key[]).filter((k) => k !== "mode").map((k) => <div key={k} className="flex items-center justify-between gap-4 py-2.5"><dt className="text-sm font-medium">{NAMES[k]}</dt><dd><Badge tone="neutral">{(LABELS[k] as (v: unknown) => string)(e[k])}</Badge></dd></div>)}
        </dl>
      </SettingsSection>
    </div>
  );
}

/** The language is always each person's own pick, whatever the owner has set for the look. */
function LanguageSettings() {
  const lv = useMe().data?.language; const pick = usePickLanguage(); const qc = useQueryClient(); const toast = useToast();
  if (!lv) return null;
  const setCompany = async (l: Lang) => {
    try {
      if (!lv.mine) await pick(lv.effective); // keep the owner's own screens as they are
      const v = await api.put<LanguageView>("/api/v1/language", { language: l });
      qc.setQueryData<Me>(keys.me, (old) => (old ? { ...old, language: v } : old));
    } catch (e) { toast.error("Couldn't save", (e as Error).message); }
  };
  return (
    <SettingsSection title="Language" description="The words on every screen, for you only. Messages to clients (WhatsApp, email) are sent as you write them.">
      <Divided>
        <FieldRow label="Your language" hint="Changes this account on every phone and computer.">
          <LanguageCards value={lv.effective} onChange={(l) => void pick(l)} label="Your language" />
        </FieldRow>
        {lv.can_set_company && (
          <FieldRow label="Starting language for your team" hint="What people see until they pick their own. Everyone can always change it for themselves.">
            <LanguageCards value={lv.company} onChange={(l) => void setCompany(l)} label="Starting language for your team" />
          </FieldRow>
        )}
      </Divided>
    </SettingsSection>
  );
}

export function AppearanceSettings() {
  const view = useAppearance();
  if (!view) return <Skeleton className="h-96" />;
  return (
    <div className="space-y-6">
      <LanguageSettings />
      {view.can_edit ? <CompanyAppearance view={view} /> : view.can_personalise ? <MyAppearance view={view} /> : <LockedAppearance view={view} />}
    </div>
  );
}
