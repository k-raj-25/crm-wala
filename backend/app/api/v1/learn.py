"""Learn & Grow: the team's training videos (Employee Training), learning resources (Real Estate Learning) and notes about
societies (Society Knowledge). Builders also sits in Learn & Grow in the menu, but keeps its own API (companies.py).

Everyone in the company can watch and read; people with `learn.manage` (the owner, by default) add, edit, order and remove.
An item can be meant for some roles only (`audience`); managers of the content always see everything.
Inside a training workspace the items, and the ticks for what was finished, come from the company's own workspace."""
from __future__ import annotations

import uuid
from typing import Literal

from flask import Blueprint, current_app, g, request
from pydantic import Field
from sqlalchemy import func

from app.core.auth import protect
from app.core.permissions import has_permission
from app.core.errors import ApiError, bad_request, forbidden, not_found
from app.core.responses import created, ok
from app.core.tenant import bypass_scope
from app.extensions import db, limiter
from app.models import FileAsset, LearnItem, LearnProgress, Project, Role, User, WorkspaceMember
from app.schemas.common import Schema, parse
from app.services import audit, learn_library, storage

bp = Blueprint("learn", __name__, url_prefix="/api/v1/learn")

SECTIONS = ("training", "library", "society")
KINDS = ("video", "link", "article", "file")
VIDEO_MIME = {"video/mp4", "video/webm", "video/quicktime", "video/x-m4v", "audio/mpeg", "audio/mp4", "audio/x-m4a"}
# Suggested categories; the owner can type any other.
CATEGORIES = {
    "training": ["Getting started", "Calling and follow-ups", "Site visits", "Closing deals", "Using the CRM", "For assistants"],  # videos only
    "library": list(learn_library.CATEGORIES),
    "society": ["How to judge a society", "Locations and areas", "Society notes"],
}


class ItemIn(Schema):
    section: Literal["training", "library", "society"]
    title: str = Field(min_length=1, max_length=200)
    kind: Literal["video", "link", "article", "file"] = "video"
    category: str | None = Field(default=None, max_length=80)
    description: str | None = Field(default=None, max_length=4000)
    url: str | None = Field(default=None, max_length=1000)
    body: str | None = Field(default=None, max_length=50_000)
    project_id: uuid.UUID | None = None
    audience: list[str] = Field(default_factory=list, max_length=20)
    minutes: int | None = Field(default=None, ge=0, le=1000)


class ItemPatch(Schema):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    kind: Literal["video", "link", "article", "file"] | None = None
    category: str | None = Field(default=None, max_length=80)
    description: str | None = Field(default=None, max_length=4000)
    url: str | None = Field(default=None, max_length=1000)
    body: str | None = Field(default=None, max_length=50_000)
    project_id: uuid.UUID | None = None
    audience: list[str] | None = Field(default=None, max_length=20)
    minutes: int | None = Field(default=None, ge=0, le=1000)
    remove_file: bool = False  # e.g. a video that was uploaded is now a YouTube link


class OrderIn(Schema):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=500)


class DoneIn(Schema):
    done: bool = True


# ---- helpers ----------------------------------------------------------------------------

def _home_id() -> uuid.UUID:
    """The company's workspace: a training workspace reads the company's lessons."""
    return g.workspace.sandbox_of or g.workspace.id


def _can_manage() -> bool:
    return not g.workspace.sandbox_of and has_permission(g.permissions, "learn.manage")


def _manager_only() -> None:
    if g.workspace.sandbox_of:
        raise forbidden("Lessons are added from the company's CRM, not a training workspace.", "training_workspace")
    if not has_permission(g.permissions, "learn.manage"):
        raise forbidden("Only the owner (or someone they allow) can add or change Learn & Grow content.", "learn_manage")


def _role_key() -> str | None:
    return g.member.role.key if getattr(g, "member", None) is not None and g.member.role else None


def _clean_url(v: str | None) -> str | None:
    v = (v or "").strip()
    if not v:
        return None
    if not v.lower().startswith(("http://", "https://")):
        v = "https://" + v
    return v


def _clean_audience(v: list[str]) -> list[str]:
    return sorted({a.strip()[:40] for a in v if a and a.strip() and a.strip() != "everyone"})


def _query(section: str | None = None):
    q = db.session.query(LearnItem).filter(LearnItem.workspace_id == _home_id())
    if section:
        q = q.filter(LearnItem.section == section)
    if not _can_manage():
        role = _role_key()
        q = q.filter((func.cardinality(LearnItem.audience) == 0) | (LearnItem.audience.any(role or "")))
    return q


def _get(iid: uuid.UUID) -> LearnItem:
    with bypass_scope():
        it = _query().filter(LearnItem.id == iid).one_or_none()
    if it is None:
        raise not_found("Lesson")
    return it


def _views(rows: list[LearnItem]) -> list[dict]:
    ids = [r.id for r in rows]
    manage = _can_manage()
    with bypass_scope():
        mine = {i for (i,) in db.session.query(LearnProgress.item_id).filter(LearnProgress.item_id.in_(ids), LearnProgress.user_id == g.user.id)} if ids else set()
        counts = dict(db.session.query(LearnProgress.item_id, func.count()).filter(LearnProgress.item_id.in_(ids)).group_by(LearnProgress.item_id).all()) if ids and manage else {}
        files = {f.id: f for f in db.session.query(FileAsset).filter(FileAsset.id.in_([r.file_id for r in rows if r.file_id]), FileAsset.deleted_at.is_(None))} if any(r.file_id for r in rows) else {}
        projects = dict(db.session.query(Project.id, Project.name).filter(Project.id.in_([r.project_id for r in rows if r.project_id]))) if any(r.project_id for r in rows) else {}
        names = dict(db.session.query(User.id, User.name).filter(User.id.in_([r.created_by for r in rows if r.created_by]))) if any(r.created_by for r in rows) else {}
    out = []
    for r in rows:
        f = files.get(r.file_id) if r.file_id else None
        out.append({
            "id": str(r.id), "section": r.section, "category": r.category, "title": r.title, "description": r.description, "kind": r.kind,
            "url": r.url, "body": r.body, "project_id": str(r.project_id) if r.project_id else None, "project_name": projects.get(r.project_id),
            "audience": r.audience or [], "minutes": r.minutes, "position": r.position,
            "file": {"id": str(f.id), "name": f.filename, "mime": f.mime_type, "size": f.size_bytes} if f else None,
            "done": r.id in mine, "done_count": counts.get(r.id, 0) if manage else None,
            "starter": r.created_by is None and r.section == "library", "created_by_name": names.get(r.created_by), "created_at": r.created_at.isoformat(), "updated_at": r.updated_at.isoformat(),
        })
    return out


def _active_members() -> int:
    with bypass_scope():
        return db.session.query(func.count(WorkspaceMember.id)).filter(WorkspaceMember.workspace_id == _home_id(), WorkspaceMember.status == "active").scalar() or 0


# ---- reading ----------------------------------------------------------------------------

@bp.get("/overview")
@protect()
def overview():
    """The Learn & Grow front page: progress in each section, the next videos to watch, what was added lately, the
    categories of Real Estate Learning, and (for people who manage the content) how far each person in the team has got."""
    learn_library.ensure_starter(g.workspace)
    home = _home_id()
    with bypass_scope():
        rows = _query().order_by(LearnItem.position, LearnItem.created_at).all()
        mine = {i for (i,) in db.session.query(LearnProgress.item_id).filter(LearnProgress.workspace_id == home, LearnProgress.user_id == g.user.id)}
    out = {s_: {"total": 0, "done": 0, "minutes": 0, "minutes_left": 0} for s_ in SECTIONS}
    cats: dict[str, dict] = {}
    for r in rows:
        o = out[r.section]
        o["total"] += 1
        o["minutes"] += r.minutes or 0
        if r.id in mine:
            o["done"] += 1
        else:
            o["minutes_left"] += r.minutes or 0
        if r.section == "library":
            c = cats.setdefault(r.category or "Other", {"name": r.category or "Other", "total": 0, "done": 0})
            c["total"] += 1
            c["done"] += 1 if r.id in mine else 0
    order = {c: n for n, c in enumerate(CATEGORIES["library"])}
    up_next = [r for r in rows if r.section == "training" and r.id not in mine][:4]
    recent = sorted([r for r in rows if r.created_by is not None], key=lambda r: r.created_at, reverse=True)[:6]
    views = {v["id"]: v for v in _views(list({r.id: r for r in up_next + recent}.values()))}
    data = {
        "sections": out, "can_manage": _can_manage(),
        "up_next": [views[str(r.id)] for r in up_next], "recent": [views[str(r.id)] for r in recent],
        "library_categories": sorted(cats.values(), key=lambda c: (order.get(c["name"], 99), c["name"])),
        "society_notes": out["society"]["total"],
    }
    if _can_manage():
        data["team"] = _team_progress(rows)
    return ok(data)


def _team_progress(rows: list[LearnItem]) -> list[dict]:
    """Each active member: training videos and learning items finished, out of what their role can see, and when they last finished one."""
    members = (db.session.query(User.id, User.name, Role.key, Role.name).join(WorkspaceMember, WorkspaceMember.user_id == User.id)
               .join(Role, Role.id == WorkspaceMember.role_id)
               .filter(WorkspaceMember.workspace_id == g.workspace.id, WorkspaceMember.status == "active").order_by(User.name).all())
    done: dict = {}
    last: dict = {}
    for uid, iid, at in db.session.query(LearnProgress.user_id, LearnProgress.item_id, LearnProgress.completed_at).filter(LearnProgress.workspace_id == g.workspace.id):
        done.setdefault(uid, set()).add(iid)
        last[uid] = max(last.get(uid, at), at)
    out = []
    for uid, name, role_key, role_name in members:
        seen = [r for r in rows if r.section in ("training", "library") and (role_key == "owner" or not r.audience or role_key in r.audience)]
        mine = done.get(uid, set())
        t = [r for r in seen if r.section == "training"]
        lib = [r for r in seen if r.section == "library"]
        out.append({"user_id": str(uid), "name": name, "role": role_name,
                    "training_done": sum(1 for r in t if r.id in mine), "training_total": len(t),
                    "library_done": sum(1 for r in lib if r.id in mine), "library_total": len(lib),
                    "last_at": last[uid].isoformat() if uid in last else None})
    return out


@bp.get("/items")
@protect()
def items():
    """Items of one section in the owner's order. `project_id` narrows Society Knowledge to one society."""
    section = request.args.get("section")
    if section not in SECTIONS:
        raise bad_request("Choose a section: training, library or society")
    if section == "library":
        learn_library.ensure_starter(g.workspace)
    with bypass_scope():
        q = _query(section)
        if request.args.get("project_id"):
            try:
                q = q.filter(LearnItem.project_id == uuid.UUID(request.args["project_id"]))
            except ValueError:
                raise bad_request("Invalid project_id")
        rows = q.order_by(LearnItem.position, LearnItem.created_at).all()
    used = sorted({r.category for r in rows if r.category})
    cats = CATEGORIES[section] + [c for c in used if c not in CATEGORIES[section]]
    return ok(_views(rows), {"categories": cats, "can_manage": _can_manage(), "members": _active_members() if _can_manage() else None})


@bp.get("/items/<uuid:iid>/progress")
@protect()
def progress(iid):
    """Who in the team has finished this item, and who hasn't yet. For the people who manage the content."""
    if not _can_manage():
        raise forbidden("Only the owner can see the team's progress.", "learn_manage")
    it = _get(iid)
    done = dict(db.session.query(LearnProgress.user_id, LearnProgress.completed_at).filter(LearnProgress.item_id == it.id).all())
    members = (db.session.query(User.id, User.name, WorkspaceMember.role_id).join(WorkspaceMember, WorkspaceMember.user_id == User.id)
               .filter(WorkspaceMember.workspace_id == g.workspace.id, WorkspaceMember.status == "active").order_by(User.name).all())
    return ok([{"user_id": str(u), "name": n, "done_at": done[u].isoformat() if u in done else None} for u, n, _ in members])


@bp.get("/items/<uuid:iid>/file")
@protect(allow_restricted=True)
def file_url(iid):
    """A short-lived link to play or download the uploaded video or document."""
    it = _get(iid)
    with bypass_scope():
        fa = db.session.get(FileAsset, it.file_id) if it.file_id else None
    if fa is None or fa.deleted_at is not None:
        raise not_found("File")
    return ok({"url": storage.get_storage().signed_url(fa.storage_key, fa.filename, expires=3600), "mime": fa.mime_type, "name": fa.filename})


# ---- finishing --------------------------------------------------------------------------

@bp.post("/items/<uuid:iid>/done")
@protect(allow_restricted=True)
def mark_done(iid):
    """Tick (or untick) an item as watched / read. Kept in the company's workspace."""
    d = parse(DoneIn)
    it = _get(iid)
    with bypass_scope():
        row = db.session.query(LearnProgress).filter_by(item_id=it.id, user_id=g.user.id).one_or_none()
        if d.done and row is None:
            db.session.add(LearnProgress(workspace_id=it.workspace_id, item_id=it.id, user_id=g.user.id))
        elif not d.done and row is not None:
            db.session.delete(row)
        db.session.commit()
    return ok({"id": str(it.id), "done": d.done})


# ---- managing ---------------------------------------------------------------------------

def _check_kind(section: str, kind: str) -> None:
    """Employee Training holds videos only: a link (YouTube, Vimeo, Loom, Drive) or an uploaded video."""
    if section == "training" and kind != "video":
        raise bad_request("Employee Training holds videos only. Paste a video link or upload a video; put articles and documents in Real Estate Learning.", "videos_only")


def _check_refs(section: str, project_id: uuid.UUID | None) -> None:
    if project_id is None:
        return
    if section != "society":
        raise bad_request("Only Society Knowledge notes can belong to a society.")
    if db.session.query(Project.id).filter(Project.id == project_id, Project.workspace_id == g.workspace.id).scalar() is None:
        raise bad_request("That society isn't in your projects.")


@bp.post("/items")
@protect()
def create_item():
    _manager_only()
    d = parse(ItemIn)
    _check_kind(d.section, d.kind)
    _check_refs(d.section, d.project_id)
    last = db.session.query(func.max(LearnItem.position)).filter(LearnItem.workspace_id == g.workspace.id, LearnItem.section == d.section).scalar()
    it = LearnItem(workspace_id=g.workspace.id, section=d.section, title=d.title.strip(), kind=d.kind, category=(d.category or "").strip() or None,
                   description=(d.description or "").strip() or None, url=_clean_url(d.url), body=(d.body or "").strip() or None,
                   project_id=d.project_id, audience=_clean_audience(d.audience), minutes=d.minutes, position=(last or 0) + 1, created_by=g.user.id)
    db.session.add(it)
    db.session.flush()
    audit.record("learn.item_added", entity_type="learn_item", entity_id=it.id, summary=f"Added “{it.title}” to Learn & Grow")
    db.session.commit()
    return created(_views([it])[0])


@bp.patch("/items/<uuid:iid>")
@protect()
def update_item(iid):
    _manager_only()
    it = _get(iid)
    d = parse(ItemPatch)
    sent = d.model_fields_set
    if "project_id" in sent:
        _check_refs(it.section, d.project_id)
        it.project_id = d.project_id
    if d.title is not None:
        it.title = d.title.strip()
    if d.kind is not None:
        _check_kind(it.section, d.kind)
        it.kind = d.kind
    if "minutes" in sent:
        it.minutes = d.minutes
    for k in ("category", "description", "body"):
        if k in sent:
            setattr(it, k, (getattr(d, k) or "").strip() or None)
    if "url" in sent:
        it.url = _clean_url(d.url)
    if "audience" in sent and d.audience is not None:
        it.audience = _clean_audience(d.audience)
    if d.remove_file and it.file_id:
        fa = db.session.get(FileAsset, it.file_id)
        if fa is not None:
            fa.deleted_at = func.now()
        it.file_id = None
    audit.record("learn.item_changed", entity_type="learn_item", entity_id=it.id, summary=f"Changed “{it.title}” in Learn & Grow")
    db.session.commit()
    return ok(_views([it])[0])


@bp.delete("/items/<uuid:iid>")
@protect()
def delete_item(iid):
    _manager_only()
    it = _get(iid)
    if it.file_id:
        fa = db.session.get(FileAsset, it.file_id)
        if fa is not None:
            fa.deleted_at = func.now()
    audit.record("learn.item_removed", entity_type="learn_item", entity_id=it.id, summary=f"Removed “{it.title}” from Learn & Grow")
    db.session.delete(it)
    db.session.commit()
    return "", 204


@bp.post("/order")
@protect()
def reorder():
    """Save the owner's order: the ids of one section, top to bottom."""
    _manager_only()
    d = parse(OrderIn)
    rows = {r.id: r for r in db.session.query(LearnItem).filter(LearnItem.workspace_id == g.workspace.id, LearnItem.id.in_(d.ids))}
    for n, i in enumerate(d.ids, start=1):
        if i in rows:
            rows[i].position = n
    db.session.commit()
    return ok({"ordered": len(rows)})


@bp.post("/items/<uuid:iid>/file")
@protect()
@limiter.limit("60 per hour")
def upload_file(iid):
    """Attach the video (MP4, WebM, MOV) or document to an item, replacing any earlier one. Videos may be up to LEARN_VIDEO_MAX_MB."""
    _manager_only()
    request.max_content_length = current_app.config["LEARN_VIDEO_MAX_MB"] * 1024 * 1024
    it = _get(iid)
    f = request.files.get("file")
    if f is None or not f.filename:
        raise bad_request("Choose a file to upload", "no_file")
    mime = (f.mimetype or "").split(";")[0].lower()
    if it.section == "training" and mime not in VIDEO_MIME:
        raise ApiError(415, "unsupported_file_type", "Employee Training holds videos only. Upload an MP4, WebM or MOV video.")
    if mime not in current_app.config["ALLOWED_UPLOAD_MIME"] | VIDEO_MIME:
        raise ApiError(415, "unsupported_file_type", "Upload a video (MP4, WebM or MOV), a PDF, an image or an Office document.")
    f.stream.seek(0, 2)
    size = f.stream.tell()
    f.stream.seek(0)
    if size == 0:
        raise bad_request("That file is empty", "empty_file")
    from app.services.features import plan_limits
    from app.services.usage import current_usage

    limit_mb = plan_limits(g.workspace).get("storage_mb")
    if limit_mb is not None and current_usage(g.workspace)["storage_mb"] + size / (1024 * 1024) > limit_mb:
        raise ApiError(402, "plan_limit_reached", f"Your plan includes {limit_mb} MB of storage. Upgrade to upload more.", {"limit": "storage_mb"})
    safe = "".join(ch for ch in f.filename if ch.isalnum() or ch in " ._-()")[:200] or "file"
    key = storage.new_key(g.workspace.id, safe)
    storage.get_storage().put(key, f.stream, mime)
    fa = FileAsset(workspace_id=g.workspace.id, filename=safe, storage_key=key, mime_type=mime, size_bytes=size, uploaded_by=g.user.id, doc_kind="learn")
    db.session.add(fa)
    db.session.flush()
    if it.file_id:
        old = db.session.get(FileAsset, it.file_id)
        if old is not None:
            old.deleted_at = func.now()
    it.file_id = fa.id
    if mime in VIDEO_MIME:
        it.kind = "video"
    elif it.kind not in ("article",):
        it.kind = "file"
    audit.record("file.uploaded", entity_type="learn_item", entity_id=it.id, summary=f"Uploaded {safe} ({size // 1024} KB) to Learn & Grow")
    db.session.commit()
    return created(_views([it])[0])
