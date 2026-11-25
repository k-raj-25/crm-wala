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
# Mira has one voice, always: Marin (a warm woman's voice), in English, Hindi and Hinglish alike.
VOICE = "marin"
STYLE = ("You are Mira, a warm, friendly woman. Speak like a sharp colleague on a phone call: relaxed and natural, with an easy conversational pace and small natural pauses between "
         "thoughts. Never sound like you are reading from a script. You are equally fluent in English, Hindi and Hinglish (Hindi mixed with English words): speak whichever the text is "
         "in with a natural, clear Indian accent, and pronounce Hindi words the way a native Hindi speaker does. Keep the same warm voice in every language.")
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


def synthesize(text: str) -> bytes:
    """WAV bytes of `text` read aloud."""
    if not available():
        raise bad_request("Natural voice needs an OpenAI key in Settings → AI assistant.", "natural_voice_unavailable")
    words = clean(text)[:MAX_CHARS]
    if not words:
        raise bad_request("Nothing to say.", "empty_text")
    key = ai_settings.resolve().key
    voice = VOICE
    last: httpx.Response | None = None
    for model in (MODEL, FALLBACK_MODEL):
        payload = {"model": model, "voice": voice, "input": words, "response_format": "wav"}  # wav starts fastest (no encoding wait)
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


# What the person said to Mira, written down by OpenAI, which works out the language by itself (a browser's listener only knows one
# language at a time). Mira knows exactly three languages: English, Hindi (Devanagari) and Hinglish (Hindi words in English letters).
# Spoken Hindi and Urdu sound the same, so the model sometimes writes Hindi in Urdu (Arabic) script; that is never allowed here.
HEAR_MODEL, HEAR_FALLBACK = "gpt-4o-transcribe", "whisper-1"
HEAR_PROMPT = ("A person talking to Mira, the assistant in a real estate CRM in India. They speak English, Hindi, or Hinglish (Hindi mixed with English words), "
               "and may switch between them. Write exactly what they said: Hindi words in Devanagari (never in Urdu or Arabic script), English words in English letters. "
               "Common words: lead, site visit, follow-up, booking, flat, tower, campaign, template, WhatsApp, approve, task.")
ARABIC_SCRIPT = re.compile(r"[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]")


def has_urdu_script(text: str) -> bool:
    """Urdu (Arabic script) letters in the text. Mira has no Urdu: this is Hindi that was written in the wrong script."""
    return bool(ARABIC_SCRIPT.search(text or ""))


def _transcribe(key: str, model: str, audio: bytes, filename: str, mime: str, language: str | None = None) -> httpx.Response:
    data = {"model": model, "prompt": HEAR_PROMPT, **({"language": language} if language else {})}
    try:
        return httpx.post("https://api.openai.com/v1/audio/transcriptions", headers={"Authorization": f"Bearer {key}"}, data=data,
                          files={"file": (filename, audio, mime)}, timeout=30)
    except httpx.HTTPError:
        raise ApiError(502, "ai_provider_error", "Couldn't reach the AI service. Please try again.")


def hear(audio: bytes, filename: str, mime: str) -> str:
    if not available():
        raise bad_request("Listening in any language needs an OpenAI key in Settings → AI assistant.", "natural_voice_unavailable")
    key = ai_settings.resolve().key
    last: httpx.Response | None = None
    for model in (HEAR_MODEL, HEAR_FALLBACK):
        r = _transcribe(key, model, audio, filename, mime)
        if r.status_code < 400:
            text = (r.json().get("text") or "").strip()
            if has_urdu_script(text):
                # It was Hindi (or Hinglish) written as Urdu: ask again with Hindi fixed as the language, which writes Devanagari.
                again = _transcribe(key, model, audio, filename, mime, "hi")
                if again.status_code < 400:
                    text = (again.json().get("text") or "").strip() or text
            # the prompt itself sometimes comes back when nothing was said
            return "" if text and text in HEAR_PROMPT else text
        last = r
        if r.status_code in (401, 403, 429):
            break
    providers._fail("openai", last)
    raise ApiError(502, "ai_provider_error", "Couldn't hear that.")
