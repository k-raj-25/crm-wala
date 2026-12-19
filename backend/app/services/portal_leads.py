"""Leads from property portals (99acres). Each enquiry goes straight to a rep, or waits in "Awaiting review" when the owner
reviews portal leads first (Settings > Lead assignment, see lead_routing).

99acres delivers enquiries three ways, and all of them end up in `intake()`:
- pull: the owner connects their 99acres login in Integrations and we fetch new responses every 15 minutes (`sync()`)
- lead push: XML/JSON/form fields POSTed to our endpoint, switched on by the 99acres account manager
- e-mail: the "You have received a response" mail, forwarded by an inbound-parse provider (SendGrid/Postmark/Mailgun/Zapier)

None of the formats is publicly documented, so parsing is label-based and tolerant: unknown fields are kept in `custom.portal_raw`.
"""
from __future__ import annotations

import decimal
import logging
import re
import datetime as dt
from dataclasses import dataclass, field
from xml.etree import ElementTree

import httpx
from flask import current_app, g
from sqlalchemy import func

from app.extensions import db
from app.models import Integration, Lead, Project, User, Workspace
from app.models.base import utcnow
from app.services import activities, analytics, audit, events, integrations, lead_dedupe, lead_routing, notifications

log = logging.getLogger("app.portal_leads")
PENDING_STATUS = {"key": "pending_review", "label": "Awaiting review", "color": "#f59e0b"}
SOURCE = "99acres"

# label (lower-case, punctuation stripped) -> field. Used for both e-mail "Label: value" lines and push payload keys.
_ALIASES = {
    "name": ("name", "full name", "buyer name", "sender name", "contact name", "responder name", "customer name", "client name", "user name"),
    "email": ("email", "email id", "e mail", "email address", "sender email", "buyer email", "user email"),
    "phone": ("mobile", "phone", "mobile number", "mobile no", "phone number", "phone no", "contact number", "contact no", "sender mobile",
              "buyer mobile", "user mobile", "isd mobile"),
    "message": ("message", "query", "enquiry", "inquiry", "requirement", "comments", "remarks", "query details", "qry info"),
    "property": ("property", "property details", "project", "project name", "listing", "listing title", "interested in", "regarding",
                 "property name", "property title", "cmpct labl"),
    "property_id": ("property id", "listing id", "prop id", "property code", "project id", "proj id", "prod id", "project code"),
    "enquiry_id": ("enquiry id", "inquiry id", "query id", "qry id", "lead id", "response id", "id"),
    "location": ("city", "location", "locality", "property location"),
    "budget": ("budget", "price", "expected price"),
}
_FIELD_BY_LABEL = {label: f for f, labels in _ALIASES.items() for label in labels}


@dataclass
class Enquiry:
    name: str | None = None
    email: str | None = None
    phone: str | None = None
    message: str | None = None
    property: str | None = None
    property_id: str | None = None
    enquiry_id: str | None = None
    location: str | None = None
    budget: str | None = None
    raw: dict = field(default_factory=dict)


def _label(s: str) -> str:
    s = re.sub(r"([a-z])([A-Z])", r"\1 \2", s)  # SenderMobile -> Sender Mobile
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", s.lower())).strip()


def _clean(v) -> str | None:
    v = re.sub(r"\s+", " ", str(v)).strip(" :-\t") if v is not None else ""
    return v or None


def _assign(e: Enquiry, label: str, value) -> bool:
    f = _FIELD_BY_LABEL.get(_label(label))
    v = _clean(value)
    if not f or not v:
        return False
    if getattr(e, f) is None:
        setattr(e, f, v)
    return True


# ---- parsing ------------------------------------------------------------------------------------------------------------

def looks_like_99acres(from_address: str, subject: str, text: str) -> bool:
    return from_address.lower().endswith(("@99acres.com", ".99acres.com")) or "99acres" in (subject or "").lower()


def parse_email(subject: str, text: str) -> Enquiry:
    """Pull an enquiry out of a 99acres response mail. Handles "Label: value" lines and HTML tables flattened to "Label\\nvalue"."""
    e = Enquiry(raw={"subject": subject})
    lines = [ln.strip() for ln in (text or "").splitlines()]
    i = 0
    while i < len(lines):
        ln = lines[i]
        m = re.match(r"^([A-Za-z][A-Za-z .\-/]{0,30}?)\s*[:\-–]\s*(.*)$", ln)
        if m and _label(m.group(1)) in _FIELD_BY_LABEL:
            value = m.group(2)
            if not value and i + 1 < len(lines):  # "Name:" with the value on the next line
                value, i = lines[i + 1], i + 1
            _assign(e, m.group(1), value)
        elif _label(ln) in _FIELD_BY_LABEL and i + 1 < len(lines) and lines[i + 1] and _label(lines[i + 1]) not in _FIELD_BY_LABEL:
            _assign(e, ln, lines[i + 1])  # table cell layout
            i += 1
        i += 1
    if e.email is None:
        m = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", text or "")
        if m and not m.group(0).lower().endswith("99acres.com"):
            e.email = m.group(0)
    if e.phone is None:
        m = re.search(r"(?:\+?91[\s-]*)?[6-9]\d{4}[\s-]?\d{5}\b", text or "")
        e.phone = m.group(0) if m else None
    if e.property is None:
        m = re.search(r"(?:response|enquiry|inquiry|interest)\s+(?:on|for)\s+(?:your\s+)?(?:property|project|listing)?[:\s]*(.+)", subject or "", re.I)
        e.property = _clean(m.group(1)) if m else None
    if e.property_id is None:
        m = re.search(r"\(\s*(?:ID|Property ID)\s*[:#]?\s*([A-Z0-9-]{5,})\s*\)", f"{subject}\n{text}", re.I)
        e.property_id = m.group(1) if m else None
    return e


def parse_xml(text: str) -> tuple[list[dict], dict | None]:
    """99acres speaks XML both when we pull and when it pushes. Returns (records, error) where each record is the flat
    {tag-or-attribute: text} of one response, e.g. {"QueryId": "...", "QryInfo": "...", "Name": "...", "Phone": "..."}."""
    text = (text or "").strip()
    if "<!doctype" in text[:2000].lower() or "<!entity" in text.lower():  # no DTDs: blocks entity-expansion bombs
        raise ValueError("XML with a DTD is not accepted")
    root = ElementTree.fromstring(text)
    error = None
    if str(root.get("ActionStatus", "")).lower() == "false" or root.find(".//ErrorCode") is not None:
        error = {"code": (root.findtext(".//ErrorCode") or "").strip(), "message": (root.findtext(".//Message") or root.findtext(".//ErrorMsg") or "").strip()}
    recs = root.findall(".//Resp") or root.findall(".//Lead") or root.findall(".//lead")
    if not recs and any(root.find(f".//{t}") is not None for t in ("QryId", "QueryId", "QryInfo", "Phone")):
        recs = [root]  # a single pushed enquiry: <Xml><QryId>..</QryId><Name>..</Name>…</Xml>
    out = []
    for r in recs:
        flat: dict = {}
        for el in r.iter():
            for k, v in el.attrib.items():
                flat.setdefault(k, v)
            if len(el) == 0 and el is not r and (el.text or "").strip():
                flat.setdefault(el.tag, el.text.strip())
        if flat:
            out.append(flat)
    return out, error


def parse_push(payload: dict) -> Enquiry:
    """A lead-push record. Field names vary by account set-up, so keys are matched by alias; nested dicts are flattened."""
    e = Enquiry(raw=payload)
    flat: dict = {}

    def walk(d, prefix=""):
        for k, v in d.items():
            if isinstance(v, dict):
                walk(v, f"{prefix}{k} ")
            elif not isinstance(v, list):
                flat.setdefault(f"{prefix}{k}", v)  # nested keys keep their parent: property.id -> "property id", not "id"

    walk(payload)
    for k, v in flat.items():
        _assign(e, k.replace("_", " "), v)
    return e


# ---- mapping onto a lead -----------------------------------------------------------------------------------------------

_CRORE, _LAKH = decimal.Decimal(10_000_000), decimal.Decimal(100_000)


def parse_amount(s: str | None) -> tuple[decimal.Decimal | None, decimal.Decimal | None]:
    """'₹ 1.25 Cr' -> (None, 12500000); '50 Lac - 1 Cr' -> (5000000, 10000000); '85,00,000' -> (None, 8500000)."""
    if not s:
        return None, None
    amounts = []
    for num, unit in re.findall(r"(\d[\d,]*(?:\.\d+)?)\s*(crores?|cr|lakhs?|lacs?|lac|l|k|thousand)?\b", s, re.I):
        n = decimal.Decimal(num.replace(",", ""))
        u = (unit or "").lower()
        n *= _CRORE if u.startswith("cr") else _LAKH if u.startswith("la") or u == "l" else decimal.Decimal(1000) if u in ("k", "thousand") else 1
        amounts.append(n.quantize(decimal.Decimal("1")))
    if not amounts:
        return None, None
    if len(amounts) == 1:
        return None, amounts[0]
    return min(amounts[:2]), max(amounts[:2])


def _requirement(text: str) -> dict:
    t = text.lower()
    out: dict = {}
    if m := re.search(r"(\d+(?:\.5)?)\s*bhk", t):
        out["bhk"] = f"{m.group(1)} BHK"
    for words, kind in ((("apartment", "flat", "bhk", "penthouse", "studio"), "apartment"), (("villa", "independent house", "bungalow", "kothi", "builder floor"), "villa"),
                        (("plot", "land"), "plot"), (("office",), "office"), (("shop", "showroom", "retail"), "shop")):
        if any(w in t for w in words):
            out["property_type"] = kind
            break
    if re.search(r"\b(for rent|on rent|rental|to rent|lease)\b", t):
        out["intent"] = "rent"
    elif re.search(r"\b(for sale|to buy|buy|purchase|resale)\b", t):
        out["intent"] = "buy"
    return out


def _split_name(name: str | None) -> tuple[str, str | None]:
    parts = (name or "").split()
    if not parts:
        return "99acres enquiry", None
    return parts[0][:100], (" ".join(parts[1:])[:100] or None)


def _phone(p: str | None) -> str | None:
    if not p:
        return None
    digits = re.sub(r"[^\d+]", "", p)
    return digits[:40] or None


def _match_project(workspace_id, text: str):
    if not text:
        return None
    t = text.lower()
    for pid, name in db.session.query(Project.id, Project.name).filter(Project.workspace_id == workspace_id, Project.deleted_at.is_(None)):
        if name and name.lower() in t:
            return pid
    return None


def _flag_repeat(lead: Lead) -> None:
    """The same buyer often enquires on several portals; point the reviewer at the existing lead instead of a silent duplicate."""
    digits = re.sub(r"\D", "", lead.phone or "")[-10:]
    conds = []
    if len(digits) == 10:
        conds.append(func.regexp_replace(func.coalesce(Lead.phone, ""), r"\D", "", "g").like(f"%{digits}"))
    if lead.email:
        conds.append(func.lower(Lead.email) == lead.email.lower())
    if not conds:
        return
    from sqlalchemy import or_

    other = db.session.query(Lead).filter(Lead.workspace_id == lead.workspace_id, Lead.id != lead.id, Lead.deleted_at.is_(None), or_(*conds)).order_by(Lead.created_at).first()
    if other is not None:
        lead.tags = sorted(set(lead.tags or []) | {"repeat enquiry"})
        lead.custom = {**(lead.custom or {}), "possible_duplicate_of": str(other.id), "possible_duplicate_source": other.source}


def ensure_pending_status(ws: Workspace) -> None:
    """Workspaces created before this status existed (or that edited their statuses) get it added after "new"."""
    statuses = list((ws.settings or {}).get("lead_statuses") or [])
    if any(s.get("key") == PENDING_STATUS["key"] for s in statuses):
        return
    at = next((i + 1 for i, s in enumerate(statuses) if s.get("key") == "new"), 0)
    statuses.insert(at, dict(PENDING_STATUS))
    ws.settings = {**(ws.settings or {}), "lead_statuses": statuses}


def _existing(ws_id, keys: list[str]):
    if not keys:
        return None
    return db.session.query(Lead).filter(Lead.workspace_id == ws_id, Lead.source == SOURCE, Lead.custom["intake_key"].astext.in_(keys)).first()


def intake(ws: Workspace, e: Enquiry, *, via: str, dedupe_key: str | None = None) -> tuple[Lead | None, bool]:
    """Create a lead from a parsed enquiry and hand it to a rep (or leave it awaiting review). Returns (lead, created); (None, False) if there is nobody to contact."""
    if not (e.phone or e.email):
        return None, False
    key, also = None, []
    if e.enquiry_id and via in ("push", "pull"):  # the same 99acres query id can arrive by push and by pull
        key, also = f"query:{e.enquiry_id}", [f"push:{e.enquiry_id}"]  # "push:" is how leads were keyed before pulling existed
    elif e.enquiry_id or dedupe_key:
        key = f"{via}:{e.enquiry_id or dedupe_key}"
    if key and (found := _existing(ws.id, [key, *also])) is not None:
        return found, False
    again = lead_dedupe.find(ws.id, _phone(e.phone)) if e.phone else None
    if again is not None:  # same number already in the CRM: add this enquiry to that lead instead of a second lead
        activities.log_activity("note", "Enquired again on 99acres", workspace_id=ws.id, lead_id=again.id, body=e.message, user_id=None,
                                data={"source": SOURCE, "via": via, "property": e.property})
        if again.owner_id:
            notifications.notify(ws.id, [again.owner_id], "new_lead", f"{again.name} enquired again on 99acres", (e.property or e.message or "")[:140] or None, f"/app/leads/{again.id}")
        return again, False
    ensure_pending_status(ws)
    first, last = _split_name(e.name)
    lo, hi = parse_amount(e.budget)
    req = _requirement(" ".join(filter(None, [e.property, e.message, e.raw.get("subject") if isinstance(e.raw.get("subject"), str) else None])))
    desc = "\n".join(filter(None, [e.message, f"Property: {e.property}" if e.property else None, f"Property ID: {e.property_id}" if e.property_id else None]))
    lead = Lead(workspace_id=ws.id, first_name=first, last_name=last, email=(e.email or "").lower()[:254] or None, phone=_phone(e.phone), source=SOURCE,
                status=PENDING_STATUS["key"], owner_id=None, tags=["99acres"], location=(e.location or "")[:160] or None, description=desc or None,
                budget_min=lo, budget_max=hi, project_id=_match_project(ws.id, f"{e.property or ''} {e.message or ''}"), **req,
                custom={"intake_key": key, "portal": SOURCE, "portal_via": via, "portal_property": e.property, "portal_property_id": e.property_id,
                        "portal_enquiry_id": e.enquiry_id, "portal_raw": e.raw})
    db.session.add(lead)
    db.session.flush()
    try:  # read the free-text requirement, tag brokers / spam and repeat buyers; never blocks the enquiry
        from app.services.ai import features

        with db.session.begin_nested():
            features.portal_cleanup(lead)
            _flag_repeat(lead)
    except Exception:
        log.exception("portal lead clean-up failed")
    from app.api.v1.leads import rescore

    rescore(lead)
    activities.log_activity("created", "Enquiry received from 99acres", workspace_id=ws.id, lead_id=lead.id, body=e.message, user_id=None,
                            data={"source": SOURCE, "via": via})
    audit.record("lead.created", entity_type="lead", entity_id=lead.id, workspace_id=ws.id, actor_type="system", actor_label="99acres",
                 summary=f"Lead “{lead.name}” received from 99acres")
    analytics.track("lead_created", {"via": f"99acres_{via}"}, workspace_id=ws.id)
    events.emit("lead.created", {"lead_id": str(lead.id), "name": lead.name, "email": lead.email, "status": lead.status, "source": SOURCE}, workspace_id=ws.id)
    owner = lead_routing.assign_new(ws, lead, via="99acres")
    if owner is None:  # review first, or nobody to give it to
        notifications.notify(ws.id, notifications.workspace_admins(ws.id), "new_lead", f"New 99acres enquiry to review: {lead.name}",
                             (e.property or e.message or "")[:140] or None, f"/app/leads/{lead.id}")
    else:
        u = db.session.get(User, owner)
        notifications.notify(ws.id, notifications.workspace_admins(ws.id), "new_lead", f"New 99acres enquiry: {lead.name}, given to {u.name if u else 'a teammate'}",
                             (e.property or e.message or "")[:140] or None, f"/app/leads/{lead.id}", exclude_user_id=owner)
    return lead, True


# ---- pulling from 99acres ---------------------------------------------------------------------------------------------

PROVIDER = "99acres"
PULL_URL = "https://www.99acres.com/99api/v1/getmy99Response/OeAuXClO43hwseaXEQ/uid/"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
MAX_WINDOW = dt.timedelta(days=7)  # 99acres answers at most 7 days per request
OVERLAP = dt.timedelta(minutes=30)  # re-read a little of the last window; query ids make repeats harmless
FIRST_SYNC = dt.timedelta(days=7)
EVERY = dt.timedelta(minutes=15)


class PortalError(Exception):
    def __init__(self, message: str, *, login: bool = False):
        super().__init__(message)
        self.login = login


def fetch(creds: dict, start: dt.datetime, end: dt.datetime) -> list[dict]:
    """One call to the 99acres responses API for [start, end] (at most 7 days). Raises PortalError with a message for the owner."""
    fmt = "%Y-%m-%d %H:%M:%S"
    q = ElementTree.Element("query")
    for tag, val in (("user_name", creds["username"]), ("pswd", creds["password"]), ("start_date", start.astimezone(IST).strftime(fmt)),
                     ("end_date", end.astimezone(IST).strftime(fmt))):
        ElementTree.SubElement(q, tag).text = val
    xml = "<?xml version='1.0'?>" + ElementTree.tostring(q, encoding="unicode")
    try:
        r = httpx.post(current_app.config.get("NINETYNINE_ACRES_PULL_URL") or PULL_URL, data={"xml": xml}, timeout=30)
    except httpx.HTTPError as e:
        raise PortalError(f"Couldn't reach 99acres ({type(e).__name__}). We'll try again on the next sync.") from e
    if r.status_code >= 500:
        raise PortalError(f"99acres is having trouble right now (HTTP {r.status_code}). We'll try again on the next sync.")
    try:
        records, error = parse_xml(r.text)
    except (ElementTree.ParseError, ValueError) as e:
        log.warning("99acres pull: unexpected reply %s %s", r.status_code, r.text[:300])
        raise PortalError(f"99acres sent back something we couldn't read (HTTP {r.status_code}). If this keeps happening, ask your 99acres "
                          "account manager to switch on API access for your account.") from e
    if error:
        msg = (error["message"] or f"error {error['code']}").rstrip(".") + "."
        login = bool(re.search(r"user|pass|login|credential|auth|invalid", msg, re.I))
        if re.search(r"no (record|response|data|lead)s?|not found", msg, re.I):
            return []  # some accounts answer an empty window with an "error"
        raise PortalError(f"99acres said: {msg}" + (" Check the username and password you use to log in to 99acres." if login else ""), login=login)
    return records


def verify(creds: dict) -> int:
    """Try the login on a short recent window. Returns how many responses it saw."""
    now = utcnow()
    return len(fetch(creds, now - dt.timedelta(days=1), now))


def get(ws_id) -> Integration | None:
    return integrations.get(ws_id, PROVIDER)


def sync(i: Integration, ws: Workspace) -> dict:
    """Fetch everything since the last sync (7-day windows), turn each response into a lead. Leaves status/last_error on `i`."""
    creds = integrations.get_creds(i)
    cfg = dict(i.config or {})
    now = utcnow()
    since = dt.datetime.fromisoformat(cfg["synced_until"]) - OVERLAP if cfg.get("synced_until") else now - FIRST_SYNC
    since = max(since, now - dt.timedelta(days=30))  # a long outage: don't walk back forever
    bind(ws)
    seen = created = skipped = 0
    try:
        while since < now:
            end = min(since + MAX_WINDOW, now)
            for rec in fetch(creds, since, end):
                seen += 1
                lead, new = intake(ws, parse_push(rec), via="pull")
                created += int(new)
                skipped += int(lead is None)
            cfg["synced_until"] = end.isoformat()
            since = end
    except PortalError as e:
        i.status, i.last_error = ("reconnect" if e.login else "error"), str(e)
        i.config = cfg
        return {"seen": seen, "created": created, "error": str(e)}
    result = {"seen": seen, "created": created, "skipped": skipped, "at": now.isoformat()}
    cfg["last_result"] = result
    i.config, i.status, i.last_error, i.last_synced_at = cfg, "connected", None, now
    return result


def sync_due() -> dict:
    """Celery beat / run-jobs: pull every connected 99acres account that hasn't synced in the last 15 minutes."""
    from app.core.tenant import tenant_scope

    now, done = utcnow(), {}
    rows = [(i.id, i.workspace_id) for i in db.session.query(Integration).filter(Integration.provider == PROVIDER, Integration.status.in_(("connected", "error")))
            if not i.last_synced_at or now - i.last_synced_at >= EVERY - dt.timedelta(minutes=1)]
    from app.services.features import ws_has

    for iid, wid in [(i, w) for i, w in rows if ws_has(w, "integrations")]:
        try:
            with tenant_scope(wid):
                i, ws = db.session.get(Integration, iid), db.session.get(Workspace, wid)
                done[str(wid)] = sync(i, ws)
                db.session.commit()
        except Exception as e:  # one workspace must never stop the others
            db.session.rollback()
            log.exception("99acres sync failed for %s", wid)
            done[str(wid)] = {"error": str(e)[:200]}
    return {"workspaces": len(rows), "created": sum(r.get("created", 0) for r in done.values())}


def bind(ws: Workspace) -> None:
    """Request globals the services above expect, for unauthenticated (webhook) requests."""
    g.workspace, g.user, g.permissions, g.features, g.member = ws, None, set(), set(), None
