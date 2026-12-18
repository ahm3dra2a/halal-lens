"""AI provider writes a grounded two-line reason, or falls back to the template."""
import json
import re

from . import ai_client

SYSTEM = """You write the 2-line explanation for a halal food check. Use ONLY the facts in the JSON given.
Do not add ingredients, E-numbers, certifiers or rulings that are not in the facts. Do not issue a religious ruling.
Plain, calm English. Return JSON: {"line1": "...", "line2": "..."} with each line under 100 characters."""


def _ok(text, allowed_blob):
    if not isinstance(text, str) or not (3 < len(text) <= 130):
        return False
    # Hallucination guard: any E-number in the output must already appear in the facts.
    return all(e.lower().replace(" ", "") in allowed_blob for e in re.findall(r"\bE\s?\d{3,4}[a-z]?\b", text, re.I))


def write_reason(result: dict) -> tuple[list[str], str]:
    """Returns (two lines, source) where source is 'llm' or 'template'."""
    if not ai_client.configured():
        return result["reason"], "template"
    facts = {"verdict": result["verdict"], "template_reason": result["reason"], "facts": result["facts"],
             "flagged": [{k: f[k] for k in ("ingredient", "status", "note")} for f in result["findings"] if f["status"] != "generally_ok"]}
    blob = json.dumps(facts).lower().replace(" ", "")
    try:
        from .ai_client import complete
        from .groq_client import parse_json
        response = complete("text", timeout=15, temperature=0.2,
            messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": json.dumps(facts)}])
        j = parse_json(response)
        lines = [j.get("line1"), j.get("line2")]
        if all(_ok(l, blob) for l in lines):
            return lines, "llm"
    except Exception:
        pass
    return result["reason"], "template"
