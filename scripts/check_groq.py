"""Tests your Groq key and shows exactly which models work for text and for photos.
    python scripts/check_groq.py
"""
import base64
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from groq import Groq  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from halal_lens import config, groq_client  # noqa: E402

if not config.GROQ_API_KEY:
    sys.exit("GROQ_API_KEY is empty. Put it in .env first.")
print("Models your key can see:", ", ".join(groq_client.available_models()) or "NONE (key invalid or no network?)")

img = Image.new("RGB", (200, 80), "white")
ImageDraw.Draw(img).text((10, 30), "SUGAR", fill="black")
buf = io.BytesIO(); img.save(buf, "JPEG")
b64 = base64.b64encode(buf.getvalue()).decode()
client = Groq(api_key=config.GROQ_API_KEY, timeout=40)
for kind in ("text", "vision"):
    print(f"\n== {kind.upper()} candidates (tried in this order) ==")
    working = None
    for m in groq_client.candidates(kind)[:8]:
        content = "Reply with the word OK." if kind == "text" else [
            {"type": "text", "text": "What word is written? One word."},
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}]
        try:
            r = client.chat.completions.create(model=m, messages=[{"role": "user", "content": content}], max_tokens=50)
            print("  WORKS  ", m, "->", (r.choices[0].message.content or "").strip()[:40])
            working = working or m
        except Exception as e:
            print("  fails  ", m, "->", str(e)[:110].replace("\n", " "))
    if working:
        print(f"  => the app will use: {working}")
    else:
        print(f"  => none worked. Pick a model from https://console.groq.com/docs/models and set GROQ_{kind.upper()}_MODEL in .env")
