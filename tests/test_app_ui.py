from pathlib import Path

from streamlit.testing.v1 import AppTest


APP_PATH = Path(__file__).resolve().parents[1] / "app.py"


def test_provider_and_all_country_market_controls_render():
    app = AppTest.from_file(str(APP_PATH)).run()
    assert not app.exception
    assert len(app.segmented_control) == 2
    assert len(app.toggle) == 1
    assert app.session_state["dark_mode"] is True
    assert len(app.selectbox) == 1
    assert "United States (US)" in app.selectbox[0].options
    assert len(app.camera_input) == 1
    assert not app.file_uploader

    app.toggle[0].set_value(False).run()
    assert not app.exception
    assert app.session_state["dark_mode"] is False

    app.segmented_control[0].set_value("Gemini").run()
    assert not app.exception
    assert app.session_state["provider_choice"] == "Gemini"

    app.segmented_control[1].set_value("Upload file").run()
    assert not app.exception
    assert len(app.file_uploader) == 1
