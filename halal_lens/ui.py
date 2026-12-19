VERDICTS = {
    "safe": ("Likely halal", "No flagged ingredients were found and a recognized mark was detected."),
    "unverified": ("Unverified", "The available label evidence is not enough to confirm the product."),
    "doubtful": ("Needs review", "A listed ingredient has a source or interpretation that needs checking."),
    "avoid": ("Avoid", "The label or expiry information contains a serious concern."),
}

THEMES = {
    "dark": {
        "background": "#0D100E",
        "surface": "#151A16",
        "raised": "#1D241E",
        "text": "#F4F7F2",
        "muted": "#B9C4B9",
        "border": "#354038",
        "accent": "#D7FF49",
        "accent_ink": "#152009",
        "link": "#D7FF49",
    },
    "light": {
        "background": "#F5F7F2",
        "surface": "#FFFFFF",
        "raised": "#EEF2EB",
        "text": "#19231C",
        "muted": "#526157",
        "border": "#D7DFD7",
        "accent": "#D5FF43",
        "accent_ink": "#18210B",
        "link": "#176B4D",
    },
}


def apply_theme(dark):
    palette = THEMES["dark" if dark else "light"]
    variables = " ".join(f"--hl-{key.replace('_', '-')}: {value};" for key, value in palette.items())
    css = """
    <style>
    :root { __THEME_VARIABLES__; color-scheme: __COLOR_SCHEME__; }
    .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"] {
        background: var(--hl-background);
        color: var(--hl-text);
    }
    [data-testid="stHeader"] { background: transparent; }
    .block-container { max-width: 1160px; padding-top: 1.4rem; padding-bottom: 4rem; }
    [data-testid="stMarkdownContainer"] :is(p, li, strong, em, h1, h2, h3, h4) {
        color: var(--hl-text);
    }
    [data-testid="stWidgetLabel"], [data-testid="stWidgetLabel"] *,
    label, [data-testid="stRadio"] label, [data-testid="stCheckbox"] label {
        color: var(--hl-text);
    }
    [data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p {
        color: var(--hl-muted);
    }
    [data-testid="stVerticalBlockBorderWrapper"] {
        background: var(--hl-surface);
        border-color: var(--hl-border);
        border-radius: 20px;
    }
    [data-testid="stTextInput"] input, [data-testid="stTextArea"] textarea,
    [data-baseweb="select"] > div {
        background: var(--hl-raised);
        color: var(--hl-text);
        border-color: var(--hl-border);
    }
    [data-testid="stFileUploaderDropzone"] {
        background: var(--hl-raised);
        border-color: var(--hl-border);
        color: var(--hl-text);
    }
    [data-testid="stFileUploaderDropzone"] * { color: var(--hl-text); }
    [data-baseweb="popover"], [data-baseweb="menu"], [role="listbox"] {
        background: var(--hl-surface);
        color: var(--hl-text);
    }
    [role="option"] { color: var(--hl-text); }
    [data-testid="stSegmentedControl"] {
        background: var(--hl-raised);
        border-radius: 999px;
    }
    [data-testid="stSegmentedControl"] button { color: var(--hl-text); }
    .stButton > button {
        color: var(--hl-text);
        background: var(--hl-raised);
        border: 1px solid var(--hl-border);
        border-radius: 999px;
        transition: transform 120ms ease, border-color 120ms ease;
    }
    .stButton > button:hover { border-color: var(--hl-accent); transform: translateY(-1px); }
    .stButton > button[kind="primary"] {
        color: var(--hl-accent-ink);
        background: var(--hl-accent);
        border-color: var(--hl-accent);
        font-weight: 700;
    }
    a { color: var(--hl-link); }
    :focus-visible { outline: 2px solid var(--hl-accent); outline-offset: 2px; }
    [data-testid="stAlert"] {
        background: var(--hl-raised);
        color: var(--hl-text);
        border: 1px solid var(--hl-border);
    }
    [data-testid="stAlert"] :is(p, span, div) { color: var(--hl-text); }
    .st-key-hero { text-align: center; padding: 1rem 0 1.4rem; }
    .st-key-hero [data-testid="stCaptionContainer"] { letter-spacing: .14em; text-transform: uppercase; }
    .st-key-hero h1 { font-size: clamp(2.5rem, 5vw, 4.3rem); letter-spacing: -.045em; }
    @media (max-width: 700px) {
        .block-container { padding: 1rem 1rem 3rem; }
        .st-key-hero h1 { font-size: 2.45rem; }
    }
    </style>
    """.replace("__THEME_VARIABLES__", variables)
    css = css.replace("__COLOR_SCHEME__", "dark" if dark else "light")
    import streamlit as st
    st.markdown(css, unsafe_allow_html=True)


def verdict_copy(verdict):
    return VERDICTS[verdict]
