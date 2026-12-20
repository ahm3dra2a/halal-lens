"""Small persistent store for the Halal Lens app. One database, four tables:

  hl_scans              per-browser scan history (keyed by the session cookie)
  hl_image_cache        image-hash -> AI reading, so the same photo is never sent to the AI twice
  hl_ingredient_status  running ledger: every ingredient ever checked and how it was classified
  hl_qa_images          a small, bounded set of sanitized QA photos kept for demos

Design notes
  * The image cache stores what the AI READ (ingredients text, logo, expiry text) and the verdict
    it produced at the time. On a hit the app re-runs the local rules on the stored reading, so rule
    updates and "expiry date has now passed" take effect immediately.
  * Hashes are exact-match only (SHA-256 of decoded pixels). Changing one pixel simply misses the
    cache and triggers a fresh AI read - the failure mode is "slower", never "wrong verdict".
    Near-duplicate / perceptual matching is deliberately NOT used: a similar-looking but different
    product must never inherit another product's verdict.
  * The ingredient ledger is informational. It never overrides the rules, so junk text pasted by a
    user can pollute the history view but cannot change anybody's verdict.
  * Works on SQLite (local) and PostgreSQL (deployment). Streamlit Cloud's disk is wiped on
    redeploy, so use a managed PostgreSQL URL if history or QA images must survive.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone

from sqlalchemy import (Column, Integer, LargeBinary, MetaData, String, Table, Text, create_engine,
                        delete, event, func, insert, select, update)
from sqlalchemy.exc import IntegrityError

MAX_SCANS_PER_SESSION = 200
MAX_QA_IMAGE_BYTES = 2_000_000
MAX_INGREDIENT_KEY = 120


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_database_url(url: str) -> str:
    """Managed Postgres providers hand out postgres:// or postgresql:// URLs; this app ships psycopg 3."""
    url = (url or "").strip()
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def normalize_ingredient(text: str) -> str | None:
    """Stable ledger key: case/spacing/punctuation-insensitive. None if empty or too long to be a real ingredient."""
    text = unicodedata.normalize("NFKC", str(text or "")).lower()
    text = re.sub(r"\s+", " ", text).strip(" .:;,-*•·")
    if not text or len(text) > MAX_INGREDIENT_KEY:
        return None
    return text


def image_set_key(image_hashes, version: str) -> str:
    """Cache key for one scan = the set of image hashes (order-independent) + the prompt version."""
    material = "|".join(sorted(image_hashes)) + "|" + version
    return hashlib.sha256(material.encode()).hexdigest()


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class AppStore:
    def __init__(self, database_url: str, qa_image_limit: int = 10):
        url = normalize_database_url(database_url)
        kwargs = {"pool_pre_ping": True}
        if url.startswith("sqlite"):
            kwargs["connect_args"] = {"check_same_thread": False, "timeout": 15}
        elif url.startswith("postgresql+psycopg"):
            # Supabase's pooled (PgBouncer, transaction mode) connection string rejects server-side prepared statements.
            kwargs["connect_args"] = {"prepare_threshold": None}
        self.engine = create_engine(url, **kwargs)
        if url.startswith("sqlite"):
            @event.listens_for(self.engine, "connect")
            def _pragmas(dbapi_conn, _record):      # better behaviour with several Streamlit sessions
                cur = dbapi_conn.cursor()
                cur.execute("PRAGMA journal_mode=WAL")
                cur.execute("PRAGMA busy_timeout=15000")
                cur.close()
        self.qa_image_limit = max(0, int(qa_image_limit))
        self.metadata = MetaData()
        self.scans = Table(
            "hl_scans", self.metadata,
            Column("seq", Integer, primary_key=True, autoincrement=True),
            Column("id", String(32), nullable=False, unique=True),
            Column("session_id", String(36), nullable=False, index=True),
            Column("result_json", Text, nullable=False),
            Column("image_hashes_json", Text, nullable=False),
            Column("created_at", String(40), nullable=False),
        )
        self.image_cache = Table(
            "hl_image_cache", self.metadata,
            Column("scan_key", String(64), primary_key=True),
            Column("image_hashes_json", Text, nullable=False),
            Column("reading_json", Text, nullable=False),
            Column("reading_sha256", String(64), nullable=False),
            Column("provider", String(60), nullable=False),
            Column("last_verdict", String(20)),
            Column("hit_count", Integer, nullable=False, default=0),
            Column("created_at", String(40), nullable=False),
            Column("last_hit_at", String(40)),
        )
        self.ingredients = Table(
            "hl_ingredient_status", self.metadata,
            Column("norm", String(MAX_INGREDIENT_KEY), primary_key=True),
            Column("display_text", String(200), nullable=False),
            Column("status", String(12), nullable=False, index=True),   # haram | doubtful | ok | unknown
            Column("matched", String(200)),
            Column("how", String(200)),
            Column("note", Text),
            Column("source", String(20), nullable=False),               # rules | knowledge_base | unlisted
            Column("seen_count", Integer, nullable=False, default=1),
            Column("first_seen", String(40), nullable=False),
            Column("last_seen", String(40), nullable=False),
        )
        self.qa_images = Table(
            "hl_qa_images", self.metadata,
            Column("image_sha256", String(64), primary_key=True),
            Column("image_bytes", LargeBinary, nullable=False),
            Column("source", String(20), nullable=False),
            Column("note", String(200)),
            Column("pixel_sha256", String(64)),     # hash the image cache uses, so a replay is an instant cache hit
            Column("created_at", String(40), nullable=False),
        )
        self.metadata.create_all(self.engine)

    @property
    def durable(self) -> bool:
        return self.engine.dialect.name != "sqlite"

    # ------------------------------------------------------------------ history
    def save_scan(self, session_id: str, payload: dict, image_hashes=(), scan_id: str | None = None) -> str:
        from uuid import uuid4
        scan_id = scan_id or uuid4().hex
        with self.engine.begin() as conn:
            conn.execute(insert(self.scans).values(
                id=scan_id, session_id=session_id,
                result_json=json.dumps(payload, ensure_ascii=False, default=str),
                image_hashes_json=json.dumps(list(image_hashes)), created_at=now_iso()))
            stale = conn.execute(select(self.scans.c.seq).where(self.scans.c.session_id == session_id)
                                 .order_by(self.scans.c.seq.desc()).offset(MAX_SCANS_PER_SESSION)).all()
            if stale:
                conn.execute(delete(self.scans).where(self.scans.c.seq.in_([r[0] for r in stale])))
        return scan_id

    def get_scan(self, session_id: str, scan_id: str) -> dict | None:
        with self.engine.connect() as conn:
            row = conn.execute(select(self.scans.c.result_json).where(
                self.scans.c.session_id == session_id, self.scans.c.id == scan_id)).first()
        return self._loads(row[0]) if row else None

    def list_history(self, session_id: str, limit: int = 50) -> list[dict]:
        """Newest first. Each item is the stored result payload plus its scan id under '_scan_id'."""
        with self.engine.connect() as conn:
            rows = conn.execute(select(self.scans.c.id, self.scans.c.result_json).where(
                self.scans.c.session_id == session_id).order_by(self.scans.c.seq.desc()).limit(limit)).all()
        out = []
        for scan_id, raw in rows:
            payload = self._loads(raw)
            if isinstance(payload, dict):
                payload["_scan_id"] = scan_id
                out.append(payload)
        return out

    def clear_history(self, session_id: str) -> None:
        with self.engine.begin() as conn:
            conn.execute(delete(self.scans).where(self.scans.c.session_id == session_id))

    @staticmethod
    def _loads(raw):
        try:
            return json.loads(raw)
        except (TypeError, ValueError):
            return None

    # -------------------------------------------------------------- image cache
    def get_cached_reading(self, key: str, max_age_days: int | None = 30) -> dict | None:
        with self.engine.connect() as conn:
            row = conn.execute(select(self.image_cache).where(self.image_cache.c.scan_key == key)).mappings().first()
        if row is None:
            return None
        if _digest(row["reading_json"]) != row["reading_sha256"]:
            return None                                    # damaged or edited row: ignore it
        if max_age_days:
            try:
                created = datetime.fromisoformat(row["created_at"])
            except ValueError:
                return None
            if datetime.now(timezone.utc) - created > timedelta(days=max_age_days):
                return None                                # old readings are re-done, not trusted forever
        reading = self._loads(row["reading_json"])
        if not isinstance(reading, dict):
            return None
        return {"data": reading, "provider": row["provider"], "last_verdict": row["last_verdict"],
                "hit_count": row["hit_count"], "created_at": row["created_at"]}

    def put_cached_reading(self, key: str, image_hashes, reading: dict, provider: str, verdict: str | None = None) -> None:
        reading_json = json.dumps(reading, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        values = dict(image_hashes_json=json.dumps(sorted(image_hashes)), reading_json=reading_json,
                      reading_sha256=_digest(reading_json), provider=provider[:60], last_verdict=verdict,
                      created_at=now_iso())
        with self.engine.begin() as conn:
            self._upsert(conn, self.image_cache, self.image_cache.c.scan_key, key,
                         insert_values={"scan_key": key, "hit_count": 0, "last_hit_at": None, **values},
                         update_values={**values, "hit_count": 0, "last_hit_at": None})

    def record_cache_hit(self, key: str, verdict: str | None) -> None:
        with self.engine.begin() as conn:
            conn.execute(update(self.image_cache).where(self.image_cache.c.scan_key == key).values(
                hit_count=self.image_cache.c.hit_count + 1, last_hit_at=now_iso(), last_verdict=verdict))

    def forget_cached_reading(self, key: str) -> None:
        with self.engine.begin() as conn:
            conn.execute(delete(self.image_cache).where(self.image_cache.c.scan_key == key))

    def cache_stats(self) -> dict:
        with self.engine.connect() as conn:
            n, hits = conn.execute(select(func.count(), func.coalesce(func.sum(self.image_cache.c.hit_count), 0))).one()
        return {"images": n, "reuses": int(hits)}

    # ------------------------------------------------------- ingredient ledger
    def record_ingredients(self, items) -> int:
        """items: dicts with text, status, matched, how, note, source. One count per ingredient per scan."""
        seen, rows = set(), []
        for item in items:
            key = normalize_ingredient(item.get("text"))
            if key and key not in seen:
                seen.add(key)
                rows.append((key, item))
        if not rows:
            return 0
        now = now_iso()
        with self.engine.begin() as conn:
            for key, item in rows:
                vals = dict(display_text=str(item.get("text"))[:200], status=item.get("status") or "unknown",
                            matched=str(item.get("matched") or "")[:200], how=str(item.get("how") or "")[:200],
                            note=str(item.get("note") or "")[:1000], source=item.get("source") or "rules", last_seen=now)
                changed = conn.execute(update(self.ingredients).where(self.ingredients.c.norm == key).values(
                    seen_count=self.ingredients.c.seen_count + 1, **vals)).rowcount
                if not changed:
                    try:
                        with conn.begin_nested():
                            conn.execute(insert(self.ingredients).values(norm=key, seen_count=1, first_seen=now, **vals))
                    except IntegrityError:                   # another session inserted it first
                        conn.execute(update(self.ingredients).where(self.ingredients.c.norm == key).values(
                            seen_count=self.ingredients.c.seen_count + 1, **vals))
        return len(rows)

    def ingredient_history(self, limit: int = 300, status: str | None = None, query: str | None = None) -> list[dict]:
        stmt = select(self.ingredients)
        if status:
            stmt = stmt.where(self.ingredients.c.status == status)
        if query and query.strip():
            stmt = stmt.where(self.ingredients.c.norm.contains(normalize_ingredient(query) or query.strip().lower(), autoescape=True))
        stmt = stmt.order_by(self.ingredients.c.last_seen.desc()).limit(limit)
        with self.engine.connect() as conn:
            return [dict(r) for r in conn.execute(stmt).mappings().all()]

    def ingredient_counts(self) -> dict:
        with self.engine.connect() as conn:
            rows = conn.execute(select(self.ingredients.c.status, func.count()).group_by(self.ingredients.c.status)).all()
        return {status: n for status, n in rows}

    # ----------------------------------------------------------------- QA images
    def save_qa_image(self, image_bytes: bytes, source: str = "upload", note: str = "", pixel_sha256: str | None = None) -> str:
        """Returns 'stored', 'duplicate', 'full', 'too_large' or 'disabled'. Never evicts: stored images stay."""
        if self.qa_image_limit <= 0:
            return "disabled"
        if len(image_bytes) > MAX_QA_IMAGE_BYTES:
            return "too_large"
        digest = hashlib.sha256(image_bytes).hexdigest()
        with self.engine.begin() as conn:
            if conn.execute(select(self.qa_images.c.image_sha256).where(self.qa_images.c.image_sha256 == digest)).first():
                return "duplicate"
            if conn.execute(select(func.count()).select_from(self.qa_images)).scalar_one() >= self.qa_image_limit:
                return "full"
            try:
                with conn.begin_nested():
                    conn.execute(insert(self.qa_images).values(image_sha256=digest, image_bytes=image_bytes,
                                                               source=source[:20], note=note[:200],
                                                               pixel_sha256=pixel_sha256, created_at=now_iso()))
            except IntegrityError:
                return "duplicate"
        return "stored"

    def list_qa_images(self) -> list[dict]:
        with self.engine.connect() as conn:
            rows = conn.execute(select(self.qa_images).order_by(self.qa_images.c.created_at.asc())
                                .limit(self.qa_image_limit)).mappings().all()
        return [dict(r) for r in rows]

    def qa_count(self) -> int:
        with self.engine.connect() as conn:
            return conn.execute(select(func.count()).select_from(self.qa_images)).scalar_one()

    def clear_qa_images(self) -> None:
        with self.engine.begin() as conn:
            conn.execute(delete(self.qa_images))

    # -------------------------------------------------------------------- utils
    @staticmethod
    def _upsert(conn, table, key_col, key, insert_values: dict, update_values: dict) -> None:
        if conn.execute(update(table).where(key_col == key).values(**update_values)).rowcount:
            return
        try:
            with conn.begin_nested():
                conn.execute(insert(table).values(**insert_values))
        except IntegrityError:
            conn.execute(update(table).where(key_col == key).values(**update_values))
