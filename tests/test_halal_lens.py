from datetime import date
import io
import pytest
from PIL import Image
from halal_lens import classifier, explain, vision
from halal_lens.demo import load_samples

TODAY = date(2026, 12, 18)


def ext(ings=("Wheat flour", "Sugar"), cert=("present", "JAKIM"), exp="2027-06-01"):
    return {"ingredients": list(ings), "certification": {"status": cert[0], "body": cert[1]}, "expiry": {"date": exp}}


def verdict(e, kb):
    return classifier.analyze(e, kb, TODAY)["verdict"]


def test_demo_products(kb):
    got = {d["id"]: classifier.analyze(d["build"](), kb)["verdict"] for d in load_samples()}
    assert got == {"biscuits": "safe", "gummies": "avoid", "yogurt": "doubtful"}


def test_expired_is_avoid(kb):
    assert verdict(ext(exp="2026-12-01"), kb) == "avoid"

def test_expiry_today_is_valid_and_near_warns(kb):
    r = classifier.analyze(ext(exp="2026-12-18"), kb, TODAY)
    assert r["verdict"] == "safe" and r["cards"]["expiry"][1] == "Soon"

def test_haram_no_cert_avoid(kb):
    assert verdict(ext(["Lard"], ("missing", None)), kb) == "avoid"

def test_haram_with_trusted_cert_is_conflict_doubtful(kb):
    assert verdict(ext(["Pork gelatin"]), kb) == "doubtful"


def test_disputed_carmine_is_not_treated_as_categorical_haram(kb):
    result = classifier.analyze(ext(["Carmine (E120)"], ("missing", None)), kb, TODAY)
    assert result["verdict"] == "doubtful"
    assert result["facts"]["haram"] == []


def test_missing_or_untrusted_cert_is_unverified_without_ingredient_flags(kb):
    assert verdict(ext(cert=("missing", None)), kb) == "unverified"
    assert verdict(ext(cert=("present", "Random Halal Co")), kb) == "unverified"


def test_common_chip_ingredients_without_cert_are_unverified_not_doubtful(kb):
    result = classifier.analyze(ext(["Potatoes", "Vegetable oil", "Salt"], ("missing", None)), kb, TODAY)
    assert result["verdict"] == "unverified"
    assert result["facts"]["doubtful"] == []


def test_empty_ingredients_unverified(kb):
    assert verdict(ext([]), kb) == "unverified"

def test_doubtful_ingredient_with_recognized_mark_stays_doubtful(kb):
    assert verdict(ext(["Emulsifier (E471)"]), kb) == "doubtful"

def test_bovine_gelatin_not_flagged_but_plain_gelatin_is(kb):
    assert classifier.analyze(ext(["Bovine gelatin"]), kb, TODAY)["facts"]["doubtful"] == []
    assert classifier.analyze(ext(["Gelatine"]), kb, TODAY)["facts"]["doubtful"] == ["Gelatine"]

def test_no_false_positives_on_common_ingredients(kb):
    common = ["Wheat flour", "Sugar", "Salt", "Palm oil", "Milk", "Cocoa powder", "Glucose syrup", "Hamburger bun",
              "Chamomile", "Maltodextrin", "Yeast", "Vegetable oil", "Skimmed milk powder", "Strawberry puree"]
    assert classifier.analyze(ext(common), kb, TODAY)["findings"] == []

def test_vector_fallback_finds_variant_and_never_claims_haram(kb):
    hit = kb.lookup("mono-glyceride")
    assert hit and hit["match"] == "similar" and hit["entry"]["id"] == "mono_diglycerides"
    # a fuzzy match to a haram entry is downgraded to doubtful
    r = classifier.analyze(ext(["porcin"], ("missing", None)), kb, TODAY)
    assert "haram" not in {f["status"] for f in r["findings"] if f["match"] == "similar"}

def test_e_number_spacing_variants(kb):
    assert kb.lookup("colour E 120")["entry"]["id"] == "carmine"
    assert kb.lookup("E472a")["entry"]["id"] == "e472"

def test_vision_normalize_handles_fences_and_garbage():
    out = vision.normalize('```json\n{"ingredients":["Sugar"],"certification":{"status":"weird","body":"JAKIM"},"expiry":{"date":"06/2027"}}\n```')
    assert out["certification"]["status"] == "unclear" and out["expiry"]["date"] is None
    with pytest.raises(Exception):
        vision.normalize("not json")


@pytest.mark.parametrize("image_format", ["PNG", "JPEG"])
def test_validate_image_accepts_png_jpeg_and_reencodes_without_trailing_payload(image_format):
    source = io.BytesIO()
    Image.new("RGB", (12, 12), "white").save(source, format=image_format)
    cleaned = vision.validate_image(source.getvalue() + b"<script>ignored</script>")
    assert b"<script>" not in cleaned
    with Image.open(io.BytesIO(cleaned)) as result:
        assert result.format == "JPEG"
        assert result.size == (12, 12)


def test_validate_image_rejects_oversized_and_non_image_payloads():
    with pytest.raises(vision.LabelReadError, match="1 MB"):
        vision.validate_image(b"x" * (vision.MAX_IMAGE_BYTES + 1))
    with pytest.raises(vision.LabelReadError, match="valid, safe"):
        vision.validate_image(b"\x89PNG\r\n\x1a\n<script>alert(1)</script>")


def test_validate_image_accepts_mpo_jpeg_and_keeps_primary_frame():
    primary = Image.new("RGB", (12, 12), "red")
    secondary = Image.new("RGB", (12, 12), "blue")
    source = io.BytesIO()
    primary.save(source, format="MPO", save_all=True, append_images=[secondary])

    cleaned = vision.validate_image(source.getvalue())
    with Image.open(io.BytesIO(cleaned)) as result:
        assert result.format == "JPEG"
        assert getattr(result, "n_frames", 1) == 1


def test_validate_image_accepts_avif_and_reencodes_to_jpeg():
    source = io.BytesIO()
    Image.new("RGB", (12, 12), "green").save(source, format="AVIF")

    cleaned = vision.validate_image(source.getvalue())
    with Image.open(io.BytesIO(cleaned)) as result:
        assert result.format == "JPEG"
        assert result.size == (12, 12)

def test_read_label_without_key_raises_instead_of_inventing_a_result():
    with pytest.raises(vision.LabelReadError):
        vision.read_label(b"x" * 10)

def test_explain_hallucination_guard():
    blob = '{"facts":"e120"}'
    assert explain._ok("Contains carmine (E120).", blob)
    assert not explain._ok("Contains E471.", blob)         # E-number not in facts
    assert not explain._ok("x" * 200, blob)                # too long


# ---------------- Groq resolver (mocked, no network) ----------------
def test_ai_resolver_matches_urdu_and_is_downgraded_from_haram(kb):
    seen = {}
    def fake(items):
        seen["items"] = items
        return {n: ("pork" if "خنزیر" in ing else None) for n, (ing, _) in enumerate(items)}
    r = classifier.analyze(ext(["Wheat flour", "چربی خنزیر"], ("missing", None)), kb, TODAY, resolver=fake)
    f = r["findings"][0]
    assert f["match"] == "ai" and f["kb_name"].startswith("Pork") and f["status"] == "doubtful"
    assert r["verdict"] == "doubtful"                     # AI match can't trigger AVOID on its own
    assert len(seen["items"][0][1]) == len(kb.entries)   # non-Latin text -> all entries offered

def test_ai_resolver_cannot_return_an_id_outside_the_candidates(kb):
    bad = lambda items: {n: "pork" for n in range(len(items))}   # "pork" is not a candidate for 'mono-glyceride'
    assert kb.lookup("mono-glyceride", resolver=bad) is None

def test_resolver_failure_falls_back_to_vector_similarity(kb):
    def boom(items): raise RuntimeError("groq down")
    hit = kb.lookup("mono-glyceride", resolver=boom)
    assert hit and hit["match"] == "similar"

def test_resolver_null_means_no_match(kb):
    assert kb.lookup("mono-glyceride", resolver=lambda items: {n: None for n in range(len(items))}) is None

def test_exact_matches_never_call_the_resolver(kb):
    def boom(items): raise AssertionError("should not be called")
    assert kb.lookup("Pork gelatin", resolver=boom)["match"] == "exact"


# ---------------- fail closed ----------------
def boom(items):
    raise RuntimeError("model_not_found")

def test_ai_failure_never_yields_safe(kb):
    # A recognized logo cannot resolve an ingredient left unchecked by a failed AI call.
    r = classifier.analyze(ext(["Wheat flour", "Stearin"]), kb, TODAY, resolver=boom)
    assert r["verdict"] == "unverified" and r["facts"]["unchecked"] == ["Stearin"] and "model_not_found" in r["facts"]["ai_error"]

def test_non_latin_ingredient_without_ai_is_unchecked_not_safe(kb):
    r = classifier.analyze(ext(["Sugar", "چربی خنزیر"]), kb, TODAY)   # no key -> no resolver
    assert r["verdict"] == "unverified" and r["cards"]["ingredients"][1] == "Unchecked"

def test_plain_ingredients_unaffected_by_ai_failure(kb):
    # nothing needed AI, so an AI outage must not spoil a clean product
    assert classifier.analyze(ext(["Wheat flour", "Sugar", "Salt"]), kb, TODAY, resolver=boom)["verdict"] == "safe"


# ---------------- groq model discovery (fake client, no network) ----------------
def test_groq_chat_skips_unavailable_model(monkeypatch):
    import types
    groq = pytest.importorskip("groq")
    from halal_lens import config, groq_client
    config.GROQ_API_KEY = "fake"; config.GROQ_TEXT_MODEL = "llama-3.3-70b-versatile"
    groq_client.available_models.cache_clear(); groq_client._working.clear()
    tried = []
    class Fake:
        def __init__(self, **k):
            self.models = types.SimpleNamespace(list=lambda: types.SimpleNamespace(data=[types.SimpleNamespace(id="openai/gpt-oss-20b"), types.SimpleNamespace(id="whisper-large-v3")]))
            self.chat = types.SimpleNamespace(completions=self)
        def create(self, model, **kw):
            tried.append(model)
            if model == "llama-3.3-70b-versatile":
                raise RuntimeError("Error code: 404 - model_not_found: The model does not exist or you do not have access to it")
            return "OK"
    monkeypatch.setattr(groq, "Groq", Fake)
    try:
        assert groq_client.chat("text", messages=[]) == "OK"
        assert tried == ["llama-3.3-70b-versatile", "openai/gpt-oss-20b"]       # whisper never tried
        tried.clear(); groq_client.chat("text", messages=[])
        assert tried == ["openai/gpt-oss-20b"]                                    # remembers the working model
    finally:
        config.GROQ_API_KEY = ""; config.GROQ_TEXT_MODEL = ""; groq_client.available_models.cache_clear()

def test_groq_chat_gives_readable_error_when_nothing_works(monkeypatch):
    pytest.importorskip("groq")
    import groq
    from halal_lens import config, groq_client
    config.GROQ_API_KEY = "fake"; groq_client.available_models.cache_clear(); groq_client._working.clear()
    class Dead:
        def __init__(self, **k):
            import types
            self.models = types.SimpleNamespace(list=lambda: (_ for _ in ()).throw(RuntimeError("offline")))
            self.chat = types.SimpleNamespace(completions=self)
        def create(self, **kw): raise RuntimeError("Error code: 401 invalid api key")
    monkeypatch.setattr(groq, "Groq", Dead)
    try:
        with pytest.raises(groq_client.GroqUnavailable, match="401"):
            groq_client.chat("text", messages=[])
    finally:
        config.GROQ_API_KEY = ""; groq_client.available_models.cache_clear()


# ---------------- samples ----------------
def test_samples_fall_back_to_placeholders_and_resolve_relative_dates():
    s = load_samples()
    assert len(s) == 3 and all(x["saved"] for x in s)
    assert all(x["build"]()["expiry"]["date"][:2] == "20" for x in s)


def test_vision_candidates_find_current_models_and_fall_back_to_everything(monkeypatch):
    import types
    groq = pytest.importorskip("groq")
    from halal_lens import config, groq_client
    config.GROQ_API_KEY = "fake"
    def with_models(ids):
        groq_client.available_models.cache_clear(); groq_client._working.clear()
        class F:
            def __init__(self, **k): self.models = types.SimpleNamespace(list=lambda: types.SimpleNamespace(data=[types.SimpleNamespace(id=i) for i in ids]))
        monkeypatch.setattr(groq, "Groq", F)
    try:
        with_models(["qwen/qwen3.6-27b", "openai/gpt-oss-20b", "whisper-large-v3"])
        assert groq_client.candidates("vision")[0] == "qwen/qwen3.6-27b"
        with_models(["some-new/model-x", "whisper-large-v3"])            # nothing recognisable: still tries it
        assert groq_client.candidates("vision") == ["some-new/model-x"]
    finally:
        config.GROQ_API_KEY = ""; groq_client.available_models.cache_clear()

def test_parse_json_handles_thinking_models_and_fences():
    from halal_lens.groq_client import parse_json
    assert parse_json('<think>hmm {not json}</think>\n```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json('Here you go: {"a": {"b": 2}} thanks') == {"a": {"b": 2}}


def test_gemini_provider_returns_generated_text(monkeypatch):
    import sys, types
    from halal_lens import ai_client, config

    calls = {}
    class FakeClient:
        def __init__(self, **kwargs):
            calls["client"] = kwargs
            self.models = types.SimpleNamespace(generate_content=self.generate_content)
        def generate_content(self, **kwargs):
            calls["request"] = kwargs
            return types.SimpleNamespace(text='{"ok": true}')

    genai = types.ModuleType("google.genai")
    genai.Client = FakeClient
    genai.types = types.SimpleNamespace(GenerateContentConfig=lambda **kwargs: kwargs)
    google = types.ModuleType("google")
    google.__path__ = []
    google.genai = genai
    monkeypatch.setitem(sys.modules, "google", google)
    monkeypatch.setitem(sys.modules, "google.genai", genai)
    monkeypatch.setattr(config, "AI_PROVIDER", "gemini")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "fake-key")
    text = ai_client.complete("text", [{"role": "user", "content": "check"}])
    assert text == '{"ok": true}'
    assert calls["request"]["model"] == config.GEMINI_TEXT_MODEL
    assert calls["request"]["config"]["response_mime_type"] == "application/json"


def test_groq_rate_limit_retries_same_request_with_gemini(monkeypatch):
    from halal_lens import ai_client, config

    monkeypatch.setattr(config, "GROQ_API_KEY", "groq-key")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "gemini-key")
    ai_client.select_provider("groq")
    ai_client.reset_usage()
    attempts = []

    def groq_rate_limited(kind, messages, image_bytes, timeout, temperature, json_mode):
        attempts.append(("groq", kind, image_bytes))
        raise RuntimeError("429 Too Many Requests: rate_limit_exceeded")

    def gemini_fallback(kind, messages, image_bytes, timeout, temperature, json_mode):
        attempts.append(("gemini", kind, image_bytes))
        return '{"ingredients": ["Sugar"]}'

    monkeypatch.setattr(ai_client, "_groq_complete", groq_rate_limited)
    monkeypatch.setattr(ai_client, "_gemini_complete", gemini_fallback)
    try:
        response = ai_client.complete("vision", [{"role": "user", "content": "read"}], image_bytes=b"jpeg")
        assert response == '{"ingredients": ["Sugar"]}'
        assert [attempt[0] for attempt in attempts] == ["groq", "gemini"]
        assert attempts[0][1:] == attempts[1][1:]
        assert ai_client.last_provider() == "gemini"
        assert ai_client.used_providers() == ("gemini",)
    finally:
        ai_client._provider_context.set(None)
        ai_client._last_provider_context.set(None)


def test_groq_non_rate_limit_error_does_not_fallback(monkeypatch):
    from halal_lens import ai_client, config

    monkeypatch.setattr(config, "GROQ_API_KEY", "groq-key")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "gemini-key")
    ai_client.select_provider("groq")

    def groq_auth_error(*args):
        raise RuntimeError("401 invalid API key")

    def unexpected_fallback(*args):
        raise AssertionError("Gemini must not mask a Groq authentication error")

    monkeypatch.setattr(ai_client, "_groq_complete", groq_auth_error)
    monkeypatch.setattr(ai_client, "_gemini_complete", unexpected_fallback)
    try:
        with pytest.raises(RuntimeError, match="401"):
            ai_client.complete("text", [{"role": "user", "content": "check"}])
    finally:
        ai_client._provider_context.set(None)
        ai_client._last_provider_context.set(None)


def test_label_read_records_the_provider_used_after_fallback(monkeypatch):
    from halal_lens import ai_client, config

    monkeypatch.setattr(config, "GROQ_API_KEY", "groq-key")
    monkeypatch.setattr(ai_client, "complete", lambda *args, **kwargs: '{"ingredients": ["Sugar"]}')
    monkeypatch.setattr(ai_client, "last_provider", lambda: "gemini")
    source = io.BytesIO()
    Image.new("RGB", (12, 12), "white").save(source, format="JPEG")

    result = vision.read_label(source.getvalue())
    assert result["source"] == "gemini"


def test_provider_choice_is_isolated_by_execution_context(monkeypatch):
    from contextvars import copy_context
    from halal_lens import ai_client, config

    monkeypatch.setattr(config, "GROQ_API_KEY", "groq-key")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "gemini-key")
    ai_client.select_provider("groq")
    assert ai_client.current_provider() == "groq"

    def select_gemini():
        ai_client.select_provider("gemini")
        assert ai_client.configured()

    copy_context().run(select_gemini)
    assert ai_client.current_provider() == "groq"


def test_product_evidence_is_excluded_until_reviewed_from_official_source(tmp_path):
    from halal_lens.product_store import ProductEvidenceStore

    store = ProductEvidenceStore(f"sqlite:///{(tmp_path / 'products.db').as_posix()}")
    observation_id = store.record_observation(
        gtin="0123456789012", market="US", product_name="Sample chips",
        ingredients=["Potatoes", "Salt"], provider="groq",
    )
    assert store.lookup_verified("0123456789012", "US") is None

    store.review_observation(
        observation_id, reviewer="qualified reviewer", decision="verified",
        source_type="manufacturer", source_url="https://brand.example/products/chips",
        valid_until="2099-12-31",
    )
    verified = store.lookup_verified("0123456789012", "US")
    assert verified["ingredients"] == ["Potatoes", "Salt"]
