from pathlib import Path

from streamlit.testing.v1 import AppTest

import app as app_module


APP_PATH = Path(__file__).resolve().parents[1] / "app.py"


def test_provider_and_all_country_market_controls_render():
    app = AppTest.from_file(str(APP_PATH), default_timeout=12).run()
    assert not app.exception
    assert [tab.label for tab in app.tabs] == ["📷 Check a product", "🔢 E-number lookup", "🕘 History", "ℹ️ About"]
    assert len(app.file_uploader) == 1
    assert len(app.segmented_control) == 2
    assert len(app.selectbox) >= 1
    provider = app.segmented_control(key="ai_provider_choice")
    assert provider.value == "Groq"
    assert provider.options == ["Groq", "Gemini"]


def test_reference_sources_are_shown_and_theme_context_loads():
    app = AppTest.from_file(str(APP_PATH), default_timeout=12)
    app.context = {"theme": "dark"}
    app.run()
    assert not app.exception
    rendered_markdown = "\n".join(str(element.value) for element in app.markdown)
    assert "--bg: #101713;" in rendered_markdown
    assert all(source["url"] in rendered_markdown for source in app_module.REFERENCE_SOURCES)
