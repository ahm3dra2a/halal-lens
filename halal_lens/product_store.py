"""Provenance-aware storage for product ingredient observations and reviewed evidence."""
from datetime import date, datetime, timezone
import json
import re
from urllib.parse import urlparse

import pycountry
from sqlalchemy import Column, Integer, MetaData, String, Table, Text, create_engine, select, update

from . import config

GTIN_LENGTHS = {8, 12, 13, 14}
REVIEWABLE_SOURCES = {"manufacturer", "certifier_registry", "official_authority"}
COUNTRY_CODES = {country.alpha_2 for country in pycountry.countries}


class ProductEvidenceStore:
    def __init__(self, database_url=None):
        self.engine = create_engine(database_url or config.PRODUCT_DATABASE_URL, pool_pre_ping=True)
        self.metadata = MetaData()
        self.observations = Table(
            "product_evidence", self.metadata,
            Column("id", Integer, primary_key=True, autoincrement=True),
            Column("gtin", String(14), nullable=False, index=True),
            Column("market", String(2), nullable=False, index=True),
            Column("product_name", String(200)),
            Column("ingredients_json", Text, nullable=False),
            Column("provider", String(20), nullable=False),
            Column("review_status", String(20), nullable=False, index=True),
            Column("source_type", String(30)),
            Column("source_url", String(1000)),
            Column("reviewer", String(200)),
            Column("review_note", Text),
            Column("valid_until", String(10)),
            Column("created_at", String(32), nullable=False),
            Column("reviewed_at", String(32)),
        )
        self.metadata.create_all(self.engine)

    @property
    def durable(self):
        return self.engine.dialect.name != "sqlite"

    @staticmethod
    def _identity(gtin, market):
        gtin = re.sub(r"\s+", "", str(gtin))
        market = str(market).strip().upper()
        if not gtin.isdigit() or len(gtin) not in GTIN_LENGTHS:
            raise ValueError("GTIN must contain 8, 12, 13, or 14 digits")
        if market not in COUNTRY_CODES:
            raise ValueError("Market must be a valid ISO 3166-1 alpha-2 country code")
        return gtin, market

    def record_observation(self, gtin, market, ingredients, provider, product_name=None):
        gtin, market = self._identity(gtin, market)
        if provider not in ("groq", "gemini", "manual"):
            raise ValueError("Unknown AI provider")
        clean_ingredients = [str(item).strip()[:500] for item in ingredients if str(item).strip()][:80]
        if not clean_ingredients:
            raise ValueError("At least one ingredient is required")
        now = datetime.now(timezone.utc).isoformat()
        with self.engine.begin() as conn:
            result = conn.execute(self.observations.insert().values(
                gtin=gtin, market=market, product_name=str(product_name or "")[:200],
                ingredients_json=json.dumps(clean_ingredients, ensure_ascii=False),
                provider=provider, review_status="pending_review", created_at=now,
            ))
            return result.inserted_primary_key[0]

    def review_observation(self, observation_id, reviewer, decision, source_type=None,
                           source_url=None, review_note="", valid_until=None):
        reviewer = str(reviewer).strip()
        if not reviewer:
            raise ValueError("Reviewer identity is required")
        if decision not in ("verified", "rejected"):
            raise ValueError("Decision must be 'verified' or 'rejected'")
        if decision == "verified":
            parsed = urlparse(str(source_url or ""))
            if source_type not in REVIEWABLE_SOURCES or parsed.scheme != "https" or not parsed.hostname:
                raise ValueError("Verified evidence requires an official source type and HTTPS source URL")
            try:
                until = date.fromisoformat(str(valid_until))
            except ValueError as exc:
                raise ValueError("Verified evidence requires a valid review expiry date") from exc
            if until < date.today():
                raise ValueError("Review expiry date must be in the future")
        values = {
            "review_status": decision,
            "source_type": source_type,
            "source_url": source_url,
            "reviewer": reviewer[:200],
            "review_note": str(review_note)[:2000],
            "valid_until": valid_until,
            "reviewed_at": datetime.now(timezone.utc).isoformat(),
        }
        with self.engine.begin() as conn:
            result = conn.execute(update(self.observations).where(
                self.observations.c.id == int(observation_id),
                self.observations.c.review_status == "pending_review",
            ).values(**values))
        if result.rowcount != 1:
            raise ValueError("Pending product observation was not found")

    def lookup_verified(self, gtin, market):
        gtin, market = self._identity(gtin, market)
        query = select(self.observations).where(
            self.observations.c.gtin == gtin,
            self.observations.c.market == market,
            self.observations.c.review_status == "verified",
            self.observations.c.source_type == "manufacturer",
            self.observations.c.valid_until >= date.today().isoformat(),
        ).order_by(self.observations.c.reviewed_at.desc()).limit(1)
        with self.engine.connect() as conn:
            row = conn.execute(query).mappings().first()
        if row is None:
            return None
        return {
            "gtin": row["gtin"],
            "market": row["market"],
            "product_name": row["product_name"],
            "ingredients": json.loads(row["ingredients_json"]),
            "source_url": row["source_url"],
            "reviewer": row["reviewer"],
            "reviewed_at": row["reviewed_at"],
            "valid_until": row["valid_until"],
        }
