"""Second-tier ingredient lookup from data/halal_knowledge.json (the RAG knowledge base of the local build).

The app's own rule list (INGREDIENT_DB in app.py) always goes first. This module is consulted only for
ingredients that list does NOT recognise, and it is FLAG-ONLY: it can add a 'haram' or 'doubtful'
finding (for example meat/poultry whose slaughter is not stated) but never an 'ok', so the extra
knowledge can only make the check more careful, never less.

Matching is exact alias / E-number matching, same as KnowledgeBase._exact in knowledge.py, but with
no ChromaDB and no network, so it is instant and works offline. A `safe_if` phrase in an entry
(e.g. "halal beef gelatin") switches that entry off for that ingredient text.
"""
from __future__ import annotations

import functools
import json
import re
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "data" / "halal_knowledge.json"
_RANK = {"generally_ok": 1, "doubtful": 2, "haram": 3}
_STATUS = {"haram": "haram", "doubtful": "doubtful", "generally_ok": "ok"}
# "chicken-free", "free from beef", "without alcohol", "non-alcoholic": the word is there but the thing is not.
_NEGATION = re.compile(r"(?:[-\s]free\b|\bfree\s+(?:from|of)\b|\bwithout\b|\bnon[-\s])", re.I)


class LocalKB:
    def __init__(self, path: Path | str = DEFAULT_PATH):
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        self.entries = data["entries"]
        self._patterns = []
        for e in self.entries:
            pats = [r"(?<![a-z0-9])" + re.escape(a.lower()) + r"(?![a-z0-9])" for a in e.get("aliases", [])]
            pats += [r"\bE[\s-]?" + re.escape(n[1:]) + r"[a-z]?\b" for n in e.get("e_numbers", [])]
            self._patterns.append((e, re.compile("|".join(pats), re.I) if pats else None))

    def match(self, text: str) -> dict | None:
        """Most severe flagged entry for `text`, as {name, status, note, alias}; None if nothing is flagged."""
        if _NEGATION.search(text):
            return None
        best = None
        for entry, pattern in self._patterns:
            if _STATUS.get(entry["status"]) == "ok" or pattern is None:
                continue                                   # flag-only
            m = pattern.search(text)
            if not m:
                continue
            if entry.get("safe_if") and re.search(entry["safe_if"], text, re.I):
                continue
            if best is None or _RANK[entry["status"]] > _RANK[best[0]["status"]]:
                best = (entry, m.group(0))
        if best is None:
            return None
        entry, alias = best
        return {"name": entry["name"], "status": _STATUS[entry["status"]], "note": entry["note"], "alias": alias}

    def search(self, query: str, limit: int = 8) -> list[dict]:
        """For the E-number lookup tab: entries (any status) whose name, alias or E-number contains `query`."""
        q = query.lower().strip()
        out = []
        if not q:
            return out
        for e in self.entries:
            terms = [e["name"], *e.get("aliases", []), *e.get("e_numbers", [])]
            if any(q in t.lower() for t in terms):
                out.append({"name": e["name"], "status": _STATUS[e["status"]], "note": e["note"],
                            "aliases": e.get("aliases", []), "e_numbers": e.get("e_numbers", [])})
        return out[:limit]


@functools.lru_cache(maxsize=1)
def get_kb(path: str | None = None) -> LocalKB | None:
    """Shared instance; None if the data file is missing or broken (the app then just skips this tier)."""
    try:
        return LocalKB(path or DEFAULT_PATH)
    except (OSError, ValueError, KeyError):
        return None
