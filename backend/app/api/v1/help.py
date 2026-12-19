"""Help page: the user guide, and a chat that answers how-to questions from it (never from the workspace's data)."""
from __future__ import annotations

from typing import Literal

from flask import Blueprint, g
from pydantic import Field

from app.core.auth import protect
from app.core.responses import ok
from app.extensions import db, limiter
from app.schemas.common import Schema, parse
from app.services import help_guide, language
from app.services.ai import help as help_ai

bp = Blueprint("help", __name__, url_prefix="/api/v1/help")


@bp.get("/guide")
@protect(allow_restricted=True)
def guide():
    return ok({**help_guide.public(language.for_request(), g.features), "ai": help_ai.ai_available(), "support": help_ai.SUPPORT})


class Turn(Schema):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=4000)


class AskIn(Schema):
    question: str = Field(min_length=1, max_length=1000)
    history: list[Turn] = Field(default_factory=list, max_length=12)


@bp.post("/ask")
@protect(allow_restricted=True)
@limiter.limit("20 per minute")
def ask():
    d = parse(AskIn)
    out = help_ai.answer(d.question.strip(), [t.model_dump() for t in d.history], language.for_request())
    db.session.commit()  # AI usage row, when the AI answered
    return ok(out)
