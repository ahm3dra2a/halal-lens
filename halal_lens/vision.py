"""Vision provider reads the label (ingredients, halal logo, expiry), never halal status."""
import base64
import io
import json
import re

from PIL import Image

from . import ai_client, config

PROMPT = """You are reading the BACK of a food product package from a photo.
Extract ONLY what is visibly printed. Do NOT judge whether it is halal. Do NOT guess.
Return JSON only, exactly in this shape:
{"ingredients": ["one string per ingredient, keep E-numbers and brackets, e.g. 'Emulsifier (E471)'"],
 "certification": {"status": "present" | "missing" | "unclear", "body": "certifier name if a halal logo is visible (e.g. JAKIM, IFANCA, HMC, SANHA) else null"},
 "expiry": {"date": "YYYY-MM-DD or null"}}
If the expiry shows only month and year, use the LAST day of that month. If ingredients are unreadable, return an empty list.
Use "unclear" for a logo you cannot identify. Ingredients may be in English, Arabic or Urdu; keep them as printed."""


def shrink(image_bytes: bytes, max_side=1400) -> bytes:
    img = Image.open(io.BytesIO(image_bytes))
    img = img.convert("RGB")
    img.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    return buf.getvalue()


def normalize(raw: str) -> dict:
    from .groq_client import parse_json
    j = parse_json(raw)
    cert = j.get("certification") or {}
    status = cert.get("status") if cert.get("status") in ("present", "missing", "unclear") else "unclear"
    date = (j.get("expiry") or {}).get("date")
    date = date if isinstance(date, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", date) else None
    ings = j.get("ingredients") if isinstance(j.get("ingredients"), list) else []
    return {"ingredients": [str(i) for i in ings][:80],
            "certification": {"status": status, "body": str(cert["body"]) if cert.get("body") else None},
            "expiry": {"date": date}}


class LabelReadError(Exception):
    """The photo could not be analysed. Message is safe to show to the user."""


def extract_label(image_bytes: bytes) -> dict:
    response = ai_client.complete("vision", timeout=40, temperature=0,
                                  messages=[{"role": "user", "content": PROMPT}], image_bytes=image_bytes)
    return normalize(response)


def read_label(image_bytes: bytes) -> dict:
    """Reads a real photo; on any failure it raises LabelReadError instead of inventing a result."""
    if not ai_client.configured():
        key_name = "GEMINI_API_KEY" if ai_client.current_provider() == "gemini" else "GROQ_API_KEY"
        raise LabelReadError(f"No {key_name} is set, so your own photos can't be analysed yet. Add it to .env, or try a sample product.")
    try:
        return {"extraction": extract_label(image_bytes), "source": ai_client.current_provider()}
    except Exception as exc:
        raise LabelReadError(f"The AI service could not read this photo. {exc}") from exc
