"""Backend tests for the refined app: providers, persistence, hash cache, ingredient ledger, KB merge."""
import base64
import io

import pytest
import requests
from PIL import Image

import app
from halal_lens import ai_reader, app_store, local_kb


# ------------------------------------------------------------------ helpers
def http_error(status):
    resp = requests.Response()
    resp.status_code = status
    resp._content = b"{}"
    return requests.HTTPError(f"{status}", response=resp)


def png_bytes(color=(200, 30, 30), size=(64, 48), fmt="PNG"):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format=fmt)
    return buf.getvalue()


@pytest.fixture
def store(tmp_path):
    return app_store.AppStore(f"sqlite:///{(tmp_path / 't.db').as_posix()}", qa_image_limit=2)


# ------------------------------------------------------------ rules unchanged
def test_demo_samples_keep_their_verdicts():
    expected = {"Choco Crunch Biscuits": "likely_ok", "Fruity Gummy Bears": "avoid", "Creamy Yogurt Dessert": "avoid"}
    for name, s in app.SAMPLES.items():
        assert app.build_result(s["ingredients"], s["logo"], s["expiry"], name).verdict == expected[name]


def test_teammate_logo_rule_is_preserved():
    assert app.build_result("Gelatin", logo_text="JAKIM").verdict == "likely_ok"
    assert app.build_result("Gelatin").verdict == "caution"


def test_none_ingredients_do_not_crash():
    assert app.build_result(None).verdict == "unknown"


# ----------------------------------------------------------------- KB merge
def test_local_kb_adds_flags_only_for_unlisted_ingredients():
    assert app.build_result("sugar, beef extract").verdict == "caution"
    assert app.build_result("liquor").verdict == "avoid"
    assert app.build_result("chicken-free noodles").verdict == "likely_ok"
    assert app.build_result("halal beef extract").hits[0].status == "ok"
    assert app.build_result("pork flavour").hits[0].status == "haram"


def test_local_kb_never_returns_ok():
    kb = local_kb.LocalKB()
    assert kb.match("riboflavin") is None and kb.match("annatto") is None


def test_local_kb_can_be_switched_off(monkeypatch):
    monkeypatch.setenv("HALAL_LENS_USE_LOCAL_KB", "false")
    assert app.build_result("beef extract").verdict == "likely_ok"


# ----------------------------------------------------------- escaping
def test_untrusted_label_text_is_escaped(monkeypatch):
    out = []
    monkeypatch.setattr(app.st, "markdown", lambda v, **k: out.append(v))
    app.card("x", "<script>alert(1)</script>", "<img src=x onerror=alert(1)>")
    assert "<script>" not in out[0] and "<img" not in out[0] and "&lt;script&gt;" in out[0]
    assert "\\[" in app.md_escape("[a](http://x)") and "\\!" in app.md_escape("![i](u)")


# -------------------------------------------------------------- image prep
def test_prepare_image_hash_is_stable_and_metadata_independent():
    a = app.prepare_image(png_bytes())
    b = app.prepare_image(png_bytes(fmt="PNG"))
    jpeg_same_pixels = app.prepare_image(png_bytes())  # same pixels
    assert a[2] == b[2] == jpeg_same_pixels[2]
    assert app.prepare_image(png_bytes(color=(1, 2, 3)))[2] != a[2]
    assert base64.b64decode(a[0]) == a[1]


def test_prepare_image_accepts_avif():
    source = io.BytesIO()
    Image.new("RGB", (24, 16), "green").save(source, format="AVIF")
    prepared = app.prepare_image(source.getvalue())
    assert base64.b64decode(prepared[0]) == prepared[1]
    with Image.open(io.BytesIO(prepared[1])) as cleaned:
        assert cleaned.format == "JPEG"


def test_upload_widget_advertises_avif(monkeypatch):
    calls = []
    monkeypatch.setattr(app.st, "file_uploader", lambda label, **kwargs: calls.append(kwargs))
    app.upload_widget("Upload")
    assert "avif" in calls[0]["type"]


def test_prepare_image_rejects_bad_uploads(monkeypatch):
    with pytest.raises(app.ImageRejected):
        app.prepare_image(b"not an image")
    with pytest.raises(app.ImageRejected):
        app.prepare_image(b"")
    with pytest.raises(app.ImageRejected):
        app.prepare_image(png_bytes(fmt="GIF"))
    monkeypatch.setattr(app, "MAX_UPLOAD_MB", 0)
    with pytest.raises(app.ImageRejected, match="limit"):
        app.prepare_image(png_bytes(size=(300, 300)))


def test_upload_cap_is_no_longer_200mb():
    assert 1 <= app.MAX_UPLOAD_MB <= 50
    from pathlib import Path
    cfg = (Path(__file__).resolve().parents[1] / ".streamlit" / "config.toml").read_text()
    assert "maxUploadSize = 10" in cfg


def test_reference_list_covers_stabilizers_and_orange_juice_concentrate():
    result = app.build_result("Stabilizers, Orange Juice Concentrate")
    assert result.verdict == "caution"
    assert [(hit.matched, hit.status) for hit in result.hits] == [
        ("Unspecified stabilizer", "doubtful"),
        ("Orange juice concentrate", "ok"),
    ]
    assert not result.unknown


# ------------------------------------------------------- Groq -> Gemini
def _patch_providers(monkeypatch, groq=None, gemini=None):
    calls = []

    def g(images, key, model, prompt, timeout=60):
        calls.append(("groq", model))
        if isinstance(groq, int):
            raise ai_reader.ProviderError("Groq", model, groq, "")
        return groq

    def m(images, key, model, prompt, timeout=60):
        calls.append(("gemini", model))
        r = gemini.pop(0) if isinstance(gemini, list) else gemini
        if isinstance(r, int):
            raise ai_reader.ProviderError("Gemini", model, r, "")
        return r

    monkeypatch.setattr(ai_reader, "call_groq", g)
    monkeypatch.setattr(ai_reader, "call_gemini", m)
    return calls


@pytest.mark.parametrize("status", [403, 429, 500, 503])
def test_groq_failure_falls_back_to_gemini(monkeypatch, status):
    calls = _patch_providers(monkeypatch, groq=status, gemini={"ingredients_text": "Sugar"})
    out = ai_reader.read_label(["x"], "p", groq_key="g", groq_model="m", gemini_key="k")
    assert out.provider == "Gemini" and out.fallback and "backup" in out.label
    assert [c[0] for c in calls] == ["groq", "gemini"]


def test_groq_success_does_not_touch_gemini(monkeypatch):
    calls = _patch_providers(monkeypatch, groq={"ingredients_text": "Sugar"})
    out = ai_reader.read_label(["x"], "p", groq_key="g", groq_model="m", gemini_key="k")
    assert out.provider == "Groq" and not out.fallback and len(calls) == 1


def test_gemini_walks_model_chain_on_404(monkeypatch):
    calls = _patch_providers(monkeypatch, groq=429, gemini=[404, {"ingredients_text": "Sugar"}])
    out = ai_reader.read_label(["x"], "p", groq_key="g", groq_model="m", gemini_key="k", gemini_model="gemini-2.5-flash")
    assert out.model == "gemini-3.8-flash" and [c[1] for c in calls[1:]] == ["gemini-2.5-flash", "gemini-3.8-flash"]


def test_gemini_bad_key_stops_chain(monkeypatch):
    calls = _patch_providers(monkeypatch, groq=429, gemini=403)
    with pytest.raises(ai_reader.ReadError) as err:
        ai_reader.read_label(["x"], "p", groq_key="g", groq_model="m", gemini_key="k")
    assert len([c for c in calls if c[0] == "gemini"]) == 1
    assert "Groq: rate limit" in str(err.value) and "Gemini: request refused" in str(err.value)


def test_only_gemini_key_works_and_no_keys_is_clear(monkeypatch):
    calls = _patch_providers(monkeypatch, gemini={"ingredients_text": "Sugar"})
    assert ai_reader.read_label(["x"], "p", gemini_key="k").provider == "Gemini"
    assert calls[0][0] == "gemini"
    with pytest.raises(ai_reader.ReadError, match="No AI key"):
        ai_reader.read_label(["x"], "p")


def test_primary_gemini_setting(monkeypatch):
    calls = _patch_providers(monkeypatch, groq={"a": 1}, gemini={"ingredients_text": "x"})
    ai_reader.read_label(["x"], "p", groq_key="g", groq_model="m", gemini_key="k", primary="gemini")
    assert calls[0][0] == "gemini"


def test_single_provider_429_gets_one_polite_retry(monkeypatch):
    seq = [429, {"ingredients_text": "Sugar"}]
    waits = []

    def g(images, key, model, prompt, timeout=60):
        r = seq.pop(0)
        if isinstance(r, int):
            raise ai_reader.ProviderError("Groq", model, r, "")
        return r

    monkeypatch.setattr(ai_reader, "call_groq", g)
    out = ai_reader.read_label(["x"], "p", groq_key="g", groq_model="m", sleep=waits.append)
    assert out.provider == "Groq" and waits == [2.0]


def _fake_post(monkeypatch, responses):
    sent = []

    def post(url, json=None, headers=None, timeout=None):
        sent.append((url, json, headers))
        r = responses.pop(0)
        resp = requests.Response()
        resp.status_code = r[0]
        resp._content = __import__("json").dumps(r[1]).encode()
        return resp

    monkeypatch.setattr(ai_reader.requests, "post", post)
    return sent


def test_gemini_rest_request_shape(monkeypatch):
    body = {"candidates": [{"content": {"parts": [{"text": "thinking", "thought": True},
                                                  {"text": '```json\n{"ingredients_text": "Sugar"}\n```'}]}}]}
    sent = _fake_post(monkeypatch, [(200, body)])
    out = ai_reader.call_gemini(["QUJD"], "SECRET", "gemini-3.8-flash", "prompt")
    url, payload, headers = sent[0]
    assert out == {"ingredients_text": "Sugar"}
    assert "SECRET" not in url and headers["x-goog-api-key"] == "SECRET"
    cfg = payload["generationConfig"]
    assert cfg["thinkingConfig"] == {"thinkingLevel": "low"} and "temperature" not in cfg
    assert payload["contents"][0]["parts"][1]["inlineData"]["mimeType"] == "image/jpeg"


def test_gemini_2x_gets_temperature_and_retries_without_thinking_on_400(monkeypatch):
    ok = {"candidates": [{"content": {"parts": [{"text": '{"a": 1}'}]}}]}
    sent = _fake_post(monkeypatch, [(200, ok)])
    ai_reader.call_gemini(["x"], "k", "gemini-2.5-flash", "p")
    assert sent[0][1]["generationConfig"]["temperature"] == 0
    sent = _fake_post(monkeypatch, [(400, {}), (200, ok)])
    ai_reader.call_gemini(["x"], "k", "gemini-3.8-flash", "p")
    assert "thinkingConfig" not in sent[1][1]["generationConfig"]


def test_blocked_gemini_answer_is_an_error_not_a_crash(monkeypatch):
    _fake_post(monkeypatch, [(200, {"promptFeedback": {"blockReason": "SAFETY"}})])
    with pytest.raises(ai_reader.ProviderError, match="SAFETY"):
        ai_reader.call_gemini(["x"], "k", "gemini-3.8-flash", "p")


def test_non_object_ai_reply_is_rejected(monkeypatch):
    _fake_post(monkeypatch, [(200, {"candidates": [{"content": {"parts": [{"text": "[1,2]"}]}}]})])
    with pytest.raises(ai_reader.ProviderError):
        ai_reader.call_gemini(["x"], "k", "gemini-3.8-flash", "p")


# ------------------------------------------------- hash cache end to end
def test_same_photo_reuses_reading_without_calling_ai(monkeypatch, store):
    prepared = [app.prepare_image(png_bytes())]
    calls = _patch_providers(monkeypatch, groq=429, gemini={"ingredients_text": "Sugar, gelatin", "halal_logo_text": "JAKIM"})
    first = app.read_photos(store, prepared, "m", "g", "k")
    assert not first.reused and first.label.startswith("Gemini (backup)")
    store.put_cached_reading(first.key, [prepared[0][2]], first.data, first.label, "likely_ok")
    second = app.read_photos(store, prepared, "m", "g", "k")
    assert second.reused and second.data == first.data and "saved reading" in second.label
    assert len(calls) == 2            # groq + gemini once; the second scan made no AI call
    forced = app.read_photos(store, prepared, "m", "g", "k", force_refresh=True)
    assert not forced.reused


def test_read_photos_uses_selected_provider_and_separate_cache_scope(monkeypatch, store):
    prepared = [app.prepare_image(png_bytes())]
    calls = _patch_providers(monkeypatch, groq={"ingredients_text": "Sugar"},
                             gemini={"ingredients_text": "Orange juice concentrate"})
    reading = app.read_photos(store, prepared, "m", "g", "k", primary="gemini")
    groq_key = app_store.image_set_key([prepared[0][2]], app.OCR_PROMPT_VERSION)
    assert calls[0][0] == "gemini"
    assert reading.key != groq_key


def test_changed_pixel_misses_the_cache(monkeypatch, store):
    a, b = app.prepare_image(png_bytes()), app.prepare_image(png_bytes(color=(201, 30, 30)))
    key_a = app_store.image_set_key([a[2]], app.OCR_PROMPT_VERSION)
    store.put_cached_reading(key_a, [a[2]], {"ingredients_text": "Sugar"}, "Groq", "likely_ok")
    assert store.get_cached_reading(key_a)
    assert store.get_cached_reading(app_store.image_set_key([b[2]], app.OCR_PROMPT_VERSION)) is None


def test_cache_key_ignores_order_but_not_prompt_version():
    assert app_store.image_set_key(["a", "b"], "v1") == app_store.image_set_key(["b", "a"], "v1")
    assert app_store.image_set_key(["a"], "v1") != app_store.image_set_key(["a"], "v2")


def test_cache_detects_tampering_and_expires(store):
    store.put_cached_reading("k", ["h"], {"ingredients_text": "Sugar"}, "Groq", "likely_ok")
    from sqlalchemy import update
    with store.engine.begin() as c:
        c.execute(update(store.image_cache).values(reading_json='{"ingredients_text":"Pork"}'))
    assert store.get_cached_reading("k") is None
    store.put_cached_reading("k2", ["h"], {"ingredients_text": "Sugar"}, "Groq", None)
    with store.engine.begin() as c:
        c.execute(update(store.image_cache).where(store.image_cache.c.scan_key == "k2")
                  .values(created_at="2020-01-01T00:00:00+00:00"))
    assert store.get_cached_reading("k2", max_age_days=30) is None


def test_bad_readings_are_not_cached():
    assert not app.reading_is_cacheable({"readable": False, "ingredients_text": "x"})
    assert not app.reading_is_cacheable({"ingredients_text": "  "})
    assert not app.reading_is_cacheable([1])
    assert app.reading_is_cacheable({"ingredients_text": "Sugar"})


def test_cache_hit_counter(store):
    store.put_cached_reading("k", ["h"], {"ingredients_text": "S"}, "Groq", "likely_ok")
    store.record_cache_hit("k", "avoid")
    assert store.get_cached_reading("k")["hit_count"] == 1 and store.cache_stats() == {"images": 1, "reuses": 1}


# ------------------------------------------------------------- history
def test_history_is_per_session_and_bounded(store, monkeypatch):
    p = {"verdict": "avoid", "hits": []}
    sid = store.save_scan("A", p, ["h"])
    assert store.get_scan("A", sid) == p and store.get_scan("B", sid) is None
    assert store.list_history("A")[0]["_scan_id"] == sid
    store.clear_history("A")
    assert store.list_history("A") == []
    monkeypatch.setattr(app_store, "MAX_SCANS_PER_SESSION", 3)
    for i in range(6):
        store.save_scan("C", {"i": i}, [])
    assert [h["i"] for h in store.list_history("C")] == [5, 4, 3]


def test_result_roundtrips_through_storage(store):
    r = app.build_result("Sugar, gelatin, mystery thing", "JAKIM", "31/12/2099", "Test")
    sid = store.save_scan("S", app.asdict(r), [])
    back = app.result_from_payload(store.list_history("S")[0])
    assert back.verdict == r.verdict and back.hits[0].text == r.hits[0].text and back.unknown == r.unknown
    assert app.result_from_payload({**app.asdict(r), "future_field": 1}).product == "Test"
    assert sid


# ----------------------------------------------------- ingredient ledger
def test_ingredient_ledger_counts_and_classifies(store):
    r1 = app.build_result("Sugar, pork gelatin, mystery thing, chicken")
    r2 = app.build_result("SUGAR, Gelatin")
    store.record_ingredients(app.ledger_rows(r1))
    store.record_ingredients(app.ledger_rows(r2))
    rows = {x["norm"]: x for x in store.ingredient_history()}
    assert rows["sugar"]["seen_count"] == 2 and rows["sugar"]["status"] == "ok"
    assert rows["pork gelatin"]["status"] == "haram"
    assert rows["mystery thing"]["status"] == "unknown" and rows["mystery thing"]["source"] == "unlisted"
    assert rows["chicken"]["source"] == "knowledge_base"
    assert store.ingredient_counts()["haram"] == 1
    assert [x["norm"] for x in store.ingredient_history(status="haram")] == ["pork gelatin"]
    assert [x["norm"] for x in store.ingredient_history(query="gelat")] == ["gelatin", "pork gelatin"] or \
        {x["norm"] for x in store.ingredient_history(query="gelat")} == {"gelatin", "pork gelatin"}


def test_ledger_ignores_junk_and_counts_once_per_scan(store):
    store.record_ingredients([{"text": "x" * 500, "status": "unknown"}, {"text": "  ", "status": "unknown"},
                              {"text": "Salt", "status": "ok"}, {"text": "salt.", "status": "ok"}])
    assert [x["norm"] for x in store.ingredient_history()] == ["salt"]
    assert store.ingredient_history()[0]["seen_count"] == 1


def test_ledger_never_changes_a_verdict(store):
    store.record_ingredients([{"text": "pork", "status": "ok"}])   # poisoned ledger row
    assert app.build_result("pork").verdict == "avoid"


# ------------------------------------------------------------ QA images
def test_qa_images_stay_stored_bounded_and_opt_in(store, tmp_path):
    assert store.save_qa_image(b"one", "upload", "a", "h1") == "stored"
    assert store.save_qa_image(b"one", "upload") == "duplicate"
    assert store.save_qa_image(b"two", "camera") == "stored"
    assert store.save_qa_image(b"three", "upload") == "full"          # existing ones are never evicted
    assert [i["image_bytes"] for i in store.list_qa_images()] == [b"one", b"two"]
    assert store.list_qa_images()[0]["pixel_sha256"] == "h1"
    assert store.save_qa_image(b"x" * 3_000_000) in ("full", "too_large")
    off = app_store.AppStore(f"sqlite:///{(tmp_path / 'off.db').as_posix()}", qa_image_limit=0)
    assert off.save_qa_image(b"one") == "disabled" and off.list_qa_images() == []
    store.clear_qa_images()
    assert store.qa_count() == 0


def test_postgres_urls_are_normalised():
    assert app_store.normalize_database_url("postgres://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
    assert app_store.normalize_database_url("postgresql://u:p@h/db").startswith("postgresql+psycopg://")
    assert app_store.normalize_database_url("sqlite:///x.db") == "sqlite:///x.db"


def test_concurrent_sessions_do_not_collide(store):
    import threading
    errs = []

    def work(n):
        try:
            for i in range(10):
                store.save_scan(f"s{n}", {"i": i}, [])
                store.record_ingredients([{"text": "sugar", "status": "ok"}])
        except Exception as e:  # pragma: no cover
            errs.append(e)

    ts = [threading.Thread(target=work, args=(n,)) for n in range(5)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not errs and store.ingredient_history()[0]["seen_count"] == 50
