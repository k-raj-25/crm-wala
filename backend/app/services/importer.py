"""CSV / Excel import: parse -> suggest mapping -> validate per row -> commit. Pure functions + a commit that writes in one transaction.
Projects have their own rules in project_import, flats and rental agreements in inventory_import.
Every column an export writes can be mapped here again, and each record type has a sample file (sample_csv)."""
from __future__ import annotations

import csv
import datetime as dt
import decimal
import io
import re
import uuid
from typing import Any

from flask import g
from pydantic import ValidationError
from sqlalchemy import func

from app.core.errors import ApiError, bad_request
from app.extensions import db
from app.models import Activity, Company, Contact, Deal, Lead, Pipeline, PipelineStage, Project
from app.models.base import utcnow
from app.schemas.crm import CompanyIn, ContactIn, DealIn, LeadIn
from app.services import custom_fields, lead_dedupe, lead_visibility, privacy
from app.services import import_utils as iu
from app.services import inventory_import, project_import

MAX_ROWS = 5000
MAX_BYTES = 10 * 1024 * 1024
OWNER = {"key": "owner", "label": "Owner", "hint": "Team member's email or name. Blank: you"}
SOCIALS = ("linkedin", "twitter", "facebook", "instagram", "whatsapp", "website")

FIELDS: dict[str, list[dict]] = {
    "leads": [
        {"key": "full_name", "label": "Full name", "hint": "Split into first/last"}, {"key": "first_name", "label": "First name", "required": True},
        {"key": "last_name", "label": "Last name"}, {"key": "email", "label": "Email"}, {"key": "phone", "label": "Phone"},
        {"key": "alternate_phone", "label": "Alternate phone"},
        {"key": "company_name", "label": "Company"}, {"key": "job_title", "label": "Job title"}, {"key": "source", "label": "Source"},
        {"key": "status", "label": "Status", "hint": "As in your lead statuses, e.g. new, contacted"}, OWNER,
        {"key": "location", "label": "Preferred areas", "hint": "Several? Separate with ;"}, {"key": "tags", "label": "Tags", "hint": "Comma separated"},
        {"key": "description", "label": "Notes"}, {"key": "intent", "label": "Looking to", "hint": "buy, rent, invest…"},
        {"key": "property_type", "label": "Property type", "hint": "flat, villa, plot…"}, {"key": "bhk", "label": "Size (BHK)"},
        {"key": "budget", "label": "Budget", "hint": "e.g. 80L - 1.2 Cr"}, {"key": "budget_min", "label": "Budget from"}, {"key": "budget_max", "label": "Budget up to"},
        {"key": "project", "label": "Project", "hint": "A project already in your CRM"},
        {"key": "next_follow_up_at", "label": "Next follow-up", "hint": "2026-12-31 or 31/12/2026 10:30"},
        {"key": "last_contacted_at", "label": "Last contacted", "hint": "2026-12-31 or 31/12/2026"}, {"key": "lost_reason", "label": "Lost reason"},
    ],
    "contacts": [
        {"key": "full_name", "label": "Full name", "hint": "Split into first/last"}, {"key": "first_name", "label": "First name", "required": True},
        {"key": "last_name", "label": "Last name"}, {"key": "email", "label": "Email"}, {"key": "phone", "label": "Phone"},
        {"key": "job_title", "label": "Job title"}, {"key": "company", "label": "Company", "hint": "Matched by name or created"}, OWNER,
        {"key": "location", "label": "Location"}, {"key": "tags", "label": "Tags"}, {"key": "description", "label": "Notes"},
        {"key": "social_linkedin", "label": "LinkedIn"}, {"key": "social_twitter", "label": "Twitter / X"}, {"key": "social_facebook", "label": "Facebook"},
        {"key": "social_instagram", "label": "Instagram"}, {"key": "social_whatsapp", "label": "WhatsApp link"}, {"key": "social_website", "label": "Website"},
        {"key": "last_contacted_at", "label": "Last contacted", "hint": "2026-12-31 or 31/12/2026"},
        {"key": "unsubscribed", "label": "Unsubscribed from email", "hint": "Yes or No"},
    ],
    "companies": [
        {"key": "name", "label": "Company name", "required": True}, {"key": "website", "label": "Website"}, {"key": "industry", "label": "Industry"},
        {"key": "size", "label": "Size"}, {"key": "location", "label": "Location"}, {"key": "annual_revenue", "label": "Annual revenue"},
        {"key": "phone", "label": "Phone"}, OWNER, {"key": "tags", "label": "Tags"}, {"key": "description", "label": "Notes"},
    ],
    "deals": [
        {"key": "name", "label": "Deal name", "required": True}, {"key": "company", "label": "Company"}, {"key": "contact_email", "label": "Lead email", "hint": "A lead already in your CRM"},
        {"key": "value", "label": "Value", "hint": "e.g. 1.2 Cr or 500000"}, {"key": "currency", "label": "Currency", "hint": "Left blank: INR"},
        {"key": "stage", "label": "Stage", "hint": "Matched by name"},
        {"key": "expected_close_date", "label": "Expected close", "hint": "YYYY-MM-DD"}, {"key": "priority", "label": "Priority", "hint": "low, medium, high, urgent"},
        {"key": "source", "label": "Source"}, OWNER, {"key": "project", "label": "Project", "hint": "A project already in your CRM"},
        {"key": "lost_reason", "label": "Lost reason", "hint": "For deals in a lost stage"},
        {"key": "tags", "label": "Tags"}, {"key": "description", "label": "Notes"},
    ],
    "projects": project_import.FIELDS,
    "units": inventory_import.FIELDS["units"],
    "rentals": inventory_import.FIELDS["rentals"],
}
# What must be mapped before a file can be checked: any one of each group
REQUIRED = {"leads": [("first_name", "full_name")], "contacts": [("first_name", "full_name")], "companies": [("name",)], "deals": [("name",)],
            "projects": [("name",)], "units": inventory_import.REQUIRED["units"], "rentals": inventory_import.REQUIRED["rentals"]}
ALIASES = {
    "full_name": ["name", "full name", "fullname", "contact name", "contact", "naam", "client name", "customer name", "buyer name"], "first_name": ["first name", "firstname", "given name", "first"],
    "last_name": ["last name", "lastname", "surname", "family name", "last"], "email": ["email address", "e-mail", "mail", "email id"],
    "phone": ["phone number", "mobile", "telephone", "tel", "cell", "contact number", "mobile no", "mobile number", "mob", "mob no", "phone no", "contact no", "whatsapp", "whatsapp number"], "company_name": ["company", "organization", "organisation", "account", "employer"],
    "alternate_phone": ["alternate number", "alternate mobile", "alt phone", "alt number", "alt mobile", "secondary phone", "phone 2", "mobile 2", "other number"],
    "company": ["company name", "organization", "organisation", "account"], "job_title": ["title", "job", "position", "designation", "role"],
    "source": ["lead source", "origin", "channel"], "status": ["lead status", "stage"], "location": ["city", "address", "country", "region", "area", "locality", "preferred location", "sector", "preferred area", "preferred areas", "areas", "locations", "preferred locations"],
    "tags": ["labels", "tag"], "description": ["notes", "note", "comments", "description", "remarks"], "name": ["deal name", "deal", "title", "company name", "account name"],
    "website": ["url", "site", "web", "domain"], "industry": ["sector", "vertical"], "size": ["employees", "company size", "team size"],
    "annual_revenue": ["revenue", "turnover"], "value": ["amount", "deal value", "deal amount", "price"], "stage": ["pipeline stage", "deal stage"],
    "expected_close_date": ["close date", "expected close", "closing date"], "contact_email": ["contact", "email"],
    "intent": ["requirement type", "purpose", "buy or rent", "looking for", "transaction", "looking to"], "property_type": ["property type", "type", "property"],
    "bhk": ["configuration", "config", "size", "bhk", "unit type", "bedrooms", "size bhk"], "budget": ["budget", "budget range", "price range", "price"],
    "budget_min": ["min budget", "budget min", "budget from"], "budget_max": ["max budget", "budget max", "budget to", "budget upto", "budget up to"],
    "owner": ["owner email", "assigned to", "assignee", "assigned", "agent", "sales rep", "sales person", "salesperson", "relationship manager", "rm", "handled by", "owner name"],
    "project": ["project name", "society", "society name", "building", "interested project"],
    "next_follow_up_at": ["next follow up", "follow up", "follow up date", "followup", "next call", "callback", "next action date"],
    "last_contacted_at": ["last contact", "last contacted on", "last called", "last call"], "lost_reason": ["reason lost", "loss reason", "why lost"],
    "social_linkedin": ["linkedin url", "linkedin profile"], "social_twitter": ["twitter", "x", "twitter x", "twitter url"], "social_facebook": ["facebook url"],
    "social_instagram": ["instagram url", "insta"], "social_whatsapp": ["whatsapp url"], "social_website": ["personal website"],
    "unsubscribed": ["unsubscribed", "opted out", "do not email", "email opt out"], "currency": ["curr"], "priority": ["deal priority"],
}


def _norm(h: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", h.lower().replace("_", " ").replace("-", " ")).strip()


def parse_file(data: bytes, filename: str | None = None) -> tuple[list[str], list[list[str]]]:
    """A CSV, or the first sheet of an Excel (.xlsx) workbook."""
    name = (filename or "").lower()
    if name.endswith(".xls"):
        raise bad_request("Old .xls files can't be read. In Excel, use Save As → Excel Workbook (.xlsx) or CSV.", "unsupported_file")
    if name.endswith((".xlsx", ".xlsm")) or data[:4] == b"PK\x03\x04":
        return parse_xlsx(data)
    return parse_csv(data)


def _cell(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, dt.datetime):
        return v.date().isoformat() if v.time() == dt.time() else v.isoformat(sep=" ", timespec="minutes")
    if isinstance(v, dt.date):
        return v.isoformat()
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def parse_xlsx(data: bytes) -> tuple[list[str], list[list[str]]]:
    from openpyxl import load_workbook

    if len(data) > MAX_BYTES:
        raise ApiError(413, "payload_too_large", "Files up to 10 MB are supported.")
    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:
        raise bad_request("That Excel file couldn't be opened. Save it again as .xlsx or CSV and retry.", "bad_xlsx") from None
    rows: list[list[str]] = []
    try:
        for r in wb.worksheets[0].iter_rows(values_only=True):
            cells = [_cell(v) for v in r[:200]]
            if any(cells):
                rows.append(cells)
            if len(rows) > MAX_ROWS + 1:
                raise ApiError(413, "too_many_rows", f"Import up to {MAX_ROWS:,} rows at a time. Split your file and import in batches.")
    finally:
        wb.close()
    width = max((max((i for i, c in enumerate(r) if c), default=-1) + 1 for r in rows), default=0)  # Excel often reports empty trailing columns
    rows = [r[:width] for r in rows]
    return _table(rows)


def parse_csv(data: bytes) -> tuple[list[str], list[list[str]]]:
    if len(data) > MAX_BYTES:
        raise ApiError(413, "payload_too_large", "CSV files up to 10 MB are supported.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    return _table(list(csv.reader(io.StringIO(text), dialect)))


def _table(rows: list[list[str]]) -> tuple[list[str], list[list[str]]]:
    rows = [r for r in rows if any(c.strip() for c in r)]
    if len(rows) < 2:
        raise bad_request("The file needs a header row and at least one data row.", "empty_csv")
    headers = [h.strip() or f"Column {i + 1}" for i, h in enumerate(rows[0])]
    body = rows[1:]
    if len(body) > MAX_ROWS:
        raise ApiError(413, "too_many_rows", f"Import up to {MAX_ROWS:,} rows at a time. Split your file and import in batches.")
    return headers, [r + [""] * (len(headers) - len(r)) for r in body]


def fields_for(entity: str) -> list[dict]:
    """The columns a file of this record type can have: the built-in ones, then the workspace's custom fields."""
    if entity == "projects":
        return project_import.fields()
    if entity in inventory_import.FIELDS:
        return FIELDS[entity]
    return FIELDS[entity] + iu.custom_fields_list(entity)


def suggest_mapping(entity: str, headers: list[str]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    used: set[str] = set()
    fields = [f["key"] for f in fields_for(entity)]
    labels = {f["key"]: f["label"] for f in fields_for(entity)}
    for key in fields:  # exact matches first: a column named like the field's key or label (what an export writes)
        for h in headers:
            if h not in used and _norm(h) in (_norm(key), _norm(labels[key])):
                mapping[key] = h
                used.add(h)
                break
    aliases = {**ALIASES, **project_import.ALIASES} if entity == "projects" else {**ALIASES, **inventory_import.ALIASES} if entity in inventory_import.FIELDS else ALIASES
    for key in fields:
        if key in mapping:
            continue
        for h in headers:
            if h not in used and _norm(h) in aliases.get(key, []):
                mapping[key] = h
                used.add(h)
                break
    if "full_name" in mapping and ("first_name" in mapping):
        del mapping["full_name"]
    return mapping


def missing_required(entity: str, mapping: dict[str, str]) -> list[str]:
    """Labels of the columns still to map (empty when the file can be checked)."""
    labels = {f["key"]: f["label"] for f in fields_for(entity)}
    return [" or ".join(labels[k] for k in group) for group in REQUIRED[entity] if not any(k in mapping for k in group)]


def _row_to_data(entity: str, mapping: dict[str, str], row: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for field, header in mapping.items():
        v = iu.clean_cell(row.get(header))
        if v is None or (isinstance(v, str) and not v.strip()):
            continue
        out[field] = v.strip() if isinstance(v, str) else v
    if "full_name" in out:
        full = out.pop("full_name")
        parts = full.split(None, 1)
        out.setdefault("first_name", parts[0])
        if len(parts) > 1:
            out.setdefault("last_name", parts[1])
    if "tags" in out and isinstance(out["tags"], str):
        out["tags"] = [t.strip() for t in re.split(r"[,;|]", out["tags"]) if t.strip()]
    if entity == "leads":
        _real_estate(out)
    elif out.get("phone"):
        from app.services.ai import extract

        out["phone"] = extract.normalize_phone(str(out["phone"]))
    for k in ("annual_revenue", "value"):
        if isinstance(out.get(k), str):
            out[k] = iu.money(out[k])
            if out[k] is None:
                out.pop(k)
    return out


def _real_estate(out: dict[str, Any]) -> None:
    """Clean what brokers' sheets actually contain: '85 lakh', '2bhk', 'Rent', '98765-43210'."""
    from app.services.ai import extract

    for k in ("phone", "alternate_phone"):
        if out.get(k):
            out[k] = extract.normalize_phone(str(out[k]))
    if "budget" in out:
        lo, hi = extract.parse_budget(str(out.pop("budget")))
        out.setdefault("budget_min", lo)
        out.setdefault("budget_max", hi)
    for k in ("budget_min", "budget_max"):
        if isinstance(out.get(k), str):
            vals = extract.money_values(out[k])
            out[k] = vals[0] if vals else None
        if out.get(k) is None:
            out.pop(k, None)
    if out.get("bhk"):
        out["bhk"] = extract.bhk(str(out["bhk"])) or (f"{out['bhk']} BHK" if str(out["bhk"]).strip().isdigit() else str(out["bhk"])[:20])
    if out.get("intent"):
        it = extract.intent(str(out["intent"])) or {"purchase": "buy", "sale": "buy", "resale": "buy", "lease": "rent", "investment": "invest"}.get(str(out["intent"]).lower().strip())
        if it:
            out["intent"] = it
        else:
            out.pop("intent")
    if out.get("property_type"):
        pt = extract.property_type(str(out["property_type"]))
        if pt:
            out["property_type"] = pt
        else:
            out.pop("property_type")


def _schema(entity: str):
    return {"leads": LeadIn, "contacts": ContactIn, "companies": CompanyIn, "deals": DealIn}[entity]


class _Ctx:
    """What a file's rows are checked against: the lead statuses, the deal stages, the team and the projects."""

    def __init__(self, entity: str, create_missing: bool = False) -> None:
        self.entity = entity
        self.create_missing = create_missing
        self.made: dict[str, uuid.UUID] = {}  # projects this import added (commit only), by lower-cased name
        self.lk = iu.Lookups()
        settings = (g.workspace.settings or {}).get("lead_statuses", [])
        self.statuses = {s["key"].lower(): s["key"] for s in settings}
        self.statuses.update({str(s.get("label", "")).lower(): s["key"] for s in settings if s.get("label")})
        self.stages: dict[str, PipelineStage] = {}
        if entity == "deals":
            for s in db.session.query(PipelineStage).join(Pipeline, Pipeline.id == PipelineStage.pipeline_id).filter(Pipeline.workspace_id == g.workspace.id, Pipeline.is_default.is_(True)):
                self.stages[s.name.lower()] = s


def _build(ctx: _Ctx, data: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], dict[str, str]]:
    """One row -> (fields for the record, the extras that aren't plain fields, the problems found)."""
    entity, errors = ctx.entity, {}
    d = dict(data)
    extras = {k: d.pop(k) for k in ("company", "contact_email", "stage") if k in d}
    custom = iu.custom_values(entity, d, errors)
    if custom:
        d["custom"] = custom
    socials = {k[7:]: d.pop(k) for k in [k for k in d if k.startswith("social_")]}
    if socials:
        d["socials"] = socials
    for key, fn, out in (("owner", ctx.lk.owner, "owner_id"), ("project", ctx.lk.project, "project_id")):
        if key in d:
            if key == "project" and ctx.create_missing and str(d[key]).strip() and str(d[key]).strip().lower() not in ctx.lk.projects:
                extras["_new_project"] = re.sub(r"\s+", " ", str(d.pop(key))).strip()[:200]  # made at commit; the row still imports
                continue
            try:
                d[out] = fn(d.pop(key))
            except ValueError as e:
                d.pop(key, None)
                errors[key] = str(e)
    if "unsubscribed" in d:
        try:
            extras["unsubscribed"] = iu.yes_no(str(d.pop("unsubscribed")))
        except ValueError as e:
            errors["unsubscribed"] = str(e)
    for k in ("next_follow_up_at", "last_contacted_at", "expected_close_date"):
        if isinstance(d.get(k), str):
            try:
                d[k] = iu.when(d[k], date_only=(k == "expected_close_date"))
            except ValueError as e:
                d.pop(k)
                errors[k] = str(e)
    for k in ("priority", "status", "intent"):
        if isinstance(d.get(k), str):
            d[k] = d[k].lower()
    if entity == "leads" and d.get("status"):
        key = ctx.statuses.get(d["status"].lower())
        if key is None:
            errors["status"] = f"Unknown status “{d['status']}”"
        else:
            d["status"] = key
    if entity == "deals":
        if d.get("currency"):
            d["currency"] = str(d["currency"]).upper()
        if extras.get("stage") and extras["stage"].lower() not in ctx.stages:
            errors["stage"] = f"Unknown stage “{extras['stage']}”"
    try:
        _schema(entity).model_validate(d)
    except ValidationError as e:
        for err in e.errors():
            errors.setdefault(str(err["loc"][0]) if err["loc"] else "_", err["msg"].removeprefix("Value error, "))
    return d, extras, errors


def validate_rows(entity: str, mapping: dict[str, str], rows: list[dict], *, create_missing: bool = False) -> dict:
    if entity == "projects":
        return project_import.validate(mapping, rows)
    if entity in inventory_import.FIELDS:
        return inventory_import.validate(entity, mapping, rows, create_missing)
    ctx = _Ctx(entity, create_missing)
    new_projects: dict[str, str] = {}
    existing_emails: set[str] = set()
    existing_names: set[str] = set()
    model = {"leads": Lead, "contacts": Contact}.get(entity)
    if model is not None:
        existing_emails = {e.lower() for (e,) in db.session.query(model.email).filter(model.workspace_id == g.workspace.id, model.deleted_at.is_(None), model.email.isnot(None))}
    if entity == "companies":
        existing_names = {n.lower() for (n,) in db.session.query(Company.name).filter(Company.workspace_id == g.workspace.id, Company.deleted_at.is_(None))}
    lead_phones: set[str] = lead_dedupe.duplicate_keys(g.workspace.id) if entity == "leads" else set()
    errors, valid, seen = [], 0, set()
    for i, raw in enumerate(rows):
        data = _row_to_data(entity, mapping, raw)
        _, row_extras, row_errors = _build(ctx, data)
        if (np := row_extras.get("_new_project")) and not row_errors:
            new_projects.setdefault(np.lower(), np)
            errors.append({"row": i, "field": "project", "message": f"“{np}” isn't in your CRM yet. It will be added and the row imported", "severity": "info", "value": np})
        dup = False
        email = (data.get("email") or "").lower()
        if email and model is not None and not row_errors.get("email"):
            dup = email in existing_emails or email in seen
            seen.add(email)
        if entity == "companies" and data.get("name"):
            nm = data["name"].lower()
            dup = nm in existing_names or nm in seen
            seen.add(nm)
        if entity == "leads" and not row_errors.get("phone") and (pk := lead_dedupe.key_of(data.get("phone"))):
            if pk in lead_phones:  # in the CRM already, or earlier in this file
                errors.append({"row": i, "field": "phone", "message": f"{lead_dedupe.MESSAGE} (in your CRM or earlier in this file), so this row is skipped",
                               "severity": "warning", "value": privacy.mask_value(data.get("phone")), "phone_duplicate": True})
            elif not row_errors:
                lead_phones.add(pk)
        for field, msg in row_errors.items():
            errors.append({"row": i, "field": field, "message": msg, "value": data.get(field)})
        if not row_errors:
            valid += 1
        if dup:
            what = "name" if entity == "companies" else "email"
            errors.append({"row": i, "field": "name" if entity == "companies" else "email", "message": f"Duplicate {what} — already exists in your CRM or earlier in this file",
                           "severity": "warning", "value": data.get("name") if entity == "companies" else email})
    out = {"total": len(rows), "valid": valid, "errors": errors}
    if new_projects:
        out["new_projects"] = sorted(new_projects.values())
    return out


def commit(entity: str, mapping: dict[str, str], rows: list[dict], *, skip_duplicates: bool = True, create_missing: bool = False) -> dict:
    if entity == "projects":
        return project_import.commit(mapping, rows, skip_duplicates=skip_duplicates)
    if entity in inventory_import.FIELDS:
        return inventory_import.commit(entity, mapping, rows, skip_duplicates=skip_duplicates, create_missing=create_missing)
    result = validate_rows(entity, mapping, rows, create_missing=create_missing)
    bad_rows = {e["row"] for e in result["errors"] if e.get("severity") is None}
    dup_rows = {e["row"] for e in result["errors"] if e.get("severity") == "warning"}
    phone_dup_rows = {e["row"] for e in result["errors"] if e.get("phone_duplicate")}  # never imported, whatever the skip setting
    ws = g.workspace.id
    ctx = _Ctx(entity, create_missing)
    projects_created = 0
    created = skipped = 0
    lead_ids: list = []
    now = utcnow()
    company_cache: dict[str, uuid.UUID] = {}
    default_pipeline = None
    stages: dict[str, PipelineStage] = {}
    first_stage = None
    if entity == "deals":
        default_pipeline = db.session.query(Pipeline).filter_by(workspace_id=ws, is_default=True, deleted_at=None).first()
        sl = db.session.query(PipelineStage).filter_by(pipeline_id=default_pipeline.id).order_by(PipelineStage.position).all()
        stages = {s.name.lower(): s for s in sl}
        first_stage = sl[0]

    def company_id_for(name: str | None):
        if not name:
            return None
        key = name.lower()
        if key in company_cache:
            return company_cache[key]
        c = db.session.query(Company).filter(Company.workspace_id == ws, Company.deleted_at.is_(None), func.lower(Company.name) == key).first()
        if c is None:
            c = Company(workspace_id=ws, name=name, owner_id=g.user.id)
            db.session.add(c)
            db.session.flush()
        company_cache[key] = c.id
        return c.id

    for i, raw in enumerate(rows):
        if i in bad_rows or i in phone_dup_rows or (skip_duplicates and i in dup_rows):
            skipped += 1
            continue
        d, extras, _ = _build(ctx, _row_to_data(entity, mapping, raw))
        if np := extras.pop("_new_project", None):
            pid = ctx.made.get(np.lower())
            if pid is None:
                proj = Project(workspace_id=ws, owner_id=g.user.id, name=np, country="India")
                db.session.add(proj)
                db.session.add(Activity(workspace_id=ws, type="created", title=f"Project added by an import: {np}"[:300], user_id=g.user.id, occurred_at=now))
                db.session.flush()
                pid = ctx.made[np.lower()] = proj.id
                projects_created += 1
            d["project_id"] = pid
        if entity == "leads":
            from app.api.v1.leads import rescore

            data = LeadIn.model_validate(d).model_dump(exclude_unset=True)
            # A mapped "Source" column is already in data; fall back to "import" only when it's blank.
            data["source"] = data.get("source") or "import"
            obj = Lead(**{"workspace_id": ws, "owner_id": g.user.id, **data})
            obj.converted_at = now if obj.status == "converted" else None  # a list of past clients
            db.session.add(obj)
            db.session.flush()
            rescore(obj)
            lead_ids.append(obj.id)
            db.session.add(Activity(workspace_id=ws, type="created", title="Lead imported from CSV", lead_id=obj.id, user_id=g.user.id, occurred_at=now))
        elif entity == "contacts":
            data = ContactIn.model_validate(d).model_dump(exclude_unset=True)
            obj = Contact(**{"workspace_id": ws, "owner_id": g.user.id, "company_id": company_id_for(extras.get("company")), **data})
            obj.unsubscribed = bool(extras.get("unsubscribed"))
            db.session.add(obj)
            db.session.flush()
            db.session.add(Activity(workspace_id=ws, type="created", title="Flat owner imported from CSV", contact_id=obj.id, company_id=obj.company_id, user_id=g.user.id, occurred_at=now))
        elif entity == "companies":
            from app.api.v1.companies import domain_of

            data = CompanyIn.model_validate(d).model_dump(exclude_unset=True)
            obj = Company(**{"workspace_id": ws, "owner_id": g.user.id, "domain": domain_of(data.get("website")), **data})
            db.session.add(obj)
            db.session.flush()
            db.session.add(Activity(workspace_id=ws, type="created", title="Company imported from CSV", company_id=obj.id, user_id=g.user.id, occurred_at=now))
        else:
            from app.api.v1.deals import apply_stage, sync_lead

            cname, cemail, sname = extras.get("company"), extras.get("contact_email"), extras.get("stage")
            data = DealIn.model_validate(d).model_dump(exclude_unset=True)
            lead = lead_visibility.apply(db.session.query(Lead)).filter(Lead.workspace_id == ws, Lead.deleted_at.is_(None), func.lower(Lead.email) == cemail.lower()).first() if cemail else None
            stage = stages.get((sname or "").lower(), first_stage)
            fields = {k: v for k, v in data.items() if k not in ("probability", "pipeline_id", "stage_id", "company_id", "lead_id")}
            obj = Deal(**{"workspace_id": ws, "owner_id": g.user.id, "pipeline_id": default_pipeline.id, "stage_id": stage.id,
                          "company_id": company_id_for(cname), "lead_id": lead.id if lead else None, **fields})
            apply_stage(obj, stage)
            db.session.add(obj)
            db.session.flush()
            db.session.add(Activity(workspace_id=ws, type="created", title=f"Deal imported into {stage.name}", deal_id=obj.id, company_id=obj.company_id, lead_id=obj.lead_id, user_id=g.user.id, occurred_at=now))
            sync_lead(obj)
        created += 1
    if lead_ids:
        from app.services import auto_welcome

        auto_welcome.queue_import(ws, lead_ids)
    result.update(created=created, skipped=skipped, projects_created=projects_created)
    return result


# ---- sample files -------------------------------------------------------------------------------------------------

def sample_csv(entity: str) -> str:
    """A CSV with every column of this record type (the workspace's custom fields too) and three realistic example rows.
    Names of owners, projects, stages and statuses are taken from this workspace, so the rows pass the check."""
    fields = [f for f in fields_for(entity) if f["key"] != "full_name"]
    ex = _examples(entity)
    custom = {f"custom.{c.key}": c for c in custom_fields.definitions(g.workspace.id, iu.CUSTOM_ENTITY[entity])} if entity in iu.CUSTOM_ENTITY else {}
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow([f["label"] for f in fields])
    for row in ex:
        w.writerow([row.get(f["key"]) if f["key"] in row else (iu.custom_example(custom[f["key"]]) if f["key"] in custom else "") for f in fields])
    return out.getvalue()


def _examples(entity: str) -> list[dict]:
    """Three example rows per record type, by field key."""
    me = g.user.email
    statuses = list(dict.fromkeys(s["key"] for s in (g.workspace.settings or {}).get("lead_statuses", []))) or ["new"]
    ctx = _Ctx("deals")
    stage_names = [s.name for s in sorted(ctx.stages.values(), key=lambda s: s.position)] or ["Proposal"]
    pick = lambda xs, i: xs[i % len(xs)]  # noqa: E731
    project_name = db.session.query(Project.name).filter(Project.workspace_id == g.workspace.id, Project.deleted_at.is_(None)).order_by(Project.created_at).limit(1).scalar() or "Green Meadows"
    if entity == "leads":
        return [
            {"first_name": "Asha", "last_name": "Rao", "email": "asha.rao@example.com", "phone": "+91 98765 43210", "company_name": "Infosys", "job_title": "Engineer",
             "source": "99acres", "status": pick(statuses, 0), "owner": me, "location": "Baner; Wakad", "tags": "hot, first-time buyer", "description": "Wants a ready-to-move flat near the IT park",
             "intent": "buy", "property_type": "apartment", "bhk": "3 BHK", "budget_min": "8000000", "budget_max": "12000000", "project": project_name,
             "next_follow_up_at": "2026-12-05 11:00", "last_contacted_at": "2026-11-20", "lost_reason": ""},
            {"first_name": "Vikram", "last_name": "Singh", "email": "vikram.singh@example.com", "phone": "+91 91234 56789", "company_name": "", "job_title": "Business owner",
             "source": "Facebook", "status": pick(statuses, 1), "owner": me, "location": "Hinjewadi", "tags": "investor", "description": "Looking for a 2 BHK to rent out",
             "intent": "invest", "property_type": "apartment", "bhk": "2 BHK", "budget_min": "5000000", "budget_max": "7500000", "project": "",
             "next_follow_up_at": "05/12/2026", "last_contacted_at": "", "lost_reason": ""},
            {"first_name": "Meera", "last_name": "Iyer", "email": "", "phone": "+91 99887 76655", "company_name": "", "job_title": "", "source": "Walk-in", "status": pick(statuses, 2),
             "owner": "", "location": "Kothrud", "tags": "", "description": "Rent a 2 BHK for 11 months", "intent": "rent", "property_type": "apartment", "bhk": "2 BHK",
             "budget_min": "30000", "budget_max": "40000", "project": "", "next_follow_up_at": "", "last_contacted_at": "", "lost_reason": ""},
        ]
    if entity == "contacts":
        return [
            {"first_name": "Rohan", "last_name": "Mehta", "email": "rohan.mehta@example.com", "phone": "+91 98200 11223", "job_title": "Director", "company": "Mehta Constructions",
             "owner": me, "location": "Pune", "tags": "owner, vip", "description": "Owns two flats in Baner", "social_linkedin": "https://linkedin.com/in/rohan-mehta",
             "social_twitter": "", "social_facebook": "", "social_instagram": "", "social_whatsapp": "https://wa.me/919820011223", "social_website": "https://mehta.example.com",
             "last_contacted_at": "2026-11-10", "unsubscribed": "No"},
            {"first_name": "Sneha", "last_name": "Kulkarni", "email": "sneha.k@example.com", "phone": "+91 98500 33445", "job_title": "Architect", "company": "Studio K",
             "owner": "", "location": "Pune", "tags": "partner", "description": "Refers clients", "social_linkedin": "", "social_twitter": "https://x.com/snehak", "social_facebook": "",
             "social_instagram": "https://instagram.com/studiok", "social_whatsapp": "", "social_website": "", "last_contacted_at": "", "unsubscribed": "No"},
            {"first_name": "Imran", "last_name": "Shaikh", "email": "", "phone": "+91 97300 55667", "job_title": "", "company": "", "owner": "", "location": "Mumbai", "tags": "",
             "description": "", "social_linkedin": "", "social_twitter": "", "social_facebook": "", "social_instagram": "", "social_whatsapp": "", "social_website": "",
             "last_contacted_at": "", "unsubscribed": "Yes"},
        ]
    if entity == "companies":
        return [
            {"name": "Mehta Constructions", "website": "https://mehta.example.com", "industry": "Construction", "size": "51-200", "location": "Pune", "annual_revenue": "250000000",
             "phone": "+91 20 4000 1000", "owner": me, "tags": "builder", "description": "Local builder, three live projects"},
            {"name": "Studio K Architects", "website": "https://studiok.example.com", "industry": "Architecture", "size": "11-50", "location": "Pune", "annual_revenue": "40000000",
             "phone": "+91 20 4000 2000", "owner": "", "tags": "partner", "description": ""},
            {"name": "Sharma Home Loans", "website": "", "industry": "Finance", "size": "1-10", "location": "Mumbai", "annual_revenue": "", "phone": "", "owner": "", "tags": "", "description": "Preferred loan partner"},
        ]
    if entity == "deals":
        return [
            {"name": "3 BHK booking - Asha Rao", "company": "Infosys", "contact_email": "asha.rao@example.com", "value": "11500000", "currency": "INR", "stage": pick(stage_names, 1),
             "expected_close_date": "2026-12-20", "priority": "high", "source": "99acres", "owner": me, "project": project_name, "lost_reason": "", "tags": "resale", "description": "Token paid, loan in process"},
            {"name": "Rent - Meera Iyer", "company": "", "contact_email": "", "value": "35000", "currency": "INR", "stage": pick(stage_names, 0), "expected_close_date": "2026-12-01",
             "priority": "medium", "source": "Walk-in", "owner": "", "project": "", "lost_reason": "", "tags": "", "description": "11-month agreement"},
            {"name": "Plot - Vikram Singh", "company": "", "contact_email": "", "value": "1.2 Cr", "currency": "", "stage": pick(stage_names, 2), "expected_close_date": "", "priority": "low",
             "source": "Facebook", "owner": "", "project": "", "lost_reason": "", "tags": "", "description": ""},
        ]
    if entity == "projects":
        return [
            {"name": "Green Meadows", "developer": "Acme Builders", "kind": "residential", "stage": "under construction", "country": "India", "state": "Maharashtra", "city": "Pune",
             "region": "West Pune", "locality": "Baner", "sector": "", "address": "Survey 12, Baner Road", "rera_id": "P52100012345", "possession_date": "Dec 2027",
             "amenities": "Pool; Gym; Clubhouse", "sizes": "2 BHK - 1200; 3 BHK - 1650", "video_url": "https://youtu.be/your-video", "tags": "premium", "description": "Two towers by the river",
             "towers": "A; B", "floors": "G+12", "units_per_floor": "4", "unit_bhk": "3 BHK", "unit_area": "1650", "unit_price": "1.2 Cr"},
            {"name": "Green Meadows", "towers": "C", "floors": "G+20", "units_per_floor": "6", "unit_bhk": "4 BHK", "unit_area": "2400", "unit_price": "2.5 Cr"},
            {"name": "Sky Plots", "developer": "Sky Realty", "kind": "plotted", "stage": "upcoming", "country": "India", "state": "Maharashtra", "city": "Nashik", "locality": "Gangapur Road",
             "possession_date": "2028", "amenities": "Gated; Garden", "description": "Gated plotted layout"},
        ]
    return inventory_import.examples(entity, project_name)

