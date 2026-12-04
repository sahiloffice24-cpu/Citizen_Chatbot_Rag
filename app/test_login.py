"""Test login: act as a real citizen, for testing only, until the app's login exists.

Two ways, both off unless configured in .env:

1. TEST_CITIZEN_ID: every request from this computer (127.0.0.1) acts as that citizen.
2. TEST_LOGIN_PIN: the page shows a "Test login" box on any device. Entering a citizen
   ID and this PIN logs that browser in as the citizen (POST /test-login). The server
   returns a signed token that the page sends with each message (X-Test-Login header);
   the server only trusts tokens it signed, so the citizen can never be changed from the
   chat text. Wrong PINs are rate-limited per device.

The profile is loaded live with GetCitizenById and used for "my info", complaint status
and registration. Never set either in production: the app's real login replaces this.
"""
import hashlib
import hmac
import os
import secrets
import time
from contextvars import ContextVar
from typing import Any

import httpx

from .api_client import call_api

LOCAL_HOSTS = {"127.0.0.1", "::1", "localhost"}
TOKEN_SECONDS = 8 * 3600
MAX_FAILED_PINS = 5          # per device, per FAILED_PIN_WINDOW
FAILED_PIN_WINDOW = 600      # seconds

_PROCESS_SECRET = secrets.token_bytes(32)  # tokens end with a restart unless CHAT_STATE_SECRET is set
_failed: dict[str, list[float]] = {}

# Set per request by app.main.
_local_request: ContextVar[bool] = ContextVar("local_request", default=False)
_token_citizen: ContextVar[str | None] = ContextVar("token_citizen", default=None)


def _pin() -> str:
    return os.getenv("TEST_LOGIN_PIN", "").strip()


def ui_enabled() -> bool:
    return bool(_pin())


def _key() -> bytes:
    # The PIN is part of the key: changing or clearing it logs everyone out.
    secret = os.getenv("CHAT_STATE_SECRET", "").encode() or _PROCESS_SECRET
    return hashlib.sha256(secret + b"|test-login|" + _pin().encode()).digest()


def make_token(citizen_id: str) -> str:
    payload = f"{citizen_id}.{int(time.time()) + TOKEN_SECONDS}"
    signature = hmac.new(_key(), payload.encode(), hashlib.sha256).hexdigest()[:32]
    return f"{payload}.{signature}"


def read_token(token: str | None) -> str | None:
    """The citizen ID in a valid, unexpired token signed by this server, else None."""
    if not token or not ui_enabled() or len(token) > 200 or token.count(".") != 2:
        return None
    citizen_id, expires, signature = token.split(".")
    expected = hmac.new(_key(), f"{citizen_id}.{expires}".encode(), hashlib.sha256).hexdigest()[:32]
    if not hmac.compare_digest(signature, expected) or not expires.isdigit() or int(expires) < time.time():
        return None
    return citizen_id


def mark_request(client_host: str | None, token: str | None = None) -> None:
    _local_request.set((client_host or "") in LOCAL_HOSTS)
    _token_citizen.set(read_token(token))


def citizen_id() -> str:
    """The citizen this request acts as: the logged-in test citizen, else TEST_CITIZEN_ID on this computer."""
    from_token = _token_citizen.get()
    if from_token:
        return from_token
    return os.getenv("TEST_CITIZEN_ID", "").strip() if _local_request.get() else ""


def active() -> bool:
    return bool(citizen_id())


async def _load(cid: str) -> dict[str, Any] | None:
    try:
        payload = await call_api("citizen_details", {"Id": cid})
    except (httpx.HTTPError, ValueError):
        return None
    citizen = payload.get("citizen") if isinstance(payload, dict) else None
    if not isinstance(citizen, dict) or not citizen.get("name"):
        return None
    return citizen


async def profile() -> dict[str, Any] | None:
    """The test citizen's profile in the shape the registration forms use, or None."""
    cid = citizen_id()
    if not cid:
        return None
    citizen = await _load(cid)
    if citizen is None:
        return None
    out = {k: ("" if v is None else v) for k, v in citizen.items()}
    # Not in GetCitizenById: the submit APIs need them; given in .env for testing.
    out["walletId"] = os.getenv("TEST_WALLET_ID", "").strip()
    out["districtId"] = os.getenv("TEST_DISTRICT_ID", "1").strip()
    out["test_login"] = True
    return out


def _too_many_failures(device: str) -> bool:
    now = time.time()
    recent = [t for t in _failed.get(device, []) if t > now - FAILED_PIN_WINDOW]
    _failed[device] = recent
    return len(recent) >= MAX_FAILED_PINS


async def login(citizen_id_text: str, pin: str, device: str) -> tuple[int, dict]:
    """(HTTP status, body) for POST /test-login."""
    if not ui_enabled():
        return 404, {"detail": "Test login is switched off on this server (TEST_LOGIN_PIN is not set)."}
    if _too_many_failures(device):
        return 429, {"detail": "Too many wrong PINs. Please wait 10 minutes."}
    if not hmac.compare_digest(pin.strip().encode(), _pin().encode()):
        _failed.setdefault(device, []).append(time.time())
        return 401, {"detail": "Wrong PIN."}
    cid = citizen_id_text.strip()
    if not cid.isdigit() or len(cid) > 12:
        return 400, {"detail": "The citizen ID must be a number."}
    citizen = await _load(cid)
    if citizen is None:
        return 404, {"detail": f"No citizen with ID {cid} was found."}
    return 200, {"token": make_token(cid), "citizen_id": cid, "name": citizen.get("name", "")}
