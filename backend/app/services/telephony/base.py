"""What a calling provider has to do for CRM-Wala, so Exotel, Twilio and later others plug in the same way.

The CRM never shows a client's number to the employee: the provider calls both sides from the company number
(the "ExoPhone" on Exotel) and bridges them. Webhooks from the provider land on
/api/v1/inbound/calls/<webhook_token>/<hook>, and the adapter turns them into the small records below.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from flask import Request, Response


@dataclass
class Leg:
    """One webhook from the provider about a call: an inbound call asking where to ring, or a status update."""

    call_sid: str
    from_number: str | None = None  # E.164 digits, no "+"
    to_number: str | None = None
    status: str | None = None  # ringing|in_progress|completed|missed|failed
    answered_number: str | None = None  # the number that picked up (the employee's phone)
    duration: int | None = None
    recording_url: str | None = None
    answered_client: str | None = None  # browser calling: the CRM identity ("u<user id hex>") that picked up in the browser
    raw: dict = field(default_factory=dict)


@dataclass
class Dial:
    """Who to ring for a call, in order. The first that answers gets the call."""

    numbers: list[str]  # E.164 digits, no "+"
    caller_id: str  # what the person being rung sees: always the company number
    record: bool = True
    ring_seconds: int = 30
    greeting: str | None = None  # spoken to the client while we ring
    status_url: str | None = None  # where the provider reports when each ring / conversation starts and ends
    # Twilio only: who to ring as people (a person can be rung on their mobile and in the CRM page at once),
    # where to ask "what next?" when the ring or conversation ends, and the CRM call id / record name for the browser.
    people: list[dict] = field(default_factory=list)  # [{"number": "9198…" | None, "client": "u…" | None}]
    to_client: bool = False  # this rings the client (an outgoing call), not employees
    action_url: str | None = None
    call_id: str | None = None
    label: str | None = None


class Provider:
    key: str = ""
    name: str = ""
    # Fields the admin fills in when connecting; `secret` ones are never sent back to the browser.
    fields: list[dict] = []
    # Webhook names the admin pastes into the provider's console, with what each one is for.
    hooks: dict[str, str] = {}
    # Hooks the admin has to paste somewhere themselves (the rest the provider is told about by the CRM).
    shown_hooks: tuple[str, ...] = ("connect", "handover")
    # How employees can talk: "phone" (their own mobile is rung) and, for some providers, "browser" (in the CRM page).
    modes: tuple[str, ...] = ("phone",)
    # Rings one person at a time and asks the "handover" hook what to do next (Exotel rings its whole list itself).
    one_at_a_time: bool = False
    # Can move a live call to a colleague straight away, without the employee hanging up first.
    live_transfer: bool = False
    # Has the "ring the client first" call-flow option (Exotel); others can hand over any call anyway.
    has_client_first: bool = False
    # Reports the end of each ring on its own (hook "status", leg=agent|client) instead of in the "what next?" request,
    # so the CRM can't always tell from that request whether the person picked up (Edesy).
    ring_end_hook: bool = False
    # Recording is switched per call from the CRM (Exotel, Twilio), not only in the provider's own portal (Edesy).
    can_record: bool = True
    # The CRM can fetch and play this provider's recordings itself (see fetch_recording), signed-in members only.
    plays_recordings: bool = False

    def verify(self, creds: dict) -> str:
        """Check the credentials with the provider and return a label for the connection ("Exotel · 080 4719 0000")."""
        raise NotImplementedError

    def setup(self, creds: dict, urls: dict[str, str]) -> dict:
        """After a connect: point the provider at the CRM's webhooks. Returns extra values to save with the credentials."""
        return {}

    def authentic(self, creds: dict, req: Request, url: str) -> bool:
        """Whether a webhook really comes from the provider (the secret token in the URL is checked before this)."""
        return True

    def start_call(self, creds: dict, *, agent: str, client: str, status_url: str, record: bool, ring_seconds: int, ref: str) -> str:
        """Ring the employee first, then the client, both seeing the company number. Returns the provider's call id."""
        raise NotImplementedError

    def set_recording(self, creds: dict, on: bool) -> None:
        """Switch call recording on or off at the provider, for providers that keep it as an account setting."""

    def fetch_recording(self, creds: dict, call_sid: str) -> tuple[bytes, str]:
        """The audio of a finished call and its media type. Raises ApiError 404 "recording_not_ready" if there is none yet."""
        raise NotImplementedError

    def can_transfer(self, creds: dict, direction: str) -> bool:
        """Whether a live call in this direction can be handed to a colleague."""
        return False

    def parse(self, hook: str, req: Request) -> Leg | None:
        raise NotImplementedError

    def dial_response(self, dial: Dial) -> Response:
        """Answer the provider's "who should I ring?" webhook."""
        raise NotImplementedError

    def branch_response(self, go_on: bool) -> Response:
        """Answer a yes/no webhook in the call flow (is there a hand-over waiting?)."""
        raise NotImplementedError

    def move_call(self, creds: dict, call_sid: str, response: Response) -> None:
        """Hand a live call over right away: run new instructions (ring the colleague) on the client's side of the call."""
        raise NotImplementedError

    def browser_token(self, creds: dict, identity: str, ttl: int) -> str:
        """A short-lived token that lets the CRM page make and take calls for this identity."""
        raise NotImplementedError
