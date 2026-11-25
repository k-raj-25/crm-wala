"""Reading the messy owner and flat columns of a broker's spreadsheet: names, several phone numbers or emails in one cell,
labels like "Floor03,Unit No 301". Pure functions, no database. Used by the flats import (services/inventory_import.py)."""
from __future__ import annotations

import re

PLACEHOLDERS = {"-", "--", "—", ".", "na", "n/a", "nil", "none", "null", "not available", "no"}
_COMPANY = re.compile(r"^(m/s|messrs|mr\.? and mrs|mr\.? & mrs)\b|\b(huf|pvt|ltd|llp|llc|inc|trust|associates|enterprises|company|co\.?|bank|properties|realty|developers|builders)\b", re.I)
_EMAIL = re.compile(r"[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+")
_EXCEL_SCI = re.compile(r"^\d(\.\d+)?e\+?\d+$", re.I)


def blank(v) -> bool:
    return v is None or str(v).strip().lower() in PLACEHOLDERS or not str(v).strip()


def split_name(raw: str) -> tuple[str, str | None]:
    """'anju Wadhawan' -> ('anju', 'Wadhawan'). A firm or a family name that starts with M/s stays whole in the first name."""
    name = re.sub(r"\s+", " ", raw or "").strip()
    if not name:
        return "", None
    if _COMPANY.search(name) or " " not in name:
        return name[:100], None
    first, last = name.split(" ", 1)
    return first[:100], last[:100]


def _one_number(digits: str) -> str | None:
    """A cleaned run of digits -> '+91 98765 43210' for an Indian mobile, '+<digits>' for a foreign number, None if it can't be a number."""
    if digits.startswith("00") and len(digits) > 11:
        digits = digits[2:]
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) == 10:
        return f"+91 {digits[:5]} {digits[5:]}" if digits[0] in "6789" else digits
    if 11 <= len(digits) <= 15:
        return f"+{digits}"
    return None


def phones(raw: str | None) -> tuple[list[str], list[str]]:
    """Every phone number in one cell -> (numbers, pieces that aren't numbers).

    '9810171981', '7506077248 ,9716014666 (anish)', '9810117684, Kunal 9810079116', '99999 99999' (one number written in two halves),
    '12127314073, 9811026765', '001 310 5919677 USA'. A placeholder ('-') gives nothing. Excel's '9.72E+11' is reported as lost."""
    if blank(raw):
        return [], []
    text = str(raw).strip()
    if _EXCEL_SCI.match(text):
        return [], [text]
    text = re.sub(r"\((?![+\d\s-]*\))[^)]*\)", " ", text)  # (anish), (Madhumita Tenant): a label, not a number. "(+1)" stays
    found: list[str] = []
    bad: list[str] = []
    for chunk in re.split(r"[,;/&|\n]|\.{2,}|\band\b", text, flags=re.I):
        digits = ""
        pieces: list[str] = []
        for tok in chunk.split():
            d = re.sub(r"\D", "", tok)
            if not d:
                continue
            digits += d
            pieces.append(tok)
            if len(digits) >= 10:  # '99999 99999' is one number, '9810171981 9810171981' is two
                n = _one_number(digits)
                (found if n else bad).append(n or " ".join(pieces))
                digits, pieces = "", []
        if digits:
            bad.append(" ".join(pieces))
    seen: set[str] = set()
    out = []
    for n in found:
        k = re.sub(r"\D", "", n)[-10:]
        if k not in seen:
            seen.add(k)
            out.append(n)
    return out, bad


def emails(raw: str | None) -> tuple[list[str], list[str]]:
    """Every email in one cell -> (addresses, pieces that aren't emails)."""
    if blank(raw):
        return [], []
    found = list(dict.fromkeys(m.lower() for m in _EMAIL.findall(str(raw))))
    leftover = _EMAIL.sub(" ", str(raw))
    bad = [p for p in re.split(r"[\s,;]+", leftover) if re.search(r"[A-Za-z0-9]", p)]
    return found, bad


def unit_label(raw: str) -> tuple[str, int | None]:
    """'Floor03,Unit No 301' -> ('301', 3). 'Floor0, Ground 001' -> ('Ground 001', 0). 'Ground 003' -> ('Ground 003', 0). '1204' -> ('1204', None)."""
    s = re.sub(r"\s+", " ", raw or "").strip()
    floor = None
    m = re.fullmatch(r"floor\s*(\d{1,3})\s*,\s*(.+)", s, re.I)
    if m:
        floor, s = int(m[1]), m[2].strip()
    s = re.sub(r"^unit\s*(?:no\.?|number|#)?\s*[:\-]?\s*(?=\S)", "", s, flags=re.I)
    if floor is None and re.match(r"ground\b", s, re.I):
        floor = 0
    return s, floor


def sqft(raw: str) -> float:
    """'1435 sqft', '3125 Sqft', '2,356' -> a number of square feet. Raises ValueError for other units or text."""
    s = str(raw).strip()
    if re.search(r"sq\.?\s*(?:m|mtr|meter|metre|yd|yard)|yard|gaj|\bsqm\b|acre|bigha", s, re.I):
        raise ValueError("Area must be in square feet")
    m = re.match(r"^\s*([\d,]+(?:\.\d+)?)\s*(?:sq\.?\s*ft\.?|sqft|sft|ft\.?)?\s*$", s, re.I)
    if not m:
        raise ValueError("Area must be a number of square feet, like 1435 or 1435 sqft")
    return float(m[1].replace(",", ""))
