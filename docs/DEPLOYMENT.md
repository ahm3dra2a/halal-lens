# Streamlit Community Cloud deployment

The GitHub repository is `ahm3dra2a/halal-lens`, with the base release on `main` and entrypoint `app.py`.

## Configure secrets

Create a Supabase PostgreSQL project first. In the Supabase dashboard, copy the recommended pooled connection string and adapt the SQLAlchemy driver prefix to `postgresql+psycopg://`. Require SSL. Add the values in Streamlit Community Cloud under the app's **Advanced settings → Secrets**. Never commit these values or send them through chat.

```toml
AI_PROVIDER = "groq"
GROQ_API_KEY = "enter-in-Streamlit-secrets"
GEMINI_API_KEY = "enter-in-Streamlit-secrets"
PRODUCT_DATABASE_URL = "postgresql+psycopg://..."
HALAL_LENS_QA_IMAGE_RETENTION = "false"
HALAL_LENS_QA_IMAGE_LIMIT = "10"
```

Only one model key is required. Groq is tried first and Gemini takes over automatically on Groq 403/429/5xx or timeouts (set `AI_PROVIDER = "gemini"` to reverse the order); `GEMINI_VISION_MODEL` is optional and `gemini-2.5-flash` should not be used (retired). `PRODUCT_DATABASE_URL` stores per-browser history, the image-hash cache, the ingredient status history and QA photos; plain `postgresql://` URLs are accepted, and Supabase's pooled string works. The session cookie (`halal_lens_sid`) is written by the app and gets the `Secure` flag automatically on HTTPS. QA photo retention is off by default and bounded by `HALAL_LENS_QA_IMAGE_LIMIT`; turn it on only in a controlled QA deployment. Without a PostgreSQL URL the app uses local SQLite; Community Cloud local storage is not durable, so history and QA photos disappear on redeploy.

Community Cloud shows apps inside a wrapper page. The Back/Forward fix was verified on a direct Streamlit URL; re-test it once on the deployed `*.streamlit.app` address.

## Create the app

1. Sign in to [Streamlit Community Cloud](https://share.streamlit.io/).
2. Select **Create app** and choose `ahm3dra2a/halal-lens`, branch `main`, file path `app.py`.
3. Paste the secrets above in **Advanced settings → Secrets**, replacing the placeholders directly in the Cloud UI.
4. Deploy and verify a sample, provider status, and a real label after adding a provider key.

The repository is configured with Streamlit's minimal toolbar mode, which hides the built-in Deploy and Main menu controls in the user-facing app.

## Current scope boundary

The country selector is used to match reviewed product evidence by GTIN and country. It does not yet load country-specific halal rulings or certifier registries. Product evidence is eligible only after a maintainer verifies the exact product on a manufacturer source and imports it with `scripts/import_reviewed_product.py`. A package logo is not independently authenticated by the current app. Keep the product in a limited pilot until qualified reviewers and official regional certification lookup paths are established.
