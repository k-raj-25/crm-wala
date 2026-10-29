/** Turns English UI text into the chosen language using that language's file (English text → translation).

    Two kinds of entries:
    - plain text, e.g. "Add lead" → "लीड जोड़ें";
    - text with blanks, e.g. "{0} of {1} free" → "{1} में से {0} खाली". A blank matches any text, and whatever fills it is
      translated too when it is a known word (so "{0} is now {1}" with "Held" also turns "Held" into Hindi).
    Lookups are remembered, so a long list of the same words costs almost nothing after the first one. */
import type { Lang } from "./languages";

type Pattern = { re: RegExp; out: string; anchor: string; weight: number };
export type Catalog = { lang: Lang; exact: Map<string, string>; patterns: Pattern[]; memo: Map<string, string> };

const SLOT = /\{(\d+)\}/g;
const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
export const norm = (s: string) => s.replace(/\s+/g, " ").trim();

export function compile(lang: Lang, dict: Record<string, string>): Catalog {
  const exact = new Map<string, string>(); const patterns: Pattern[] = [];
  for (const [k, v] of Object.entries(dict)) {
    if (!v || k.startsWith("@")) continue; // "@..." keys are notes for translators
    const key = norm(k);
    if (!SLOT.test(key)) { exact.set(key, v); continue; }
    SLOT.lastIndex = 0;
    const parts = key.split(SLOT); // literal, slot, literal, slot, ...
    let src = "^"; let anchor = ""; let weight = 0; const seen = new Set<string>();
    parts.forEach((p, i) => {
      if (i % 2) { src += seen.has(p) ? `\\k<s${p}>` : `(?<s${p}>.+?)`; seen.add(p); }
      else { src += escape(p); weight += p.trim().length; if (p.trim().length > anchor.length) anchor = p.trim(); }
    });
    if (!anchor) continue; // a key that is only blanks would match everything
    patterns.push({ re: new RegExp(src + "$", "s"), out: v, anchor, weight });
  }
  // the most specific wins: "Call {0} now" before "Call {0}"
  patterns.sort((a, b) => b.weight - a.weight || b.anchor.length - a.anchor.length);
  return { lang, exact, patterns, memo: new Map() };
}

/* Dates stay in the Indian day-month-year order with English digits; only the day and month names change, e.g.
   "Thursday, 29 October" → "गुरुवार, 29 अक्टूबर". */
const DATE_WORDS = "Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|Mon|Tue|Wed|Thu|Fri|Sat|Sun|January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept|Sep|Oct|Nov|Dec";
const DATE = new RegExp(`^(?:[\\d\\s,.:'/()–—→-]|am|pm|AM|PM|${DATE_WORDS})+$`);
const DATE_WORD = new RegExp(`\\b(${DATE_WORDS})\\b`, "g");

const LEAD = /^([+•·→←↗✓✔#*–—-]\s*|\(\s*)/; // bits around a label that don't need translating
const TRAIL = /(\s*[:：…→←↗*.!?,;)]+|\s*\.\.\.)$/;

function lookup(c: Catalog, s: string, deep: boolean): string | null {
  const hit = c.exact.get(s);
  if (hit !== undefined) return hit;
  if (/^[\d\s.,:/%₹+\-–—()]*$/.test(s)) return null; // numbers, dates, money
  // a label used mid-sentence, like the "lead" in "Open lead": look it up as "Lead", and keep it small in Hinglish
  if (/^[a-z]/.test(s)) {
    const up = c.exact.get(s[0]!.toUpperCase() + s.slice(1));
    if (up !== undefined) return /^[A-Z][a-z]/.test(up) ? up[0]!.toLowerCase() + up.slice(1) : up;
  }
  const lead = s.match(LEAD)?.[0] ?? ""; const trail = s.slice(lead.length).match(TRAIL)?.[0] ?? "";
  if (lead || trail) {
    const core = s.slice(lead.length, s.length - trail.length);
    const h = core && c.exact.get(core);
    if (h) return lead + h + trail;
  }
  if (/\d/.test(s) && DATE.test(s)) {
    const out = s.replace(DATE_WORD, (w) => c.exact.get(w) ?? w);
    return out === s ? null : out;
  }
  if (!deep) return null;
  for (const p of c.patterns) {
    if (!s.includes(p.anchor)) continue;
    const m = p.re.exec(s);
    if (!m) continue;
    return p.out.replace(SLOT, (_, n) => { const v = m.groups?.[`s${n}`] ?? ""; return lookup(c, norm(v), false) ?? v; });
  }
  // "Friday, 16 October · Late · 9:40 am": each part between the dots on its own
  if (s.includes(" · ")) {
    const parts = s.split(" · "); const out = parts.map((p) => lookup(c, p, true) ?? p);
    return out.some((p, i) => p !== parts[i]) ? out.join(" · ") : null;
  }
  return null;
}

/** The translation of one piece of UI text, keeping its surrounding spaces; the text itself when there is none. */
export function translateWith(c: Catalog | null, text: string): string {
  if (!c || !text) return text;
  const key = norm(text);
  if (key.length < 1 || !/\p{L}/u.test(key)) return text;
  let out = c.memo.get(key);
  if (out === undefined) {
    out = lookup(c, key, true) ?? key;
    if (c.memo.size > 20000) c.memo.clear();
    c.memo.set(key, out);
  }
  if (out === key) return text;
  const lead = text.match(/^\s*/)![0]; const trail = text.match(/\s*$/)![0];
  return lead + out + trail;
}

let active: Catalog | null = null;
export const setActiveCatalog = (c: Catalog | null) => { active = c; };
export const activeCatalog = () => active;

/** For text the page can't show by itself, like a browser confirm box: `t("Delete {name}?", { name })`. */
export function t(text: string, vars?: Record<string, string | number>): string {
  let out = translateWith(active, text);
  if (vars) for (const [k, v] of Object.entries(vars)) out = out.split(`{${k}}`).join(String(v));
  return out;
}
