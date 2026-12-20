# Halal Lens

Upload a food-label photo to review visible ingredients, certification marks, and expiry information. Results are an AI-assisted first check, not a religious ruling or a product certification.

Take a label photo directly in the app or choose an existing image. Photo inputs are limited to 10 MB and PNG/JPG/JPEG/WebP/AVIF. The app verifies the decoded image format and dimensions, then re-encodes it before sending it to the selected AI provider; this discards metadata and trailing non-image payloads.

**Stack:** Streamlit · Groq or Gemini · ChromaDB · local starter reference list

## Run it
```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
streamlit run app.py
python -m pytest
```

Set `GROQ_API_KEY` and/or `GEMINI_API_KEY` in `.env`. Choose Groq or Gemini as the preferred provider in the sidebar; the other configured provider is used as a fallback. `AI_PROVIDER=groq` or `AI_PROVIDER=gemini` sets the initial preference. Gemini uses `GEMINI_VISION_MODEL` and `GEMINI_TEXT_MODEL`; Groq models are auto-detected unless overridden. Restart Streamlit after changing `.env`.

When Groq returns a rate-limit (HTTP 429) error and `GEMINI_API_KEY` is configured, that request automatically retries with Gemini. Authentication and other errors are reported rather than silently switched.

Users can choose the preferred provider in the sidebar. The app uses server-side keys configured by the operator; users do not enter or share API keys. For Streamlit Community Cloud, add `GROQ_API_KEY` and `GEMINI_API_KEY` in the app's Secrets settings.

Without a key, the saved fictional samples still work. New label photos require the configured provider. Ingredient vectors are generated locally; photos and label text are sent to the selected AI provider for analysis.

## Pipeline
```
photo ─► Groq or Gemini Vision (reads label → JSON: ingredients, mark, expiry) halal_lens/vision.py
      ─► RAG: each ingredient → exact alias/E-number match, else ChromaDB       halal_lens/knowledge.py
         retrieves candidates from data/halal_knowledge.json and AI confirms    halal_lens/resolver.py
         which one (if any) is the same ingredient (spelling variants, Urdu, Arabic)
      ─► Rules: expiry + certification + retrieved statuses → verdict            halal_lens/classifier.py
      ─► AI writes the 2-line reason, using ONLY the retrieved facts            halal_lens/explain.py
         (guard rejects invented E-numbers; falls back to a template)
      ─► Streamlit UI: Upload → Result                                           app.py, halal_lens/ui.py
```
**Design rule:** AI reads and matches text; deterministic rules and the reference list determine status. AI/fuzzy matches cannot independently assert `haram`. A detected logo is not checked against a live certifier registry.

## Real sample photos (recommended for the stage demo)
1. Pick 3 products and photograph the **back** of the pack yourself (best: your own shelf), or use label photos from
   [Open Food Facts](https://world.openfoodfacts.org) (check and preserve its applicable attribution/licence). Include clear labels and deliberately difficult cases.
2. Copy the photos into `assets/samples/` (clear, well-lit, ingredients readable).
3. `python scripts/prepare_samples.py` reads each one with the configured provider and saves `<photo>.json` next to it.
4. Open each `.json`: fix anything misread, set a nice `name`. Dates like `"+200d"` mean "200 days from today" so samples never expire on stage.
5. Commit the photos + json. From now on a sample click needs **no network**: the saved reading goes through the live RAG + rules.

## Result rules
- `Avoid`: expired product or an exact high-confidence ingredient match categorized as haram; a recognized logo plus an explicit haram ingredient becomes `Needs review` because the evidence conflicts.
- `Needs review`: an ingredient is marked doubtful in the starter reference list, including unresolved animal/source questions.
- `Unverified`: no recognized mark was detected, the ingredient list could not be read, or some ingredient text could not be checked. This is not a claim that the product is haram.
- `Likely halal`: no flagged or unchecked ingredients and a recognized mark appears in the photo. The logo is not authenticated against a live registry, so this is not certification.
- AI failures never produce invented ingredient results. The reference data is currently unreviewed and may miss ingredients or encode differences between certifiers and scholarly opinions.

## Knowledge base status
`data/halal_knowledge.json` is an unreviewed starter list with no per-entry source citations. The About tab lists exact regulatory reference URLs used for technical identity and additive-use context; those are not halal rulings and do not source every classification. The list is not certified data and must not support public halal claims. The current detector recognizes configured certifier names in OCR; it does not verify certification scope, product, manufacturer, market, or current validity. See [the release roadmap](docs/RELEASE_ROADMAP.md) for the required review and launch gates.

## Product evidence database
Optional barcode/market fields can match a reviewed manufacturer ingredient record. The market selector uses ISO 3166-1 country codes. New label submissions are saved only with user consent and remain pending; they do not train the classifier or enter RAG until a maintainer verifies the exact product and source. Import reviewed records with `python scripts/import_reviewed_product.py path/to/reviewed-product.json`. Local development defaults to SQLite. Streamlit Cloud needs a managed PostgreSQL database configured as the `PRODUCT_DATABASE_URL` secret for durable evidence; do not rely on the app's local filesystem for production records. Official manufacturer pages are not queried by arbitrary URL because there is no universal product API; records must be sourced and reviewed explicitly.

For Supabase, create a PostgreSQL project and add its pooled connection URL under `PRODUCT_DATABASE_URL` in Streamlit Cloud Secrets, using the SQLAlchemy driver prefix `postgresql+psycopg://` and `sslmode=require`. Keep the connection string and model keys out of GitHub.

See [the Streamlit Community Cloud deployment guide](docs/DEPLOYMENT.md) for the setup steps and current launch-scope limitations.

## Team workflow
- `main` is always demo-ready; work on `feat/<name>` branches and open Pull Requests.
- Never commit `.env` (git-ignored).
- Knowledge changes → `data/halal_knowledge.json`; verdict logic → `halal_lens/classifier.py`; run `python -m pytest` before pushing.
