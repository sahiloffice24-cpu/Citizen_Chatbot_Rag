"""Calls the Citizen App APIs.

Built for many users at once:
- One shared HTTP client per server process, so connections (and TLS handshakes)
  to the API servers are reused instead of opened for every chat message.
- Answers that rarely change are cached for a while (CACHE_SECONDS), so a
  million citizens asking "where are the toilets" do not become a million calls
  to the API. Citizen-specific answers (complaint status) are never cached.
- When a cached answer expires, only one request refreshes it; the others wait
  for that result instead of all calling the API at the same moment.
"""
import asyncio
import copy
import os
import time
from typing import Any

import httpx
from dotenv import load_dotenv

from .api_registry import BASE_URLS, APIS

load_dotenv()

# How long each API's answer may be reused, in seconds. 0 = never cached.
CACHE_SECONDS = {
    "grievance_types": 3600,
    "district_list": 86400,
    "zone_list": 86400,
    "ulb_list": 86400,
    "city_info": 86400,
    "how_to_reach": 86400,
    "toilets": 3600,
    "blood_donors": 600,
    "garbage_vehicles": 10,   # live vehicle coordinates: only seconds old
    "grievance_status": 0,    # one citizen's own data: never shared
}

# APIs on the Grievance API host; the rest are on the Reward API host.
GRIEVANCE_HOST = {"grievance_types", "grievance_status", "district_list", "ulb_list", "zone_list", "grievance_submit"}

_cache: dict[tuple, tuple[float, Any]] = {}
_locks: dict[tuple, asyncio.Lock] = {}
_client: tuple[asyncio.AbstractEventLoop, httpx.AsyncClient] | None = None


def cache_enabled() -> bool:
    return os.getenv("CITIZEN_API_CACHE", "true").strip().lower() not in {"0", "false", "no"}


def clear_cache() -> None:
    _cache.clear()
    _locks.clear()


def _host(api_name: str) -> str:
    return "grievance" if api_name in GRIEVANCE_HOST else "reward"


# The two hosts read the key from differently named headers (checked live 2026-12-04):
# the Reward API reads "XApiKey"; the Grievance API reads "X-Api-Key" and rejects the
# Reward key as invalid, so it has its own key setting.
_KEY_HEADER_DEFAULT = {"reward": "XApiKey", "grievance": "X-Api-Key"}


def _headers(api_name: str) -> dict[str, str] | None:
    """The API's own headers plus the API key header for its host."""
    host = _host(api_name)
    headers = dict(APIS[api_name]["headers"] or {})
    key = os.getenv(f"{host.upper()}_API_KEY", "").strip() or os.getenv("CITIZEN_API_KEY", "").strip()
    if key:
        name = os.getenv(f"{host.upper()}_API_KEY_HEADER", "").strip() or _KEY_HEADER_DEFAULT[host]
        headers[name] = key
    return headers or None


def _http_client() -> httpx.AsyncClient:
    """The shared client for this event loop (one per server process)."""
    global _client
    loop = asyncio.get_running_loop()
    if _client is None or _client[0] is not loop or _client[1].is_closed:
        timeout = float(os.getenv("CITIZEN_API_TIMEOUT_SECONDS", "15"))
        client = httpx.AsyncClient(
            timeout=timeout,
            limits=httpx.Limits(max_connections=100, max_keepalive_connections=20),
        )
        _client = (loop, client)
    return _client[1]


async def close_client() -> None:
    global _client
    if _client is not None:
        await _client[1].aclose()
        _client = None


async def _fetch(api_name: str, request_params: dict[str, Any]) -> dict[str, Any]:
    api = APIS[api_name]
    # Some parameters go in a header, not the query string ("header_params" in the registry).
    in_header = set(api.get("header_params") or ())
    query = {k: v for k, v in request_params.items() if k not in in_header}
    headers = _headers(api_name) or {}
    headers.update({k: str(v) for k, v in request_params.items() if k in in_header})
    response = await _http_client().request(
        api["method"],
        f"{BASE_URLS[_host(api_name)]}{api['path']}",
        params=query or None,
        headers=headers or None,
    )
    response.raise_for_status()
    return response.json()


async def call_api(api_name: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    request_params = dict(APIS[api_name]["params"] or {})
    if params:
        request_params.update(params)

    ttl = CACHE_SECONDS.get(api_name, 0) if cache_enabled() else 0
    if ttl <= 0:
        return await _fetch(api_name, request_params)
    key = (api_name, tuple(sorted(request_params.items())))
    hit = _cache.get(key)
    if hit and hit[0] > time.monotonic():
        return copy.deepcopy(hit[1])
    lock = _locks.setdefault(key, asyncio.Lock())
    async with lock:
        hit = _cache.get(key)  # another request may have refreshed it while we waited
        if hit and hit[0] > time.monotonic():
            return copy.deepcopy(hit[1])
        data = await _fetch(api_name, request_params)  # errors are raised, never cached
        _cache[key] = (time.monotonic() + ttl, data)
        return copy.deepcopy(data)


async def submit_api(
    api_name: str,
    *,
    form: dict[str, Any] | None = None,
    files: dict[str, tuple[str, bytes, str]] | None = None,
    json_body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """POST to a submit API (register a complaint, register a blood donor).

    Never cached and never retried: a retry could file the same complaint twice.
    """
    api = APIS[api_name]
    response = await _http_client().request(
        api["method"],
        f"{BASE_URLS[_host(api_name)]}{api['path']}",
        data={k: "" if v is None else str(v) for k, v in (form or {}).items()} or None,
        files=files or None,
        json=json_body,
        headers=_headers(api_name),
    )
    response.raise_for_status()
    return response.json()
