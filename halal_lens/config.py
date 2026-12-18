import os
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

def _setting(name, default=""):
    value = os.getenv(name, "").strip()
    if value:
        return value
    try:
        import streamlit as st
        return str(st.secrets.get(name, default)).strip()
    except Exception:
        return default


GROQ_API_KEY = _setting("GROQ_API_KEY")
GROQ_VISION_MODEL = os.getenv("GROQ_VISION_MODEL", "").strip()   # blank = auto-detect a model your key can use
GROQ_TEXT_MODEL = os.getenv("GROQ_TEXT_MODEL", "").strip()
AI_PROVIDER = os.getenv("AI_PROVIDER", "groq").strip().lower()
GEMINI_API_KEY = _setting("GEMINI_API_KEY")
GEMINI_VISION_MODEL = os.getenv("GEMINI_VISION_MODEL", "gemini-2.5-flash").strip()
GEMINI_TEXT_MODEL = os.getenv("GEMINI_TEXT_MODEL", "gemini-2.5-flash").strip()
KB_PATH = ROOT / "data" / "halal_knowledge.json"
CHROMA_DIR = Path(os.getenv("CHROMA_DIR", ROOT / ".chroma"))
PRODUCT_DATABASE_URL = _setting(
    "PRODUCT_DATABASE_URL",
    f"sqlite:///{(ROOT / 'data' / 'product_evidence.sqlite3').as_posix()}",
)

TRUSTED_CERTS = ["IFANCA", "JAKIM", "HMC", "SANHA"]
NEAR_EXPIRY_DAYS = 14
