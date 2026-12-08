"""The branded site-visit report: one PDF for the client, made from the sheet they signed in Client mode.

Only what the client saw and said goes in (societies, their star ratings, favourite, how the visit went, what they asked for,
their own note, chosen photos and, when ticked, their signature). Nothing internal: no rep feedback, concerns, next steps or lead notes."""
from __future__ import annotations

import base64
import datetime as dt
import io
import logging
import re
import uuid
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from flask import g

from app.extensions import db
from app.models import FileAsset, Project, User, VisitSignoff
from app.services import storage
from app.services.comparison import _fonts
from app.services.site_visits import ASPECT_LABELS, ASPECTS

log = logging.getLogger(__name__)

MAX_PHOTOS = 6
LOGO_MAX_BYTES = 2 * 1024 * 1024
FEEL = ["Not good", "Okay", "Good", "Very good", "Excellent"]  # same words as Client mode
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def project_photos(r: VisitSignoff) -> dict[str, list[FileAsset]]:
    """The photos of each society on the sheet that can go in the report, oldest first (project order kept)."""
    pids = [uuid.UUID(s["project_id"]) for s in r.societies or [] if s.get("project_id")]
    if not pids:
        return {}
    rows = db.session.query(FileAsset).filter(FileAsset.workspace_id == r.workspace_id, FileAsset.project_id.in_(pids), FileAsset.unit_id.is_(None),
                                              FileAsset.deleted_at.is_(None), FileAsset.doc_kind == "photo").order_by(FileAsset.created_at).all()
    out: dict[str, list[FileAsset]] = {}
    for f in rows:
        out.setdefault(str(f.project_id), []).append(f)
    return out


def photo_options(r: VisitSignoff) -> list[dict]:
    """For the Share report dialog: each society on the sheet with its photos to tick."""
    photos = project_photos(r)
    st = storage.get_storage() if photos else None
    return [{"project_id": s["project_id"], "name": s.get("name"),
             "photos": [{"id": str(f.id), "url": st.signed_url(f.storage_key, f.filename, expires=3600)} for f in photos.get(s["project_id"], [])]}
            for s in r.societies or []]


def chosen_photos(r: VisitSignoff, photo_ids: list[uuid.UUID]) -> list[tuple[str, FileAsset]]:
    """Ticked photos that really belong to the sheet's societies, in the order ticked, at most MAX_PHOTOS. Others are skipped quietly."""
    names = {s["project_id"]: s.get("name") or "" for s in r.societies or []}
    by_id = {f.id: (pid, f) for pid, fs in project_photos(r).items() for f in fs}
    out = []
    for i in dict.fromkeys(photo_ids):
        if i in by_id:
            pid, f = by_id[i]
            out.append((names.get(pid, ""), f))
    return out[:MAX_PHOTOS]


def _logo(url: str | None) -> bytes | None:
    """The workspace logo from Settings (a public https link). Only public addresses are fetched, small and quick, never redirects."""
    if not url or not url.startswith("https://"):
        return None
    from app.services.automation import safe_url

    try:
        if not safe_url(url):
            return None
        import httpx

        raw = b""
        with httpx.stream("GET", url, timeout=5, follow_redirects=False) as res:
            if res.status_code != 200:
                return None
            for chunk in res.iter_bytes():
                raw += chunk
                if len(raw) > LOGO_MAX_BYTES:
                    return None
        return raw or None
    except Exception:
        log.info("visit report: couldn't load the workspace logo", exc_info=True)
        return None


def _signature(data_url: str | None) -> bytes | None:
    m = re.match(r"^data:image/png;base64,([A-Za-z0-9+/=]+)$", (data_url or "").strip())
    if not m:
        return None
    try:
        return base64.b64decode(m.group(1), validate=True)
    except ValueError:
        return None


def _zone(ws) -> ZoneInfo:
    try:
        return ZoneInfo(ws.timezone or "Asia/Kolkata")
    except Exception:
        return ZoneInfo("Asia/Kolkata")


def filename(r: VisitSignoff) -> str:
    when = r.signed_at.astimezone(_zone(g.workspace)) if r.signed_at else dt.datetime.now()
    return f"Site visit report {r.client_name[:60]} {when:%d %b %Y}.pdf".replace("/", "-")


def render_pdf(r: VisitSignoff, *, photos: list[tuple[str, FileAsset]], include_signature: bool) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.utils import ImageReader
    from reportlab.platypus import Flowable, Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    from app.services.society_comparison import _fit_image

    ws = g.workspace
    regular, bold = _fonts()
    accent = ws.brand_color if ws.brand_color and _HEX.match(ws.brand_color) else "#4f46e5"
    ink, muted, brand, line, soft, star, star_off = (colors.HexColor(c) for c in ("#0f172a", "#64748b", accent, "#e2e8f0", "#f8fafc", "#f59e0b", "#cbd5e1"))
    st = {
        "company": ParagraphStyle("co", fontName=bold, fontSize=15, leading=19, textColor=ink),
        "contact": ParagraphStyle("ct", fontName=regular, fontSize=9, leading=12, textColor=muted),
        "title": ParagraphStyle("t", fontName=bold, fontSize=20, leading=25, textColor=ink),
        "sub": ParagraphStyle("s", fontName=regular, fontSize=10, leading=14, textColor=muted),
        "h": ParagraphStyle("h", fontName=bold, fontSize=11, leading=14, textColor=brand),
        "soc": ParagraphStyle("so", fontName=bold, fontSize=12, leading=15, textColor=ink),
        "label": ParagraphStyle("l", fontName=regular, fontSize=9.5, leading=13, textColor=muted),
        "cell": ParagraphStyle("c", fontName=regular, fontSize=10, leading=14, textColor=ink),
        "fav": ParagraphStyle("f", fontName=bold, fontSize=9, leading=12, textColor=brand, alignment=2),
        "score": ParagraphStyle("sc", fontName=regular, fontSize=9.5, leading=13, textColor=muted, alignment=2),
        "caption": ParagraphStyle("cap", fontName=regular, fontSize=8.5, leading=11, textColor=muted),
        "foot": ParagraphStyle("ft", fontName=regular, fontSize=8, leading=11, textColor=muted),
    }
    page = A4
    margin = 36
    body_w = page[0] - 2 * margin
    zone = _zone(ws)
    signed = r.signed_at.astimezone(zone) if r.signed_at else None
    rep = db.session.get(User, r.user_id) if r.user_id else None
    projects = {str(p.id): p for p in db.session.query(Project).filter(Project.workspace_id == ws.id, Project.id.in_(
        [uuid.UUID(s["project_id"]) for s in r.societies or [] if s.get("project_id")])).all()}
    preferred = str(r.preferred_project_id) if r.preferred_project_id else None

    class Stars(Flowable):
        """Five drawn stars, n filled. Drawn rather than typed: the bundled font has no star sign, and a phone's PDF viewer may lack one too."""

        def __init__(self, n, size=11):
            super().__init__()
            self.n, self.size = max(0, min(5, int(n or 0))), size
            self.width, self.height = 5 * size + 4 * 2.5, size

        def draw(self):
            import math

            c, r = self.canv, self.size / 2
            for i in range(5):
                cx, cy = r + i * (self.size + 2.5), r
                pts = [(cx + (r if k % 2 == 0 else r * 0.45) * math.sin(k * math.pi / 5), cy + (r if k % 2 == 0 else r * 0.45) * math.cos(k * math.pi / 5)) for k in range(10)]
                path = c.beginPath()
                path.moveTo(*pts[0])
                for pt in pts[1:]:
                    path.lineTo(*pt)
                path.close()
                c.setFillColor(star if i < self.n else star_off)
                c.drawPath(path, stroke=0, fill=1)

    def picture(raw: bytes, max_w: float, max_h: float):
        try:
            raw = _fit_image(raw, max_w, max_h)
            w, h = ImageReader(io.BytesIO(raw)).getSize()
        except Exception:
            return None
        s = min(max_w / w, max_h / h)
        return Image(io.BytesIO(raw), width=w * s, height=h * s)

    # header: logo, company name and website; then the title
    logo = (raw := _logo(ws.logo_url)) and picture(raw, 52, 52)
    contact = " · ".join(x for x in (ws.website,) if x)
    brand_cell = [Paragraph(escape(ws.name), st["company"])] + ([Paragraph(escape(contact), st["contact"])] if contact else [])
    head = Table([[logo, brand_cell] if logo else [brand_cell]], colWidths=[62, body_w - 62] if logo else [body_w])
    head.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                              ("LINEBELOW", (0, 0), (-1, -1), 2, brand), ("BOTTOMPADDING", (0, 0), (-1, -1), 10)]))
    when = f"{signed:%A, %d %B %Y} · {signed:%I:%M %p}".replace(" 0", " ") if signed else ""
    els = [head, Spacer(1, 16), Paragraph("Site visit report", st["title"]), Spacer(1, 2),
           Paragraph(escape(" · ".join(x for x in (f"Prepared for {r.client_name}", when) if x)), st["sub"]), Spacer(1, 16)]

    # summary
    seen = [s.get("name") or "" for s in r.societies or []]
    fav = next((s.get("name") for s in r.societies or [] if s.get("project_id") == preferred), None)
    summary = [[Paragraph("Societies visited", st["label"]), Paragraph(escape(", ".join(seen)) or "—", st["cell"])]]
    if fav:
        summary.append([Paragraph("Liked most", st["label"]), Paragraph(f"<b>{escape(fav)}</b>", st["cell"])])
    if r.satisfaction:
        feel = Table([[Stars(r.satisfaction), Paragraph(FEEL[r.satisfaction - 1], st["cell"])]], colWidths=[72, None], hAlign="LEFT",
                     style=TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
        summary.append([Paragraph("How the visit went", st["label"]), feel])
    if r.requests:
        summary.append([Paragraph("You asked for", st["label"]), Paragraph(escape(", ".join(r.requests)), st["cell"])])
    if r.notes:
        summary.append([Paragraph("Your remarks", st["label"]), Paragraph(escape(r.notes).replace("\n", "<br/>"), st["cell"])])
    t = Table(summary, colWidths=[130, body_w - 130])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BACKGROUND", (0, 0), (-1, -1), soft), ("LINEBELOW", (0, 0), (-1, -2), 0.5, line),
                           ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 10), ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    els += [t, Spacer(1, 18), Paragraph("YOUR RATINGS", st["h"]), Spacer(1, 6)]

    # one card per society: where it is, then the four ratings
    for s in r.societies or []:
        p = projects.get(s.get("project_id"))
        where = ", ".join(x for x in ((p.sector, p.locality, p.city) if p else ()) if x)
        top = [Paragraph(escape(s.get("name") or "") + (f"<br/><font name='{regular}' size=8.5 color='#64748b'>{escape(where)}</font>" if where else ""), st["soc"]),
               Paragraph("LIKED MOST" if s.get("project_id") == preferred else (f"{s['score']:.1f} / 5" if s.get("score") else ""), st["fav"] if s.get("project_id") == preferred else st["score"])]
        rows = [top] + [[Paragraph(ASPECT_LABELS[k], st["label"]), Stars(n) if (n := (s.get("ratings") or {}).get(k)) else Paragraph("Not rated", st["label"])]
                        for k in ASPECTS]
        card = Table(rows, colWidths=[body_w * 0.62, body_w * 0.38])
        card.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("ALIGN", (1, 0), (1, -1), "RIGHT"), ("BOX", (0, 0), (-1, -1), 0.8, brand if s.get("project_id") == preferred else line),
                                  ("LINEBELOW", (0, 0), (-1, 0), 0.5, line), ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                                  ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4), ("TOPPADDING", (0, 0), (-1, 0), 8), ("BOTTOMPADDING", (0, 0), (-1, 0), 8)]))
        els += [KeepTogether([card]), Spacer(1, 8)]

    # photos the rep ticked, two to a row
    st_store = storage.get_storage()
    cells = []
    for name, f in photos:
        try:
            raw = st_store.read(f.storage_key)
        except Exception:
            log.warning("visit report: couldn't read photo %s", f.id, exc_info=True)
            continue
        im = picture(raw, body_w / 2 - 10, 190)
        if im:
            cells.append([im, Paragraph(escape(name), st["caption"])])
    if cells:
        grid = [cells[i:i + 2] + [""] * (2 - len(cells[i:i + 2])) for i in range(0, len(cells), 2)]
        pt = Table(grid, colWidths=[body_w / 2] * 2)
        pt.setStyle(TableStyle([("ALIGN", (0, 0), (-1, -1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
        els += [Spacer(1, 10), Paragraph("PHOTOS", st["h"]), Spacer(1, 6), pt]

    # signature, only when the rep ticked it (the client agreed)
    if include_signature and (raw := _signature(r.signature)) and (im := picture(raw, 200, 80)):
        sig = Table([[im], [Paragraph(escape(f"Signed by {r.client_name}" + (f" on {signed:%d %b %Y}".replace(" 0", " ") if signed else "")), st["caption"])]], colWidths=[220], hAlign="LEFT")
        sig.setStyle(TableStyle([("LINEBELOW", (0, 0), (0, 0), 0.5, line), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
        els += [Spacer(1, 16), KeepTogether([Paragraph("CLIENT SIGNATURE", st["h"]), Spacer(1, 6), sig])]

    # footer: who showed the sites and how to reach them
    adv = " · ".join(x for x in ((rep.name, rep.phone or rep.email) if rep else ()) if x)  # email only when there's no phone
    els += [Spacer(1, 22), Table([[Paragraph(escape(f"Your advisor: {adv}" if adv else ws.name), st["cell"])]], colWidths=[body_w],
                                 style=TableStyle([("LINEABOVE", (0, 0), (-1, -1), 0.5, line), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 8)])),
            Paragraph(escape(f"Thank you for visiting with {ws.name}. Prices and availability can change; please confirm before booking."), st["foot"])]

    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=page, leftMargin=margin, rightMargin=margin, topMargin=margin, bottomMargin=margin,
                      title=f"Site visit report for {r.client_name}", author=rep.name if rep else ws.name).build(els)
    return buf.getvalue()
