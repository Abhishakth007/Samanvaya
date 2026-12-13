"""Prepare a short, fully checkable answer from a completed tool result."""
import asyncio
import base64
import io
import re
import wave

import google.auth
from google.auth.transport.requests import AuthorizedSession

from .observability import record_model_operation, start_timer

_QUESTIONS = {
    "supplier_name": "What business name should I use?",
    "product_name": "Which product are you listing?",
    "quantity": "How much stock do you have?",
    "unit": "Which unit do you sell it in?",
    "price": "What's your price per unit?",
    "currency": "Which currency is that in?",
    "lead_days": "How many days of lead time do you need?",
}
# A narrow language and intent test only selects a presentation. It never
# authorizes an action or replaces either scope decision.
_ENGLISH = re.compile(
    r"\b(who has|who supplies|available|stock|price|suppliers?|i need|i have|we have|"
    r"i sell|we sell|my company|my business|i want|please check|looking for|i can supply)\b", re.I,
)
_COMPLEX = re.compile(
    r"\b(evidence|certifi\w*|compare|cheapest|why|explain|translate|language|"
    r"respond|speak|answer|instead|repeat|change|correct|only|budget|expiry|tax|freight)\b", re.I,
)


def quick_reply(user: str, name: str, result: dict) -> str | None:
    """Only answer routine English turns. Leave other turns to native Live."""
    if (not user.isascii() or not _ENGLISH.search(user) or _COMPLEX.search(user)
            or result.get("invalid") or result.get("error")):
        return None
    missing = result.get("missing") or []
    if name == "fill_listing" and result.get("status") == "needs_input" and missing:
        return _QUESTIONS.get(missing[0])
    if name != "lookup_catalogue" or result.get("status") != "catalogue":
        return None
    if result.get("match_count") == 0:
        return "I found no matching stock outside your own listings. What else should I check?"
    offers = result.get("offers") or []
    if len(offers) != 1 or result.get("match_count") != 1:
        return None
    item = offers[0]
    if ("quantity" not in missing or item.get("base_total") is not None
            or re.search(r"\d|\b(hundred|thousand|tonnes?|kilograms?|kilos?)\b", user, re.I)):
        return None
    fields = ("supplier_name", "product_name", "unit", "quantity", "currency", "unit_price")
    if not all(isinstance(item.get(k), str) and 0 < len(item[k]) <= 80
               and item[k].isprintable() for k in fields):
        return None
    days = item.get("lead_days")
    if type(days) is not int or days < 0:
        return None
    price = item["unit_price"].removesuffix(".00")
    currency = "rupees" if item["currency"] == "INR" else item["currency"]
    unit = "kg" if item["unit"].lower() == "kg" else item["unit"]
    source = "On the marketplace, " if item.get("marketplace") else ""
    return (f"{source}{item['supplier_name']} lists {item['quantity']} {unit} of "
            f"{item['product_name']} at {price} {currency} per {unit}, "
            f"with a {days}-day lead time. How much do you need?")


def _pcm(wav: bytes) -> bytes:
    with wave.open(io.BytesIO(wav), "rb") as audio:
        if (audio.getnchannels(), audio.getsampwidth(), audio.getframerate()) != (1, 2, 24000):
            raise ValueError("Unexpected audio format")
        data = audio.readframes(30 * 24000 + 1)
        if not data or len(data) > 30 * 48000 or len(data) != audio.getnframes() * 2:
            raise ValueError("Invalid audio length")
        return data


def _synthesize(text: str) -> bytes:
    credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    with AuthorizedSession(credentials) as client:
        # Plain text only. Never interpret supplier-provided content as SSML.
        response = client.post("https://texttospeech.googleapis.com/v1/text:synthesize", json={
            "input": {"text": text},
            "voice": {"languageCode": "en-IN", "name": "en-IN-Chirp3-HD-Aoede"},
            "audioConfig": {"audioEncoding": "LINEAR16", "sampleRateHertz": 24000},
        }, timeout=2, allow_redirects=False)
        response.raise_for_status()
        return _pcm(base64.b64decode(response.json()["audioContent"], validate=True))


async def synthesize(text: str) -> bytes | None:
    started = start_timer()
    try:
        async with asyncio.timeout(2.4):
            audio = await asyncio.to_thread(_synthesize, text)
    except Exception as exc:
        record_model_operation("tts", started, error=exc)
        return None
    record_model_operation("tts", started)
    return audio
