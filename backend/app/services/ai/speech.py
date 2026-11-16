"""Spoken answers for the voice assistant: a human-sounding voice from the workspace's own OpenAI key.

Browsers ship text-to-speech voices that range from lifelike (Edge "Natural") to robotic (old desktop voices), and which one a
person gets is luck. When the workspace's AI key is OpenAI's, the voice assistant reads English answers with OpenAI's speech
model instead, so every device sounds the same and like a person. Without that key the browser's best voice is used."""
from __future__ import annotations

import re

import httpx

from app.core.errors import ApiError, bad_request
from app.services.ai import providers, settings as ai_settings

MODEL, FALLBACK_MODEL = "gpt-4o-mini-tts", "tts-1"
# (id, label shown in the voice picker). The first is the default.
VOICES: list[tuple[str, str]] = [("marin", "Marin (woman, warm)"), ("coral", "Coral (woman, friendly)"), ("sage", "Sage (woman, calm)"), ("shimmer", "Shimmer (woman, bright)"),
                                 ("nova", "Nova (woman, lively)"), ("cedar", "Cedar (man, warm)"), ("ash", "Ash (man, relaxed)"), ("echo", "Echo (man, clear)")]
VOICE_IDS = {v for v, _ in VOICES}
STYLE = ("Speak like a friendly, sharp colleague on a phone call: relaxed, warm and natural, with an easy conversational pace and small natural pauses between "
         "thoughts. Never sound like you are reading from a script. Clear, neutral Indian English accent.")
MAX_CHARS = 500


def available() -> bool:
    """True when this workspace's AI key can make speech (OpenAI's)."""
    cfg = ai_settings.resolve()
    return cfg.provider == "openai" and bool(cfg.key) and cfg.source != "basic"


def clean(text: str) -> str:
    """Only words a person would say: no markdown, links, ids or emoji."""
    t = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text or "")
    t = re.sub(r"https?://\S+", "", t)
    t = re.sub(r"[*_`#|>~]+", "", t)
    t = re.sub(r"[\U0001F000-\U0001FFFF☀-➿️]", "", t)
    return re.sub(r"\s+", " ", t).strip()


def synthesize(text: str, voice: str | None = None) -> bytes:
    """MP3 bytes of `text` read aloud."""
    if not available():
        raise bad_request("Natural voice needs an OpenAI key in Settings → AI assistant.", "natural_voice_unavailable")
    words = clean(text)[:MAX_CHARS]
    if not words:
        raise bad_request("Nothing to say.", "empty_text")
    key = ai_settings.resolve().key
    voice = voice if voice in VOICE_IDS else VOICES[0][0]
    last: httpx.Response | None = None
    for model in (MODEL, FALLBACK_MODEL):
        payload = {"model": model, "voice": voice, "input": words, "response_format": "mp3"}
        if model == MODEL:
            payload["instructions"] = STYLE
        try:
            r = httpx.post("https://api.openai.com/v1/audio/speech", headers={"Authorization": f"Bearer {key}"}, json=payload, timeout=30)
        except httpx.HTTPError:
            raise ApiError(502, "ai_provider_error", "Couldn't reach the AI service. Please try again.")
        if r.status_code < 400:
            return r.content
        last = r
        if r.status_code in (401, 403, 429):  # the key itself is the problem, a second model won't help
            break
    providers._fail("openai", last)  # raises the provider's own message
    raise ApiError(502, "ai_provider_error", "Couldn't make the voice.")
