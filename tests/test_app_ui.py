from pathlib import Path

from streamlit.testing.v1 import AppTest


APP_PATH = Path(__file__).resolve().parents[1] / "app.py"


def test_provider_and_all_country_market_controls_render():
    app = AppTest.from_file(str(APP_PATH)).run()
    assert not app.exception
    assert len(app.segmented_control) == 1
    assert len(app.selectbox) == 1
    assert "United States (US)" in app.selectbox[0].options

    app.segmented_control[0].set_value("Gemini").run()
    assert not app.exception
    assert app.session_state["provider_choice"] == "Gemini"
