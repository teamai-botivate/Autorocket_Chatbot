"""Voice input: the browser records a short clip, the server sends it to AssemblyAI and returns the text.

Speech-to-text only. The AssemblyAI key stays on the server (env ASSEMBLYAI_API_KEY); audio and text are never
logged or stored. Read-only with respect to AutoRocket: nothing is written anywhere.
"""
from __future__ import annotations

import asyncio
import logging
import time

import httpx

from .config import get_settings

log = logging.getLogger("chatbot.voice")
BASE = "https://api.assemblyai.com/v2"
MAX_AUDIO_BYTES = 12 * 1024 * 1024
POLL_EVERY = 1.0
MAX_WAIT = 60.0
KEYTERMS = ["AutoRocket", "Tally", "GST", "lakh", "crore", "ledger", "voucher", "invoice", "receivable", "payable",
            "outstanding", "purchase order", "indent", "GRN", "dispatch", "attendance", "payroll", "petty cash"]


class VoiceError(Exception):
    """Message is safe to show to the user."""


def enabled() -> bool:
    return bool(get_settings().assemblyai_api_key)


def _models() -> list[str]:
    return [m.strip() for m in get_settings().assemblyai_models.split(",") if m.strip()]


async def transcribe(audio: bytes, client: httpx.AsyncClient | None = None) -> str:
    key = get_settings().assemblyai_api_key
    if not key:
        raise VoiceError("Voice input is not configured.")
    if not audio or len(audio) < 800:
        raise VoiceError("I could not hear anything. Please try again.")
    if len(audio) > MAX_AUDIO_BYTES:
        raise VoiceError("That recording is too long. Please keep it under two minutes.")
    own = client is None
    c = client or httpx.AsyncClient(timeout=30.0)
    hdr = {"authorization": key}
    try:
        up = await c.post(f"{BASE}/upload", headers={**hdr, "content-type": "application/octet-stream"}, content=audio)
        if up.status_code != 200 or not up.json().get("upload_url"):
            raise VoiceError("Voice service is unavailable right now.")
        body: dict = {"audio_url": up.json()["upload_url"], "language_detection": True, "punctuate": True, "format_text": True,
                      "word_boost": KEYTERMS, "boost_param": "default"}
        models = _models()
        if models:
            body["speech_models"] = models
        tr = await c.post(f"{BASE}/transcript", headers=hdr, json=body)
        if tr.status_code == 400 and models:  # a model name this account does not know: retry on the default model
            body.pop("speech_models", None)
            tr = await c.post(f"{BASE}/transcript", headers=hdr, json=body)
        if tr.status_code != 200 or not tr.json().get("id"):
            raise VoiceError("Voice service is unavailable right now.")
        tid = tr.json()["id"]
        t0 = time.monotonic()
        while time.monotonic() - t0 < MAX_WAIT:
            await asyncio.sleep(POLL_EVERY)
            r = await c.get(f"{BASE}/transcript/{tid}", headers=hdr)
            if r.status_code != 200:
                raise VoiceError("Voice service is unavailable right now.")
            j = r.json()
            if j.get("status") == "completed":
                text = (j.get("text") or "").strip()
                if not text:
                    raise VoiceError("I could not hear anything. Please try again.")
                return text
            if j.get("status") == "error":
                raise VoiceError("I could not understand that recording. Please try again.")
        raise VoiceError("Voice service took too long. Please try again.")
    except VoiceError:
        raise
    except Exception as e:  # noqa: BLE001 - never log the audio, the key or the transcript
        log.warning("voice upstream failed (%s)", type(e).__name__)
        raise VoiceError("Voice service is unavailable right now.") from None
    finally:
        if own:
            await c.aclose()
