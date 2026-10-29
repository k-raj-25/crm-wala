"use client";
import * as React from "react";
import { COOKIE, DEFAULT_LANG, LOADERS, isLang, langInfo, type Lang } from "./languages";
import { compile, setActiveCatalog, t, type Catalog } from "./runtime";
import { translatePage } from "./dom";

type Ctx = { lang: Lang; ready: boolean; setLanguage: (l: Lang) => Promise<void>; t: typeof t };
const I18n = React.createContext<Ctx>({ lang: DEFAULT_LANG, ready: true, setLanguage: async () => {}, t });

const cache = new Map<Lang, Promise<Catalog | null>>();
/** Fetch and prepare a language file once; English needs none. */
export function loadCatalog(lang: Lang): Promise<Catalog | null> {
  if (lang === "en") return Promise.resolve(null);
  let p = cache.get(lang);
  if (!p) {
    p = LOADERS[lang]().then((m) => compile(lang, m.default)).catch(() => { cache.delete(lang); return null; });
    cache.set(lang, p);
  }
  return p;
}

export function readLangCookie(): Lang | null {
  if (typeof document === "undefined") return null;
  const m = document.cookie.match(new RegExp(`(?:^|; )${COOKIE}=([^;]+)`));
  const v = m ? decodeURIComponent(m[1]) : null;
  return isLang(v) ? v : null;
}
function writeLangCookie(l: Lang) {
  document.cookie = `${COOKIE}=${encodeURIComponent(l)}; path=/; max-age=${60 * 60 * 24 * 400}; samesite=lax`;
}

/* A language picked before signing in (on the website or the sign-in page) is remembered as that person's own choice once they
   sign in. The language cookie alone can't say that, because it also just remembers what the app last showed, which may be
   the owner's starting language. So a pick made while signed out leaves this note too, and signing in uses it up. */
const PICKED = `${COOKIE}_picked`;
export function markSignedOutPick() {
  document.cookie = `${PICKED}=1; path=/; max-age=${60 * 60 * 24 * 30}; samesite=lax`;
}
/** The language picked while signed out, if there is one; reading it forgets the note. */
export function takeSignedOutPick(): Lang | null {
  if (typeof document === "undefined" || !new RegExp(`(?:^|; )${PICKED}=1`).test(document.cookie)) return null;
  document.cookie = `${PICKED}=; path=/; max-age=0; samesite=lax`;
  return readLangCookie();
}

/** Holds the language for this device (a cookie, so it works before sign-in too) and keeps the page translated into it.
    Inside the app, the language saved on the person's account wins (see LanguageSync in the app shell). */
export function LanguageProvider({ children }: { children: React.ReactNode }) {
  const [lang, setLang] = React.useState<Lang>(DEFAULT_LANG);
  const [ready, setReady] = React.useState(false);
  const want = React.useRef<Lang>(DEFAULT_LANG);

  const apply = React.useCallback(async (l: Lang) => {
    want.current = l;
    const c = await loadCatalog(l);
    if (want.current !== l) return; // a newer pick came in while this one loaded
    const root = document.documentElement;
    root.lang = langInfo(l).html; root.setAttribute("data-lang", l);
    setActiveCatalog(c);
    const show = () => root.removeAttribute("data-i18n");
    translatePage(c, show);
    setTimeout(show, 1500); // never keep the page hidden for long, even if part of it is slow to start
    setLang(l); setReady(true);
  }, []);

  React.useEffect(() => { void apply(readLangCookie() ?? DEFAULT_LANG); }, [apply]);

  const setLanguage = React.useCallback(async (l: Lang) => { writeLangCookie(l); await apply(l); }, [apply]);
  const value = React.useMemo(() => ({ lang, ready, setLanguage, t }), [lang, ready, setLanguage]);
  return <I18n.Provider value={value}>{children}</I18n.Provider>;
}

/** The current language, and a way to change it on this device. Components that call `t()` should use this so they
    re-render when the language changes. */
export const useLanguage = () => React.useContext(I18n);
