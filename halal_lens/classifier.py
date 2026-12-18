"""Turns extracted label data + knowledge-base findings into a verdict. Plain code, no LLM."""
from datetime import date, datetime

from . import ai_client, config
from .resolver import ai_resolver


def _days_until(iso, today):
    try:
        d = datetime.strptime(iso, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None
    return (d - today).days


def _short(items, n=3):
    items = list(dict.fromkeys(i.strip().lower() for i in items))
    return ", ".join(items[:n]) + (" and more" if len(items) > n else "")


def analyze(extraction, kb, today=None, resolver=None):
    today = today or date.today()
    resolver = resolver or (ai_resolver if ai_client.configured() else None)
    ingredients = [str(i) for i in (extraction.get("ingredients") or []) if str(i).strip()]
    cert = extraction.get("certification") or {}
    cert_status = cert.get("status", "unclear")
    cert_body = str(cert.get("body") or "")
    trusted = next((c for c in config.TRUSTED_CERTS if c in cert_body.upper()), None)
    cert_trusted = cert_status == "present" and trusted is not None

    # ---- RAG lookups ------------------------------------------------------
    findings = []
    hits, meta = kb.lookup_many(ingredients, resolver)
    unchecked = meta["unchecked"]
    for ing, hit in zip(ingredients, hits):
        if not hit:
            continue
        status = hit["entry"]["status"]
        if hit["match"] != "exact" and status == "haram":
            status = "doubtful"  # only an exact match may claim "haram"; AI/fuzzy matches say "verify"
        findings.append({"ingredient": ing, "kb_name": hit["entry"]["name"], "status": status,
                         "note": hit["entry"]["note"], "match": hit["match"], "similarity": hit["similarity"]})
    haram = [f["ingredient"] for f in findings if f["status"] == "haram"]
    doubtful = [f["ingredient"] for f in findings if f["status"] == "doubtful"]

    # ---- expiry -----------------------------------------------------------
    days = _days_until((extraction.get("expiry") or {}).get("date"), today)
    expired = days is not None and days < 0
    near = days is not None and 0 <= days <= config.NEAR_EXPIRY_DAYS
    plural = lambda n: "" if n == 1 else "s"

    # ---- cards ------------------------------------------------------------
    if not ingredients:
        c_ing = ("warn", "Unreadable", "Could not read the ingredients")
    elif haram:
        c_ing = ("bad", "Issue", _short(haram))
    elif doubtful:
        c_ing = ("warn", "Check", _short(doubtful))
    elif unchecked:
        c_ing = ("warn", "Unchecked", f"Could not verify: {_short(unchecked)}")
    else:
        c_ing = ("good", "No issue found", "No flagged ingredients")

    if cert_trusted:
        c_cert = ("good", "Recognized mark", f"{trusted} logo detected; registry not checked")
    elif cert_status == "present":
        c_cert = ("warn", "Unrecognised", f"{cert_body or 'Logo'} not on trusted list")
    elif cert_status == "unclear":
        c_cert = ("warn", "Unclear", "Logo hard to read")
    else:
        c_cert = ("bad", "Missing", "No halal logo found")

    if days is None:
        c_exp = ("warn", "Not found", "No expiry date read")
    elif expired:
        c_exp = ("bad", "Expired", f"Expired {-days} day{plural(-days)} ago")
    elif near:
        c_exp = ("warn", "Soon", f"Expires in {days} day{plural(days)}")
    else:
        c_exp = ("good", "Safe", f"Valid until {extraction['expiry']['date']}")

    # ---- verdict + template reason (also the fallback if the LLM is unavailable)
    if expired:
        verdict, reason = "avoid", ["This product is past its expiry date.", "Do not eat expired food."]
    elif haram and not cert_trusted:
        verdict, reason = "avoid", [f"Contains {_short(haram)}.", "Not suitable for a halal diet."]
    elif haram:
        verdict, reason = "doubtful", [f"Label lists {_short(haram)} but also a {trusted} logo.", "Conflict: verify with the manufacturer."]
    elif not ingredients:
        verdict, reason = "unverified", ["The ingredients could not be read clearly.", "Retake the photo in better light."]
    elif doubtful:
        verdict, reason = "doubtful", [f"Check {_short(doubtful)}; its source may matter.", "The label does not resolve this ingredient concern."]
    elif unchecked:
        verdict, reason = "unverified", [f"Could not verify {_short(unchecked)}.", "Try again or verify the ingredient manually."]
    elif not cert_trusted:
        verdict, reason = "unverified", ["No recognized halal mark was detected.", "No specific ingredient issue was found in the readable list."]
    else:
        verdict = "safe"
        reason = [f"No flagged ingredients found; a {trusted} mark was detected.",
                  f"Heads up: expires in {days} day{plural(days)}." if near else "Expiry date is fine."]

    return {
        "verdict": verdict, "reason": reason, "findings": findings,
        "cards": {"ingredients": c_ing, "certification": c_cert, "expiry": c_exp},
        "facts": {"unchecked": unchecked, "ai_error": meta["ai_error"], "haram": haram, "doubtful": doubtful, "cert_trusted": cert_trusted, "cert_body": trusted,
                  "expired": expired, "near_expiry": near, "days": days},
    }
