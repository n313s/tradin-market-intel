from pathlib import Path

from streamlit.testing.v1 import AppTest


def test_dashboard_script_renders_without_external_secrets_or_engine():
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "dashboard.py"))
    app.run(timeout=30)
    assert not app.exception
