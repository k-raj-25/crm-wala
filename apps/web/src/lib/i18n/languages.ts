/** The languages the CRM speaks. English is the source: every other language is one file in ./locales that maps the English
    text to its translation, and anything missing falls back to English. To add a language: add it here, add its loader below,
    and create locales/<code>.json (scripts/i18n/README.md has the steps). */
export const LANGUAGES = [
  { code: "en", name: "English", native: "English", html: "en-IN", sample: "Leads" },
  { code: "hi", name: "Hindi", native: "हिन्दी", html: "hi", sample: "लीड" },
  { code: "hi-Latn", name: "Hinglish", native: "Hinglish", html: "hi-Latn", sample: "Leads" },
  { code: "pa", name: "Punjabi", native: "ਪੰਜਾਬੀ", html: "pa", sample: "ਲੀਡ" },
] as const;
export type Lang = (typeof LANGUAGES)[number]["code"];
export const DEFAULT_LANG: Lang = "en";
export const COOKIE = "crm_lang";

export const isLang = (v: unknown): v is Lang => LANGUAGES.some((l) => l.code === v);
export const langInfo = (code: Lang) => LANGUAGES.find((l) => l.code === code) ?? LANGUAGES[0];

/** Each language file is its own small download, fetched only when someone picks that language. */
export const LOADERS: Record<Exclude<Lang, "en">, () => Promise<{ default: Record<string, string> }>> = {
  hi: () => import("./locales/hi.json"),
  "hi-Latn": () => import("./locales/hi-Latn.json"),
  pa: () => import("./locales/pa.json"),
};

/** Runs in <head> before the page paints: sets <html lang> from the saved choice, and hides the page for a moment while a
    non-English language file loads, so nobody sees English flash first. It always shows the page again after 3 seconds. */
export const langScript = `(function(){try{var r=document.documentElement,m=document.cookie.match(/(?:^|; )${COOKIE}=([^;]+)/),l=m?decodeURIComponent(m[1]):'en',H=${JSON.stringify(Object.fromEntries(LANGUAGES.map((l) => [l.code, l.html])))};if(!H[l])l='en';r.lang=H[l];r.setAttribute('data-lang',l);if(l!=='en'){r.setAttribute('data-i18n','loading');setTimeout(function(){r.removeAttribute('data-i18n')},3000)}}catch(e){}})()`;
