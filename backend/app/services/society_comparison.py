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
from app.services import inventory, storage
from app.services.comparison import STAGES, _fonts, _indian_digits, _plain, inr

log = logging.getLogger(__name__)

MAX_SOCIETIES = 4
EMAIL_LIMIT_MB = 20  # most mail servers refuse bigger attachments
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
    from app.services import project_access

    rows = {p.id: p for p in project_access.apply(db.session.query(Project).filter(Project.id.in_(ids), Project.workspace_id == g.workspace.id, Project.deleted_at.is_(None))).all()}
    missing = [i for i in ids if i not in rows]
    if missing:
        raise ApiError(404, "not_found", "One of these societies no longer exists. Remove it from the comparison and try again.", {"missing": [str(i) for i in missing]})
    return [rows[i] for i in ids]


TARGET_MARKETS = {"affordable": "Affordable", "mid": "Mid-segment", "premium": "Premium", "luxury": "Luxury", "ultra_luxury": "Ultra luxury"}
PLACE_KINDS = {"landmark": "City landmark", "healthcare": "Healthcare", "business": "Business district", "education": "Education",
               "lifestyle": "Lifestyle & leisure", "connectivity": "Connectivity"}
SCORE_PARTS = (("score_builder", "Builder credibility"), ("score_investment", "Investment potential"), ("score_location", "Location"),
               ("score_product", "Product quality"))
SECTIONS = (("overview", "Project overview"), ("product", "Product details"), ("nearby", "Nearby infrastructure"), ("price", "Price intelligence"))


def _size_of(p: Project, pick: dict) -> dict | None:
    """The one layout (unit configuration) this society is compared on. `size` names it; the older `sizes` list means its first
    entry, and an empty list means none. Left out: the project's first size."""
    sizes = [z for z in (p.sizes or []) if z.get("label")]
    if pick.get("size"):
        want = _key(pick["size"])
        return next((z for z in sizes if _key(z["label"]) == want), sizes[0] if sizes else None)
    if pick.get("sizes") is not None:
        keep = {_key(x) for x in pick["sizes"]}
        return next((z for z in sizes if _key(z["label"]) in keep), None)
    return sizes[0] if sizes else None


def size_text(z: dict | None) -> str | None:
    if not z:
        return None
    return f"{z['label']} ({_indian_digits(round(z['area_sqft']))} sq ft)" if z.get("area_sqft") else z["label"]


def _rating(pct: float, steps: tuple) -> tuple[str, str]:
    for floor, word, tone in steps:
        if pct >= floor:
            return word, tone
    return steps[-1][1], steps[-1][2]


CARPET_STEPS = ((65, "Excellent", "good"), (58, "Good", "good"), (50, "Average", "warn"), (0, "Low", "bad"))
BUILTUP_STEPS = ((75, "Excellent", "good"), (65, "Good", "good"), (55, "Average", "warn"), (0, "Low", "bad"))


def _lines(text: str | None) -> list[str]:
    return [x.strip(" -•\t") for x in (text or "").splitlines() if x.strip(" -•\t")]


def build(projects: list[Project], picks: dict[uuid.UUID, dict] | None = None) -> dict:
    """One column per society, compared on the layout chosen for it, in numbered sections (overview, product, nearby, price),
    then the team's scores and verdict. Rows where every society is blank are dropped. `best` marks the winner of a row
    (lowest price, rate, distance and density; most carpet, efficiency, ceiling, clubhouse, flats available) when at least two
    societies have a value and they differ."""
    picks = picks or {}
    pids = [p.id for p in projects]
    inventory.release_expired_holds(g.workspace.id)
    counts = inventory.counts_by(Unit.project_id, pids)
    summ = {p.id: inventory.summarize(counts.get(p.id, {})) for p in projects}
    towers: dict[uuid.UUID, list[Tower]] = {}
    for t in db.session.query(Tower).filter(Tower.project_id.in_(pids)).order_by(Tower.position).all():
        towers.setdefault(t.project_id, []).append(t)
    # flats on the busiest floor of each tower, for "Apartments / floor" when the owner hasn't written it
    per_floor: dict[uuid.UUID, list[int]] = {}
    for pid, n in db.session.query(Unit.project_id, func.count()).filter(Unit.project_id.in_(pids), Unit.deleted_at.is_(None)).group_by(Unit.project_id, Unit.tower_id, Unit.floor).all():
        per_floor.setdefault(pid, []).append(n)
    live = (Unit.project_id.in_(pids), Unit.deleted_at.is_(None), Unit.status.in_(inventory.AVAILABLE))
    flats = db.session.query(Unit.project_id, Unit.bhk, Unit.sale_price, Unit.area_sqft).filter(*live).all()

    chosen = [_size_of(p, picks.get(p.id) or {}) for p in projects]
    facts = [p.facts or {} for p in projects]

    def mine(p: Project, z: dict | None):
        """Flats still on offer in the chosen layout (all of the society's when it has no sizes set up)."""
        return [f for f in flats if f[0] == p.id and (z is None or _key(f[1]) == _key(z["label"]))]

    def span(lo, hi, fmt):
        if lo is None:
            return None
        return fmt(lo) if round(lo) == round(hi) else f"{fmt(lo)} – {fmt(hi)}"

    rate = lambda v: f"{_plain(round(v))}/sq ft"  # noqa: E731
    prices = []
    for p, z in zip(projects, chosen):
        fs = [f for f in mine(p, z) if f[2] is not None]
        total = [float(f[2]) for f in fs]
        sup = [float(f[2]) / float(f[3]) for f in fs if f[3]]
        carpet = float(z["carpet_sqft"]) if z and z.get("carpet_sqft") else None
        car = [x / carpet for x in total] if carpet else []
        prices.append({"total": (min(total), max(total)) if total else (None, None), "super": (min(sup), max(sup)) if sup else (None, None),
                       "carpet": (min(car), max(car)) if car else (None, None), "available": len(mine(p, z))})

    def stage(p: Project):
        return STAGES.get(p.stage, p.stage)

    def possession(p: Project):
        if p.stage == "ready":
            return "Ready"
        return f"{p.possession_date:%b %Y}" if p.possession_date else None

    def tower_text(p: Project):
        ts = towers.get(p.id) or []
        if not ts:
            return None
        lo, hi = min(t.floors for t in ts), max(t.floors for t in ts)
        floors = f"{lo} floors" if lo == hi else f"{lo}–{hi} floors"
        return f"{len(ts)} tower{'s' if len(ts) != 1 else ''} · {floors}"

    def units(p: Project, f: dict):
        return f.get("total_units") or summ[p.id]["total"] or None

    def density(p: Project, f: dict):
        n, acres = units(p, f), f.get("land_acres")
        return n / acres if n and acres else None

    def flats_per_floor(p: Project, f: dict):
        if f.get("flats_per_floor"):
            return f["flats_per_floor"]
        ns = per_floor.get(p.id)
        if not ns:
            return None
        return str(max(ns)) if min(ns) == max(ns) else f"{min(ns)}–{max(ns)}"

    def where(p: Project):
        return " · ".join(x for x in (p.sector, p.locality or p.region, p.city) if x) or None

    def eff(z, key):
        return float(z[key]) / float(z["area_sqft"]) * 100 if z and z.get(key) and z.get("area_sqft") else None

    def amen(p: Project):
        a = [x for x in (p.amenities or []) if x.strip()]
        return (", ".join(a[:5]) + (f" +{len(a) - 5} more" if len(a) > 5 else "")) if a else None

    sqft = lambda v: f"{_indian_digits(round(v))} sq ft"  # noqa: E731
    pct = lambda v: f"{round(v)}%"  # noqa: E731
    # (group, sub, key, label, hint, values, fmt, best, notes)
    spec: list[tuple] = [
        ("overview", None, "target", "Target market", None, [TARGET_MARKETS.get(f.get("target_market")) for f in facts], str, None, None),
        ("overview", None, "developer", "Developer", None, [p.developer for p in projects], str, None, None),
        ("overview", None, "location", "Location", None, [where(p) for p in projects], str, None, None),
        ("overview", None, "stage", "Status", None, [stage(p) for p in projects], str, None, None),
        ("overview", None, "possession", "Possession", None, [possession(p) for p in projects], str, None, None),
        ("overview", None, "rera", "RERA", None, [p.rera_id for p in projects], str, None, None),
        ("overview", None, "kind", "Type", None, [PROJECT_KINDS.get(p.kind, p.kind) for p in projects] if len({p.kind for p in projects}) > 1 or projects[0].kind != "residential" else [None] * len(projects), str, None, None),
        ("overview", None, "land", "Project area", None, [f.get("land_acres") for f in facts], lambda v: f"{v:g} acres", None, None),
        ("overview", None, "towers", "Towers / floors", None, [tower_text(p) for p in projects], str, None, None),
        ("overview", None, "total", "Total units", None, [units(p, f) for p, f in zip(projects, facts)], lambda v: f"{_indian_digits(int(v))} units", None, None),
        ("overview", None, "density", "Density", "Fewer homes per acre = more open space", [density(p, f) for p, f in zip(projects, facts)], lambda v: f"{v:.1f} / acre", "min", None),
        ("overview", None, "available", "Flats available", None, [summ[p.id]["available"] if summ[p.id]["total"] else None for p in projects], lambda v: f"{v}", "max", None),
        ("product", None, "areas", "Carpet / super area", "More carpet = better value",
         [(z.get("carpet_sqft"), z.get("area_sqft")) if z and (z.get("carpet_sqft") or z.get("area_sqft")) else None for z in chosen],
         lambda v: " / ".join(_indian_digits(round(x)) if x else "—" for x in v) + " sq ft", None, None),
        ("product", None, "carpet_eff", "Carpet efficiency", "Carpet area as a share of super area", [eff(z, "carpet_sqft") for z in chosen], pct, "max", CARPET_STEPS),
        ("product", None, "builtup_eff", "Built-up efficiency", "Built-up area as a share of super area", [eff(z, "builtup_sqft") for z in chosen], pct, "max", BUILTUP_STEPS),
        ("product", None, "per_floor", "Apartments / floor", None, [flats_per_floor(p, f) for p, f in zip(projects, facts)], lambda v: f"{v} per floor", None, None),
        ("product", None, "ceiling", "Ceiling height", None, [f.get("ceiling_ft") for f in facts], lambda v: f"{v:g} ft", "max", None),
        ("product", None, "lifts", "Lifts", None, [f.get("lifts") for f in facts], str, None, None),
        ("product", None, "club", "Clubhouse", "Larger club = better lifestyle", [f.get("club_sqft") for f in facts], sqft, "max", None),
        ("product", None, "amenities", "Amenities", "First 5 listed", [amen(p) for p in projects], str, None, None),
        ("product", None, "plan", "Floor plan", None, [("Yes" if z.get("floor_plan_file_id") else "Not uploaded") if z else None for z in chosen], str, None, None),
    ]

    # nearby: landmarks lined up by name (the ones most societies list first), then the nearest place of each kind
    places = [[x for x in f.get("nearby") or [] if x.get("name")] for f in facts]
    marks: dict[str, str] = {}
    for ps in places:
        for x in ps:
            if x.get("kind", "landmark") == "landmark":
                marks.setdefault(x["name"].strip().lower(), x["name"].strip())
    have = [{x["name"].strip().lower(): x["km"] for x in ps if x.get("kind", "landmark") == "landmark"} for ps in places]
    for k in sorted(marks, key=lambda k: -sum(k in h for h in have)):
        spec.append(("nearby", "landmarks", f"mark:{k}", marks[k], None, [h.get(k) for h in have], lambda v: f"{v:g} km", "min", None))
    for kind, label in PLACE_KINDS.items():
        if kind == "landmark":
            continue
        near = [min((x for x in ps if x.get("kind") == kind), key=lambda x: x["km"], default=None) for ps in places]
        spec.append(("nearby", "essentials", f"near:{kind}", label, None, [(x["name"], x["km"]) if x else None for x in near], lambda v: v[0], "min:km", None))

    spec += [
        ("price", None, "price_total", "Total price", None, [x["total"] if x["total"][0] is not None else None for x in prices], lambda v: span(v[0], v[1], inr), "min:lo", None),
        ("price", None, "price_super", "Price per sq ft (super area)", None, [x["super"] if x["super"][0] is not None else None for x in prices], lambda v: span(v[0], v[1], rate), "min:lo", None),
        ("price", None, "price_carpet", "Price per sq ft (carpet area)", None, [x["carpet"] if x["carpet"][0] is not None else None for x in prices], lambda v: span(v[0], v[1], rate), "min:lo", None),
        ("price", None, "price_available", "Available in this layout", None, [x["available"] if z else None for x, z in zip(prices, chosen)], lambda v: f"{v} flat{'s' if v != 1 else ''}" if v else "None right now", None, None),
    ]

    rows = []
    for group, sub, key, label, hint, values, fmt, best, steps in spec:
        if all(v is None or v == "" for v in values):
            continue
        cmp_vals = [(v[1] if best == "min:km" else v[0] if best == "min:lo" else v) if v is not None else None for v in values]
        present = [v for v in cmp_vals if v is not None]
        winners: list[int] = []
        if best and len(present) >= 2 and len(set(present)) > 1:
            target = max(present) if best == "max" else min(present)
            winners = [i for i, v in enumerate(cmp_vals) if v == target]
        texts = [fmt(v) if v is not None and v != "" else "—" for v in values]
        row = {"group": group, "key": key, "label": label, "values": texts, "best": winners, "same": len(set(texts)) == 1}
        if sub:
            row["sub"] = sub
        if hint:
            row["hint"] = hint
        if steps:
            rated = [_rating(v, steps) if v is not None else (None, None) for v in values]
            row["notes"], row["tones"] = [r[0] for r in rated], [r[1] for r in rated]
        elif best == "min:km":
            row["notes"] = [f"{v[1]:g} km" if v else None for v in values]
        rows.append(row)

    societies = []
    for p, z, f, pr in zip(projects, chosen, facts, prices):
        parts = [{"key": k, "label": label, "value": f.get(k)} for k, label in SCORE_PARTS]
        scored = [x["value"] for x in parts if x["value"] is not None]
        societies.append({
            "id": str(p.id), "name": p.name, "subtitle": ", ".join(x for x in (p.locality or p.sector, p.city) if x), "developer": p.developer,
            "target_market": TARGET_MARKETS.get(f.get("target_market")), "stage": p.stage,
            "sizes": [{"label": x["label"], "area_sqft": x.get("area_sqft"), "has_floor_plan": bool(x.get("floor_plan_file_id"))} for x in (p.sizes or []) if x.get("label")],
            "size": z["label"] if z else None, "size_text": size_text(z),
            "score": {"total": sum(scored) if len(scored) == len(parts) else None, "parts": parts} if scored else None,
            "best_for": f.get("best_for"), "strengths": _lines(f.get("strengths")), "watch_outs": _lines(f.get("watch_outs")),
        })
    totals = [s["score"]["total"] if s["score"] else None for s in societies]
    best_pick = None
    if any(t is not None for t in totals):
        top = max(t for t in totals if t is not None)
        best_pick = {"index": totals.index(top), "score": top} if totals.count(top) == 1 else None
    tiers = list(dict.fromkeys(s["target_market"] for s in societies if s["target_market"]))
    return {"societies": societies, "rows": rows, "sections": [{"key": k, "title": t} for k, t in SECTIONS], "best_pick": best_pick,
            "tier": " & ".join(tiers) or None}


# ---- what goes into the PDF -------------------------------------------------------------------------------------------

def attachments(projects: list[Project], picks: dict[uuid.UUID, dict]) -> dict[uuid.UUID, dict]:
    """For each society: the photos the broker ticked and the floor plan of the layout it is compared on (unless turned off).
    Ids that aren't this project's files are skipped, so a photo deleted since the page loaded doesn't break the send."""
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
        z = _size_of(p, pick)
        if z and pick.get("floor_plan", True) and (fid := z.get("floor_plan_file_id")):
            f = by_id.get(uuid.UUID(fid))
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
    """A portrait report: dark title band, a strip with date / segment / scope, the column bar with each society's layout and
    score, the numbered sections as cards, price and score cards side by side, the team's verdict; then each society's photos
    and the floor plan of its layout."""
    from pypdf import PdfReader, PdfWriter
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.utils import ImageReader
    from reportlab.platypus import Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    regular, bold = _fonts()
    C = {k: colors.HexColor(v) for k, v in {
        "ink": "#0f172a", "muted": "#64748b", "subtle": "#94a3b8", "brand": "#4f46e5", "brand_soft": "#eef2ff", "line": "#e2e8f0", "card": "#f8fafc",
        "good": "#15803d", "good_soft": "#dcfce7", "warn": "#b45309", "warn_soft": "#fef3c7", "bad": "#b91c1c", "bad_soft": "#fee2e2", "night": "#0f172a",
        "night_line": "#1e293b", "night_sub": "#a5b4fc"}.items()}

    def S(name, size=9.5, font=None, color="ink", leading=None, **kw):
        return ParagraphStyle(name, fontName=font or regular, fontSize=size, leading=leading or size * 1.32, textColor=C[color] if isinstance(color, str) else color, **kw)

    st = {
        "tag": S("tag", 7.5, bold, "night_sub"), "title": S("t", 19, bold, colors.white, 23), "sub": S("s", 9, color="night_sub"),
        "meta_k": S("mk", 7, bold, "muted"), "meta_v": S("mv", 8.5, bold),
        "bar_k": S("bk", 8, bold, colors.white), "bar_s": S("bs", 7.5, color="night_sub"), "bar_name": S("bn", 9.5, bold, colors.white),
        "sec": S("sec", 12.5, bold, leading=16), "subhead": S("sh", 7.5, bold, "brand"),
        "label": S("l", 8.8, bold, "ink"), "hint": S("h", 7, color="muted"), "cell": S("c", 9), "best": S("b", 9, bold, "good"),
        "note_good": S("ng", 7.5, bold, "good"), "note_warn": S("nw", 7.5, bold, "warn"), "note_bad": S("nb", 7.5, bold, "bad"),
        "card_t": S("ct", 10.5, bold), "card_s": S("cs", 7.5, color="muted"), "cap": S("cap", 7, bold, "brand"), "big": S("big", 16, bold, leading=20),
        "score": S("sc", 16, bold, "good", 20), "small": S("sm", 8), "foot": S("f", 7.2, color="muted", leading=10),
        "h2": S("h2", 15, bold, leading=19), "caption": S("cp", 9, color="muted"),
    }
    page = A4
    margin = 28
    W = page[0] - 2 * margin
    today = dt.date.today()
    st_store = storage.get_storage()
    socs, rows = data["societies"], data["rows"]
    n = len(socs)

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont(regular, 7.5)
        canvas.setFillColor(C["muted"])
        canvas.drawString(margin, 16, f"{workspace_name} · Society comparison")
        canvas.drawRightString(page[0] - margin, 16, f"Page {doc.page}")
        canvas.restoreState()

    def chunk(els) -> bytes:
        buf = io.BytesIO()
        SimpleDocTemplate(buf, pagesize=page, leftMargin=margin, rightMargin=margin, topMargin=margin, bottomMargin=margin + 8, title=title,
                          author=prepared_by).build(els, onFirstPage=footer, onLaterPages=footer)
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
        sc = min(max_w / w, max_h / h)
        return Image(io.BytesIO(raw), width=w * sc, height=h * sc)

    def P(text, style):
        return Paragraph(escape(str(text)), st[style] if isinstance(style, str) else style)

    def box(content, *, bg="card", pad=10, border="line", widths=None, extra=()):
        t = Table(content if isinstance(content, list) and content and isinstance(content[0], list) else [[content]], colWidths=widths)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), C[bg]), ("BOX", (0, 0), (-1, -1), 0.6, C[border]),
                               ("LEFTPADDING", (0, 0), (-1, -1), pad), ("RIGHTPADDING", (0, 0), (-1, -1), pad), ("TOPPADDING", (0, 0), (-1, -1), pad * 0.7),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), pad * 0.7), ("VALIGN", (0, 0), (-1, -1), "TOP"), *extra]))
        return t

    # 1. title band
    names = " vs ".join(s["name"] for s in socs)
    custom_title = title and title != "Society comparison"
    band = [[P("SOCIETY COMPARISON", "tag")], [P(title if custom_title else names, "title")], [P(names if custom_title else "Layout, efficiency, prices, nearby places and our scores, side by side", "sub")]]
    who = " · ".join(x for x in (f"Prepared for {client_name}" if client_name else None, f"by {prepared_by}, {workspace_name}") if x)
    band.append([P(who, "sub")])
    els = [box(band, bg="night", border="night", pad=16, widths=[W]), Spacer(1, 8)]
    meta = [[P("REPORT DATE", "meta_k"), P(today.strftime("%d %B %Y"), "meta_v"), P("SEGMENT", "meta_k"), P(data.get("tier") or "Mixed", "meta_v"),
             P("SCOPE", "meta_k"), P(f"{n} {'society' if n == 1 else 'societies'} compared", "meta_v")]]
    els += [box(meta, bg="card", pad=8, widths=[W * 0.13, W * 0.19, W * 0.11, W * 0.25, W * 0.08, W * 0.24], extra=[("VALIGN", (0, 0), (-1, -1), "MIDDLE")]), Spacer(1, 8)]
    if note:
        els += [P(note, "small"), Spacer(1, 8)]

    label_w = 140 if n > 1 else 170
    col_w = (W - label_w) / max(n, 1)
    head = [Paragraph("PARAMETER<br/><font size=7 color='#a5b4fc'>Side-by-side</font>", st["bar_k"])]
    for s in socs:
        sc = s["score"]["total"] if s.get("score") else None
        bits = " · ".join(x for x in (s.get("size_text"), f"Score {sc}/100" if sc is not None else None) if x)
        head.append(Paragraph(f"{escape(s['name'])}<br/><font size=7.5 color='#a5b4fc'>{escape(bits or s.get('subtitle') or '')}</font>", st["bar_name"]))
    els += [box([head], bg="night", border="night", pad=10, widths=[label_w] + [col_w] * n), Spacer(1, 10)]

    # 2. sections as cards
    def value_cell(r, i):
        v = r["values"][i]
        style = "best" if i in r["best"] else "cell"
        parts = [P(v + (" ✓" if i in r["best"] else ""), style)]
        note_ = (r.get("notes") or [None] * n)[i]
        if note_:
            tone = (r.get("tones") or [None] * n)[i]
            parts.append(P(note_, {"good": "note_good", "warn": "note_warn", "bad": "note_bad"}.get(tone, "hint")))
        return parts

    def row_cells(r):
        lab = [P(r["label"], "label")] + ([P(r["hint"], "hint")] if r.get("hint") else [])
        return [lab] + [value_cell(r, i) for i in range(n)]

    def section(title_: str, parts: list[tuple[str | None, list]]):
        """One card that can run onto the next page: a spanning title row, optional spanning sub-heads, then the rows."""
        data_, style = [[P(title_, "sec")] + [""] * n], [("SPAN", (0, 0), (-1, 0)), ("BOTTOMPADDING", (0, 0), (-1, 0), 8)]
        for cap, rs in parts:
            if cap:
                data_.append([P(cap, "subhead")] + [""] * n)
                style += [("SPAN", (0, len(data_) - 1), (-1, len(data_) - 1)), ("TOPPADDING", (0, len(data_) - 1), (-1, len(data_) - 1), 10)]
            for r in rs:
                data_.append(row_cells(r))
                if len(data_) > 2 and data_[-2][1] != "":
                    style.append(("LINEABOVE", (0, len(data_) - 1), (-1, len(data_) - 1), 0.5, C["line"]))
        t = Table(data_, colWidths=[label_w] + [col_w] * n, repeatRows=0)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), C["card"]), ("BOX", (0, 0), (-1, -1), 0.6, C["line"]), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                               ("LEFTPADDING", (0, 0), (-1, -1), 9), ("RIGHTPADDING", (0, 0), (-1, -1), 6), ("TOPPADDING", (0, 0), (-1, -1), 5),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 5), ("TOPPADDING", (0, 0), (-1, 0), 9), *style]))
        return t

    subs = {"landmarks": "CITY LANDMARKS", "essentials": "NEAREST ESSENTIALS"}
    for i, sec in enumerate(data.get("sections") or [], 1):
        rs = [r for r in rows if r["group"] == sec["key"]]
        if not rs or sec["key"] == "price":  # price is drawn as cards below
            continue
        parts = [(cap, [r for r in rs if r.get("sub") == sub]) for sub, cap in subs.items()] if sec["key"] == "nearby" else [(None, rs)]
        els += [section(f"{i:02d} / {sec['title']}", [x for x in parts if x[1]]), Spacer(1, 10)]

    # price cards
    price_rows = [r for r in rows if r["group"] == "price"]
    if price_rows:
        by = {r["key"]: r for r in price_rows}
        cards = []
        cw = (W - 16 - 8 * (n - 1)) / max(n, 1)
        for i, s in enumerate(socs):
            c = [[P(s["name"], "card_t")], [P(s.get("size_text") or "All layouts", "card_s")], [Spacer(1, 4)], [P("TOTAL PRICE", "cap")],
                 [P(by["price_total"]["values"][i] if "price_total" in by else "—", "big")]]
            for k, lab in (("price_super", "Per sq ft (super)"), ("price_carpet", "Per sq ft (carpet)"), ("price_available", "Available")):
                if k in by:
                    c.append([Paragraph(f"<font color='#64748b'>{escape(lab)}</font>&nbsp;&nbsp;<b>{escape(by[k]['values'][i])}</b>", st["small"])])
            cards.append(box(c, bg="card", pad=8, widths=[cw - 16], border="line"))
        num = SECTIONS.index(("price", "Price intelligence")) + 1
        grid = Table([cards], colWidths=[cw + 8] * n)
        grid.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 8), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        els += [KeepTogether([box([[P(f"{num:02d} / Price intelligence", "sec")], [grid]], bg="card", pad=8, widths=[W])]), Spacer(1, 10)]

    # scores + verdict
    if any(s.get("score") for s in socs):
        cw = (W - 16 - 8 * (n - 1)) / max(n, 1)
        cards = []
        iw = cw - 32  # inside a card's padding
        for s in socs:
            sc = s.get("score")
            if not sc:
                cards.append(box([[P(s["name"], "card_t")], [P("Not scored yet", "card_s")]], pad=8, widths=[cw - 16]))
                continue
            total = f"{sc['total']}" if sc["total"] is not None else "—"
            c = [[Table([[P(s["name"], "card_t"), Paragraph(f"{total}<font size=8 color='#64748b'> / 100</font>", st["score"])]], colWidths=[iw - 50, 50],
                        style=[("ALIGN", (1, 0), (1, 0), "RIGHT"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)])]]
            for part in sc["parts"]:
                v = part["value"]
                tone = "good" if v is not None and v >= 18 else "warn"
                c.append([Table([[P(part["label"], "small"), Paragraph(f"<b>{v if v is not None else '—'}</b> / 25", st["small"])]], colWidths=[iw - 50, 50],
                                style=[("ALIGN", (1, 0), (1, 0), "RIGHT"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                                       ("BOTTOMPADDING", (0, 0), (-1, -1), 1)])])
                filled = max(min((v or 0) / 25, 1), 0.001) * iw
                bar = Table([["", ""]], colWidths=[filled, max(iw - filled, 0.001)], rowHeights=[4])
                bar.setStyle(TableStyle([("BACKGROUND", (0, 0), (0, 0), C[tone]), ("BACKGROUND", (1, 0), (1, 0), C["line"]), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                         ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
                c.append([bar])
            cards.append(box(c, pad=8, widths=[cw - 16]))
        grid = Table([cards], colWidths=[cw + 8] * n)
        grid.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 8), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        els += [KeepTogether([box([[P("Score breakdown", "sec")], [P("Our team's scores, each out of 25", "card_s")], [grid]], bg="card", pad=8, widths=[W])]), Spacer(1, 10)]

    if any(s.get("best_for") or s.get("strengths") or s.get("watch_outs") for s in socs):
        cw = (W - 16 - 8 * (n - 1)) / max(n, 1)
        cards = []
        for i, s in enumerate(socs):
            pick = data.get("best_pick") and data["best_pick"]["index"] == i
            c = [[P(s["name"] + ("  ★ Best overall pick" if pick else ""), "card_t")]]
            if s.get("best_for"):
                c.append([Paragraph(f"<font color='#64748b'>Best for:</font> {escape(s['best_for'])}", st["small"])])
            if s.get("strengths"):
                c += [[P("STRENGTHS", "cap")]] + [[Paragraph(f"<font color='#15803d'>+</font> {escape(x)}", st["small"])] for x in s["strengths"]]
            if s.get("watch_outs"):
                c += [[P("WATCH OUT FOR", "cap")]] + [[Paragraph(f"<font color='#b45309'>!</font> {escape(x)}", st["small"])] for x in s["watch_outs"]]
            cards.append(box(c, pad=8, widths=[cw - 16]))
        grid = Table([cards], colWidths=[cw + 8] * n)
        grid.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 8), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        els += [KeepTogether([box([[P("Our verdict", "sec")], [grid]], bg="card", pad=8, widths=[W])]), Spacer(1, 10)]

    sent = [p.name for p in projects if (x := extras.get(p.id)) and (x["photos"] or x["plans"])]
    els.append(P("✓ marks the better value in a row. Prices and availability are from our inventory on " + today.strftime("%d %b %Y")
                 + " and can change; distances are approximate and scores are our team's own view. Please confirm before booking."
                 + (" Photos and floor plans follow on the next pages." if sent else ""), "foot"))
    writer = PdfWriter()
    writer.append(PdfReader(io.BytesIO(chunk(els))))

    def append_pdf(raw: bytes | None, what: str):
        if not raw:
            return
        try:
            writer.append(PdfReader(io.BytesIO(raw)))
        except Exception:
            log.warning("comparison: skipped a %s that isn't a readable PDF", what, exc_info=True)

    # 3. per society: photos and image floor plans, then PDF floor plans as they are
    body_w, body_h = W, page[1] - 2 * margin - 8
    for p in projects:
        x = extras.get(p.id)
        if not x or not (x["photos"] or x["plans"]):
            continue
        els = [P(p.name, "h2"), P(" · ".join(b for b in (", ".join(y for y in (p.sector, p.locality, p.city) if y), f"RERA {p.rera_id}" if p.rera_id else None) if b), "caption"), Spacer(1, 10)]
        photos = [im for f in x["photos"] if (raw := read(f)) and (im := picture(raw, (body_w - 12) / 2, (body_h - 80) / 3 - 8))]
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
                # the plan shares the society's opening page when there are no photos above it
                els += ([PageBreak(), P(f"{p.name} · Floor plan", "h2")] if len(els) > 3 else []) + [P(cap, "caption"), Spacer(1, 8), im]
        if pdf_plans:
            later = [f"{z['label']} floor plan" for z, _ in pdf_plans]
            els += [Spacer(1, 10), P("Next pages: " + ", ".join(later) + ".", "caption")]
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
