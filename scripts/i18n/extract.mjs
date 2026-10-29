// Lists the user-facing English strings in the web app, so the language files can be checked for gaps.
// Usage: node scripts/i18n/extract.mjs [--json out.json]
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
const ts = require("typescript");

const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname), "../..");
const DIRS = ["apps/web/src", "packages/ui/src"];
const SKIP_FILES = [/\/i18n\//, /charts\//];
const TEXT_ATTRS = new Set(["placeholder", "title", "aria-label", "alt", "label", "description", "hint", "emptyText", "empty", "confirmLabel", "cancelLabel", "subtitle", "heading", "message", "text", "tooltip", "caption", "helper", "help", "body", "cta", "action", "actionLabel", "submitLabel", "summary", "blurb", "note"]);
const NON_TEXT_ATTRS = new Set(["className", "href", "src", "id", "key", "type", "name", "variant", "size", "as", "role", "rel", "target", "method", "mode", "tone", "icon", "color", "side", "align", "inputMode", "autoComplete", "pattern", "accept", "htmlFor", "form", "lang", "dir", "style", "value", "defaultValue", "data-tour", "viewBox", "d", "fill", "stroke", "queryKey", "path", "to", "entity", "field", "kind", "sizes", "loading", "fetchPriority", "crossOrigin", "transform", "points", "gradientTransform", "x", "y", "width", "height", "strokeWidth", "stopColor", "offset"]);
const NON_TEXT_CALLEES = /^(cn|clsx|cva|twMerge|api\.\w+|fetch|useQuery|useMutation|router\.\w+|localStorage\.\w+|sessionStorage\.\w+|document\.\w+|window\.\w+|new URL|URLSearchParams|console\.\w+|require|import|setAttribute|getAttribute|addEventListener|removeEventListener|querySelector|querySelectorAll|matchMedia|format|formatDate|split|join|replace|startsWith|endsWith|includes|indexOf|get|set|has|delete|append|toLocaleString|toLocaleDateString|toLocaleTimeString|Intl\.\w+|encodeURIComponent|params\.set|searchParams\.\w+|qs|track|emit|on|off|dispatchEvent|CustomEvent|Event|postMessage|navigator\.\w+|invalidateQueries|setQueryData|getQueryData|refetchQueries|removeQueries|cancelQueries|prefetchQuery|useSearchParams|usePathname|z\.\w+|keyOf|perm|can|hasPerm|useHotkey|hotkey|kbd)$/;

const looksLikeText = (s) => {
  const t = s.trim();
  if (t.length < 2 || !/[A-Za-z]/.test(t)) return false;
  if (/^(https?:|mailto:|tel:|\/|#|\.|@|data:)/.test(t)) return false;
  if (/^[a-z0-9_.:\-\/\[\]#]+$/.test(t)) return false; // identifiers, keys, css tokens
  if (/^[A-Z0-9_]+$/.test(t)) return false; // CONSTANTS
  if (/\b(bg|text|border|px|py|mx|my|p|m|w|h|flex|grid|rounded|gap|items|justify|shadow|ring|size|min|max|inset|top|left|right|bottom|z|opacity|font|leading|tracking|overflow|absolute|relative|hidden|block|inline|sm|md|lg|xl|hover|focus|dark|group|transition|duration|ease|animate|translate|scale|rotate|pointer|cursor|select|truncate|whitespace|break|shrink|grow|basis|order|col|row|space|divide|outline|fill|stroke|object|aspect)[-:]/.test(t) && !/[.!?]$/.test(t)) return false;
  if (/^[\w-]+(\s+[\w-]+:[\w-]+)+$/.test(t)) return false;
  if (/^\w+\/\w+/.test(t) && !t.includes(" ")) return false; // mime
  if (/[{}<>;=]/.test(t) && !/\{\d\}/.test(t)) return false;
  return true;
};

const out = new Map(); // text -> [locations]
const add = (text, where) => {
  const t = text.replace(/\s+/g, " ").trim();
  if (!looksLikeText(t)) return;
  if (!out.has(t)) out.set(t, []);
  out.get(t).push(where);
};

function calleeName(call) {
  const e = call.expression;
  return e.getText().replace(/\s+/g, "");
}

function walk(file, src) {
  const sf = ts.createSourceFile(file, src, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
  const rel = path.relative(ROOT, file);
  const visit = (node, ctx) => {
    const line = () => `${rel}:${sf.getLineAndCharacterOfPosition(node.getStart()).line + 1}`;
    if (ts.isImportDeclaration(node) || ts.isExportDeclaration(node)) return;
    if (ts.isJsxText(node)) { add(node.text, line()); return; }
    if (ts.isJsxAttribute(node)) {
      const name = node.name.getText();
      if (NON_TEXT_ATTRS.has(name) || name.startsWith("on") && /^on[A-Z]/.test(name) || name.startsWith("data-")) return;
      ts.forEachChild(node, (c) => visit(c, { ...ctx, attr: name }));
      return;
    }
    if (ts.isCallExpression(node)) {
      const n = calleeName(node);
      if (NON_TEXT_CALLEES.test(n)) return;
    }
    if (ts.isElementAccessExpression(node)) { visit(node.expression, ctx); return; }
    if (ts.isPropertyAssignment(node)) {
      const k = node.name.getText().replace(/["']/g, "");
      if (NON_TEXT_ATTRS.has(k) || /class|Class|key$|Key$|^(id|href|url|path|icon|tone|dot|chip|ring|bar|bg|fg|color|cls|style|perm|entity|field|value|kind|type|status|slug|code|role|mode|variant|tab|route|api|endpoint|queryKey|sort|order|format|tz|currency|unit)$/.test(k)) {
        if (ts.isStringLiteral(node.initializer) || ts.isNoSubstitutionTemplateLiteral(node.initializer)) return;
      }
    }
    if (ts.isBinaryExpression(node) && [ts.SyntaxKind.EqualsEqualsEqualsToken, ts.SyntaxKind.ExclamationEqualsEqualsToken, ts.SyntaxKind.EqualsEqualsToken, ts.SyntaxKind.ExclamationEqualsToken].includes(node.operatorToken.kind)) return;
    if (ts.isCaseClause(node)) { node.statements.forEach((s) => visit(s, ctx)); return; }
    if (ts.isTypeNode(node) || ts.isTypeAliasDeclaration(node) || ts.isInterfaceDeclaration(node)) return;
    if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) {
      if (ctx.attr && NON_TEXT_ATTRS.has(ctx.attr)) return;
      const p = node.parent;
      if (ts.isPropertyAssignment(p) && p.name === node) return;
      if (ts.isPropertyAccessExpression(p) || ts.isElementAccessExpression(p) && p.argumentExpression === node) return;
      // plain strings only count when they read like a sentence or a label
      const t = node.text.trim();
      if (ctx.attr && TEXT_ATTRS.has(ctx.attr) || /\s/.test(t) || /^[A-Z][a-z]/.test(t)) add(node.text, line());
      return;
    }
    if (ts.isTemplateExpression(node)) {
      let s = node.head.text; let i = 0;
      node.templateSpans.forEach((sp) => { s += `{${i++}}` + sp.literal.text; visit(sp.expression, ctx); });
      if (/\s/.test(s.replace(/\{\d\}/g, "")) && /[A-Za-z]{2}/.test(s.replace(/\{\d\}/g, ""))) add(s, line());
      return;
    }
    ts.forEachChild(node, (c) => visit(c, ctx));
  };
  visit(sf, {});
}

const files = [];
const scan = (d) => { for (const e of fs.readdirSync(d, { withFileTypes: true })) { const p = path.join(d, e.name); if (e.isDirectory()) scan(p); else if (/\.(tsx|ts)$/.test(e.name) && !e.name.endsWith(".d.ts")) files.push(p); } };
DIRS.forEach((d) => scan(path.join(ROOT, d)));
for (const f of files) if (!SKIP_FILES.some((r) => r.test(f))) walk(f, fs.readFileSync(f, "utf8"));

const arr = [...out.entries()].map(([text, where]) => ({ text, where }));
const jsonAt = process.argv.indexOf("--json");
if (jsonAt > 0) fs.writeFileSync(process.argv[jsonAt + 1], JSON.stringify(arr, null, 1));
console.log(`${arr.length} strings from ${files.length} files`);
