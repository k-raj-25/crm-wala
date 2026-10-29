"use client";
import { useQueryClient } from "@tanstack/react-query";
import { Check, Languages } from "lucide-react";
import * as React from "react";
import { Button, DropdownContent, DropdownItem, DropdownMenu, DropdownSub, DropdownSubContent, DropdownSubTrigger, DropdownTrigger, cn, useToast } from "@crm/ui";
import { api } from "@/lib/api";
import { LANGUAGES, langInfo, markSignedOutPick, useLanguage, type Lang } from "@/lib/i18n";
import { keys } from "@/lib/queries";
import type { LanguageView, Me } from "@/lib/types";

/** Change the language on this device and, when signed in, on the person's account so every device follows. */
export function usePickLanguage() {
  const { setLanguage } = useLanguage(); const qc = useQueryClient(); const toast = useToast();
  return React.useCallback(async (l: Lang) => {
    await setLanguage(l);
    if (!qc.getQueryData<Me>(keys.me)) { markSignedOutPick(); return; } // not signed in yet: saved to the account at sign-in
    try {
      const v = await api.put<LanguageView>("/api/v1/language/me", { language: l });
      qc.setQueryData<Me>(keys.me, (old) => (old ? { ...old, language: v } : old));
    } catch (e) { toast.error("Couldn't save your language", (e as Error).message); }
  }, [setLanguage, qc, toast]);
}

/** A language's name in its own script, with the English name beside it. Never translated. */
export function LangName({ code, both = true }: { code: Lang; both?: boolean }) {
  const l = langInfo(code);
  return <span translate="no" lang={l.html}>{l.native}{both && l.native !== l.name && <span className="text-fg-subtle"> · {l.name}</span>}</span>;
}

/** The small globe button on the landing page, sign-in pages and the public society page. */
export function LanguageMenu({ className, compact }: { className?: string; compact?: boolean }) {
  const { lang } = useLanguage(); const pick = usePickLanguage();
  return (
    <DropdownMenu>
      <DropdownTrigger asChild>
        <Button variant="ghost" size={compact ? "icon" : "sm"} className={cn("gap-1.5", className)} aria-label="Language">
          <Languages />{!compact && <span translate="no" lang={langInfo(lang).html}>{langInfo(lang).native}</span>}
        </Button>
      </DropdownTrigger>
      <DropdownContent className="w-56">
        {LANGUAGES.map((l) => (
          <DropdownItem key={l.code} onSelect={() => void pick(l.code)} icon={lang === l.code ? <Check className="!text-primary" /> : <span className="size-4" />}>
            <LangName code={l.code} />
          </DropdownItem>
        ))}
      </DropdownContent>
    </DropdownMenu>
  );
}

/** "Language" inside the account menu in the app. */
export function LanguageSubmenu() {
  const { lang } = useLanguage(); const pick = usePickLanguage();
  return (
    <DropdownSub>
      <DropdownSubTrigger icon={<Languages />}>Language <span translate="no" lang={langInfo(lang).html} className="ml-1 text-fg-subtle">{langInfo(lang).native}</span></DropdownSubTrigger>
      <DropdownSubContent>
        {LANGUAGES.map((l) => (
          <DropdownItem key={l.code} onSelect={() => void pick(l.code)} icon={lang === l.code ? <Check className="!text-primary" /> : <span className="size-4" />}>
            <LangName code={l.code} />
          </DropdownItem>
        ))}
      </DropdownSubContent>
    </DropdownSub>
  );
}

/** Big tappable cards, for Settings. */
export function LanguageCards({ value, onChange, label = "Language" }: { value: Lang; onChange: (l: Lang) => void; label?: string }) {
  return (
    <div role="radiogroup" aria-label={label} className="grid grid-cols-2 gap-2 sm:grid-cols-4">
      {LANGUAGES.map((l) => {
        const on = value === l.code;
        return (
          <button key={l.code} type="button" role="radio" aria-checked={on} onClick={() => onChange(l.code)}
            className={cn("relative rounded-2xl border px-3 py-2.5 text-left transition-colors", on ? "border-primary bg-primary-soft ring-1 ring-primary" : "border-border hover:border-border-strong hover:bg-surface-hover")}>
            <span translate="no" lang={l.html} className="block text-base font-semibold">{l.native}</span>
            <span translate="no" className="mt-0.5 block text-xs text-fg-muted">{l.code === "hi-Latn" ? "Hindi in English letters" : l.name}</span>
            {on && <span className="absolute right-2 top-2 grid size-5 place-items-center rounded-full bg-toggle text-white"><Check className="size-3" strokeWidth={3} /></span>}
          </button>
        );
      })}
    </div>
  );
}
