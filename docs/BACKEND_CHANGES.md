# Backend changes on top of the refined `app.py`

The UI, texts and verdict rules are the refined version's. Only the backend changed.

| Area | What it does | Where |
|---|---|---|
| Session cookie | Random id in cookie `halal_lens_sid` (1 year, SameSite=Lax, Secure on HTTPS). History survives refresh / new tab / reopening the browser. Read server-side via `st.context.cookies`, written once for new browsers. | `app.py` `browser_session_id`, `ensure_session_cookie` |
| Back / Forward | `?tab=` and `?scan=<id>` in the URL; every tab switch / result pushes a history entry. | `app.py` `sync_navigation` |
| Upload limit | 10 MB (was Streamlit's 200 MB). `.streamlit/config.toml` + `HALAL_LENS_MAX_UPLOAD_MB`; type, pixel-count and decode checks; EXIF stripped by re-encoding. | `app.py` `_prepare_image_bytes` |
| Gemini | Groq first; on 403/429/5xx/timeout/bad reply Gemini answers (model chain `gemini-3.8-flash > 3.5-flash-lite > 3.6-flash`). `AI_PROVIDER=gemini` reverses the order. | `halal_lens/ai_reader.py` |
| Ingredient history | Every ingredient checked is recorded with its status, match, count and last-seen. Shown under History. Informational only: never changes a verdict. | `halal_lens/app_store.py` |
| Knowledge-base merge | `data/halal_knowledge.json` is consulted only for ingredients the main list does not know; flag-only (can add haram/doubtful, never ok). `HALAL_LENS_USE_LOCAL_KB=false` turns it off. | `halal_lens/local_kb.py` |
| Image-hash database | SHA-256 of the decoded pixels. Same photo(s) -> the saved AI *reading* is reused (no AI call) and the rules are re-run on it. 30-day expiry, integrity checksum, "Re-read with AI" button. | `app_store.py`, `app.py` `read_photos` |
| QA photos | `HALAL_LENS_QA_IMAGE_RETENTION=true` shows a per-photo opt-in checkbox; up to `HALAL_LENS_QA_IMAGE_LIMIT` sanitized photos are kept permanently (never evicted) and can be replayed from the home screen (instant if already read). | `app.py` `qa_library_panel` |
| Escaping | OCR/AI text is HTML-escaped in every `unsafe_allow_html` block and markdown-escaped elsewhere. | `app.py` |

## Why the hash cache stores the reading, not the verdict
Hashes can be defeated by changing one pixel (that just means a fresh AI read, never a wrong answer), and a cached
verdict would go stale when the rules change or the expiry date passes. So the AI's *reading* is cached and the
verdict is recomputed every time. Perceptual ("looks similar") matching is deliberately not used.
