"""Team chat between colleagues: one-to-one chats, groups, rooms about a record, files, voice notes, shared records and calls.

How messages arrive quickly without a long-lived connection (gunicorn's threads are few, see web-push-alerts):
- The open chat asks for changes every ~2.5 s (`messages(after=...)`), the rest of the CRM every ~15 s (`pulse`).
- Each new message is also sent as a web push (when the person allowed alerts on that device), and the page refreshes the
  chat the moment that push lands, so it is usually instant.
- Calls swap their connection messages through `chat_signals`, asked for about once a second while ringing or talking.

Privacy:
- Only members of a conversation can read it, and only active members of the same workspace can be added.
- A shared record shows a short card (name, status, budget, areas, owner). Phone numbers and emails are never in a card, and
  numbers typed into messages are masked for people who may not see client numbers (the blueprint masks responses).
- Opening the record behind a card still follows the person's own role and lead visibility.
"""
from __future__ import annotations

import datetime as dt
import re
import uuid
from typing import Iterable

from flask import g
from sqlalchemy import String, and_, cast, func, or_

from app.core.errors import ApiError, bad_request, forbidden, not_found
from app.core.permissions import has_permission
from app.extensions import db
from app.models import (
    AttendanceDay, Call, ChatCall, ChatConversation, ChatMember, ChatMessage, ChatReceipt, ChatSignal, Contact, Deal, LeaveRequest, Lead, Project,
    Role, Unit, User, Workspace, WorkspaceMember,
)
from app.models.base import utcnow
from app.services import notifications, push

MAX_BODY = 4000
MAX_GROUP = 300
MAX_CALL = 8  # browsers connect to each other directly, so every extra person adds a stream to everyone; past 8 it gets choppy
RING_SECONDS = 45
STALE_SECONDS = 30  # a person in a call who hasn't asked for news this long has dropped off
TYPING_SECONDS = 6
ONLINE_SECONDS = 120
PAGE = 40
EDIT_WINDOW = dt.timedelta(hours=24)
CARD_TYPES = ("lead", "contact", "deal", "project", "unit")
CHAT_MIME_EXTRA = {
    "audio/webm", "audio/ogg", "audio/mp4", "audio/mpeg", "audio/aac", "audio/wav", "audio/x-m4a", "audio/x-wav",
    "video/mp4", "video/webm", "video/quicktime",
}
MENTION_ALL = re.compile(r"(^|\s)@(all|everyone|here)\b", re.I)


def _now() -> dt.datetime:
    return utcnow()


def _iso(v: dt.datetime | None) -> str | None:
    return v.isoformat() if v else None


# ---- people and presence -----------------------------------------------------------------------------------------------

def active_member_ids(ws_id) -> set[uuid.UUID]:
    return {r[0] for r in db.session.query(WorkspaceMember.user_id).filter(WorkspaceMember.workspace_id == ws_id, WorkspaceMember.status == "active")}


def users(ids: Iterable) -> dict[uuid.UUID, dict]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    rows = db.session.query(User.id, User.name, User.avatar_url, User.job_role).filter(User.id.in_(ids)).all()
    return {r.id: {"id": str(r.id), "name": r.name, "avatar_url": r.avatar_url, "job_role": r.job_role} for r in rows}


def touch_seen(member: WorkspaceMember | None) -> None:
    """Remember the person is in the CRM right now (for the green dot). At most once a minute."""
    from app.core import cache

    if member is None:
        return
    now = _now()
    if member.last_seen_at and now - member.last_seen_at < dt.timedelta(seconds=60):
        return
    if cache.set_once(f"chat-seen:{member.id}", 55):
        member.last_seen_at = now


STATUSES = ("auto", "busy", "away", "offline")  # what a person can pick; "auto" lets the CRM work it out
AWAY_SECONDS = 15 * 60  # gone quiet for longer than this (and not checked in) shows as offline


def manual_status(prefs: dict | None, now: dt.datetime | None = None) -> dict | None:
    """The status a person picked themselves ({status, until}), or None when it's automatic or the time ran out."""
    v = (prefs or {}).get("chat_status") or None
    if not isinstance(v, dict) or v.get("status") not in ("busy", "away", "offline"):
        return None
    until = v.get("until")
    if until:
        try:
            if dt.datetime.fromisoformat(until) <= (now or _now()):
                return None
        except (TypeError, ValueError):
            return None
    return {"status": v["status"], "until": until}


def set_status(user: User, status: str, minutes: int | None = None) -> dict | None:
    if status not in STATUSES:
        raise bad_request("Pick Automatic, Busy, Away or Appear offline.", "bad_status")
    prefs = dict(user.preferences or {})
    if status == "auto":
        prefs.pop("chat_status", None)
    else:
        until = _now() + dt.timedelta(minutes=max(5, min(int(minutes), 7 * 24 * 60))) if minutes else None
        prefs["chat_status"] = {"status": status, "until": _iso(until)}
    user.preferences = prefs
    return manual_status(prefs)


def note_idle(user_id, idle: bool) -> None:
    """The browser says whether the person has touched the CRM lately. Kept for 90 s, so a closed tab doesn't stay idle."""
    from app.core import cache

    cache.set_json(f"chat-idle:{user_id}", 1 if idle else 0, ttl=90)


def _idle(ids: Iterable) -> set[str]:
    from app.core import cache

    ids = [str(i) for i in ids]
    c = cache.client()
    if not c or not ids:
        return set()
    try:
        vals = c.mget([f"chat-idle:{i}" for i in ids])
    except Exception:  # noqa: BLE001  (no Redis: nobody shows as idle)
        return set()
    return {i for i, v in zip(ids, vals) if v in (b"1", "1")}


def _call_flags(ws_id, now: dt.datetime) -> tuple[set[str], set[str]]:
    """Who is in a team call right now, and who of them is sharing their screen."""
    on_call, sharing = set(), set()
    for c in db.session.query(ChatCall).filter(ChatCall.workspace_id == ws_id, ChatCall.status == "live"):
        for uid, p in (c.participants or {}).items():
            if p.get("state") == "joined" and _fresh(p, now):
                on_call.add(uid)
                if p.get("screen"):
                    sharing.add(uid)
    return on_call, sharing


def quiet_ids(ws_id, ids: Iterable) -> set[uuid.UUID]:
    """People who shouldn't get chat pop-ups now: they set themselves Busy, or they're sharing their screen
    (so a colleague's message never pops up in front of everyone). @mentions and calls still reach them."""
    ids = {i for i in ids if i}
    if not ids:
        return set()
    now = _now()
    out = {u for u, prefs in db.session.query(User.id, User.preferences).filter(User.id.in_(ids))
           if (manual_status(prefs, now) or {}).get("status") == "busy"}
    _, sharing = _call_flags(ws_id, now)
    return out | {u for u in ids if str(u) in sharing}


def presence(ws: Workspace, user_ids: Iterable) -> dict[str, dict]:
    """Each person's status in the chat: online, busy, screen sharing, away or offline, with a short label.

    Built from what the CRM already knows, plus what the person picked:
    - "Appear offline" always shows offline. Sharing a screen in a team call shows screen sharing.
    - On a team call or a client call through the company number, or set to Busy, shows busy.
    - Approved leave today shows offline ("On leave today").
    - Not in the CRM in the last 2 minutes: away if seen in the last 15 minutes or checked in for the day, else offline.
    - In the CRM but set to Away, or not touched it for a while (the browser says so), shows away. Otherwise online."""
    from app.services import attendance

    ids = {u for u in user_ids if u}
    if not ids:
        return {}
    now = _now()
    today = attendance.today(ws, now)
    seen = dict(db.session.query(WorkspaceMember.user_id, WorkspaceMember.last_seen_at).filter(
        WorkspaceMember.workspace_id == ws.id, WorkspaceMember.user_id.in_(ids)).all())
    prefs = dict(db.session.query(User.id, User.preferences).filter(User.id.in_(ids)).all())
    leave = {r[0] for r in db.session.query(LeaveRequest.user_id).filter(
        LeaveRequest.workspace_id == ws.id, LeaveRequest.user_id.in_(ids), LeaveRequest.status == "approved",
        LeaveRequest.start_date <= today, LeaveRequest.end_date >= today)}
    days = {r.user_id: r for r in db.session.query(AttendanceDay).filter(AttendanceDay.workspace_id == ws.id, AttendanceDay.user_id.in_(ids),
                                                                         AttendanceDay.day == today)}
    on_call, sharing = _call_flags(ws.id, now)
    client_calls = {r[0] for r in db.session.query(Call.user_id).filter(
        Call.workspace_id == ws.id, Call.user_id.in_(ids), Call.status == "in_progress", Call.deleted_at.is_(None),
        Call.updated_at > now - dt.timedelta(hours=2))}
    idle = _idle(ids)
    out = {}
    for uid in ids:
        s = str(uid)
        day = days.get(uid)
        at_work = bool(day and day.check_in_at and not day.check_out_at)
        where = {"field": " · in the field", "remote": " · working remotely"}.get(day.mode if at_work and day else "", "")
        last = seen.get(uid)
        here = bool(last and now - last < dt.timedelta(seconds=ONLINE_SECONDS))
        mine = manual_status(prefs.get(uid), now)
        pick = mine["status"] if mine else None
        if pick == "offline":
            st, label = "offline", "Offline"
        elif s in sharing:
            st, label = "screen_sharing", "Sharing their screen"
        elif s in on_call or uid in client_calls:
            st, label = "busy", "Busy · on a call"
        elif pick == "busy":
            st, label = "busy", "Busy"
        elif uid in leave:
            st, label = "offline", "On leave today"
        elif not here:
            if at_work or (last and now - last < dt.timedelta(seconds=AWAY_SECONDS)):
                st, label = "away", "Away · checked in" if at_work else "Away"
            else:
                st, label = "offline", "Offline"
        elif pick == "away" or s in idle:
            st, label = "away", "Away"
        else:
            st, label = "online", "Online" + where
        out[s] = {"state": st, "label": label, "last_seen_at": _iso(last), "until": mine["until"] if mine and st == pick else None}
    return out


def people(ws: Workspace) -> list[dict]:
    """Everyone the person can chat with: active members of this workspace (never their phone numbers)."""
    rows = (db.session.query(User, Role.name).join(WorkspaceMember, WorkspaceMember.user_id == User.id).join(Role, Role.id == WorkspaceMember.role_id)
            .filter(WorkspaceMember.workspace_id == ws.id, WorkspaceMember.status == "active", User.deleted_at.is_(None)).order_by(User.name).all())
    pres = presence(ws, [u.id for u, _ in rows])
    return [{"id": str(u.id), "name": u.name, "avatar_url": u.avatar_url, "job_role": u.job_role, "role": role, "presence": pres.get(str(u.id))}
            for u, role in rows]


# ---- conversations -----------------------------------------------------------------------------------------------------

def direct_key(a, b) -> str:
    x, y = sorted([str(a), str(b)])
    return f"{x}:{y}"


def _check_people(ws_id, ids: Iterable) -> set[uuid.UUID]:
    want = set()
    for i in ids:
        try:
            want.add(uuid.UUID(str(i)))
        except ValueError:
            raise bad_request("That person isn't in this workspace.")
    active = active_member_ids(ws_id)
    if want - active:
        raise bad_request("Some of those people aren't active members of this workspace.", "not_a_member")
    return want


def _add_member(conv: ChatConversation, user_id, role: str = "member") -> ChatMember:
    m = db.session.query(ChatMember).filter_by(conversation_id=conv.id, user_id=user_id).one_or_none()
    if m is None:
        m = ChatMember(workspace_id=conv.workspace_id, conversation_id=conv.id, user_id=user_id, role=role, last_read_at=_now())
        db.session.add(m)
    elif m.left_at:
        m.left_at, m.last_read_at = None, _now()
    return m


def mark_read(conv: ChatConversation, member: ChatMember) -> None:
    """The person is looking at the chat: note when they read each message they hadn't read yet (for its sender's
    "Message info"), then move their read marker. Reading also means their CRM has the messages (delivered)."""
    from sqlalchemy.dialects.postgresql import insert

    now = _now()
    since = member.last_read_at or member.created_at or now
    newly = (db.session.query(ChatMessage.id).filter(ChatMessage.conversation_id == conv.id, ChatMessage.created_at > since,
                                                     ChatMessage.created_at <= now, ChatMessage.sender_id.isnot(None),
                                                     ChatMessage.sender_id != member.user_id, ChatMessage.kind != "system",
                                                     ChatMessage.deleted_at.is_(None))
             .order_by(ChatMessage.created_at.desc()).limit(500).all())
    if newly:
        db.session.execute(insert(ChatReceipt).values([{"workspace_id": conv.workspace_id, "message_id": r[0], "user_id": member.user_id,
                                                        "read_at": now} for r in newly]).on_conflict_do_nothing())
    member.last_read_at = now
    if not member.delivered_at or member.delivered_at < now:
        member.delivered_at = now


def mark_delivered(ws_id, user_id) -> None:
    """Their CRM has fetched their chats: every chat with something newer than what it last got is now delivered."""
    from sqlalchemy import update

    db.session.execute(update(ChatMember).where(
        ChatMember.conversation_id == ChatConversation.id, ChatMember.user_id == user_id, ChatMember.workspace_id == ws_id,
        ChatMember.left_at.is_(None), ChatConversation.last_message_at.isnot(None),
        or_(ChatMember.delivered_at.is_(None), ChatMember.delivered_at < ChatConversation.last_message_at),
    ).values(delivered_at=_now()).execution_options(synchronize_session=False))


def receipts(m: ChatMessage, conv: ChatConversation) -> dict:
    """Who has read, who has only received, and who hasn't got the sender's message yet (for "Message info")."""
    members = [x for x in active_members(conv.id) if x.user_id != m.sender_id and (x.created_at or m.created_at) <= m.created_at + dt.timedelta(seconds=1)]
    got = dict(db.session.query(ChatReceipt.user_id, ChatReceipt.read_at).filter(ChatReceipt.message_id == m.id).all())
    pmap = users([x.user_id for x in members])
    read, delivered, waiting = [], [], []
    for x in members:
        who = pmap.get(x.user_id) or {"id": str(x.user_id), "name": "Someone"}
        at = got.get(x.user_id) or (x.last_read_at if x.last_read_at and x.last_read_at >= m.created_at else None)
        if at:
            read.append({**who, "at": _iso(at)})
        elif x.delivered_at and x.delivered_at >= m.created_at:
            delivered.append({**who, "at": _iso(x.delivered_at)})
        else:
            waiting.append(who)
    read.sort(key=lambda r: r["at"] or "")
    return {"read": read, "delivered": delivered, "waiting": waiting, "sent_at": _iso(m.created_at)}


def get_or_create_direct(ws: Workspace, me: User, other_id) -> ChatConversation:
    (other,) = _check_people(ws.id, [other_id]) or {None}
    if other == me.id:
        raise bad_request("Pick a colleague to chat with.")
    key = direct_key(me.id, other)
    conv = db.session.query(ChatConversation).filter_by(workspace_id=ws.id, direct_key=key).one_or_none()
    if conv is None:
        conv = ChatConversation(workspace_id=ws.id, kind="direct", direct_key=key, created_by=me.id)
        db.session.add(conv)
        db.session.flush()
    for u in (me.id, other):
        _add_member(conv, u)
    db.session.flush()
    return conv


def create_group(ws: Workspace, me: User, title: str, member_ids: Iterable, description: str | None = None) -> ChatConversation:
    title = (title or "").strip()[:120]
    if not title:
        raise bad_request("Give the group a name.", "no_title")
    ids = _check_people(ws.id, member_ids) | {me.id}
    if len(ids) > MAX_GROUP:
        raise bad_request(f"A group can have up to {MAX_GROUP} people.")
    conv = ChatConversation(workspace_id=ws.id, kind="group", title=title, description=(description or "").strip()[:300] or None, created_by=me.id)
    db.session.add(conv)
    db.session.flush()
    for u in ids:
        _add_member(conv, u, "admin" if u == me.id else "member")
    system_message(conv, f"{me.name} created the group “{title}”.", sender_id=me.id)
    return conv


def get_or_create_record_room(ws: Workspace, me: User, record_type: str, record_id) -> ChatConversation:
    """"Discuss with team": one room per lead, client, deal, project or flat. The person opening it joins it, and so does the
    record's owner; they can add anyone else."""
    card = build_card(record_type, record_id)  # also checks the person may see the record
    rid = uuid.UUID(str(record_id))
    conv = db.session.query(ChatConversation).filter_by(workspace_id=ws.id, record_type=record_type, record_id=rid).one_or_none()
    if conv is None:
        conv = ChatConversation(workspace_id=ws.id, kind="record", record_type=record_type, record_id=rid, title=card["title"][:120], created_by=me.id)
        db.session.add(conv)
        db.session.flush()
        _add_member(conv, me.id, "admin")
        owner = _record_owner(record_type, rid)
        if owner and owner != me.id and owner in active_member_ids(ws.id):
            _add_member(conv, owner, "admin")
        post_message(conv, me, kind="card", body=f"{me.name} started a team discussion about this {card['label'].lower()}.", card=card, notify=True)
    else:
        conv.title = card["title"][:120]
        _add_member(conv, me.id)
    db.session.flush()
    return conv


def _record_owner(record_type: str, rid) -> uuid.UUID | None:
    model = {"lead": Lead, "contact": Contact, "deal": Deal, "project": Project}.get(record_type)
    if model is None:
        return None
    return db.session.query(model.owner_id).filter(model.id == rid).scalar()


def membership(conv_id, user_id, *, allow_left: bool = False) -> tuple[ChatConversation, ChatMember]:
    row = (db.session.query(ChatConversation, ChatMember).join(ChatMember, ChatMember.conversation_id == ChatConversation.id)
           .filter(ChatConversation.id == conv_id, ChatConversation.workspace_id == g.workspace.id, ChatMember.user_id == user_id).one_or_none())
    if row is None or (row[1].left_at and not allow_left):
        raise not_found("Chat")
    return row


def is_admin(conv: ChatConversation, m: ChatMember) -> bool:
    return m.role == "admin" or has_permission(getattr(g, "permissions", set()), "team.manage")


def add_members(conv: ChatConversation, by: User, user_ids: Iterable) -> list[uuid.UUID]:
    if conv.kind == "direct":
        raise bad_request("Start a group to chat with more people.", "direct_chat")
    ids = _check_people(conv.workspace_id, user_ids)
    current = {m.user_id for m in active_members(conv.id)}
    new = [u for u in ids if u not in current]
    if len(current) + len(new) > MAX_GROUP:
        raise bad_request(f"A group can have up to {MAX_GROUP} people.")
    for u in new:
        _add_member(conv, u)
    if new:
        names = ", ".join(v["name"] for v in users(new).values())
        system_message(conv, f"{by.name} added {names}.", sender_id=by.id)
    return new


def remove_member(conv: ChatConversation, by: User, by_member: ChatMember, user_id) -> None:
    if conv.kind == "direct":
        raise bad_request("You can mute a one-to-one chat, but not leave it.", "direct_chat")
    target = db.session.query(ChatMember).filter_by(conversation_id=conv.id, user_id=user_id).one_or_none()
    if target is None or target.left_at:
        raise not_found("Member")
    if target.user_id != by.id and not is_admin(conv, by_member):
        raise forbidden("Only the group's admins can remove people.")
    target.left_at = _now()
    target.role = "member"
    name = users([target.user_id]).get(target.user_id, {}).get("name", "Someone")
    system_message(conv, f"{name} left." if target.user_id == by.id else f"{by.name} removed {name}.", sender_id=by.id)
    left = [m for m in active_members(conv.id) if m.user_id != target.user_id]
    if left and not any(m.role == "admin" for m in left):
        left[0].role = "admin"  # a group always keeps an admin


def active_members(conv_id) -> list[ChatMember]:
    return db.session.query(ChatMember).filter(ChatMember.conversation_id == conv_id, ChatMember.left_at.is_(None)).order_by(ChatMember.created_at).all()


def _muted(m: ChatMember, now=None) -> bool:
    return bool(m.muted_until and m.muted_until > (now or _now()))


def unread_counts(user_id) -> dict[uuid.UUID, int]:
    """Unread messages per conversation for this person (not their own, not deleted)."""
    rows = (db.session.query(ChatMessage.conversation_id, func.count(ChatMessage.id))
            .join(ChatMember, and_(ChatMember.conversation_id == ChatMessage.conversation_id, ChatMember.user_id == user_id))
            .filter(ChatMessage.workspace_id == g.workspace.id, ChatMember.left_at.is_(None), ChatMessage.deleted_at.is_(None),
                    or_(ChatMessage.sender_id.is_(None), ChatMessage.sender_id != user_id),
                    ChatMessage.created_at > func.coalesce(ChatMember.last_read_at, ChatMember.created_at))
            .group_by(ChatMessage.conversation_id).all())
    return {cid: n for cid, n in rows}


def mention_counts(user_id) -> dict[uuid.UUID, int]:
    me = str(user_id)
    rows = (db.session.query(ChatMessage.conversation_id, func.count(ChatMessage.id))
            .join(ChatMember, and_(ChatMember.conversation_id == ChatMessage.conversation_id, ChatMember.user_id == user_id))
            .filter(ChatMessage.workspace_id == g.workspace.id, ChatMember.left_at.is_(None), ChatMessage.deleted_at.is_(None),
                    ChatMessage.mentions.any(me), ChatMessage.created_at > func.coalesce(ChatMember.last_read_at, ChatMember.created_at))
            .group_by(ChatMessage.conversation_id).all())
    return {cid: n for cid, n in rows}


def title_for(conv: ChatConversation, me_id, members_by_conv: dict, people_map: dict) -> str:
    if conv.kind == "direct":
        other = next((u for u in members_by_conv.get(conv.id, []) if u != me_id), None)
        return people_map.get(other, {}).get("name", "Former teammate")
    return conv.title or "Group"


def list_conversations(ws: Workspace, me: User) -> list[dict]:
    rows = (db.session.query(ChatConversation, ChatMember).join(ChatMember, ChatMember.conversation_id == ChatConversation.id)
            .filter(ChatConversation.workspace_id == ws.id, ChatMember.user_id == me.id, ChatMember.left_at.is_(None))
            .order_by(ChatMember.starred.desc(), func.coalesce(ChatConversation.last_message_at, ChatConversation.created_at).desc()).limit(500).all())
    conv_ids = [c.id for c, _ in rows]
    mem_rows = db.session.query(ChatMember.conversation_id, ChatMember.user_id).filter(ChatMember.conversation_id.in_(conv_ids), ChatMember.left_at.is_(None)).all() if conv_ids else []
    by_conv: dict = {}
    for cid, uid in mem_rows:
        by_conv.setdefault(cid, []).append(uid)
    others = {u for c, _ in rows if c.kind == "direct" for u in by_conv.get(c.id, []) if u != me.id}
    pmap = users(others | {c.last_sender_id for c, _ in rows if c.last_sender_id})
    pres = presence(ws, others)
    unread, mentions = unread_counts(me.id), mention_counts(me.id)
    live = {c.conversation_id: c for c in db.session.query(ChatCall).filter(ChatCall.conversation_id.in_(conv_ids), ChatCall.status.in_(("ringing", "live")))} if conv_ids else {}
    out = []
    now = _now()
    for c, m in rows:
        other = next((u for u in by_conv.get(c.id, []) if u != me.id), None) if c.kind == "direct" else None
        sender = pmap.get(c.last_sender_id)
        out.append({
            "id": str(c.id), "kind": c.kind, "title": title_for(c, me.id, by_conv, pmap), "record_type": c.record_type, "record_id": _iso_id(c.record_id),
            "member_count": len(by_conv.get(c.id, [])), "other": {**pmap[other], "presence": pres.get(str(other))} if other in pmap else None,
            "last_message_at": _iso(c.last_message_at or c.created_at), "last_preview": c.last_preview,
            "last_sender": ("You" if c.last_sender_id == me.id else sender["name"].split(" ")[0]) if sender else None,
            "unread": unread.get(c.id, 0), "mentions": mentions.get(c.id, 0), "muted": _muted(m, now), "muted_until": _iso(m.muted_until), "starred": m.starred,
            "active_call": {"id": str(live[c.id].id), "media": live[c.id].media, "status": live[c.id].status} if c.id in live else None,
        })
    return out


def _iso_id(v) -> str | None:
    return str(v) if v else None


def conversation_view(ws: Workspace, conv: ChatConversation, me_member: ChatMember) -> dict:
    members = active_members(conv.id)
    pmap = users([m.user_id for m in members])
    pres = presence(ws, [m.user_id for m in members])
    by_conv = {conv.id: [m.user_id for m in members]}
    pinned = (db.session.query(ChatMessage).filter(ChatMessage.conversation_id == conv.id, ChatMessage.pinned_at.isnot(None), ChatMessage.deleted_at.is_(None))
              .order_by(ChatMessage.pinned_at.desc()).limit(20).all())
    call = db.session.query(ChatCall).filter(ChatCall.conversation_id == conv.id, ChatCall.status.in_(("ringing", "live"))).first()
    return {
        "id": str(conv.id), "kind": conv.kind, "title": title_for(conv, me_member.user_id, by_conv, pmap), "description": conv.description,
        "record_type": conv.record_type, "record_id": _iso_id(conv.record_id), "record_url": record_url(conv.record_type, conv.record_id),
        "created_at": _iso(conv.created_at), "me": {"role": me_member.role, "admin": is_admin(conv, me_member), "muted_until": _iso(me_member.muted_until),
                                                    "muted": _muted(me_member), "starred": me_member.starred},
        "members": [{**pmap.get(m.user_id, {"id": str(m.user_id), "name": "Former teammate"}), "role": m.role, "presence": pres.get(str(m.user_id)),
                     "last_read_at": _iso(m.last_read_at)} for m in members],
        "pinned": message_views(pinned, me_member.user_id),
        "active_call": call_view(call, me_member.user_id) if call else None,
        "max_call": MAX_CALL,
        "can_call_to_cabin": conv.kind == "direct" and any(m.user_id != me_member.user_id and can_call_to_cabin(ws, me_member.user_id, m.user_id) for m in members),
    }


def record_url(record_type: str | None, rid) -> str | None:
    if not record_type or not rid:
        return None
    return {"lead": f"/app/leads/{rid}", "contact": f"/app/contacts/{rid}", "deal": f"/app/deals/{rid}", "project": f"/app/projects/{rid}",
            "unit": f"/app/inventory?unit={rid}"}.get(record_type)


# ---- record cards ------------------------------------------------------------------------------------------------------

def _need(perm: str) -> None:
    if not has_permission(getattr(g, "permissions", set()), perm):
        raise forbidden("Your role can't see that kind of record, so it can't be shared.", "permission_denied")


def build_card(record_type: str, record_id) -> dict:
    """A short, safe summary of a CRM record for a chat: no phone numbers or emails. The sharer must be able to see it."""
    from app.services import lead_visibility as lv
    from app.services.ai.actions import money, status_label

    if record_type not in CARD_TYPES:
        raise bad_request("That kind of record can't be shared in chat.")
    try:
        rid = uuid.UUID(str(record_id))
    except ValueError:
        raise not_found("Record")
    ws_id = g.workspace.id
    lines: list[list[str]] = []
    if record_type == "lead":
        _need("leads.read")
        r = db.session.query(Lead).filter(Lead.id == rid, Lead.workspace_id == ws_id, Lead.deleted_at.is_(None), *lv.filters()).one_or_none()
        if r is None:
            raise not_found("Lead")
        budget = " – ".join(x for x in (money(r.budget_min), money(r.budget_max)) if x)
        want = " ".join(x for x in (r.bhk, (r.intent or "").replace("_", " ").title() or None) if x)
        lines = [["Status", status_label(r.status) or r.status], ["Looking for", want], ["Budget", budget], ["Areas", ", ".join(r.locations or [])[:120]],
                 ["Owner", _owner_name(r.owner_id)], ["Score", str(r.score) if r.score else ""]]
        title, sub, label = r.name, r.source and f"From {r.source}", "Lead"
    elif record_type == "contact":
        _need("contacts.read")
        r = db.session.query(Contact).filter(Contact.id == rid, Contact.workspace_id == ws_id, Contact.deleted_at.is_(None)).one_or_none()
        if r is None:
            raise not_found("Client")
        title, sub, label = f"{r.first_name} {r.last_name or ''}".strip(), r.job_title, "Client"
        lines = [["Location", r.location or ""], ["Owner", _owner_name(r.owner_id)]]
    elif record_type == "deal":
        _need("deals.read")
        r = db.session.query(Deal).filter(Deal.id == rid, Deal.workspace_id == ws_id, Deal.deleted_at.is_(None)).one_or_none()
        if r is None:
            raise not_found("Deal")
        title, sub, label = r.name, (r.stage.name if r.stage else None), "Deal"
        lines = [["Value", money(r.value) or ""], ["Status", r.status.title()], ["Closes", r.expected_close_date.strftime("%d %b %Y") if r.expected_close_date else ""],
                 ["Owner", _owner_name(r.owner_id)]]
    elif record_type == "project":
        _need("projects.read")
        r = db.session.query(Project).filter(Project.id == rid, Project.workspace_id == ws_id, Project.deleted_at.is_(None)).one_or_none()
        if r is None:
            raise not_found("Project")
        title, sub, label = r.name, ", ".join(x for x in (r.locality, r.city) if x) or None, "Project"
        lines = [["Builder", r.developer or ""], ["Stage", (r.stage or "").replace("_", " ").title()], ["RERA", r.rera_id or ""]]
    else:
        _need("units.read")
        from app.services.ai.actions import unit_label

        r = db.session.query(Unit).filter(Unit.id == rid, Unit.workspace_id == ws_id, Unit.deleted_at.is_(None)).one_or_none()
        if r is None:
            raise not_found("Flat")
        title, sub, label = unit_label(r), r.bhk, "Flat"
        lines = [["Status", (r.status or "").replace("_", " ").title()], ["Price", money(r.sale_price) or ""],
                 ["Area", f"{float(r.area_sqft):,.0f} sq ft" if r.area_sqft else ""], ["Facing", (r.facing or "").title()]]
    return {"type": record_type, "id": str(rid), "label": label, "title": title or label, "subtitle": sub or None,
            "lines": [[k, v] for k, v in lines if v], "url": record_url(record_type, rid)}


def _owner_name(uid) -> str:
    return users([uid]).get(uid, {}).get("name", "") if uid else "Not assigned"


# ---- messages ----------------------------------------------------------------------------------------------------------

def _preview(m: ChatMessage) -> str:
    if m.deleted_at:
        return "Message deleted"
    if m.kind == "voice":
        return "🎤 Voice note"
    if m.kind == "file" and m.attachments:
        a = m.attachments[0]
        if a.get("recording"):
            return "🎥 Call recording" + (f" ({_clock(int(a['seconds']))})" if a.get("seconds") else "")
        icon = "📷" if str(a.get("mime", "")).startswith("image/") else "🎞️" if str(a.get("mime", "")).startswith("video/") else "📎"
        return f"{icon} {m.body or a.get('name') or 'File'}"
    if m.kind == "card" and m.card:
        return f"🔗 {m.card.get('label')}: {m.card.get('title')}" if not m.body else m.body
    if m.kind == "call":
        return "📞 " + (m.body or "Call")
    if m.kind == "ai":
        return "✨ " + (m.body or "AI notes")
    return (m.body or "").replace("\n", " ")


def _clean_mentions(conv: ChatConversation, body: str | None, mentions: Iterable | None, sender_id) -> list[str]:
    member_ids = {str(m.user_id) for m in active_members(conv.id)}
    want = {str(x) for x in (mentions or [])}
    if conv.kind != "direct" and body and MENTION_ALL.search(body):
        want |= member_ids
    return sorted(want & member_ids - {str(sender_id)})


def post_message(conv: ChatConversation, sender: User | None, *, kind: str = "text", body: str | None = None, attachments: list | None = None,
                 card: dict | None = None, reply_to_id=None, mentions: Iterable | None = None, data: dict | None = None, notify: bool = True) -> ChatMessage:
    body = (body or "").strip()[:MAX_BODY] or None
    if not body and not attachments and not card and kind not in ("call", "system"):
        raise bad_request("Type a message first.", "empty")
    reply = None
    if reply_to_id:
        reply = db.session.query(ChatMessage).filter_by(id=reply_to_id, conversation_id=conv.id).one_or_none()
        if reply is None:
            raise bad_request("The message you're replying to isn't in this chat.")
    sender_id = sender.id if sender else None
    m = ChatMessage(workspace_id=conv.workspace_id, conversation_id=conv.id, sender_id=sender_id, kind=kind, body=body,
                    attachments=attachments or [], card=card, reply_to_id=reply.id if reply else None,
                    mentions=_clean_mentions(conv, body, mentions, sender_id), data=data or {})
    db.session.add(m)
    db.session.flush()
    conv.last_message_at, conv.last_preview, conv.last_sender_id = m.created_at, _preview(m)[:200], sender_id
    if sender_id:
        me = db.session.query(ChatMember).filter_by(conversation_id=conv.id, user_id=sender_id).one_or_none()
        if me:
            me.last_read_at, me.typing_at = m.created_at, None
    if notify and kind != "system":
        _alert(conv, m, sender)
    return m


def system_message(conv: ChatConversation, text: str, *, sender_id=None, data: dict | None = None) -> ChatMessage:
    m = ChatMessage(workspace_id=conv.workspace_id, conversation_id=conv.id, sender_id=sender_id, kind="system", body=text[:MAX_BODY], data=data or {})
    db.session.add(m)
    db.session.flush()
    conv.last_message_at, conv.last_preview, conv.last_sender_id = m.created_at, text[:200], sender_id
    return m


def _alert(conv: ChatConversation, m: ChatMessage, sender: User | None) -> None:
    """Mentions become a bell alert (and push). Everyone else not muted gets a push only, so the bell isn't flooded."""
    now = _now()
    members = [x for x in active_members(conv.id) if x.user_id != m.sender_id]
    if not members:
        return
    who = sender.name if sender else "CRM Wala"
    where = None if conv.kind == "direct" else (conv.title or "a group")
    link = f"/app/chat/{conv.id}"
    preview = _preview(m)[:160]
    mentioned = set(m.mentions or [])
    if mentioned:
        notifications.notify(conv.workspace_id, [uuid.UUID(u) for u in mentioned], "mention",
                             f"{who} mentioned you" + (f" in {where}" if where else ""), preview, f"{link}?m={m.id}",
                             {"conversation_id": str(conv.id), "message_id": str(m.id)})
    prefs = {wm.user_id: wm for wm in db.session.query(WorkspaceMember).filter(WorkspaceMember.workspace_id == conv.workspace_id,
                                                                                WorkspaceMember.user_id.in_([x.user_id for x in members]))}
    quiet = quiet_ids(conv.workspace_id, [x.user_id for x in members])  # Busy, or sharing their screen
    for x in members:
        if str(x.user_id) in mentioned or _muted(x, now) or x.user_id in quiet:
            continue
        if not notifications.prefs_for(prefs.get(x.user_id), "team_chat").get("in_app", True):
            continue
        push.queue(x.user_id, {"id": None, "tag": f"chat-{conv.id}", "type": "team_chat", "title": f"{who}" + (f" · {where}" if where else ""),
                               "body": preview, "link": link, "workspace_id": str(conv.workspace_id), "conversation_id": str(conv.id)})


def attachment_url(fid) -> str:
    return f"/api/v1/chat/files/{fid}"


def message_views(rows: list[ChatMessage], me_id) -> list[dict]:
    if not rows:
        return []
    reply_ids = {r.reply_to_id for r in rows if r.reply_to_id}
    replies = {r.id: r for r in db.session.query(ChatMessage).filter(ChatMessage.id.in_(reply_ids))} if reply_ids else {}
    pmap = users({r.sender_id for r in rows} | {r.sender_id for r in replies.values()} | {uuid.UUID(u) for r in rows for us in (r.reactions or {}).values() for u in us})
    me = str(me_id)
    out = []
    for r in rows:
        rep = replies.get(r.reply_to_id)
        deleted = r.deleted_at is not None
        out.append({
            "id": str(r.id), "conversation_id": str(r.conversation_id), "kind": r.kind,
            "sender": pmap.get(r.sender_id) if r.sender_id else None, "mine": r.sender_id == me_id,
            "body": None if deleted else r.body,
            "attachments": [] if deleted else [{**a, "url": attachment_url(a["file_id"])} for a in (r.attachments or []) if a.get("file_id") and not a.get("hidden")],
            "card": None if deleted else r.card,
            "reply_to": {"id": str(rep.id), "sender": (pmap.get(rep.sender_id) or {}).get("name"), "preview": _preview(rep)[:140]} if rep else None,
            "mentions": r.mentions or [], "mentions_me": me in (r.mentions or []),
            "reactions": [{"emoji": e, "count": len(us), "mine": me in us, "names": [pmap.get(uuid.UUID(u), {}).get("name", "Someone") for u in us][:12]}
                          for e, us in (r.reactions or {}).items() if us],
            "pinned": r.pinned_at is not None, "edited": r.edited_at is not None and not deleted, "deleted": deleted,
            "data": {} if deleted else (r.data or {}), "created_at": _iso(r.created_at), "updated_at": _iso(r.updated_at),
        })
    return out


def messages(conv: ChatConversation, me_id, *, before: dt.datetime | None = None, after: dt.datetime | None = None, around=None,
             limit: int = PAGE) -> tuple[list[dict], dict]:
    q = db.session.query(ChatMessage).filter(ChatMessage.conversation_id == conv.id)
    if after is not None:
        # a few seconds of overlap: a message saved a moment before an earlier ask finished may carry an older time
        rows = q.filter(ChatMessage.updated_at > after - dt.timedelta(seconds=5)).order_by(ChatMessage.created_at).limit(300).all()
        return message_views(rows, me_id), {"has_more": False}
    if around is not None:
        target = q.filter(ChatMessage.id == around).one_or_none()
        if target is not None:
            before = target.created_at + dt.timedelta(microseconds=1)
            newer = q.filter(ChatMessage.created_at >= before).order_by(ChatMessage.created_at).limit(limit).all()
        else:
            newer = []
    else:
        newer = []
    if before is not None:
        q = q.filter(ChatMessage.created_at < before)
    rows = q.order_by(ChatMessage.created_at.desc()).limit(limit + 1).all()
    has_more = len(rows) > limit
    rows = list(reversed(rows[:limit])) + newer
    return message_views(rows, me_id), {"has_more": has_more}


def live_meta(conv: ChatConversation, me_id) -> dict:
    """Who is typing, how far each member has read (for the ticks) and any call going on."""
    now = _now()
    members = active_members(conv.id)
    names = users([m.user_id for m in members if m.user_id != me_id and m.typing_at and now - m.typing_at < dt.timedelta(seconds=TYPING_SECONDS)])
    call = db.session.query(ChatCall).filter(ChatCall.conversation_id == conv.id, ChatCall.status.in_(("ringing", "live"))).first()
    if call:
        expire(call)
    return {"typing": [v["name"] for v in names.values()], "reads": {str(m.user_id): _iso(m.last_read_at) for m in members},
            "delivered": {str(m.user_id): _iso(max(filter(None, (m.delivered_at, m.last_read_at)), default=None)) for m in members},
            "active_call": call_view(call, me_id) if call and call.status in ("ringing", "live") else None, "server_time": _iso(now)}


def editable(m: ChatMessage, me_id) -> None:
    if m.sender_id != me_id or m.kind not in ("text", "card", "file") or m.deleted_at:
        raise forbidden("You can only edit your own messages.")
    if _now() - m.created_at > EDIT_WINDOW:
        raise forbidden("Messages can be edited for 24 hours after sending.")


def edit_message(m: ChatMessage, me_id, body: str) -> None:
    editable(m, me_id)
    body = (body or "").strip()[:MAX_BODY]
    if not body and not m.attachments and not m.card:
        raise bad_request("Type a message first.", "empty")
    m.body, m.edited_at = body or None, _now()


def delete_message(conv: ChatConversation, member: ChatMember, m: ChatMessage) -> None:
    if m.sender_id != member.user_id and not (conv.kind != "direct" and is_admin(conv, member)):
        raise forbidden("You can only delete your own messages.")
    m.deleted_at, m.pinned_at = _now(), None
    m.reactions = {}
    if conv.last_message_at and m.created_at >= conv.last_message_at:
        conv.last_preview = "Message deleted"


def toggle_reaction(m: ChatMessage, me_id, emoji: str) -> None:
    emoji = (emoji or "").strip()
    if not emoji or len(emoji) > 16 or m.deleted_at:
        raise bad_request("Pick a reaction.")
    r = {k: list(v) for k, v in (m.reactions or {}).items()}
    me = str(me_id)
    us = r.get(emoji, [])
    if me in us:
        us.remove(me)
    else:
        if len(r) >= 20 and emoji not in r:
            raise bad_request("This message has plenty of reactions already.")
        us.append(me)
    r[emoji] = us
    m.reactions = {k: v for k, v in r.items() if v}


def search(ws: Workspace, me_id, query: str, conversation_id=None, limit: int = 40) -> list[dict]:
    q = (query or "").strip()
    if len(q) < 2:
        return []
    like = f"%{q.replace('%', '').replace('_', ' ')}%"
    base = (db.session.query(ChatMessage).join(ChatMember, and_(ChatMember.conversation_id == ChatMessage.conversation_id, ChatMember.user_id == me_id))
            .filter(ChatMessage.workspace_id == ws.id, ChatMember.left_at.is_(None), ChatMessage.deleted_at.is_(None),
                    or_(ChatMessage.body.ilike(like), ChatMessage.card["title"].astext.ilike(like),
                        cast(ChatMessage.attachments, String).ilike(like))))
    if conversation_id:
        base = base.filter(ChatMessage.conversation_id == conversation_id)
    rows = base.order_by(ChatMessage.created_at.desc()).limit(limit).all()
    views = message_views(rows, me_id)
    convs = {c.id: c for c in db.session.query(ChatConversation).filter(ChatConversation.id.in_({r.conversation_id for r in rows}))} if rows else {}
    mem = {}
    if convs:
        for cid, uid in db.session.query(ChatMember.conversation_id, ChatMember.user_id).filter(ChatMember.conversation_id.in_(list(convs))):
            mem.setdefault(cid, []).append(uid)
    pmap = users({u for us in mem.values() for u in us})
    for v, r in zip(views, rows):
        v["conversation_title"] = title_for(convs[r.conversation_id], me_id, mem, pmap)
    return views


# ---- lead hand-over ----------------------------------------------------------------------------------------------------

def on_lead_reassigned(ws_id, lead: Lead, before_owner, by: User) -> None:
    """When a lead moves from one rep to another, the CRM puts the lead in a chat between the two, so the new owner can ask
    the old one what happened so far; and the new owner joins the lead's team discussion if there is one. Best effort."""
    try:
        before = uuid.UUID(str(before_owner)) if before_owner else None
    except ValueError:
        before = None
    new = lead.owner_id
    if not new or not before or new == before:
        return
    active = active_member_ids(ws_id)
    if not {new, before} <= active:
        return
    ws = db.session.get(Workspace, ws_id)
    card = _handover_card(lead)
    conv = get_or_create_direct(ws, db.session.get(User, before), new)
    old_name, new_name = users([before, new]).get(before, {}).get("name", "the previous owner"), users([new]).get(new, {}).get("name", "the new owner")
    text = (f"{by.name} handed this lead from {old_name} to {new_name}. " if by.id not in (before, new) else f"Lead handed over from {old_name} to {new_name}. ")
    text += f"{new_name.split(' ')[0]}, ask {old_name.split(' ')[0]} here about anything that happened so far."
    post_message(conv, None, kind="card", body=text, card=card, data={"handover": True, "lead_id": str(lead.id)}, notify=False)
    push.queue(new, {"id": None, "tag": f"chat-{conv.id}", "type": "team_chat", "title": "Lead handed to you", "body": f"{lead.name}: chat with {old_name} about it",
                     "link": f"/app/chat/{conv.id}", "workspace_id": str(ws_id)})
    room = db.session.query(ChatConversation).filter_by(workspace_id=ws_id, record_type="lead", record_id=lead.id).one_or_none()
    if room is not None:
        _add_member(room, new)
        system_message(room, f"{new_name} now owns this lead and joined the discussion.")


def _handover_card(lead: Lead) -> dict:
    from app.services.ai.actions import money, status_label

    budget = " – ".join(x for x in (money(lead.budget_min), money(lead.budget_max)) if x)
    lines = [["Status", status_label(lead.status) or lead.status], ["Looking for", " ".join(x for x in (lead.bhk, (lead.intent or "").title() or None) if x)],
             ["Budget", budget], ["Areas", ", ".join(lead.locations or [])[:120]]]
    return {"type": "lead", "id": str(lead.id), "label": "Lead", "title": lead.name, "subtitle": "Handed over",
            "lines": [[k, v] for k, v in lines if v], "url": record_url("lead", lead.id)}


# ---- calls -------------------------------------------------------------------------------------------------------------

def _fresh(p: dict, now: dt.datetime) -> bool:
    try:
        return now - dt.datetime.fromisoformat(p.get("seen") or p.get("at")) < dt.timedelta(seconds=STALE_SECONDS)
    except (TypeError, ValueError):
        return False


def ice_servers() -> list[dict]:
    """STUN finds each browser's public address; TURN relays the call when two networks can't connect directly
    (strict office or mobile networks). Set CHAT_TURN_URLS and either a fixed CHAT_TURN_USERNAME / CHAT_TURN_CREDENTIAL or a
    coturn CHAT_TURN_SECRET (short-lived passwords are made from it), or CHAT_ICE_SERVERS as JSON."""
    import base64
    import hashlib
    import hmac
    import json
    import time

    from flask import current_app

    c = current_app.config
    if c.get("CHAT_ICE_SERVERS"):
        try:
            v = json.loads(c["CHAT_ICE_SERVERS"])
            if isinstance(v, list):
                return v
        except ValueError:
            pass
    out = [{"urls": [u.strip() for u in (c.get("CHAT_STUN_URLS") or "stun:stun.l.google.com:19302").split(",") if u.strip()]}]
    turn = [u.strip() for u in (c.get("CHAT_TURN_URLS") or "").split(",") if u.strip()]
    if turn:
        if c.get("CHAT_TURN_SECRET"):
            user = f"{int(time.time()) + 6 * 3600}:{g.user.id}"
            cred = base64.b64encode(hmac.new(c["CHAT_TURN_SECRET"].encode(), user.encode(), hashlib.sha1).digest()).decode()
            out.append({"urls": turn, "username": user, "credential": cred})
        elif c.get("CHAT_TURN_USERNAME"):
            out.append({"urls": turn, "username": c["CHAT_TURN_USERNAME"], "credential": c.get("CHAT_TURN_CREDENTIAL") or ""})
    return out


def call_view(call: ChatCall | None, me_id) -> dict | None:
    if call is None:
        return None
    now = _now()
    ids = [uuid.UUID(u) for u in (call.participants or {})]
    pmap = users(ids)
    parts = []
    for u, p in (call.participants or {}).items():
        st = p.get("state")
        if st == "joined" and not _fresh(p, now):
            st = "dropped"
        parts.append({**pmap.get(uuid.UUID(u), {"id": u, "name": "Someone"}), "state": st, "muted": bool(p.get("muted")), "video": bool(p.get("video")),
                      "screen": bool(p.get("screen")), "hand": p.get("hand") if st == "joined" else None})
    duration = int(((call.ended_at or now) - call.answered_at).total_seconds()) if call.answered_at else 0
    return {"id": str(call.id), "conversation_id": str(call.conversation_id), "media": call.media, "status": call.status,
            "started_by": str(call.started_by) if call.started_by else None, "started_at": _iso(call.created_at), "answered_at": _iso(call.answered_at),
            "ended_at": _iso(call.ended_at), "duration_seconds": duration, "participants": parts,
            "me": (call.participants or {}).get(str(me_id), {}).get("state"),
            "recording": {"by": (pmap.get(call.recording_by) or {}).get("name"), "since": _iso(call.recording_started_at)} if call.recording_by else None,
            "recording_file": attachment_url(call.recording_file_id) if call.recording_file_id else None,
            "summary": call.summary}


def _participants(call: ChatCall) -> dict:
    return {k: dict(v) for k, v in (call.participants or {}).items()}


def start_call(ws: Workspace, conv: ChatConversation, me: User, media: str) -> ChatCall:
    media = "video" if media == "video" else "audio"
    existing = db.session.query(ChatCall).filter(ChatCall.conversation_id == conv.id, ChatCall.status.in_(("ringing", "live"))).first()
    if existing is not None:
        expire(existing)
        if existing.status in ("ringing", "live"):
            join(existing, me)
            return existing
    members = active_members(conv.id)
    if len(members) < 2:
        raise bad_request("There's nobody else in this chat to call.")
    if len(members) > MAX_CALL:
        raise bad_request(f"Calls work for up to {MAX_CALL} people. Start the call from a smaller group.", "call_too_big")
    mine = db.session.query(ChatCall).filter(ChatCall.workspace_id == ws.id, ChatCall.status.in_(("ringing", "live")),
                                             ChatCall.participants[str(me.id)]["state"].astext == "joined").all()
    for c in mine:  # one call at a time: leave the old one
        leave(c, me)
    now = _now().isoformat()
    parts = {str(m.user_id): {"state": "joined" if m.user_id == me.id else "invited", "at": now, "seen": now, "video": media == "video" and m.user_id == me.id}
             for m in members}
    call = ChatCall(workspace_id=ws.id, conversation_id=conv.id, started_by=me.id, media=media, status="ringing", participants=parts)
    db.session.add(call)
    db.session.flush()
    msg = post_message(conv, me, kind="call", body=f"{'Video' if media == 'video' else 'Voice'} call", data={"call_id": str(call.id), "media": media, "status": "ringing"},
                       notify=False)
    call.message_id = msg.id
    for m in members:
        if m.user_id != me.id:
            push.queue(m.user_id, {"id": None, "tag": f"call-{call.id}", "type": "team_call", "title": f"{me.name} is calling",
                                   "body": f"{'Video' if media == 'video' else 'Voice'} call" + (f" · {conv.title}" if conv.kind != "direct" and conv.title else "") + ". Tap to answer.",
                                   "link": f"/app/chat/{conv.id}?call={call.id}", "workspace_id": str(ws.id), "call_id": str(call.id)})
    return call


def _member_of_call(call: ChatCall, me_id) -> dict:
    p = (call.participants or {}).get(str(me_id))
    if p is None:
        raise not_found("Call")
    return p


def join(call: ChatCall, me: User) -> None:
    if call.status not in ("ringing", "live"):
        raise ApiError(409, "call_over", "This call has ended.")
    parts = _participants(call)
    if str(me.id) not in parts:
        # someone added to the group after the call started can still join it
        if not db.session.query(ChatMember.id).filter_by(conversation_id=call.conversation_id, user_id=me.id, left_at=None).first():
            raise not_found("Call")
        if sum(1 for p in parts.values() if p.get("state") == "joined") >= MAX_CALL:
            raise bad_request(f"This call already has {MAX_CALL} people.", "call_full")
    now = _now()
    parts[str(me.id)] = {**parts.get(str(me.id), {}), "state": "joined", "at": now.isoformat(), "seen": now.isoformat(), "video": call.media == "video"}
    call.participants = parts
    if call.status == "ringing" and me.id != call.started_by:
        call.status, call.answered_at = "live", now
        _update_call_message(call)


def decline(call: ChatCall, me: User) -> None:
    parts = _participants(call)
    p = parts.get(str(me.id))
    if p is None:
        raise not_found("Call")
    if p.get("state") == "invited":
        parts[str(me.id)] = {**p, "state": "declined", "at": _now().isoformat()}
        call.participants = parts
    _maybe_end(call)


def leave(call: ChatCall, me: User) -> None:
    parts = _participants(call)
    p = parts.get(str(me.id))
    if p is None:
        raise not_found("Call")
    if p.get("state") == "joined":
        parts[str(me.id)] = {**p, "state": "left", "at": _now().isoformat()}
        call.participants = parts
        db.session.query(ChatSignal).filter(ChatSignal.call_id == call.id, ChatSignal.to_user == me.id).delete(synchronize_session=False)
    _maybe_end(call)


def heartbeat(call: ChatCall, me_id, *, muted=None, video=None, screen=None, hand=None) -> None:
    parts = _participants(call)
    p = parts.get(str(me_id))
    if p is None or p.get("state") != "joined":
        return
    now = _now()
    changed = False
    for k, v in (("muted", muted), ("video", video), ("screen", screen)):
        if v is not None and bool(v) != bool(p.get(k)):
            p[k] = bool(v)
            changed = True
    if hand is not None and bool(hand) != bool(p.get("hand")):  # raised hand: kept with the time, so hands are taken in turn
        p["hand"] = now.isoformat() if hand else None
        changed = True
    try:
        old = dt.datetime.fromisoformat(p.get("seen"))
    except (TypeError, ValueError):
        old = None
    if changed or old is None or now - old > dt.timedelta(seconds=5):
        p["seen"] = now.isoformat()
        call.participants = parts


def expire(call: ChatCall) -> None:
    """Calls end by themselves: nobody answered in time, or everyone else has dropped off."""
    if call.status not in ("ringing", "live"):
        return
    now = _now()
    parts = _participants(call)
    changed = False
    ring_over = now - call.created_at > dt.timedelta(seconds=RING_SECONDS)
    for u, p in parts.items():
        if p.get("state") == "invited" and ring_over:
            p.update(state="missed", at=now.isoformat())
            changed = True
        elif p.get("state") == "joined" and not _fresh(p, now):
            p.update(state="left", at=now.isoformat())
            changed = True
    if changed:
        call.participants = parts
    _maybe_end(call)


def _maybe_end(call: ChatCall) -> None:
    if call.status not in ("ringing", "live"):
        return
    parts = call.participants or {}
    joined = [u for u, p in parts.items() if p.get("state") == "joined"]
    ringing = [u for u, p in parts.items() if p.get("state") == "invited"]
    if len(joined) >= 2 or (joined and ringing):
        return
    end(call)


def end(call: ChatCall) -> None:
    if call.status in ("ended", "missed"):
        return
    now = _now()
    parts = _participants(call)
    for p in parts.values():
        if p.get("state") == "invited":
            p.update(state="missed", at=now.isoformat())
        elif p.get("state") == "joined":
            p.update(state="left", at=now.isoformat())
    call.participants = parts
    call.status = "ended" if call.answered_at else "missed"
    call.ended_at = now
    db.session.query(ChatSignal).filter(ChatSignal.call_id == call.id).delete(synchronize_session=False)
    _update_call_message(call)
    if call.status == "missed":
        caller = users([call.started_by]).get(call.started_by, {}).get("name", "A colleague") if call.started_by else "A colleague"
        missed = [uuid.UUID(u) for u, p in parts.items() if p.get("state") == "missed"]
        declined = [u for u, p in parts.items() if p.get("state") == "declined"]
        if missed and not declined:
            notifications.notify(call.workspace_id, missed, "team_call", f"Missed {'video' if call.media == 'video' else 'voice'} call from {caller}",
                                 "Tap to call back.", f"/app/chat/{call.conversation_id}", {"call_id": str(call.id)})


def _update_call_message(call: ChatCall) -> None:
    if not call.message_id:
        return
    m = db.session.get(ChatMessage, call.message_id)
    if m is None:
        return
    d = dict(m.data or {})
    d["status"] = call.status
    if call.answered_at:
        d["duration_seconds"] = int(((call.ended_at or _now()) - call.answered_at).total_seconds())
    d["people"] = [u for u, p in (call.participants or {}).items() if p.get("state") in ("joined", "left") and p.get("seen")]
    m.data = d
    kind = "Video call" if call.media == "video" else "Voice call"
    m.body = {"ringing": kind, "live": f"{kind} · going on now", "missed": f"Missed {kind.lower()}"}.get(call.status) or (
        f"{kind} · {_clock(d.get('duration_seconds', 0))}")
    conv = db.session.get(ChatConversation, call.conversation_id)
    if conv and conv.last_message_at and m.created_at >= conv.last_message_at:
        conv.last_preview = _preview(m)[:200]


def _clock(s: int) -> str:
    s = max(0, int(s or 0))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def send_signal(call: ChatCall, me_id, to, kind: str, payload: dict) -> None:
    if call.status not in ("ringing", "live"):
        raise ApiError(409, "call_over", "This call has ended.")
    _member_of_call(call, me_id)
    try:
        to_id = uuid.UUID(str(to))
    except ValueError:
        raise bad_request("Unknown person in this call.")
    if str(to_id) not in (call.participants or {}) or to_id == me_id:
        raise bad_request("Unknown person in this call.")
    if kind not in ("offer", "answer", "ice", "bye", "renegotiate"):
        raise bad_request("Unknown call message.")
    import json

    if len(json.dumps(payload or {})) > 64_000:
        raise bad_request("That call message is too large.")
    db.session.add(ChatSignal(workspace_id=call.workspace_id, call_id=call.id, from_user=me_id, to_user=to_id, kind=kind, payload=payload or {}))


def take_signals(call: ChatCall, me_id, after: int) -> list[dict]:
    rows = (db.session.query(ChatSignal).filter(ChatSignal.call_id == call.id, ChatSignal.to_user == me_id, ChatSignal.seq > after)
            .order_by(ChatSignal.seq).limit(200).all())
    return [{"seq": r.seq, "from": str(r.from_user), "kind": r.kind, "payload": r.payload} for r in rows]


def ringing_for(ws_id, me_id) -> list[ChatCall]:
    rows = db.session.query(ChatCall).filter(ChatCall.workspace_id == ws_id, ChatCall.status.in_(("ringing", "live")),
                                             ChatCall.participants[str(me_id)]["state"].astext == "invited").all()
    for c in rows:
        expire(c)
    return [c for c in rows if c.status in ("ringing", "live") and (c.participants or {}).get(str(me_id), {}).get("state") == "invited"]


def my_live_call(ws_id, me_id) -> ChatCall | None:
    rows = db.session.query(ChatCall).filter(ChatCall.workspace_id == ws_id, ChatCall.status.in_(("ringing", "live")),
                                             ChatCall.participants[str(me_id)]["state"].astext == "joined").all()
    for c in rows:
        expire(c)
    return next((c for c in rows if c.status in ("ringing", "live")), None)


def call_history(ws_id, me_id, limit: int = 50) -> list[dict]:
    rows = (db.session.query(ChatCall).filter(ChatCall.workspace_id == ws_id, ChatCall.participants.has_key(str(me_id)))  # noqa: W601
            .order_by(ChatCall.created_at.desc()).limit(limit).all())
    convs = {c.id: c for c in db.session.query(ChatConversation).filter(ChatConversation.id.in_({r.conversation_id for r in rows}))} if rows else {}
    mem: dict = {}
    if convs:
        for cid, uid in db.session.query(ChatMember.conversation_id, ChatMember.user_id).filter(ChatMember.conversation_id.in_(list(convs))):
            mem.setdefault(cid, []).append(uid)
    pmap = users({u for us in mem.values() for u in us})
    out = []
    for r in rows:
        v = call_view(r, me_id)
        v["conversation_title"] = title_for(convs[r.conversation_id], me_id, mem, pmap) if r.conversation_id in convs else "Chat"
        v["incoming"] = r.started_by != me_id
        out.append(v)
    return out


def call_recordings(call: ChatCall) -> list[dict]:
    """Every recording saved from this call (someone may record twice), oldest first, with who saved it."""
    rows = (db.session.query(ChatMessage).filter(ChatMessage.conversation_id == call.conversation_id, ChatMessage.deleted_at.is_(None),
                                                 ChatMessage.data["call_id"].astext == str(call.id), ChatMessage.data["recording"].astext == "true")
            .order_by(ChatMessage.created_at).all())
    pmap = users({r.sender_id for r in rows})
    return [{**a, "url": attachment_url(a["file_id"]), "message_id": str(r.id), "by": (pmap.get(r.sender_id) or {}).get("name"), "at": _iso(r.created_at)}
            for r in rows for a in (r.attachments or []) if a.get("recording") and not a.get("hidden")]


# ---- "since you were away" -----------------------------------------------------------------------------------------------

def pulse(ws: Workspace, me: User, member: WorkspaceMember | None, since: dt.datetime | None, idle: bool | None = None) -> dict:
    touch_seen(member)
    if idle is not None:
        note_idle(me.id, idle)
    mark_delivered(ws.id, me.id)
    unread = unread_counts(me.id)
    rows = db.session.query(ChatMember).filter(ChatMember.user_id == me.id, ChatMember.workspace_id == ws.id, ChatMember.left_at.is_(None)).all()
    now = _now()
    muted = {m.conversation_id for m in rows if _muted(m, now)}
    mentions = mention_counts(me.id)
    total = sum(n for c, n in unread.items() if c not in muted) + sum(n for c, n in mentions.items() if c in muted)
    fresh = []
    if since is not None:
        q = (db.session.query(ChatMessage).join(ChatMember, and_(ChatMember.conversation_id == ChatMessage.conversation_id, ChatMember.user_id == me.id))
             .filter(ChatMessage.workspace_id == ws.id, ChatMember.left_at.is_(None), ChatMessage.created_at > since, ChatMessage.deleted_at.is_(None),
                     ChatMessage.sender_id.isnot(None), ChatMessage.sender_id != me.id, ChatMessage.kind != "system",
                     ChatMessage.created_at > func.coalesce(ChatMember.last_read_at, ChatMember.created_at))
             .order_by(ChatMessage.created_at.desc()).limit(5).all())
        fresh = [v for v in message_views(q, me.id) if uuid.UUID(v["conversation_id"]) not in muted or v["mentions_me"]]
        convs = {c.id: c for c in db.session.query(ChatConversation).filter(ChatConversation.id.in_({uuid.UUID(v["conversation_id"]) for v in fresh}))} if fresh else {}
        for v in fresh:
            c = convs.get(uuid.UUID(v["conversation_id"]))
            v["conversation_title"] = None if c is None or c.kind == "direct" else c.title
    ringing = ringing_for(ws.id, me.id)
    live = my_live_call(ws.id, me.id)
    ring_views = []
    if ringing:
        rconvs = {c.id: c for c in db.session.query(ChatConversation).filter(ChatConversation.id.in_({c.conversation_id for c in ringing}))}
        callers = users({c.started_by for c in ringing if c.started_by})
        for c in ringing:
            v = call_view(c, me.id)
            conv = rconvs.get(c.conversation_id)
            caller = callers.get(c.started_by, {}).get("name") if c.started_by else None
            # a one-on-one call shows who is calling; a group call shows the group (the card names the caller too)
            v["conversation_title"] = (caller or "Colleague") if conv is None or conv.kind == "direct" else conv.title
            v["caller_name"] = caller
            ring_views.append(v)
    return {"unread_total": total, "unread": {str(k): v for k, v in unread.items()}, "fresh": fresh,
            "ringing": ring_views, "live_call": call_view(live, me.id) if live else None, "server_time": _iso(now),
            "me_status": manual_status(me.preferences, now), "quiet": me.id in quiet_ids(ws.id, [me.id]), "cabin": cabin_calls_for(ws.id, me.id)}


# ---- call to cabin ---------------------------------------------------------------------------------------------------------
# A manager or the owner asks a colleague to come over. The colleague gets a pop-up (like a reminder, with a sound) on any
# page, and a push on their phone; their answer goes back into the chat between the two of them.

CABIN_MINUTES = 30  # an unanswered call to the cabin pops up for this long
CABIN_ANSWERS = {"coming": "On my way 🚶", "soon": "Coming in 5 minutes ⏳", "busy": "Busy right now, I'll come as soon as I'm free 🙏"}


def can_call_to_cabin(ws: Workspace, by_id, user_id) -> bool:
    """The owner and admins can call anyone; a manager can call the people who report to them (or rank below them)."""
    from app.services import reminders

    if by_id == user_id:
        return False
    member = db.session.query(WorkspaceMember).filter_by(workspace_id=ws.id, user_id=by_id, status="active").one_or_none()
    if member is None:
        return False
    perms = set(member.role.permissions or [])
    scope = reminders.visible_users(member, perms)
    return scope is None or user_id in scope


def call_to_cabin(ws: Workspace, by: User, user_id, note: str | None = None) -> ChatMessage:
    (uid,) = _check_people(ws.id, [user_id]) or {None}
    if not can_call_to_cabin(ws, by.id, uid):
        raise forbidden("Only the owner and managers can call someone to their cabin, and a manager only their own team.", "not_allowed")
    note = (note or "").strip()[:200] or None
    conv = get_or_create_direct(ws, by, uid)
    m = post_message(conv, by, body="🚪 Please come to my cabin" + (f"\n{note}" if note else ""),
                     data={"cabin": {"to": str(uid), "status": "waiting", "note": note}}, notify=False)
    push.queue(uid, {"id": None, "tag": f"cabin-{m.id}", "type": "cabin", "title": f"{by.name} is calling you to their cabin", "body": note or "Tap to answer",
                     "link": f"/app/chat/{conv.id}", "workspace_id": str(ws.id), "conversation_id": str(conv.id), "require_interaction": True})
    return m


def cabin_calls_for(ws_id, me_id) -> list[dict]:
    """Calls to the cabin waiting for this person's answer (newest first)."""
    since = _now() - dt.timedelta(minutes=CABIN_MINUTES)
    rows = (db.session.query(ChatMessage).join(ChatMember, and_(ChatMember.conversation_id == ChatMessage.conversation_id, ChatMember.user_id == me_id))
            .filter(ChatMessage.workspace_id == ws_id, ChatMessage.created_at > since, ChatMessage.deleted_at.is_(None), ChatMember.left_at.is_(None),
                    ChatMessage.data["cabin"]["to"].astext == str(me_id), ChatMessage.data["cabin"]["status"].astext == "waiting")
            .order_by(ChatMessage.created_at.desc()).limit(5).all())
    pmap = users({r.sender_id for r in rows})
    return [{"id": str(r.id), "conversation_id": str(r.conversation_id), "from": pmap.get(r.sender_id), "note": (r.data or {}).get("cabin", {}).get("note"),
             "at": _iso(r.created_at)} for r in rows]


def answer_cabin(m: ChatMessage, conv: ChatConversation, me: User, answer: str) -> ChatMessage:
    cabin = dict((m.data or {}).get("cabin") or {})
    if cabin.get("to") != str(me.id):
        raise forbidden("This call to the cabin was for someone else.")
    if answer not in CABIN_ANSWERS:
        raise bad_request("Answer with coming, soon or busy.")
    cabin.update(status=answer, answered_at=_iso(_now()))
    m.data = {**(m.data or {}), "cabin": cabin}
    return post_message(conv, me, body=CABIN_ANSWERS[answer], reply_to_id=m.id, data={"cabin_answer": answer})
