"""NoBroker leads. NoBroker has no lead API and its login is a one-time code sent to a phone, so the CRM cannot log in for the
owner the way it does for 99acres. What NoBroker does send is an e-mail alert for every enquiry. The owner connects the mailbox
those alerts go to (IMAP, the same login as Settings > Email or any other mailbox), and every 15 minutes we read new mail from
NoBroker and turn each alert into a lead through `portal_leads.intake()`. Nothing is marked read, moved or deleted.

The alerts can also be forwarded to the inbound e-mail webhook, or pushed by NoBroker's team to /api/v1/inbound/nobroker/<token>.
"""
from __future__ import annotations

import datetime as dt
import email
import html
import imaplib
import logging
import re
import socket
import ssl
from email import policy
from email.utils import parseaddr

from app.extensions import db
from app.models import Integration, Workspace
from app.models.base import utcnow
from app.services import integrations, portal_leads

log = logging.getLogger("app.nobroker")
PROVIDER = PORTAL = "nobroker"
FIRST_SYNC = dt.timedelta(days=7)
EVERY = dt.timedelta(minutes=15)
MAX_PER_SYNC = 200  # a mailbox with years of NoBroker mail: take the newest, the rest follow on the next runs

# Mail server for the address' domain, and for the SMTP server already saved in Settings > Email.
IMAP_BY_DOMAIN = {"gmail.com": "imap.gmail.com", "googlemail.com": "imap.gmail.com", "outlook.com": "outlook.office365.com",
                  "hotmail.com": "outlook.office365.com", "live.com": "outlook.office365.com", "zoho.com": "imap.zoho.com",
                  "zohomail.in": "imap.zoho.in", "yahoo.com": "imap.mail.yahoo.com", "yahoo.co.in": "imap.mail.yahoo.com", "rediffmail.com": "imap.rediffmail.com"}
IMAP_BY_SMTP = {"smtp.gmail.com": "imap.gmail.com", "smtp.office365.com": "outlook.office365.com", "smtp-mail.outlook.com": "outlook.office365.com",
                "smtp.zoho.in": "imap.zoho.in", "smtp.zoho.com": "imap.zoho.com", "smtp.mail.yahoo.com": "imap.mail.yahoo.com"}

# Subjects of NoBroker mail that carries an enquiry; newsletters and listing tips don't match and are left alone.
_LEAD_SUBJECT = re.compile(r"interest|enquir|inquir|\blead|contact|wants? to|response|call ?back|visit|buyer|tenant|requirement", re.I)


_PROPERTY_IN_TEXT = re.compile(r"(?:interested in|enquir\w* (?:on|for|about)|inquir\w* (?:on|for|about)|contacted you (?:for|about))\s+"
                               r"(?:your\s+)?(?:property|project|listing|flat|home)?\s*[:\-]?\s*([^\n]{4,})", re.I)


class MailboxError(Exception):
    def __init__(self, message: str, *, login: bool = False):
        super().__init__(message)
        self.login = login


def guess_host(address: str, smtp_host: str | None = None) -> str | None:
    if smtp_host:
        return IMAP_BY_SMTP.get(smtp_host.lower()) or (re.sub(r"^smtp\.", "imap.", smtp_host.lower()) if smtp_host.lower().startswith("smtp.") else None)
    return IMAP_BY_DOMAIN.get(parseaddr(address)[1].rpartition("@")[2].lower())


def company_mailbox(ws_id) -> dict | None:
    """The company email from Settings > Email as an IMAP login, if it is set up."""
    from app.services import company_email

    i = company_email.active(ws_id)
    if i is None:
        return None
    c = integrations.get_creds(i)
    host = guess_host(c.get("username", ""), c.get("host"))
    return {"username": c["username"], "password": c["password"], "host": host, "port": 993} if host and c.get("username") and c.get("password") else None


def _friendly(e: Exception, host: str) -> MailboxError:
    if isinstance(e, imaplib.IMAP4.error):
        msg = str(e).strip("b'\"")
        return MailboxError("The mailbox rejected the login. For Gmail and Google Workspace use an app password (myaccount.google.com/apppasswords), "
                            f"not your normal password, and make sure IMAP is allowed for this mailbox. The server said: {msg[:160]}", login=True)
    if isinstance(e, socket.gaierror):
        return MailboxError(f"Couldn't find the mail server “{host}”. Check the IMAP server name.")
    if isinstance(e, (ConnectionError, TimeoutError, socket.timeout, ssl.SSLError, OSError)):
        return MailboxError(f"Couldn't reach the mail server {host} on port 993 ({type(e).__name__}). We'll try again on the next check.")
    return MailboxError(f"The mail server said: {str(e)[:200]}")


def _open(creds: dict) -> imaplib.IMAP4:
    host = creds["host"]
    try:
        m = imaplib.IMAP4_SSL(host, int(creds.get("port") or 993), timeout=20)
    except Exception as e:
        raise _friendly(e, host) from e
    try:
        m.login(creds["username"], creds["password"])
        typ, _ = m.select("INBOX", readonly=True)  # read-only: nothing is marked as read
        if typ != "OK":
            raise MailboxError("Logged in, but couldn't open the inbox of this mailbox.")
    except MailboxError:
        _close(m)
        raise
    except Exception as e:
        _close(m)
        raise _friendly(e, host) from e
    return m


def _close(m) -> None:
    try:
        m.logout()
    except Exception:
        pass


def verify(creds: dict) -> None:
    _close(_open(creds))


# ---- reading one mail ---------------------------------------------------------------------------------------------------

def html_to_text(s: str) -> str:
    """Enough of an HTML renderer for alert mails: each table cell, row, paragraph and line break on its own line."""
    s = re.sub(r"(?is)<(script|style|head)\b.*?</\1>", " ", s)
    s = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|td|th|li|h[1-6]|table)>", "\n", s)
    s = html.unescape(re.sub(r"<[^>]+>", " ", s))
    return "\n".join(ln for ln in (re.sub(r"[ \t\xa0]+", " ", x).strip() for x in s.splitlines()) if ln)


def read_message(raw: bytes) -> dict:
    msg = email.message_from_bytes(raw, policy=policy.default)
    body = ""
    plain, rich = msg.get_body(preferencelist=("plain",)), msg.get_body(preferencelist=("html",))
    if plain is not None:
        body = plain.get_content()
    if rich is not None and len(body.strip()) < 40:  # some alerts have an empty or "view in browser" text part
        body = html_to_text(rich.get_content())
    return {"from": parseaddr(str(msg.get("From", "")))[1].lower(), "subject": str(msg.get("Subject", "")), "text": body,
            "message_id": str(msg.get("Message-ID", "")).strip() or None}


def is_lead_mail(m: dict) -> bool:
    return portal_leads.looks_like_nobroker(m["from"], m["subject"], m["text"]) and bool(_LEAD_SUBJECT.search(m["subject"] or ""))


def intake_mail(ws: Workspace, m: dict, via: str = "email"):
    """One NoBroker alert -> (lead, created, why_skipped)."""
    e = portal_leads.parse_email(m["subject"], m["text"])
    e.raw = {**e.raw, "from": m["from"]}
    if e.property is None and (p := _PROPERTY_IN_TEXT.search(m["text"] or "")):  # "A buyer is interested in your property 3 BHK Flat in …"
        e.property = p.group(1).strip(" .")[:300] or None
    hidden = bool(e.phone and portal_leads.hidden_phone(e.phone))
    lead, created = portal_leads.intake(ws, e, via=via, dedupe_key=m.get("message_id"), portal=PORTAL)
    return lead, created, (None if lead else "hidden" if hidden else "no_contact")


# ---- checking the mailbox -----------------------------------------------------------------------------------------------

def get(ws_id) -> Integration | None:
    return integrations.get(ws_id, PROVIDER)


def sync(i: Integration, ws: Workspace) -> dict:
    """Read NoBroker mail that arrived since the last check and turn each enquiry into a lead. Leaves status/last_error on `i`."""
    creds = integrations.get_creds(i)
    cfg = dict(i.config or {})
    now = utcnow()
    portal_leads.bind(ws)
    seen = created = hidden = 0
    try:
        m = _open(creds)
    except MailboxError as e:
        i.status, i.last_error = ("reconnect" if e.login else "error"), str(e)
        return {"seen": 0, "created": 0, "error": str(e)}
    try:
        validity = (m.untagged_responses.get("UIDVALIDITY") or [b""])[0]
        validity = validity.decode() if isinstance(validity, bytes) else str(validity)
        last_uid = int(cfg.get("last_uid") or 0) if cfg.get("uidvalidity") == validity else 0
        since = dt.datetime.fromisoformat(cfg["synced_until"]) - dt.timedelta(days=1) if cfg.get("synced_until") else now - FIRST_SYNC
        since = max(since, now - dt.timedelta(days=30))
        typ, data = m.uid("SEARCH", None, "SINCE", since.strftime("%d-%b-%Y"), "FROM", '"nobroker"')
        if typ != "OK":
            raise MailboxError("The mail server wouldn't search the inbox. We'll try again on the next check.")
        uids = sorted(int(u) for u in (data[0] or b"").split() if int(u) > last_uid)[-MAX_PER_SYNC:]
        for uid in uids:
            typ, parts = m.uid("FETCH", str(uid), "(BODY.PEEK[])")
            raw = next((p[1] for p in parts or [] if isinstance(p, tuple) and len(p) > 1), None)
            if typ != "OK" or raw is None:
                continue
            mail = read_message(raw)
            if is_lead_mail(mail):
                seen += 1
                _, new, why = intake_mail(ws, mail)
                created += int(new)
                hidden += int(why == "hidden")
            last_uid = max(last_uid, uid)
    except MailboxError as e:
        i.status, i.last_error = "error", str(e)
        return {"seen": seen, "created": created, "error": str(e)}
    except (imaplib.IMAP4.error, OSError) as e:
        err = _friendly(e, creds["host"])
        i.status, i.last_error = "error", str(err)
        return {"seen": seen, "created": created, "error": str(err)}
    finally:
        _close(m)
    result = {"seen": seen, "created": created, "hidden": hidden, "at": now.isoformat()}
    cfg.update(last_result=result, last_uid=last_uid, uidvalidity=validity, synced_until=now.isoformat())
    i.config, i.status, i.last_error, i.last_synced_at = cfg, "connected", None, now
    return result


def sync_due() -> dict:
    """Celery beat / run-jobs: check every connected NoBroker mailbox that hasn't been checked in the last 15 minutes."""
    from app.core.tenant import tenant_scope

    now, done = utcnow(), {}
    rows = [(i.id, i.workspace_id) for i in db.session.query(Integration).filter(Integration.provider == PROVIDER, Integration.status.in_(("connected", "error")))
            if not i.last_synced_at or now - i.last_synced_at >= EVERY - dt.timedelta(minutes=1)]
    for iid, wid in rows:
        try:
            with tenant_scope(wid):
                i, ws = db.session.get(Integration, iid), db.session.get(Workspace, wid)
                done[str(wid)] = sync(i, ws)
                db.session.commit()
        except Exception as e:  # one workspace must never stop the others
            db.session.rollback()
            log.exception("NoBroker sync failed for %s", wid)
            done[str(wid)] = {"error": str(e)[:200]}
    return {"workspaces": len(rows), "created": sum(r.get("created", 0) for r in done.values())}
