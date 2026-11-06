"""Shows which English text has no translation yet, per language.

  python3 scripts/i18n/check.py           counts for the Help guide and tutorials, and for the web app's screens
  python3 scripts/i18n/check.py --list    also prints each missing text

Missing text is shown in English, so nothing breaks; this just tells you what to translate next.
Hinglish (hi-Latn) leaves words people already say in English (Leads, Settings, Reports...) out of its file on purpose, so it
always shows more "missing" than Hindi or Punjabi.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from extract_py import guide  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "apps/web/src/lib/i18n/locales"
SERVER = ROOT / "backend/app/i18n/locales"
EDGE = re.compile(r"^[\s.,:;!?…·•()\[\]\"'“”‘’-]+|[\s.,:;!?…·•()\[\]\"'“”‘’-]+$")


def langs(d: Path) -> list[str]:
    return sorted(p.stem for p in d.glob("*.json"))


def missing(texts: list[str], cat: dict[str, str], loose: bool) -> list[str]:
    keys = set(cat) | ({EDGE.sub("", k) for k in cat} if loose else set())
    return [t for t in texts if t not in keys and not (loose and EDGE.sub("", t) in keys)]


def report(title: str, texts: list[str], d: Path, loose: bool, show: bool) -> None:
    print(f"{title}: {len(texts)} texts")
    for lang in langs(d):
        miss = missing(texts, json.loads((d / f"{lang}.json").read_text("utf-8")), loose)
        print(f"  {lang:8} {len(texts) - len(miss):5} translated, {len(miss)} missing")
        if show:
            for t in miss:
                print("      -", t)


def main() -> None:
    show = "--list" in sys.argv
    report("Help guide and tutorials (backend/app/i18n/locales)", list(dict.fromkeys(guide())), SERVER, False, show)
    with tempfile.NamedTemporaryFile(suffix=".json") as f:
        subprocess.run(["node", str(ROOT / "scripts/i18n/extract.mjs"), "--json", f.name], check=True, stdout=subprocess.DEVNULL)
        web = [t["text"] if isinstance(t, dict) else t for t in json.loads(Path(f.name).read_text("utf-8"))]
    # blanks like {0} are matched by the web app at run time, so a key with blanks counts for every text it fits
    report("Screens (apps/web/src/lib/i18n/locales)", web, WEB, True, show)


if __name__ == "__main__":
    main()
