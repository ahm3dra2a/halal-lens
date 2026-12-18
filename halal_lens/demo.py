"""Sample products. Real photos go in assets/samples/ (see README). Each photo may have a same-named
.json file holding the saved label reading, so the stage demo never depends on the network.
If fewer than 3 real samples exist, fictional placeholders from assets/placeholders/ fill the gaps."""
import json
import re
from datetime import date, timedelta

from .ai_client import configured
from . import config

EXTS = {".png", ".jpg", ".jpeg", ".webp"}
SAMPLES_DIR = config.ROOT / "assets" / "samples"
PLACEHOLDER_DIR = config.ROOT / "assets" / "placeholders"


def _resolve_date(value):
    """'+200d' means 200 days from today (keeps samples from expiring); otherwise YYYY-MM-DD."""
    if isinstance(value, str) and re.fullmatch(r"\+\d+d", value):
        return (date.today() + timedelta(days=int(value[1:-1]))).isoformat()
    return value


def _load_dir(folder, placeholder):
    items = []
    for img in sorted(folder.glob("*")) if folder.exists() else []:
        if img.suffix.lower() not in EXTS:
            continue
        side = img.with_suffix(".json")
        meta = json.loads(side.read_text(encoding="utf-8")) if side.exists() else {}
        raw = meta.get("extraction")
        items.append({"id": img.stem, "name": meta.get("name") or img.stem.replace("_", " ").replace("-", " ").title(),
                      "image": img, "placeholder": placeholder, "saved": raw is not None,
                      "build": (lambda r=raw: {**r, "expiry": {**(r.get("expiry") or {}), "date": _resolve_date((r.get("expiry") or {}).get("date"))}}) if raw else None})
    return items


def load_samples(max_n=3):
    items = _load_dir(SAMPLES_DIR, False)[:max_n]
    if not configured():
        items = [item for item in items if item["saved"]]
    if len(items) < max_n:
        items += _load_dir(PLACEHOLDER_DIR, True)[: max_n - len(items)]
    return items
