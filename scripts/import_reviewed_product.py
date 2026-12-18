"""Import one human-reviewed manufacturer ingredient record from a JSON file."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from halal_lens.product_store import ProductEvidenceStore  # noqa: E402


def main(path):
    record = json.loads(Path(path).read_text(encoding="utf-8"))
    required = ("gtin", "market", "ingredients", "source_url", "reviewer", "valid_until")
    missing = [key for key in required if not record.get(key)]
    if missing:
        raise ValueError("Missing required fields: " + ", ".join(missing))
    if not record.get("review_note"):
        raise ValueError("review_note must explain how the source and product match were checked")

    store = ProductEvidenceStore()
    observation_id = store.record_observation(
        gtin=record["gtin"], market=record["market"],
        ingredients=record["ingredients"], provider="manual",
        product_name=record.get("product_name"),
    )
    store.review_observation(
        observation_id, reviewer=record["reviewer"], decision="verified",
        source_type="manufacturer", source_url=record["source_url"],
        review_note=record["review_note"], valid_until=record["valid_until"],
    )
    print(f"Imported reviewed evidence for GTIN {record['gtin']} ({record['market']}).")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python scripts/import_reviewed_product.py path/to/reviewed-product.json")
    main(sys.argv[1])
