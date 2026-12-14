"""Side-by-side flat comparison: one table definition shared by the app screen and the PDF sent to clients."""
from __future__ import annotations

import datetime as dt
import io
import uuid
from pathlib import Path
from xml.sax.saxutils import escape

from flask import current_app, g

from app.core import crypto
from app.core.errors import ApiError
from app.extensions import db
from app.models import Project, Tower, Unit

MAX_FLATS = 6
FLAT_SECTIONS = (("project", "Project overview"), ("flat", "Flat details"), ("price", "Price intelligence"))

STATUS_LABELS = {"vacant": "Vacant", "for_sale": "For sale", "for_rent": "For rent", "on_hold": "On hold", "booked": "Booked",
                 "sold": "Sold", "rented": "Rented", "self_occupied": "Self occupied"}
STAGES = {"ready": "Ready to move", "under_construction": "Under construction", "upcoming": "Upcoming"}
KINDS = {"apartment": "Flat", "villa": "Villa", "shop": "Shop", "office": "Office", "plot": "Plot"}


def _indian_digits(n: int) -> str:
    s = str(abs(n))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        s = ",".join(([head] if head else []) + parts) + "," + tail
    return ("-" if n < 0 else "") + s


SYMBOLS = {"INR": "₹", "USD": "$", "EUR": "€", "GBP": "£", "AUD": "A$", "CAD": "C$", "SGD": "S$", "AED": "AED "}


def workspace_currency() -> str:
    """The signed-in workspace's currency (INR outside a request or before a workspace is known)."""
    from flask import has_app_context

    ws = g.get("workspace") if has_app_context() else None
    cur = (getattr(ws, "currency", None) or "INR").upper()
    return cur if len(cur) == 3 else "INR"


def _intl(d, cur: str) -> str:
    """$1.25M / $850K / $1,234,567, exact like `inr`: short forms only when nothing is rounded away."""
    from decimal import Decimal

    sym = SYMBOLS.get(cur, cur + " ")
    n = float(d)
    trim = lambda x: f"{x:.2f}".rstrip("0").rstrip(".")  # noqa: E731
    for unit, label in ((1_000_000_000, "B"), (1_000_000, "M")):
        if abs(d) >= unit:
            short = Decimal(trim(n / unit))
            if short * unit == d:
                return f"{'-' if d < 0 else ''}{sym}{short.normalize():f}{label}"
            break
    whole, frac = divmod(abs(d), 1)
    text = f"{int(whole):,}"
    if frac:
        text += f"{frac.quantize(Decimal('0.01')):f}"[1:]
    return f"{'-' if d < 0 else ''}{sym}{text}"


def _plain(n: int, rupee: str | None = None) -> str:
    """A whole amount with no short form: ₹9,000 / $9,000 (a per sq ft rate)."""
    cur = workspace_currency()
    if cur != "INR":
        return f"{SYMBOLS.get(cur, cur + ' ')}{n:,}"
    return f"{rupee or '₹'}{_indian_digits(n)}"


def inr(v, rupee: str | None = None, currency: str | None = None) -> str:
    """₹1.25 Cr / ₹85 L / ₹45,000, the way brokers quote prices.

    Short forms are used only when they are exact; otherwise the full Indian-grouped
    figure is shown (₹1,23,45,678), so a price is never silently rounded.
    A workspace on another currency gets that currency instead ($1.25M / $1,234,567)."""
    from decimal import Decimal

    d = Decimal(str(v))
    cur = (currency or workspace_currency()).upper()
    if cur != "INR":
        return _intl(d, cur)
    rupee = rupee or "₹"
    n = float(d)
    trim = lambda x: f"{x:.2f}".rstrip("0").rstrip(".")  # noqa: E731
    for unit, label in ((10_000_000, "Cr"), (100_000, "L")):
        if abs(d) >= unit:
            short = Decimal(trim(n / unit))
            if short * unit == d:
                return f"{'-' if d < 0 else ''}{rupee}{short.normalize():f} {label}"
            break
    whole, frac = divmod(abs(d), 1)
    text = _indian_digits(int(whole))
    if frac:
        text += f"{frac.quantize(Decimal('0.01')):f}"[1:]
    return f"{'-' if d < 0 else ''}{rupee}{text}"


def _floor(f: int) -> str:
    if f == 0:
        return "Ground"
    suffix = "th" if 10 <= f % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(f % 10, "th")
    return f"{f}{suffix} floor"


def load_units(ids: list[uuid.UUID]) -> list[Unit]:
    """The flats in the order given. Unknown, deleted or other-workspace ids are an error, so a client never gets a short list silently."""
    ids = list(dict.fromkeys(ids))
    if not ids:
        raise ApiError(422, "validation_error", "Pick at least one flat to compare", {"unit_ids": "Pick at least one flat"})
    if len(ids) > MAX_FLATS:
        raise ApiError(422, "validation_error", f"You can compare up to {MAX_FLATS} flats at a time", {"unit_ids": f"Up to {MAX_FLATS} flats"})
    rows = {u.id: u for u in db.session.query(Unit).filter(Unit.id.in_(ids), Unit.workspace_id == g.workspace.id, Unit.deleted_at.is_(None)).all()}
    missing = [i for i in ids if i not in rows]
    if missing:
        raise ApiError(404, "not_found", "One of these flats no longer exists. Remove it from the comparison and try again.", {"missing": [str(i) for i in missing]})
    return [rows[i] for i in ids]


def build(units: list[Unit], rupee: str | None = None) -> dict:
    """Columns (one per flat) and rows (one per attribute). Rows where every flat is blank are dropped.
    `best` marks the cheapest price, cheapest rate and biggest area when at least two flats have a value."""
    towers = {t.id: t for t in db.session.query(Tower).filter(Tower.id.in_({u.tower_id for u in units})).all()}
    projects = {p.id: p for p in db.session.query(Project).filter(Project.id.in_({u.project_id for u in units})).all()}
    flats = []
    for u in units:
        t, p = towers.get(u.tower_id), projects.get(u.project_id)
        flats.append({"id": str(u.id), "number": u.number, "title": f"Flat {u.number}", "subtitle": " · ".join(x for x in (t.name if t else None, p.name if p else None) if x),
                      "project_id": str(u.project_id), "tower_id": str(u.tower_id), "status": u.status})

    def num(v):
        return float(v) if v is not None else None

    def rate(u):
        return num(u.sale_price) / num(u.area_sqft) if u.sale_price and u.area_sqft else None

    def stage(p: Project | None):
        if p is None:
            return None
        s = STAGES.get(p.stage, p.stage)
        return f"{s}, possession {p.possession_date:%b %Y}" if p.possession_date and p.stage != "ready" else s

    def where(p: Project | None):
        return ", ".join(x for x in (p.sector, p.locality, p.city) if x) if p else None

    # (group, key, label, values, fmt, best): sections run project overview, flat details, price, like the society report
    spec = [
        ("project", "project", "Project", [projects[u.project_id].name if u.project_id in projects else None for u in units], str, None),
        ("project", "developer", "Developer", [projects[u.project_id].developer if u.project_id in projects else None for u in units], str, None),
        ("project", "location", "Location", [where(projects.get(u.project_id)) or None for u in units], str, None),
        ("project", "stage", "Possession", [stage(projects.get(u.project_id)) for u in units], str, None),
        ("project", "rera", "RERA", [projects[u.project_id].rera_id if u.project_id in projects else None for u in units], str, None),
        ("project", "amenities", "Amenities", [", ".join(projects[u.project_id].amenities[:6]) if u.project_id in projects and projects[u.project_id].amenities else None for u in units], str, None),
        ("flat", "tower", "Tower", [towers[u.tower_id].name if u.tower_id in towers else None for u in units], str, None),
        ("flat", "bhk", "Size", [u.bhk for u in units], str, None),
        ("flat", "area", "Area", [num(u.area_sqft) for u in units], lambda v: f"{_indian_digits(round(v))} sq ft", "max"),
        ("flat", "floor", "Floor", [u.floor for u in units], _floor, None),
        ("flat", "facing", "Facing", [u.facing for u in units], str, None),
        ("flat", "status", "Availability", [u.status for u in units], lambda v: STATUS_LABELS.get(v, v), None),
        ("flat", "kind", "Type", [u.kind for u in units] if any(u.kind != "apartment" for u in units) else [None] * len(units), lambda v: KINDS.get(v, v), None),
        ("price", "price", "Price", [num(u.sale_price) for u in units], lambda v: inr(v, rupee), "min"),
        ("price", "rate", "Price per sq ft", [rate(u) for u in units], lambda v: _plain(round(v), rupee), "min"),
        ("price", "rent", "Monthly rent", [num(u.monthly_rent) for u in units], lambda v: f"{inr(v, rupee)}/mo", "min"),
    ]
    rows = []
    for group, key, label, values, fmt, best in spec:
        if all(v is None or v == "" for v in values):
            continue
        present = [v for v in values if v is not None]
        winners: list[int] = []
        if best and len(present) >= 2 and len(set(present)) > 1:
            target = min(present) if best == "min" else max(present)
            winners = [i for i, v in enumerate(values) if v == target]
        texts = [fmt(v) if v is not None and v != "" else "—" for v in values]
        rows.append({"group": group, "key": key, "label": label, "values": texts, "raw": values, "best": winners, "same": len(set(texts)) == 1})
    return {"flats": flats, "rows": rows, "sections": [{"key": k, "title": t} for k, t in FLAT_SECTIONS]}


# ---- PDF -------------------------------------------------------------------------------------------------------------

_FONTS: tuple[str, str] | None = None


def _fonts() -> tuple[str, str]:
    """A bundled font that has the ₹ sign (Helvetica doesn't). Falls back to Helvetica if the files are missing."""
    global _FONTS
    if _FONTS is None:
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont

        root = Path(__file__).resolve().parent.parent / "assets" / "fonts"
        try:
            pdfmetrics.registerFont(TTFont("CmpSans", str(root / "DejaVuSans.ttf")))
            pdfmetrics.registerFont(TTFont("CmpSans-Bold", str(root / "DejaVuSans-Bold.ttf")))
            _FONTS = ("CmpSans", "CmpSans-Bold")
        except Exception:  # pragma: no cover
            _FONTS = ("Helvetica", "Helvetica-Bold")
    return _FONTS


def render_pdf(data: dict, *, title: str, client_name: str | None, prepared_by: str, workspace_name: str, note: str | None = None) -> bytes:
    """The same report look as the society comparison: dark title band, date / scope strip, a dark bar naming each flat, then
    one card per section (project overview, flat details, price) that can run onto the next page."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    regular, bold = _fonts()
    ink, muted, line, good, card, night = (colors.HexColor(c) for c in ("#0f172a", "#64748b", "#e2e8f0", "#15803d", "#f8fafc", "#0f172a"))
    sub_c = colors.HexColor("#a5b4fc")
    st = {
        "tag": ParagraphStyle("tag", fontName=bold, fontSize=7.5, leading=10, textColor=sub_c),
        "title": ParagraphStyle("t", fontName=bold, fontSize=18, leading=22, textColor=colors.white),
        "sub": ParagraphStyle("s", fontName=regular, fontSize=9, leading=12, textColor=sub_c),
        "mk": ParagraphStyle("mk", fontName=bold, fontSize=7, leading=9, textColor=muted),
        "mv": ParagraphStyle("mv", fontName=bold, fontSize=8.5, leading=11, textColor=ink),
        "bar_k": ParagraphStyle("bk", fontName=bold, fontSize=8, leading=10, textColor=colors.white),
        "head": ParagraphStyle("h", fontName=bold, fontSize=9.5, leading=12, textColor=colors.white),
        "sec": ParagraphStyle("sec", fontName=bold, fontSize=12, leading=15, textColor=ink),
        "label": ParagraphStyle("l", fontName=bold, fontSize=8.8, leading=11.5, textColor=ink),
        "cell": ParagraphStyle("c", fontName=regular, fontSize=9, leading=12, textColor=ink),
        "best": ParagraphStyle("b", fontName=bold, fontSize=9, leading=12, textColor=good),
        "foot": ParagraphStyle("f", fontName=regular, fontSize=7.5, leading=10, textColor=muted),
    }
    page = landscape(A4)
    margin = 28
    W = page[0] - 2 * margin
    buf = io.BytesIO()

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont(regular, 7.5)
        canvas.setFillColor(muted)
        canvas.drawString(margin, 14, f"{workspace_name} · Flat comparison")
        canvas.drawRightString(page[0] - margin, 14, f"Page {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(buf, pagesize=page, leftMargin=margin, rightMargin=margin, topMargin=margin, bottomMargin=margin + 6, title=title, author=prepared_by)
    today = dt.date.today()
    flats, rows = data["flats"], data["rows"]
    n = len(flats)
    P = lambda t, k: Paragraph(escape(str(t)), st[k])  # noqa: E731

    def boxed(rows_, widths, bg, extra=()):
        t = Table(rows_, colWidths=widths)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), bg), ("BOX", (0, 0), (-1, -1), 0.6, bg if bg == night else line), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                               ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 6),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 6), *extra]))
        return t

    custom_title = title and title != "Flat comparison"
    names = " vs ".join(f["title"] for f in flats)
    who = " · ".join(x for x in (f"Prepared for {client_name}" if client_name else None, f"by {prepared_by}, {workspace_name}") if x)
    els = [boxed([[P("FLAT COMPARISON", "tag")], [P(title if custom_title else names, "title")], [P(who, "sub")]], [W], night, [("TOPPADDING", (0, 0), (-1, 0), 14), ("BOTTOMPADDING", (0, -1), (-1, -1), 14)]),
           Spacer(1, 8),
           boxed([[P("REPORT DATE", "mk"), P(today.strftime("%d %B %Y"), "mv"), P("SCOPE", "mk"), P(f"{n} flat{'s' if n != 1 else ''} compared", "mv")]], [W * 0.12, W * 0.38, W * 0.08, W * 0.42], card),
           Spacer(1, 8)]
    if note:
        els += [P(note, "cell"), Spacer(1, 8)]
    label_w = 120
    col_w = (W - label_w) / max(n, 1)
    head = [P("PARAMETER", "bar_k")] + [Paragraph(f"{escape(f['title'])}<br/><font size=7.5 color='#a5b4fc'>{escape(f['subtitle'])}</font>", st["head"]) for f in flats]
    els += [boxed([head], [label_w] + [col_w] * n, night), Spacer(1, 10)]
    for i, sec in enumerate(data.get("sections") or [{"key": None, "title": "Details"}], 1):
        rs = [r for r in rows if sec["key"] is None or r.get("group") == sec["key"]]
        if not rs:
            continue
        table = [[P(f"{i:02d} / {sec['title']}", "sec")] + [""] * n]
        for r in rs:
            table.append([P(r["label"], "label")] + [P(v + (" ✓" if j in r["best"] else ""), "best" if j in r["best"] else "cell") for j, v in enumerate(r["values"])])
        t = Table(table, colWidths=[label_w] + [col_w] * n)
        t.setStyle(TableStyle([("SPAN", (0, 0), (-1, 0)), ("BACKGROUND", (0, 0), (-1, -1), card), ("BOX", (0, 0), (-1, -1), 0.6, line), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                               ("LINEBELOW", (0, 1), (-1, -2), 0.5, line), ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                               ("TOPPADDING", (0, 0), (-1, -1), 4.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5), ("TOPPADDING", (0, 0), (-1, 0), 9), ("BOTTOMPADDING", (0, 0), (-1, 0), 7)]))
        els += [t, Spacer(1, 10)]
    els.append(P("✓ marks the lowest price, lowest rate per sq ft and largest area. Prices and availability are as of " + today.strftime("%d %b %Y")
                 + " and can change; please confirm before booking.", "foot"))
    doc.build(els, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


def filename(data: dict) -> str:
    nums = "-".join(f["number"] for f in data["flats"])[:60]
    return f"Flat comparison {nums}.pdf".replace("/", "-")


# ---- public link (for WhatsApp) -------------------------------------------------------------------------------------

def public_sig(file_id) -> str:
    return crypto.sign(f"comparison-pdf|{file_id}")[:32]


def public_url(file_id) -> str:
    return f"{current_app.config['WEB_ORIGIN']}/api/v1/public/comparisons/{file_id}/{public_sig(file_id)}.pdf"
