"""Side-by-side society (project) comparison. The client gets one PDF: the comparison table, then for each society the photos,
and floor plans the broker chose to send."""
from __future__ import annotations

import datetime as dt
import io
import logging
import re
import uuid
from xml.sax.saxutils import escape

from flask import g
from sqlalchemy import func

from app.core.errors import ApiError
from app.extensions import db
from app.models import FileAsset, Project, Tower, Unit
from app.services import inventory, project_specs, storage
from app.services.comparison import STAGES, _fonts, _indian_digits, inr

log = logging.getLogger(__name__)

MAX_SOCIETIES = 4
MAX_AMENITY_ROWS = 24
EMAIL_LIMIT_MB = 20  # most mail servers refuse bigger attachments
# the order rows appear in; the PDF folds these into numbered sections (see SECTION_OF)
GROUP_ORDER = ["overview", "layouts", "location", "lifestyle", "amenities", "financial", "investment"]
SECTION_OF = {"overview": "overview", "layouts": "overview", "location": "location", "lifestyle": "lifestyle", "amenities": "lifestyle", "financial": "financial", "investment": "investment"}
SUB_HEADS = {"layouts": "LAYOUTS", "amenities": "AMENITIES"}
PROJECT_KINDS = {"residential": "Residential", "commercial": "Commercial", "villa": "Villas", "plotted": "Plots", "mixed": "Mixed use"}


def _key(label: str | None) -> str:
    """'3 BHK', '3bhk' and ' 3 Bhk ' are the same size."""
    return re.sub(r"\s+", "", (label or "").lower())


def load_projects(ids: list[uuid.UUID]) -> list[Project]:
    ids = list(dict.fromkeys(ids))
    if not ids:
        raise ApiError(422, "validation_error", "Pick at least one society to compare", {"societies": "Pick at least one society"})
    if len(ids) > MAX_SOCIETIES:
        raise ApiError(422, "validation_error", f"You can compare up to {MAX_SOCIETIES} societies at a time", {"societies": f"Up to {MAX_SOCIETIES} societies"})
    rows = {p.id: p for p in db.session.query(Project).filter(Project.id.in_(ids), Project.workspace_id == g.workspace.id, Project.deleted_at.is_(None)).all()}
    missing = [i for i in ids if i not in rows]
    if missing:
        raise ApiError(404, "not_found", "One of these societies no longer exists. Remove it from the comparison and try again.", {"missing": [str(i) for i in missing]})
    return [rows[i] for i in ids]


def _chosen_sizes(p: Project, labels: list[str] | None) -> list[dict]:
    """The project's sizes the broker kept, in the project's own order. None means all of them."""
    sizes = [z for z in (p.sizes or []) if z.get("label")]
    if labels is None:
        return sizes
    keep = {_key(x) for x in labels}
    return [z for z in sizes if _key(z["label"]) in keep]


def build(projects: list[Project], picks: dict[uuid.UUID, dict] | None = None) -> dict:
    """Columns (one per society) and rows grouped into overview, layouts and amenities. Rows where every society is blank are dropped.
    `best` marks the lowest starting price and rate, and the most flats available / amenities, when at least two societies have a value."""
    picks = picks or {}
    pids = [p.id for p in projects]
    inventory.release_expired_holds(g.workspace.id)
    counts = inventory.counts_by(Unit.project_id, pids)
    towers = dict(db.session.query(Tower.project_id, func.count()).filter(Tower.project_id.in_(pids)).group_by(Tower.project_id).all())
    live = (Unit.project_id.in_(pids), Unit.deleted_at.is_(None), Unit.status.in_(inventory.AVAILABLE))
    priced = db.session.query(Unit.project_id, func.min(Unit.sale_price), func.max(Unit.sale_price), func.avg(Unit.sale_price / func.nullif(Unit.area_sqft, 0))).filter(
        *live, Unit.sale_price.isnot(None)).group_by(Unit.project_id).all()
    prices = {pid: (lo, hi, rate) for pid, lo, hi, rate in priced}
    # per size: how many are free and the cheapest, matched on the flat's BHK
    by_size: dict[tuple, list] = {}
    for pid, bhk, n, lo in db.session.query(Unit.project_id, Unit.bhk, func.count(), func.min(Unit.sale_price)).filter(*live).group_by(Unit.project_id, Unit.bhk).all():
        cur = by_size.setdefault((pid, _key(bhk)), [0, None])
        cur[0] += n
        if lo is not None and (cur[1] is None or lo < cur[1]):
            cur[1] = lo

    societies = []
    for p in projects:
        pick = picks.get(p.id) or {}
        societies.append({"id": str(p.id), "name": p.name, "subtitle": ", ".join(x for x in (p.locality or p.sector, p.city) if x),
                          "sizes": [{"label": z["label"], "area_sqft": z.get("area_sqft"), "has_floor_plan": bool(z.get("floor_plan_file_id"))} for z in (p.sizes or []) if z.get("label")],
                          "chosen_sizes": [z["label"] for z in _chosen_sizes(p, pick.get("sizes"))]})

    def num(v):
        return float(v) if v is not None else None

    def stage(p: Project):
        s = STAGES.get(p.stage, p.stage)
        return f"{s}, possession {p.possession_date:%b %Y}" if p.possession_date and p.stage != "ready" else s

    def price_range(pid):
        lo, hi, _ = prices.get(pid, (None, None, None))
        if lo is None:
            return None
        return inr(lo) if lo == hi else f"{inr(lo)} – {inr(hi)}"

    summ = {p.id: inventory.summarize(counts.get(p.id, {})) for p in projects}
    spec: list[tuple] = [
        ("overview", "location", "Location", [", ".join(x for x in (p.sector, p.locality, p.city) if x) or None for p in projects], str, None),
        ("overview", "developer", "Developer", [p.developer for p in projects], str, None),
        ("overview", "stage", "Possession", [stage(p) for p in projects], str, None),
        ("overview", "rera", "RERA", [p.rera_id for p in projects], str, None),
        ("overview", "kind", "Type", [PROJECT_KINDS.get(p.kind, p.kind) for p in projects] if len({p.kind for p in projects}) > 1 or projects[0].kind != "residential" else [None] * len(projects), str, None),
        ("overview", "price", "Starting price", [num(prices.get(p.id, (None,))[0]) for p in projects], inr, "min"),
        ("overview", "range", "Price range", [price_range(p.id) for p in projects], str, None),
        ("overview", "rate", "Avg. price per sq ft", [num(prices.get(p.id, (None, None, None))[2]) for p in projects], lambda v: f"₹{_indian_digits(round(v))}", "min"),
        ("overview", "towers", "Towers", [towers.get(p.id) or None for p in projects], str, None),
        ("overview", "available", "Flats available", [summ[p.id]["available"] if summ[p.id]["total"] else None for p in projects], lambda v: f"{v}", "max"),
        ("overview", "total", "Total flats", [summ[p.id]["total"] or None for p in projects], str, None),
    ]

    # one row per layout the broker kept, lined up by size name across societies
    chosen = [_chosen_sizes(p, (picks.get(p.id) or {}).get("sizes")) for p in projects]
    def shown(z, zs):
        """A project with two sizes of the same name (two kinds of office) tells them apart by area."""
        dup = sum(_key(y["label"]) == _key(z["label"]) for y in zs) > 1
        return f"{z['label']} ({_indian_digits(round(z['area_sqft']))} sq ft)" if dup and z.get("area_sqft") else z["label"]

    labels: dict[str, str] = {}
    for zs in chosen:
        for z in zs:
            labels.setdefault(_key(shown(z, zs)), shown(z, zs))
    for k, label in labels.items():
        values = []
        for p, zs in zip(projects, chosen):
            z = next((z for z in zs if _key(shown(z, zs)) == k), None)
            if z is None:
                values.append(None)
                continue
            n, lo = by_size.get((p.id, _key(z["label"])), (0, None))
            bits = [f"{_indian_digits(round(z['area_sqft']))} sq ft" if z.get("area_sqft") else None, f"from {inr(lo)}" if lo is not None else None,
                    f"{n} available" if n else "None available right now", "with floor plan" if z.get("floor_plan_file_id") else None]
            values.append(" · ".join(b for b in bits if b))
        spec.append(("layouts", f"size:{k}", label, values, str, None))

    # the facts the broker wrote down on each project (distances, charges, outlook ...): one row per field somebody filled in
    for sec in project_specs.SECTIONS:
        for f in sec["fields"]:
            spec.append((sec["id"], f"spec:{f['key']}", f["label"], [(p.specs or {}).get(f["key"]) for p in projects], str, None))

    amen = {}
    for p in projects:
        for a in p.amenities or []:
            amen.setdefault(a.strip().lower(), a.strip())
    if amen:
        have = [{a.strip().lower() for a in p.amenities or []} for p in projects]
        spec.append(("amenities", "amenity_count", "Amenities listed", [len(h) or None for h in have], lambda v: f"{v}", "max"))
        # amenities most societies share first, so the differences sit together at the bottom
        order = sorted(amen, key=lambda a: (-sum(a in h for h in have), amen[a].lower()))[:MAX_AMENITY_ROWS]
        for a in order:
            spec.append(("amenities", f"amenity:{a}", amen[a], ["Yes" if a in h else "No" for h in have], str, None))

    spec.sort(key=lambda r: GROUP_ORDER.index(r[0]))  # stable: rows keep their order inside a group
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
        rows.append({"group": group, "key": key, "label": label, "values": texts, "best": winners, "same": len(set(texts)) == 1})
    notes = [{"id": str(p.id), **{k: (p.specs or {}).get(k) or None for k in ("pros", "cons")}} for p in projects]
    return {"societies": societies, "rows": rows, "notes": notes if any(n["pros"] or n["cons"] for n in notes) else []}


# ---- what goes into the PDF -------------------------------------------------------------------------------------------

def attachments(projects: list[Project], picks: dict[uuid.UUID, dict]) -> dict[uuid.UUID, dict]:
    """For each society: the photos and floor plans (with their size) the broker ticked. Ids that aren't this
    project's files are skipped, so a photo deleted since the page loaded doesn't break the send."""
    files = db.session.query(FileAsset).filter(FileAsset.project_id.in_([p.id for p in projects]), FileAsset.unit_id.is_(None), FileAsset.deleted_at.is_(None),
                                               FileAsset.doc_kind.in_(("photo", "floor_plan"))).order_by(FileAsset.created_at).all()
    out = {}
    for p in projects:
        pick = picks.get(p.id) or {}
        mine = [f for f in files if f.project_id == p.id]
        by_id = {f.id: f for f in mine}
        want = list(dict.fromkeys(pick.get("photo_ids") or []))
        photos = [by_id[i] for i in want if i in by_id and by_id[i].doc_kind == "photo"][: inventory.MAX_PROJECT_PHOTOS]
        plans = []
        for z in _chosen_sizes(p, pick.get("sizes")):
            fid = z.get("floor_plan_file_id")
            f = by_id.get(uuid.UUID(fid)) if fid else None
            if f is not None and f.doc_kind == "floor_plan":
                plans.append((z, f))
        out[p.id] = {"photos": photos, "plans": plans}
    return out


PRINT_DPI = 200  # sharp on screen and on paper; a phone photo is ~4x more than its box on the page needs


def _fit_image(raw: bytes, max_w: float, max_h: float) -> bytes:
    """Shrink an image to what its box (in points) needs at PRINT_DPI. Placing a 12 MP phone photo as-is costs reportlab
    ~90 MB of memory and makes the PDF too big to email; JPEGs are decoded at reduced scale so even the shrink stays small."""
    from PIL import Image as PILImage

    box = (round(max_w / 72 * PRINT_DPI), round(max_h / 72 * PRINT_DPI))
    with PILImage.open(io.BytesIO(raw)) as im:
        if im.width <= box[0] and im.height <= box[1]:
            return raw
        is_jpeg = im.format == "JPEG"
        if is_jpeg:
            im.draft("RGB", box)
        im = im.convert("RGB" if is_jpeg else "RGBA" if "A" in im.getbands() else "RGB")
        im.thumbnail(box)
        out = io.BytesIO()
        # photos stay JPEG; floor plans (usually PNG line drawings) stay lossless so thin lines and labels stay crisp
        im.save(out, "JPEG", quality=85, optimize=True) if is_jpeg else im.save(out, "PNG", optimize=True)
        return out.getvalue()


def render_pdf(data: dict, extras: dict[uuid.UUID, dict], projects: list[Project], *, title: str, client_name: str | None, prepared_by: str,
               workspace_name: str, note: str | None = None) -> bytes:
    from pypdf import PdfReader, PdfWriter
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.utils import ImageReader
    from reportlab.platypus import CondPageBreak, Image, KeepInFrame, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    regular, bold = _fonts()
    ink, ink_soft, muted, brand, bright, line, good, bad, band = (colors.HexColor(c) for c in (
        "#0f172a", "#1e293b", "#64748b", "#4f46e5", "#a5b4fc", "#e2e8f0", "#15803d", "#b91c1c", "#eef2ff"))
    stripe, label_bg = colors.HexColor("#f8fafc"), colors.HexColor("#e0e7ff")
    st = {
        "eyebrow": ParagraphStyle("e", fontName=bold, fontSize=8.5, leading=11, textColor=bright),
        "hero": ParagraphStyle("hero", fontName=bold, fontSize=24, leading=29, textColor=colors.white),
        "herosub": ParagraphStyle("hs", fontName=regular, fontSize=10, leading=15, textColor=colors.HexColor("#cbd5e1")),
        "cardlbl": ParagraphStyle("cl", fontName=bold, fontSize=7, leading=9, textColor=colors.HexColor("#94a3b8")),
        "cardval": ParagraphStyle("cv", fontName=regular, fontSize=10.5, leading=13, textColor=colors.white),
        "title": ParagraphStyle("t", fontName=bold, fontSize=20, leading=24, textColor=ink),
        "h2": ParagraphStyle("h2", fontName=bold, fontSize=16, leading=20, textColor=ink),
        "sec": ParagraphStyle("sec", fontName=bold, fontSize=15, leading=19, textColor=ink),
        "secnum": ParagraphStyle("sn", fontName=bold, fontSize=10, leading=17, textColor=brand),
        "secdesc": ParagraphStyle("sd", fontName=regular, fontSize=9, leading=12, textColor=muted),
        "sub": ParagraphStyle("s", fontName=regular, fontSize=10, leading=14, textColor=muted),
        "head": ParagraphStyle("h", fontName=bold, fontSize=10.5, leading=13, textColor=colors.white),
        "headsub": ParagraphStyle("hsub", fontName=regular, fontSize=7.5, leading=10, textColor=bright),
        "group": ParagraphStyle("g", fontName=bold, fontSize=8, leading=10, textColor=brand),
        "label": ParagraphStyle("l", fontName=bold, fontSize=8.5, leading=11, textColor=ink),
        "cell": ParagraphStyle("c", fontName=regular, fontSize=9, leading=12, textColor=ink),
        "no": ParagraphStyle("n", fontName=regular, fontSize=9, leading=12, textColor=colors.HexColor("#94a3b8")),
        "best": ParagraphStyle("b", fontName=bold, fontSize=9, leading=12, textColor=good),
        "pros": ParagraphStyle("pr", fontName=bold, fontSize=7.5, leading=10, textColor=good),
        "cons": ParagraphStyle("co", fontName=bold, fontSize=7.5, leading=10, textColor=bad),
        "caption": ParagraphStyle("cap", fontName=regular, fontSize=9, leading=12, textColor=muted),
        "foot": ParagraphStyle("f", fontName=regular, fontSize=8, leading=11, textColor=muted),
    }
    page = landscape(A4)
    margin, margin_b = 36, 44
    body_w = page[0] - 2 * margin
    body_h = page[1] - margin - margin_b
    today = dt.date.today().strftime("%d %b %Y")
    st_store = storage.get_storage()
    BAND_H = 262  # the dark header on the first page

    def furniture(canvas, doc, hero=False):
        """The dark blueprint-style header (first page of the dossier only) and the footer line on every page."""
        canvas.saveState()
        if hero:
            canvas.setFillColor(ink)
            canvas.rect(0, page[1] - BAND_H, page[0], BAND_H, stroke=0, fill=1)
            canvas.setStrokeColor(colors.HexColor("#1e293b"))
            canvas.setLineWidth(0.5)
            for x in range(0, int(page[0]) + 1, 24):
                canvas.line(x, page[1] - BAND_H, x, page[1])
            for y in range(int(page[1] - BAND_H), int(page[1]) + 1, 24):
                canvas.line(0, y, page[0], y)
        canvas.setFont(regular, 7.5)
        canvas.setFillColor(muted)
        canvas.drawString(margin, 22, f"{workspace_name}  ·  Prices and availability as of {today} and can change. Please confirm before booking.")
        canvas.restoreState()

    def chunk(els, hero=False) -> bytes:
        buf = io.BytesIO()
        SimpleDocTemplate(buf, pagesize=page, leftMargin=margin, rightMargin=margin, topMargin=margin, bottomMargin=margin_b, title=title, author=prepared_by).build(
            els, onFirstPage=lambda c, d: furniture(c, d, hero), onLaterPages=lambda c, d: furniture(c, d, False))
        return buf.getvalue()

    def read(f: FileAsset) -> bytes | None:
        try:
            return st_store.read(f.storage_key)
        except Exception:  # a file missing from storage shouldn't stop the whole PDF
            log.warning("comparison: couldn't read file %s", f.id, exc_info=True)
            return None

    def picture(raw: bytes, max_w: float, max_h: float):
        try:
            raw = _fit_image(raw, max_w, max_h)
            w, h = ImageReader(io.BytesIO(raw)).getSize()
        except Exception:
            return None
        s = min(max_w / w, max_h / h)
        return Image(io.BytesIO(raw), width=w * s, height=h * s)

    # 1. the dossier: dark header with who it is for, numbered tables, then pros and cons
    socs, rows = data["societies"], data["rows"]
    n = len(socs)
    label_w = 150
    col_w = (body_w - label_w) / max(n, 1)
    names = ", ".join(s["name"] for s in socs)
    card_cells = [("Prepared for", client_name or "—"), ("Prepared by", f"{prepared_by}, {workspace_name}"), ("Societies", names), ("Date", today)]
    card = Table([[Paragraph(k.upper(), st["cardlbl"]) for k, _ in card_cells], [Paragraph(escape(v), st["cardval"]) for _, v in card_cells]],
                 colWidths=[body_w * 0.22, body_w * 0.26, body_w * 0.36, body_w * 0.16])
    card.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), ink_soft), ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#334155")), ("ROUNDEDCORNERS", [8, 8, 8, 8]),
                              ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 14), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                              ("TOPPADDING", (0, 0), (-1, 0), 12), ("BOTTOMPADDING", (0, 0), (-1, 0), 2), ("TOPPADDING", (0, 1), (-1, 1), 0), ("BOTTOMPADDING", (0, 1), (-1, 1), 12)]))
    hero = [Paragraph(escape(f"{workspace_name} · {title}").upper(), st["eyebrow"]), Spacer(1, 8),
            Paragraph("Compare projects side by side.<br/>Decide with the numbers, not the sales pitch.", st["hero"]), Spacer(1, 8),
            Paragraph("Every number below comes from the project's own details, as of the date shown.", st["herosub"])]
    if note:
        hero += [Spacer(1, 6), Paragraph(escape(note).replace("\n", "<br/>"), st["herosub"])]
    hero += [Spacer(1, 16), card]
    top = KeepInFrame(body_w, BAND_H - margin - 16, hero, mode="shrink")
    els = [top, Spacer(1, BAND_H - margin + 26 - min(sum(f.wrap(body_w, 9999)[1] for f in hero), BAND_H - margin - 16))]  # the first section starts just under the dark header

    def numbered(num, name, desc, need=110):
        head = Table([[Paragraph(num, st["secnum"]), Paragraph(escape(name), st["sec"])]], colWidths=[26, body_w - 26])
        head.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "BOTTOM"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
        return [CondPageBreak(need), head, Paragraph(escape(desc), st["secdesc"]), Spacer(1, 8)]

    def section_table(sec_rows):
        table = [[Paragraph("", st["label"])] + [Paragraph(f"{escape(s['name'])}<br/><font size=7.5 color='#a5b4fc'>{escape(s['subtitle'])}</font>", st["head"]) for s in socs]]
        styles = [("BACKGROUND", (0, 0), (-1, 0), ink), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.5, line), ("BOX", (0, 0), (-1, -1), 0.5, line),
                  ("LEFTPADDING", (0, 0), (-1, -1), 9), ("RIGHTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                  ("TOPPADDING", (0, 0), (-1, 0), 10), ("BOTTOMPADDING", (0, 0), (-1, 0), 10), ("BACKGROUND", (0, 1), (0, -1), label_bg), ("LINEAFTER", (0, 1), (0, -1), 0.5, line)]
        last, stripe_i = None, 0
        for r in sec_rows:
            if r["group"] in SUB_HEADS and r["group"] != last and last is not None:
                table.append([Paragraph(SUB_HEADS[r["group"]], st["group"])] + [""] * n)
                i = len(table) - 1
                styles += [("SPAN", (0, i), (-1, i)), ("BACKGROUND", (0, i), (-1, i), band), ("TOPPADDING", (0, i), (-1, i), 6), ("NOSPLIT", (0, i), (-1, i + 1))]
                stripe_i = 0
            last = r["group"]
            cells = [Paragraph(escape(r["label"]), st["label"])]
            for i, v in enumerate(r["values"]):
                if i in r["best"]:
                    cells.append(Paragraph(escape(v) + " ✓", st["best"]))
                elif r["group"] == "amenities" and v in ("Yes", "No") and r["key"] != "amenity_count":
                    cells.append(Paragraph("✓" if v == "Yes" else "—", st["best"] if v == "Yes" else st["no"]))
                else:
                    cells.append(Paragraph(escape(v), st["no"] if v == "—" else st["cell"]))
            table.append(cells)
            stripe_i += 1
            if stripe_i % 2 == 0:
                styles.append(("BACKGROUND", (1, len(table) - 1), (-1, len(table) - 1), stripe))
        t = Table(table, colWidths=[label_w] + [col_w] * n, repeatRows=1)
        t.setStyle(TableStyle(styles))
        return t

    num = 0
    for sec in project_specs.SECTIONS:
        sec_rows = [r for r in rows if SECTION_OF[r["group"]] == sec["id"]]
        if not sec_rows:
            continue
        num += 1
        els += numbered(f"{num:02d}", sec["title"], sec["desc"]) + [section_table(sec_rows), Spacer(1, 22)]

    notes = [x for x in data.get("notes") or []]
    if notes:
        num += 1
        els += numbered(f"{num:02d}", "Pros & Cons", "The honest read on each project.", need=260)
        by_id = {x["id"]: x for x in notes}
        cards = []
        for s in socs:
            x = by_id.get(s["id"]) or {}
            body = [[Paragraph(escape(s["name"]), st["head"])], [Paragraph("PROS", st["pros"])], [Paragraph(escape(x.get("pros") or "—").replace("\n", "<br/>"), st["cell"])],
                    [Paragraph("CONS", st["cons"])], [Paragraph(escape(x.get("cons") or "—").replace("\n", "<br/>"), st["cell"])]]
            c = Table(body, colWidths=[body_w / n - 10])
            c.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), ink), ("BOX", (0, 0), (-1, -1), 0.5, line), ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                                   ("TOPPADDING", (0, 0), (-1, 0), 9), ("BOTTOMPADDING", (0, 0), (-1, 0), 9), ("TOPPADDING", (0, 1), (-1, -1), 4), ("BOTTOMPADDING", (0, 1), (-1, -1), 4)]))
            cards.append(c)
        grid = Table([cards], colWidths=[body_w / n] * n)
        grid.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 10)]))
        # very long notes shrink to fit one page rather than failing the whole PDF
        els += [KeepInFrame(body_w, body_h - 70, [grid], mode="shrink"), Spacer(1, 14)]

    sent = [p.name for p in projects if (x := extras.get(p.id)) and (x["photos"] or x["plans"])]
    els += [Paragraph("✓ marks the lowest starting price and rate, and the most flats available and amenities." + (" Photos and floor plans follow on the next pages." if sent else ""), st["foot"])]
    writer = PdfWriter()
    writer.append(PdfReader(io.BytesIO(chunk(els, hero=True))))

    def append_pdf(raw: bytes | None, what: str):
        if not raw:
            return
        try:
            writer.append(PdfReader(io.BytesIO(raw)))
        except Exception:
            log.warning("comparison: skipped a %s that isn't a readable PDF", what, exc_info=True)

    # 2. per society: photos and image floor plans, then PDF floor plans as they are
    for p in projects:
        x = extras.get(p.id)
        if not x or not (x["photos"] or x["plans"]):
            continue
        els = [Paragraph(escape(p.name), st["h2"]), Paragraph(escape(" · ".join(b for b in (", ".join(y for y in (p.sector, p.locality, p.city) if y), f"RERA {p.rera_id}" if p.rera_id else None) if b)), st["sub"]), Spacer(1, 10)]
        photos = [im for f in x["photos"] if (raw := read(f)) and (im := picture(raw, (body_w - 12) / 2, (body_h - 80) / 2 - 8))]
        if photos:
            grid = [photos[i:i + 2] + [""] * (2 - len(photos[i:i + 2])) for i in range(0, len(photos), 2)]
            pt = Table(grid, colWidths=[body_w / 2] * 2)
            pt.setStyle(TableStyle([("ALIGN", (0, 0), (-1, -1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
            els.append(pt)
        pdf_plans = []
        for z, f in x["plans"]:
            if f.mime_type == "application/pdf":
                pdf_plans.append((z, f))
                continue
            im = (raw := read(f)) and picture(raw, body_w, body_h - 60)
            if im:
                cap = " · ".join(b for b in (z["label"], f"{_indian_digits(round(z['area_sqft']))} sq ft" if z.get("area_sqft") else None) if b)
                # the first plan shares the society's opening page when there are no photos above it
                els += ([PageBreak(), Paragraph(escape(f"{p.name} · Floor plan"), st["h2"])] if len(els) > 3 else []) + [Paragraph(escape(cap), st["caption"]), Spacer(1, 8), im]
        if pdf_plans:
            later = [f"{z['label']} floor plan" for z, _ in pdf_plans]
            els += [Spacer(1, 10), Paragraph(escape("Next pages: " + ", ".join(later) + "."), st["caption"])]
        writer.append(PdfReader(io.BytesIO(chunk(els))))
        for z, f in pdf_plans:
            append_pdf(read(f), "floor plan")

    writer.add_metadata({"/Title": title, "/Author": prepared_by})
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def filename(data: dict) -> str:
    names = " vs ".join(s["name"] for s in data["societies"])[:80]
    return f"Society comparison {names}.pdf".replace("/", "-")
