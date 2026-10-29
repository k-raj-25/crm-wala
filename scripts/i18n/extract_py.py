"""Lists the English text the server words itself, for the language files.

  ui    -> error messages, notifications and "Do this next" steps that the web app shows (go in apps/web/src/lib/i18n/locales)
  guide -> the Help guide and the training tutorials (go in backend/app/i18n/locales)

Usage: python3 scripts/i18n/extract_py.py ui|guide out.json
"""
from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "backend" / "app"
MSG_FIRST = {"bad_request", "forbidden", "conflict", "payment_required", "unauthorized"}
UI_FILES_ALL = {"next_action.py"}  # every sentence in these files is shown on screen


def text_of(node) -> str | None:
    """A string, or an f-string with its blanks as {0}, {1}..."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        out, i = "", 0
        for v in node.values:
            if isinstance(v, ast.Constant):
                out += str(v.value)
            else:
                out += "{%d}" % i
                i += 1
        return out
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        a, b = text_of(node.left), text_of(node.right)
        return a + b if a is not None and b is not None else None
    return None


def looks_like_text(s: str) -> bool:
    t = s.strip()
    core = t.replace("{0}", "").replace("{1}", "").replace("{2}", "")
    return len(core) > 2 and any(c.isalpha() for c in core) and (" " in core or core[:1].isupper()) and not core.startswith(("/", "http"))


def ui() -> list[str]:
    found: list[str] = []
    for f in APP.rglob("*.py"):
        rel = f.relative_to(APP).as_posix()
        if rel.startswith(("admin_api/", "i18n/", "seeds/")) or rel in ("services/help_guide.py", "services/training.py"):
            continue
        tree = ast.parse(f.read_text("utf-8"))
        for node in ast.walk(tree):
            if f.name in UI_FILES_ALL and isinstance(node, (ast.Constant, ast.JoinedStr)):
                s = text_of(node)
                if s and looks_like_text(s) and not isinstance(getattr(node, "parent", None), ast.Expr):
                    found.append(s)
            if not isinstance(node, ast.Call):
                continue
            name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
            args = list(node.args)
            picks = []
            if name == "ApiError" and len(args) >= 3:
                picks.append(args[2])
            elif name in MSG_FIRST and args:
                picks.append(args[0])
            elif name == "not_found" and args:
                s = text_of(args[0])
                if s:
                    found.append(f"{s} not found")
            elif name == "notify" and len(args) >= 4:
                picks += args[3:5]
            for kw in node.keywords:
                if (name == "ApiError" and kw.arg == "message") or (name == "notify" and kw.arg in ("title", "body")) or (name in MSG_FIRST and kw.arg == "message"):
                    picks.append(kw.value)
            for p in picks:
                s = text_of(p)
                if s and looks_like_text(s):
                    found.append(s)
    found += ["Please check the highlighted fields", "Too many requests. Please slow down.", "Authentication required", "You don't have permission to do that",
              "Resource not found"]
    return found


def guide() -> list[str]:
    found: list[str] = []
    for name in ("services/help_guide.py", "services/training.py"):
        tree = ast.parse((APP / name).read_text("utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "_a":
                # _a(id, area, title, summary, steps, url, keywords=, tips=)
                a = node.args
                found += [text_of(a[2]), text_of(a[3])] + [text_of(x) for x in a[4].elts]
                for kw in node.keywords:
                    if kw.arg == "keywords":
                        found.append(text_of(kw.value))
                    if kw.arg == "tips":
                        found += [text_of(x) for x in kw.value.elts]
            elif isinstance(node, ast.Call) and getattr(node.func, "id", "") == "_q":
                a = node.args
                found += [text_of(a[0])] + [text_of(x) for x in a[1].elts] + [text_of(a[3])]
            elif isinstance(node, ast.Dict):
                keys = [text_of(k) if k is not None else None for k in node.keys]
                for k, v in zip(keys, node.values):
                    if k in ("title", "blurb") and text_of(v):
                        found.append(text_of(v))
    # fixed phrases of the Help chat (services/ai/help.py) and who-can-do-it names
    found += ["I couldn't find that in the guide. Try other words, like *hold a flat* or *apply for leave*, browse the areas on this page, or email {support}.",
              "Tip: {tip}", "Your role can't do this one. Ask {who}.", "{reason}. Showing the closest guide article instead.",
              "the owner", "the owner or an admin", "a manager, admin or the owner", "The AI couldn't answer just now"]
    return [s for s in found if s]


if __name__ == "__main__":
    kind, out = sys.argv[1], sys.argv[2]
    items = list(dict.fromkeys(ui() if kind == "ui" else guide()))
    Path(out).write_text(json.dumps(items, ensure_ascii=False, indent=1), "utf-8")
    print(f"{len(items)} {kind} strings, {sum(map(len, items))} characters")
