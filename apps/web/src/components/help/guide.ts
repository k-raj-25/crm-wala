import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useLanguage } from "@/lib/i18n";

export type HelpArea = { key: string; title: string; icon: string; blurb: string };
export type HelpArticle = { id: string; area: string; title: string; summary: string; steps: string[]; tips: string[]; url: string; keywords: string; roles: string[] | null; perm: string | null };
export type HelpGuide = { areas: HelpArea[]; articles: HelpArticle[]; ai: boolean; support: string };
export type HelpAnswer = { answer: string; articles: string[]; ai: boolean; found: boolean; note: string | null };

/** The guide is written in the backend (app/services/help_guide.py), where the Help chat answers from it too. */
export const useHelpGuide = () => { const { lang } = useLanguage(); return useQuery({ queryKey: ["help-guide", lang], queryFn: () => api.get<HelpGuide>("/api/v1/help/guide", { lang }), staleTime: 10 * 60_000 }); };

export function audience(a: HelpArticle): string | null {
  const r = a.roles?.join(",");
  return r === "owner" ? "Owner only" : r === "owner,admin" ? "Owner and admins" : r ? "Managers and up" : null;
}
export function whoCan(a: HelpArticle): string {
  const r = a.roles?.join(",");
  return r === "owner" ? "the owner" : r === "owner,admin" ? "the owner or an admin" : "a manager, an admin or the owner";
}

// ---- Search: the same as search() in backend/app/services/help_guide.py, so the page and the chat find the same articles ----

const STOP = new Set(("a an the and or to of in on for with how do does i my me we our you your is are be can what where when which who why it this that " +
  "there then also please want need get from at by into as so if any some way use using " +
  // Hinglish, Hindi and Punjabi question words
  "kaise kya hai ka ki ke ko mein main mera meri se aur ya karein karna kare kar hota hoti kahan kab kyun " +
  "कैसे क्या है हैं का की के को में मैं मेरा मेरी से और या करें करना करे कर होता होती कहाँ कहां कब क्यों पर भी " +
  "ਕਿਵੇਂ ਕੀ ਹੈ ਹਨ ਦਾ ਦੀ ਦੇ ਨੂੰ ਵਿੱਚ ਮੈਂ ਮੇਰਾ ਮੇਰੀ ਤੋਂ ਅਤੇ ਜਾਂ ਕਰੋ ਕਰਨਾ ਕਰੇ ਕਰ ਕਿੱਥੇ ਕਦੋਂ ਕਿਉਂ ਵੀ").split(" "));
const WORD = /[a-z0-9]+|[\u0900-\u097f]+|[\u0a00-\u0a7f]+/g; // English letters, Devanagari (Hindi), Gurmukhi (Punjabi)
const SYNONYMS: Record<string, string> = { enquiry: "lead", enquiries: "lead", customer: "client", buyer: "lead", unit: "flat", apartment: "flat", society: "project",
  building: "project", number: "phone", mobile: "phone", hidden: "masked", hide: "masked", chhutti: "leave", holiday: "leave", theme: "appearance", font: "text",
  employee: "team", staff: "team", user: "team", agent: "rep", salesperson: "rep", punch: "check", booking: "deal", sale: "deal", assigned: "assign" };

function stem(w: string) {
  if (!/^[\x00-\x7f]*$/.test(w)) return w;
  for (const suf of ["ing", "ed", "es", "s"]) if (w.length > suf.length + 2 && w.endsWith(suf)) return w.slice(0, -suf.length);
  return w;
}
export function tokens(text: string): string[] {
  const out: string[] = [];
  for (const raw of (text || "").toLowerCase().match(WORD) ?? []) {
    if (STOP.has(raw) || raw.length < 2) continue;
    const w = stem(SYNONYMS[raw] ?? raw);
    out.push(SYNONYMS[w] ?? w);
  }
  return out;
}

type Index = { fields: Map<string, [Set<string>, Set<string>, Set<string>]>; df: Map<string, number>; n: number };
const cache = new WeakMap<HelpArticle[], Index>();
function index(articles: HelpArticle[]): Index {
  let ix = cache.get(articles);
  if (ix) return ix;
  ix = { fields: new Map(), df: new Map(), n: articles.length };
  for (const a of articles) {
    const f: [Set<string>, Set<string>, Set<string>] = [new Set(tokens(a.title)), new Set(tokens(a.keywords)), new Set(tokens([a.summary, ...a.steps, ...a.tips].join(" ")))];
    ix.fields.set(a.id, f);
    for (const w of new Set([...f[0], ...f[1], ...f[2]])) ix.df.set(w, (ix.df.get(w) ?? 0) + 1);
  }
  cache.set(articles, ix);
  return ix;
}

/** Title hits count most, then keywords, then the text; a word few articles use counts more than a common one. */
export function searchGuide(articles: HelpArticle[], query: string): { a: HelpArticle; score: number }[] {
  const words = [...new Set(tokens(query))];
  if (!words.length) return [];
  const ix = index(articles);
  return articles.map((a) => {
    const [title, kw, body] = ix.fields.get(a.id)!;
    let s = 0;
    for (const w of words) { const f = title.has(w) ? 3 : kw.has(w) ? 2 : body.has(w) ? 1 : 0; if (f) s += f * (1 + Math.log(ix.n / ix.df.get(w)!)); }
    return { a, score: s };
  }).filter((r) => r.score > 0).sort((x, y) => y.score - x.score).filter((r, _, all) => r.score >= all[0].score * 0.35); // drop the long tail of one-word matches
}
