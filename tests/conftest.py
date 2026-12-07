"""Keep the tests independent of the developer's .env.

The app loads .env with load_dotenv(), which never overrides a variable already set.
Setting these here, before any app module is imported, means a .env made for running
the server (live submit on, a test login) cannot change what the tests see or do.
Tests that need another value still use monkeypatch.setenv.
"""
import os

os.environ["ALLOW_LIVE_SUBMIT"] = "false"   # never file a real complaint from a test
os.environ["USE_DUMMY_DATA"] = "false"
os.environ["TEST_CITIZEN_ID"] = ""          # no test login unless a test sets one
os.environ["TEST_LOGIN_PIN"] = ""
os.environ["IEC_LOG_PATH"] = ""             # do not write the unknown-item log during tests
