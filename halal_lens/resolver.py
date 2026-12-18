"""AI resolver: given label ingredients and candidate knowledge-base entries retrieved
from ChromaDB, says which candidate (if any) is the SAME substance. It does not judge halal/haram;
the knowledge base supplies the status."""
import json

SYSTEM = """You match food-label ingredients to knowledge-base entries.
For each item, pick the candidate id ONLY if the ingredient is the same substance (a spelling variant,
translation, or another name for it, in any language, including Urdu and Arabic). Otherwise answer null.
Do not judge whether anything is halal. Do not invent ids. Return JSON:
{"matches": [{"i": 0, "id": "candidate_id or null"}, ...]} with one entry per item."""


def ai_resolver(items):
    """items: list of (ingredient, [entry dicts]). Returns {index: id or None}."""
    from .ai_client import complete
    from .groq_client import parse_json
    payload = [{"i": n, "ingredient": ing,
                "candidates": [{"id": e["id"], "name": e["name"], "aliases": e["aliases"][:6]} for e in entries]}
               for n, (ing, entries) in enumerate(items)]
    response = complete("text", timeout=15, temperature=0,
        messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}])
    matches = parse_json(response)["matches"]
    return {int(m["i"]): m.get("id") for m in matches}


groq_resolver = ai_resolver
