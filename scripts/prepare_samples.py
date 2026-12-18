"""Reads sample photos with the configured provider and saves each label reading beside its image.
The demo then uses the saved reading (fast, works offline). Open the .json and fix anything the AI misread.

    python scripts/prepare_samples.py            # only photos without a .json yet
    python scripts/prepare_samples.py --force    # redo all
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from halal_lens import config, vision  # noqa: E402
from halal_lens.ai_client import configured  # noqa: E402
from halal_lens.demo import EXTS, SAMPLES_DIR  # noqa: E402

force = "--force" in sys.argv
if not configured():
    key = "GEMINI_API_KEY" if config.AI_PROVIDER == "gemini" else "GROQ_API_KEY"
    sys.exit(f"Set {key} in .env first.")
photos = [p for p in sorted(SAMPLES_DIR.glob("*")) if p.suffix.lower() in EXTS]
if not photos:
    sys.exit(f"No photos found in {SAMPLES_DIR}. Add 3 product photos first.")
for img in photos:
    side = img.with_suffix(".json")
    if side.exists() and not force:
        print("skip (already has json):", img.name)
        continue
    ext = vision.extract_label(img.read_bytes())
    orig = ext["expiry"]["date"]
    ext["expiry"]["date"] = "+200d"  # keeps the sample from expiring on stage; edit if you want an expired demo
    json.dump({"name": img.stem.replace("_", " ").replace("-", " ").title(), "_original_expiry_read": orig, "extraction": ext},
              open(side, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    print("saved", side.name, "->", len(ext["ingredients"]), "ingredients, cert:", ext["certification"])
print("Done. Open each .json, check the ingredients, and set a nicer product 'name'.")
