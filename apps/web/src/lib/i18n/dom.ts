/** Shows the page in the chosen language by translating the text the browser is showing, as React puts it there.

    The app's screens are written in English. Rather than every screen asking for its words, this watches the page and swaps each
    piece of English (text, placeholders, tooltips, labels for screen readers) for its translation from the language file, the
    moment it appears and before the browser paints. It only ever changes the words inside a text node, never adds or removes
    nodes, so React keeps working as usual: when React later changes a text, the new English is translated again.

    It leaves alone anything marked translate="no" (names, notes, messages people typed), code, and form fields. */
import { translateWith, type Catalog } from "./runtime";

const ATTRS = ["placeholder", "title", "aria-label", "alt", "aria-description", "data-label"];
const SKIP_TAGS = new Set(["SCRIPT", "STYLE", "NOSCRIPT", "TEMPLATE", "CODE", "PRE", "TEXTAREA", "KBD", "SAMP"]);
const BOX = "TEXTAREA"; // what's typed in it stays as typed, but its placeholder and label are translated

type Rec = { src: string; out: string };
const texts = new WeakMap<Text, Rec>(); // the English behind every text we changed
const attrs = new WeakMap<Element, Record<string, Rec>>();

let catalog: Catalog | null = null;
let observer: MutationObserver | null = null;

/* Text the server sent must stay English until React has hydrated it, or React sees different words than it rendered and
   throws the page away. React tags every element it has hydrated (or made) with a "__reactFiber$…" key, after checking its
   text, so text inside such an element is safe. Text still waiting (a slow part of the page) is counted, and the page is
   looked at again shortly after. */
let fiberKey: string | null = null;
let waiting = 0;
function owned(node: Node): boolean {
  const n = node.nodeType === 3 ? node.parentElement : node;
  if (!n) return false;
  if (!fiberKey) {
    for (const k in n) if (k.startsWith("__reactFiber$")) { fiberKey = k; break; }
    if (!fiberKey) return false;
  }
  return (n as unknown as Record<string, unknown>)[fiberKey] !== undefined;
}

function skipped(el: Element | null): boolean {
  for (let e = el; e; e = e.parentElement) {
    if (SKIP_TAGS.has(e.tagName)) return true;
    if (e.getAttribute("translate") === "no" || (e as HTMLElement).isContentEditable) return true;
  }
  return false;
}

/** The English a text node is showing (it may be showing our translation of it). */
function source(n: Text): string {
  const r = texts.get(n); const v = n.nodeValue ?? "";
  return r && v === r.out ? r.src : v;
}

function set(n: Text, src: string, out: string) {
  if (n.nodeValue !== out && !owned(n)) { waiting++; return; }
  texts.set(n, { src, out });
  if (n.nodeValue !== out) n.nodeValue = out;
}

/** An element whose children are all text, e.g. `Add a flat to {name}` that React splits into two text nodes: translate the
    whole sentence at once so the words can move around the name the way the language needs, falling back to each piece. */
function element(el: Element, checked = false) {
  if (!checked && skipped(el)) return;
  const kids = el.childNodes;
  if (kids.length > 1 && Array.from(kids).every((k) => k.nodeType === 3)) {
    const parts = (Array.from(kids) as Text[]).map(source); const whole = parts.join("");
    const out = translateWith(catalog, whole);
    if (out !== whole) { (Array.from(kids) as Text[]).forEach((k, i) => set(k, parts[i], i === 0 ? out : "")); return; }
  }
  kids.forEach((k) => { if (k.nodeType === 3) text(k as Text, false); });
}

function text(n: Text, check = true) {
  if (check && skipped(n.parentElement)) return;
  const src = source(n);
  set(n, src, translateWith(catalog, src));
}

function attr(el: Element, name: string) {
  const v = el.getAttribute(name);
  if (v == null) return;
  const recs = attrs.get(el) ?? {}; const r = recs[name];
  const src = r && v === r.out ? r.src : v;
  const out = translateWith(catalog, src);
  if (v !== out && !owned(el)) { waiting++; return; }
  recs[name] = { src, out }; attrs.set(el, recs);
  if (v !== out) el.setAttribute(name, out);
}

function walk(root: Node) {
  if (root.nodeType === 3) { if (root.parentElement) element(root.parentElement); return; }
  if (root.nodeType !== 1) return;
  const start = root as Element;
  if (start.tagName === BOX) { if (!skipped(start.parentElement)) for (const a of ATTRS) if (start.hasAttribute(a)) attr(start, a); return; }
  if (skipped(start)) return;
  const w = document.createTreeWalker(start, NodeFilter.SHOW_ELEMENT, {
    acceptNode: (e) => ((SKIP_TAGS.has((e as Element).tagName) && (e as Element).tagName !== BOX) || (e as Element).getAttribute("translate") === "no" ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT),
  });
  for (let e: Node | null = start; e; e = w.nextNode()) {
    const el = e as Element;
    if (el.firstChild && el.tagName !== BOX) element(el, true);
    for (const a of ATTRS) if (el.hasAttribute(a)) attr(el, a);
  }
}

function onMutations(list: MutationRecord[]) {
  const parents = new Set<Element>();
  for (const m of list) {
    if (m.type === "characterData") { const p = (m.target as Text).parentElement; if (p) parents.add(p); }
    else if (m.type === "attributes") {
      const el = m.target as Element;
      if (m.attributeName && !skipped(el.tagName === BOX ? el.parentElement : el)) attr(el, m.attributeName);
    }
    else m.addedNodes.forEach((n) => { if (n.nodeType === 3) { if (n.parentElement) parents.add(n.parentElement); } else walk(n); });
  }
  parents.forEach((p) => element(p));
  observer?.takeRecords(); // our own changes
}

let retry: ReturnType<typeof setTimeout> | undefined;

/** Start (or switch) translating the whole page. `null` puts the English back and stops. Calls `settled` once nothing is left
    waiting for React (or after a few seconds at most). */
export function translatePage(c: Catalog | null, settled?: () => void) {
  clearTimeout(retry);
  if (!c && !catalog) { settled?.(); return; } // English already
  observer?.disconnect(); observer = null;
  catalog = c;
  const started = Date.now();
  const pass = () => {
    waiting = 0;
    walk(document.documentElement); // with c = null every text goes back to its English
    observer?.takeRecords();
    if (waiting && catalog === c && Date.now() - started < 8000) retry = setTimeout(pass, 60);
    else settled?.();
  };
  pass();
  if (!c) return;
  observer = new MutationObserver(onMutations);
  observer.observe(document.documentElement, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATTRS });
}
