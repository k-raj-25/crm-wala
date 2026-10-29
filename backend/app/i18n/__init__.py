"""Translations for the words the server shows on screen itself: the Help guide and the training tutorials.

Same format as the web app's files (apps/web/src/lib/i18n/locales): one JSON file per language mapping the English text to its
translation. Anything missing stays in English, so a new article shows in English until it is translated.
Run `python scripts/i18n/check.py` from the repo root to list what is missing.
"""
from __future__ import annotations

import functools
import json
from pathlib import Path

DIR = Path(__file__).parent / "locales"


@functools.cache
def catalog(lang: str) -> dict[str, str]:
    f = DIR / f"{lang}.json"
    if lang == "en" or not f.is_file():
        return {}
    return {k: v for k, v in json.loads(f.read_text("utf-8")).items() if v and not k.startswith("@")}


def tr(text: str, lang: str) -> str:
    if not text or lang == "en":
        return text
    return catalog(lang).get(text, text)
