"""Halal Lens label-checking app."""
import time

import pycountry
import streamlit as st

from halal_lens import ai_client, classifier, config, explain, knowledge, ui, vision
from halal_lens.demo import load_samples
from halal_lens.vision import LabelReadError

st.set_page_config(page_title="Halal Lens", page_icon=":material/search:", layout="wide")

S = st.session_state
S.setdefault("screen", "upload")
S.setdefault("pending", None)
S.setdefault("result", None)
S.setdefault("up_key", 0)
S.setdefault("error", None)
S.setdefault("provider_choice", config.AI_PROVIDER.title())
S.setdefault("observation_saved", False)
S.setdefault("dark_mode", True)
if S.provider_choice not in ("Groq", "Gemini"):
    S.provider_choice = "Groq"

ui.apply_theme(S.dark_mode)

with st.container(horizontal=True, vertical_alignment="center"):
    st.image("assets/halal-lens-mark.svg", width=54, alt="Halal Lens inspection mark")
    st.markdown("### Halal Lens")
    with st.popover("AI provider", icon=":material/tune:"):
        st.segmented_control("Choose provider", ["Groq", "Gemini"], key="provider_choice")
        selected = S.provider_choice.lower()
        st.caption("Ready" if ai_client.configured(selected) else "Not configured for this app")
    st.toggle("Dark mode", key="dark_mode")

ai_client.select_provider(S.provider_choice.lower())
SAMPLES = load_samples()
COUNTRIES = {country.alpha_2: country.name for country in pycountry.countries}


@st.cache_resource(show_spinner="Loading halal knowledge base...")
def get_kb():
    return knowledge.KnowledgeBase()


@st.cache_resource
def get_product_store():
    from halal_lens.product_store import ProductEvidenceStore
    return ProductEvidenceStore()


def start(kind, payload):
    S.pending, S.screen = (kind, payload), "loading"
    st.rerun()


def reset():
    S.screen, S.pending, S.result, S.error = "upload", None, None, None
    S.up_key += 1
    st.rerun()


with st.container(horizontal=True, vertical_alignment="center"):
    st.badge(f"{S.provider_choice} · {'ready' if ai_client.configured() else 'no key'}",
             color="green" if ai_client.configured() else "gray")

st.caption("Ingredient evidence and certification signals, kept separate.")

# ------------------------------------------------------------------ screen 1
if S.screen == "upload":
    with st.container(key="hero"):
        st.caption("AI-POWERED FOOD LABEL SCANNER")
        st.title("Know what's in your food.")
        st.write("Scan a label for ingredient flags, certification signals, and expiry details.")

    with st.container(border=True):
        upload_col, note_col = st.columns([1.5, 0.8], vertical_alignment="center")
        with upload_col:
            st.subheader("Start a scan")
            st.write("Take a clear photo of the ingredients and any certification mark.")
            gtin = st.text_input("Barcode (optional)", max_chars=14, key="gtin")
            market = st.selectbox(
                "Product market (optional)", options=[None, *COUNTRIES], index=0, key="market_code",
                format_func=lambda code: "Select a market" if code is None else f"{COUNTRIES[code]} ({code})",
            )
            photo_source = st.segmented_control(
                "Photo source", ["Camera", "Upload file"], default="Camera", key=f"photo_source_{S.up_key}",
            )
            if photo_source == "Camera":
                photo = st.camera_input("Take a label photo", key=f"camera_{S.up_key}", resolution="720p")
            else:
                photo = st.file_uploader(
                    "Product label photo", type=["png", "jpg", "jpeg", "avif"], max_upload_size=1,
                    key=f"up{S.up_key}",
                )
            if photo:
                try:
                    safe_image = vision.validate_image(photo.getvalue())
                    start("file", {"image": safe_image, "gtin": gtin, "market": market})
                except LabelReadError as exc:
                    st.error(str(exc))
        with note_col:
            st.subheader("How it works")
            st.markdown("**01 · Read the label**  \nAI extracts visible ingredients and dates.")
            st.markdown("**02 · Check the evidence**  \nRules compare ingredients with the local reference list.")
            st.markdown("**03 · Review the result**  \nUncertain matches stay cautious and visible.")
            st.write("Ingredient flags come from the local reference list. A logo is detected from the photo, not checked against a live certifier registry.")
            st.caption("First-pass information only; not a religious ruling.")

    st.subheader("Explore a sample scan")
    for col, d in zip(st.columns(3), SAMPLES):
        with col.container(border=True):
            st.image(str(d["image"]), width="stretch", alt=f"Sample package for {d['name']}")
            st.write(d["name"])
            if st.button("Analyze sample", key=f"s_{d['id']}", width="stretch"):
                start("sample", d["id"])

# ------------------------------------------------------------------ loading
elif S.screen == "loading":
    kind, payload = S.pending
    st.subheader("Reading the label")
    with st.spinner(" "):
        t0 = time.time()
        try:
            ai_client.reset_usage()
            gtin = market = None
            product_record = None
            if kind == "sample":
                d = next(x for x in SAMPLES if x["id"] == payload)
                image = str(d["image"])
                if d["saved"]:
                    read = {"extraction": d["build"](), "source": "sample", "product_name": d["name"], "placeholder": d["placeholder"]}
                else:  # real photo with no saved reading yet: read it live
                    read = {**vision.read_label(d["image"].read_bytes()), "source": "sample", "product_name": d["name"], "placeholder": False}
            else:
                image, gtin = payload["image"], payload["gtin"].strip()
                market = (payload["market"] or "").strip().upper()
                read = {**vision.read_label(image), "product_name": None, "placeholder": False}
                if gtin and market:
                    try:
                        product_record = get_product_store().lookup_verified(gtin, market)
                    except ValueError:
                        product_record = None
            extraction = read["extraction"]
            if product_record:
                extraction = {**extraction, "ingredients": list(dict.fromkeys(
                    [*extraction.get("ingredients", []), *product_record["ingredients"]]))}
            res = classifier.analyze(extraction, get_kb())                         # RAG + rules (fails closed)
            res["reason"], res["reason_source"] = explain.write_reason(res)     # Groq LLM (grounded) or template
            res.update(source=read["source"], product=read["product_name"], image=image, placeholder=read["placeholder"],
                       extraction=read["extraction"], gtin=gtin, market=market, product_record=product_record,
                       providers_used=ai_client.used_providers())
            S.observation_saved = False
            S.result, S.screen = res, "result"
        except LabelReadError as exc:
            S.error, S.screen = str(exc), "error"
        time.sleep(max(0, 1.6 - (time.time() - t0)))
    st.rerun()

# ------------------------------------------------------------------ error (never shows a fake verdict)
elif S.screen == "error":
    st.error("We couldn't analyze this photo, so we are not giving a verdict.", icon=":material/error:")
    st.caption(S.error)
    st.write("")
    c1, c2 = st.columns(2)
    if c1.button("Try again"):
        S.screen = "loading"
        st.rerun()
    if c2.button("Back"):
        reset()

# ------------------------------------------------------------------ screen 2
else:
    r = S.result
    if r.get("placeholder"):
        st.badge("Demo sample · fictional product", color="orange")
    elif r["source"] == "sample":
        st.badge("Sample product · saved label reading", color="blue")
    title, summary = ui.verdict_copy(r["verdict"])
    message = f"{summary}\n\n{r['reason'][0]} {r['reason'][1]}"
    if r["verdict"] == "safe":
        st.success(message, title=title)
    elif r["verdict"] == "avoid":
        st.error(message, title=title)
    elif r["verdict"] == "doubtful":
        st.warning(message, title=title)
    else:
        st.info(message, title=title)

    st.subheader("Evidence summary")
    for col, (label, key) in zip(st.columns(3), [("Ingredients", "ingredients"), ("Certification", "certification"), ("Expiry", "expiry")]):
        _, value, detail = r["cards"][key]
        with col.container(border=True, height="stretch"):
            st.caption(label)
            st.markdown(f"**{value}**")
            st.write(detail)

    if r["facts"]["ai_error"]:
        st.warning(f"AI ingredient check was unavailable, so this result is cautious. ({r['facts']['ai_error'][:160]})")
    if r.get("providers_used"):
        st.caption("AI provider used: " + ", ".join(provider.title() for provider in r["providers_used"]))
    with st.expander("Ingredient evidence"):
        if not r["findings"]:
            st.write("No ingredient matched a reference entry.")
        for f in r["findings"]:
            how = {"exact": "exact match", "ai": "AI-confirmed match"}.get(f["match"], f"similar match ({f['similarity']})")
            st.markdown(f"**{f['ingredient']}** → *{f['kb_name']}* ({how}; {f['status']})")
            st.write(f["note"])
        if r["facts"]["unchecked"]:
            st.warning("Not checked: " + ", ".join(r["facts"]["unchecked"]))
        st.caption("Starter reference data; not reviewed by a qualified scholar or certifier.")

    if r.get("product_record"):
        record = r["product_record"]
        with st.expander("Reviewed manufacturer data"):
            st.write(f"Additional ingredients from a reviewed manufacturer source for {record['gtin']} ({record['market']}).")
            st.link_button("Open source", record["source_url"], icon=":material/open_in_new:")
            st.caption(f"Reviewed {record['reviewed_at'][:10]} by {record['reviewer']}; review expires {record['valid_until']}.")

    if r.get("gtin") and r.get("market"):
        with st.expander("Contribute label evidence"):
            store = get_product_store()
            if not store.durable:
                st.caption("Submissions are unavailable until a durable PostgreSQL database is configured.")
            else:
                st.caption("With your consent, ingredient text and barcode are saved for human review. The photo is not stored, and submissions do not affect results until reviewed.")
                consent = st.checkbox("I agree to save this label reading for review", key="evidence_consent")
                if st.button("Submit for review", disabled=not consent or S.observation_saved):
                    try:
                        store.record_observation(
                            gtin=r["gtin"], market=r["market"], ingredients=r["extraction"]["ingredients"],
                            provider=r["source"], product_name=r["product"],
                        )
                        S.observation_saved = True
                        st.success("Label evidence submitted for review.")
                    except ValueError as exc:
                        st.error(str(exc))

    st.image(r["image"], width=220, caption=r["product"] or "Submitted package photo", alt="Submitted package label used for this analysis")
    st.caption("AI-assisted first check, not a religious ruling. Certification logos are not checked against a live registry.")
    if st.button("Scan another product", type="primary", icon=":material/refresh:"):
        reset()
