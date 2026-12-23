"""Shared fixtures. Tests that write operational records run only against a database whose name ends in _test."""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def write_tests_allowed() -> bool:
    from app.config import get_settings
    s = get_settings()
    return s.is_configured_local_database and s.db_name.endswith("_test")


def pytest_collection_modifyitems(items):
    if any("command_db" in i.keywords for i in items) and not write_tests_allowed():
        skip = pytest.mark.skip(reason="writes records: run 'npm run test:platform', which uses a separate _test database")
        for i in items:
            if "command_db" in i.keywords:
                i.add_marker(skip)


def pytest_configure(config):
    config.addinivalue_line("markers", "command_db: writes to the isolated test database")
    os.environ.setdefault("CARECOMPASS_WEATHER_PROVIDER", "disabled")
    os.environ.setdefault("CARECOMPASS_ROUTING_PROVIDER", "estimate")  # tests never call an external routing service
    # Tests never call Gemini, even when .env holds a real key: an environment variable outranks .env.
    # Tests of the Gemini path inject a fake client. Set CARECOMPASS_TEST_LIVE_GEMINI=1 to keep the real settings.
    if os.environ.get("CARECOMPASS_TEST_LIVE_GEMINI") != "1":
        os.environ.update(GEMINI_API_KEY="", GOOGLE_GENAI_USE_VERTEXAI="false", GOOGLE_CLOUD_PROJECT="")
