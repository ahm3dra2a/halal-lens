"""RAG knowledge base: halal ingredient entries stored in a ChromaDB vector store.

Lookup order for every ingredient on the label:
  1. EXACT   - alias / E-number match (high precision, no AI guessing)
    2. AI      - ChromaDB retrieves candidate entries, then the configured provider confirms which one
               (if any) is really the same ingredient. Handles spelling variants, Urdu/Arabic.
    3. SIMILAR - only if the AI provider is unavailable: plain vector similarity above a threshold.
No local ML model is used: vectors come from a small built-in hashing embedder, so
nothing is ever downloaded.
"""
import hashlib
import json
import math
import re

import chromadb

from . import config

RANK = {"generally_ok": 1, "doubtful": 2, "haram": 3}
NON_LATIN = re.compile(r"[\u0600-\u06ff]")


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9\u0600-\u06ff]+", " ", text.lower()).strip()


class HashEmbedder:
    """Offline character n-gram embedder (no downloads)."""
    name = "hash512"
    dim = 512
    threshold = 0.6          # vector-only match (used when the AI provider is unavailable)
    candidate_floor = 0.45   # minimum similarity offered to the AI resolver

    def encode(self, texts):
        out = []
        for t in texts:
            s = f" {_norm(t)} "
            v = [0.0] * self.dim
            for n in (3, 4):
                for i in range(len(s) - n + 1):
                    h = int(hashlib.md5(s[i:i + n].encode()).hexdigest()[:8], 16)
                    v[h % self.dim] += 1.0 if (h >> 20) & 1 else -1.0
            norm = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / norm for x in v])
        return out


class KnowledgeBase:
    def __init__(self, chroma_dir=None, embedder=None):
        data = json.loads(config.KB_PATH.read_text(encoding="utf-8"))
        self.entries = {e["id"]: e for e in data["entries"]}
        self.embedder = embedder or HashEmbedder()
        self._compile_patterns()
        client = chromadb.PersistentClient(path=str(chroma_dir or config.CHROMA_DIR))
        self.collection = self._build_index(client)

    # ---------- indexing ----------
    def _compile_patterns(self):
        self.patterns = {}
        for e in self.entries.values():
            pats = [r"(?<![a-z0-9])" + re.escape(a.lower()) + r"(?![a-z0-9])" for a in e["aliases"]]
            pats += [r"\bE[\s-]?" + re.escape(n[1:]) + r"[a-z]?\b" for n in e["e_numbers"]]
            self.patterns[e["id"]] = re.compile("|".join(pats), re.I) if pats else None

    def _build_index(self, client):
        docs, ids, metas = [], [], []
        for e in self.entries.values():
            for i, term in enumerate([e["name"], *e["aliases"], *e["e_numbers"]]):
                docs.append(term)
                ids.append(f"{e['id']}:{i}")
                metas.append({"entry_id": e["id"]})
        name = f"halal_kb_{self.embedder.name}"
        col = client.get_or_create_collection(name, metadata={"hnsw:space": "cosine"}, embedding_function=None)
        if col.count() != len(docs):
            client.delete_collection(name)
            col = client.create_collection(name, metadata={"hnsw:space": "cosine"}, embedding_function=None)
            col.add(ids=ids, documents=docs, metadatas=metas, embeddings=self.embedder.encode(docs))
        return col

    # ---------- retrieval ----------
    def _blocked_by_context(self, entry, text):
        return bool(entry.get("safe_if") and re.search(entry["safe_if"], text, re.I))

    def _exact(self, text):
        hits = [e for eid, e in self.entries.items()
                if self.patterns[eid] and self.patterns[eid].search(text) and not self._blocked_by_context(e, text)]
        if not hits:
            return None
        return {"entry": max(hits, key=lambda e: RANK[e["status"]]), "match": "exact", "similarity": 1.0}

    def candidates(self, text, k=5):
        """Candidate entries for the AI resolver. Vector search; non-Latin text gets every entry
               (character n-grams cannot bridge scripts, but an LLM can)."""
        if NON_LATIN.search(text):
            return [{"entry": e, "sim": None} for e in self.entries.values() if not self._blocked_by_context(e, text)]
        res = self.collection.query(query_embeddings=self.embedder.encode([text]), n_results=k * 3)
        seen, out = set(), []
        for n, (meta, dist) in enumerate(zip(res["metadatas"][0], res["distances"][0])):
            eid, sim = meta["entry_id"], 1.0 - dist
            entry = self.entries[eid]
            if self._blocked_by_context(entry, text):
                if n == 0:
                    return []  # closest entry was explicitly cleared (e.g. "bovine gelatin"): don't fall through to others
                continue
            if eid in seen or sim < self.embedder.candidate_floor:
                continue
            seen.add(eid)
            out.append({"entry": entry, "sim": round(sim, 2)})
        return out[:k]

    def lookup_many(self, ingredients, resolver=None):
        """Returns (hits, meta). hits is aligned with `ingredients` (hit dict or None).
        meta = {"ai_error": str | None, "unchecked": [ingredients we could NOT verify]}.
        resolver(list[(ingredient, [candidate entries])]) -> {index: entry_id | None}."""
        results = [None] * len(ingredients)
        pending = []
        for i, text in enumerate(ingredients):
            text = text.strip()
            if not text:
                continue
            hit = self._exact(text)
            if hit:
                results[i] = hit
                continue
            cands = self.candidates(text)
            if cands:
                pending.append((i, text, cands))

        picks, ai_error = None, None
        if resolver and pending:
            try:
                picks = resolver([(t, [c["entry"] for c in cands]) for _, t, cands in pending])
            except Exception as exc:
                ai_error = str(exc)[:200] or type(exc).__name__  # Provider down -> vector fallback + mark unchecked

        unchecked = []
        for n, (i, text, cands) in enumerate(pending):
            if picks is not None:
                eid = picks.get(n)
                chosen = next((c for c in cands if c["entry"]["id"] == eid), None)  # must be one of the candidates
                if chosen:
                    results[i] = {"entry": chosen["entry"], "match": "ai", "similarity": chosen["sim"]}
                continue
            best = cands[0]
            if best["sim"] is not None and best["sim"] >= self.embedder.threshold:
                results[i] = {"entry": best["entry"], "match": "similar", "similarity": best["sim"]}
            # FAIL CLOSED: if the AI check failed, or text is non-Latin and nothing could read it, we did not verify it
            elif ai_error or NON_LATIN.search(text):
                unchecked.append(text)
        return results, {"ai_error": ai_error, "unchecked": unchecked}

    def lookup(self, ingredient, resolver=None):
        return self.lookup_many([ingredient], resolver)[0][0]
