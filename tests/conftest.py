"""Keep the tests independent of the developer's .env.

The app loads .env with load_dotenv(), which never overrides a variable already set.
Setting these here, before any app module is imported, means a .env made for running
the server (live submit on, a test login) cannot change what the tests see or do.
Tests that need another value still use monkeypatch.setenv.
"""
import os

os.environ["ALLOW_LIVE_SUBMIT"] = "false"   # never file a real complaint from a test
os.environ["TEST_CITIZEN_ID"] = ""          # no test login unless a test sets one
os.environ["TEST_LOGIN_PIN"] = ""
os.environ["IEC_LOG_PATH"] = ""             # do not write the unknown-item log during tests
os.environ["LEARN_LOG_PATH"] = ""           # do not write the learning log during tests
os.environ["EMBED_ENABLED"] = "false"       # keyword matching only; tests/test_embed.py turns it on
os.environ["LLM_ENABLED"] = "false"         # never call a real LLM; tests/test_llm.py uses a fake one
os.environ["LLM_LOG_PATH"] = ""             # do not write the LLM log during tests
os.environ["RATE_LIMIT_PER_MINUTE"] = "0"     # no limits; tests/test_limits.py turns them on
os.environ["RATE_LIMIT_PER_DAY"] = "0"
os.environ["RATE_LIMIT_PHOTOS_PER_HOUR"] = "0"
os.environ["RATE_LIMIT_IP_PER_MINUTE"] = "0"
os.environ["HIDE_TEST_DATA"] = "false"        # the fixtures look like test data; tests/test_followups.py turns it on


import pytest  # noqa: E402

from tests import fake_api  # noqa: E402


@pytest.fixture(autouse=True)
def no_live_api(monkeypatch):
    """Every test answers from tests/fixtures/api/, never from the live API."""
    from app import chat
    monkeypatch.setattr(chat, "call_api", fake_api.call_api)


@pytest.fixture
def logged_in(monkeypatch):
    """A made-up logged-in citizen (tests/fake_api.TEST_PROFILE), for the registration flows."""
    from app import chat
    monkeypatch.setattr(chat, "citizen_profile", lambda: dict(fake_api.TEST_PROFILE))
    return fake_api.TEST_PROFILE


@pytest.fixture
def fake_submit(monkeypatch):
    """Submitting switched on, but to tests/fake_api.submit_api: what would be sent is in the
    returned list, and nothing reaches the municipality."""
    from app import chat
    fake_api.SENT.clear()
    monkeypatch.setenv("ALLOW_LIVE_SUBMIT", "true")
    monkeypatch.setattr(chat, "submit_api", fake_api.submit_api)
    return fake_api.SENT
