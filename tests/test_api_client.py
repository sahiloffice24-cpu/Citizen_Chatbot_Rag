"""API-layer tests for the additional read-only APIs.

HTTP is mocked, so these tests prove the request we build and how responses and
errors are handled. The live Reward API was checked with the key on 2026-12-04;
the live Grievance API still needs its own key.

Sample payloads are copied from the API document.
"""
import asyncio

import httpx
import pytest

from app import api_client

GRIEVANCE = "https://wbgrievanceapi.ictsbmwb.com"
REWARD = "https://wbrewardapi.ictsbmwb.com"

DISTRICT_SAMPLE = {
    "code": 200, "status": "Success", "message": "District List fetched successfully",
    "districtList": [{"disid": 1, "districtName": "Kolkata", "districtNameMar": "কলকাতা"}],
}
ULB_SAMPLE = {
    "code": 200, "status": "Success", "message": "ULB List Get Successfully",
    "ulbList": [{"appid": 1, "ulbName": "West Bengal Testing ULB", "ulbNameMar": "x"}],
}
# The document shows zone data only as a table (zoneId, zoneName), not the JSON
# wrapper, so this payload shape is an assumption for the test only.
ZONE_SAMPLE = [{"zoneId": 1, "zoneName": "North 24 Parganas"}]
CITIZEN_SAMPLE = {
    "code": 200, "status": "Success", "message": "Citizen Details Found",
    "citizen": {
        "name": "<citizen_name>", "mobile": "<mobile_number>", "email": "<email>",
        "dob": "DD-MM-YYYY", "gender": "M", "houseId": "<house_id>",
        "address": "<address>", "wardName": None, "zoneName": None,
        "areaName": "<area_name>", "ulbName": "West Bengal Testing ULB",
    },
}

# name, extra params from caller, expected URL, expected query, expected AppId header, sample
CASES = [
    ("district_list", None, f"{GRIEVANCE}/api/ULB/GetDistrictList", {}, None, DISTRICT_SAMPLE),
    ("ulb_list", {"disid": 1}, f"{GRIEVANCE}/api/ULB/GetULBList", {}, None, ULB_SAMPLE),  # disid: header
    ("zone_list", None, f"{GRIEVANCE}/api/ULB/GetZoneList", {}, "1", ZONE_SAMPLE),  # AppId: header
    ("citizen_details", {"Id": 5}, f"{REWARD}/api/Account/GetCitizenById", {}, "1", CITIZEN_SAMPLE),
]
IDS = [c[0] for c in CASES]


@pytest.fixture(autouse=True)
def fresh_cache():
    """Each test starts with an empty response cache."""
    api_client.clear_cache()
    yield
    api_client.clear_cache()


def mock_http(monkeypatch, handler):
    """Route every httpx.AsyncClient created in api_client through `handler`."""
    real_client = httpx.AsyncClient
    seen = []

    def wrapped(request):
        seen.append(request)
        return handler(request)

    monkeypatch.setattr(
        api_client.httpx, "AsyncClient",
        lambda **kw: real_client(transport=httpx.MockTransport(wrapped), **kw),
    )
    return seen


def call(name, params=None):
    return asyncio.run(api_client.call_api(name, params))


# 1-4: API can be called, correct URL/method, headers, params, response returned
@pytest.mark.parametrize("name,params,url,query,app_id,sample", CASES, ids=IDS)
def test_request_and_response(monkeypatch, name, params, url, query, app_id, sample):
    seen = mock_http(monkeypatch, lambda r: httpx.Response(200, json=sample))

    result = call(name, params)

    assert len(seen) == 1
    req = seen[0]
    assert req.method == "GET"
    assert str(req.url).split("?")[0] == url
    assert dict(req.url.params) == query
    assert req.headers.get("AppId") == app_id
    assert result == sample


# GetCitizenById reads the citizen Id from a header, not the query (checked live 2026-12-04).
def test_citizen_id_is_sent_as_a_header(monkeypatch):
    seen = mock_http(monkeypatch, lambda r: httpx.Response(200, json=CITIZEN_SAMPLE))
    call("citizen_details", {"Id": 5})
    assert seen[0].headers.get("Id") == "5"
    assert "Id" not in dict(seen[0].url.params)


# The API key goes in the header each host reads (checked live 2026-12-04).
def test_api_key_header_per_host(monkeypatch):
    monkeypatch.setenv("CITIZEN_API_KEY", "shared-key")
    monkeypatch.setenv("GRIEVANCE_API_KEY", "grievance-key")
    monkeypatch.delenv("REWARD_API_KEY", raising=False)
    seen = mock_http(monkeypatch, lambda r: httpx.Response(200, json={"code": 200}))

    call("toilets")
    call("district_list")

    reward, grievance = seen
    assert reward.headers.get("XApiKey") == "shared-key"
    assert reward.headers.get("AppId") == "1"
    assert grievance.headers.get("X-Api-Key") == "grievance-key"
    assert "XApiKey" not in grievance.headers


def test_no_key_header_without_a_key(monkeypatch):
    for name in ("CITIZEN_API_KEY", "REWARD_API_KEY", "GRIEVANCE_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    seen = mock_http(monkeypatch, lambda r: httpx.Response(200, json={"code": 200}))

    call("toilets")

    assert "XApiKey" not in seen[0].headers


# 5: empty response is returned without error (callers decide the "no data" answer)
@pytest.mark.parametrize(
    "name,params,empty",
    [
        ("district_list", None, {"code": 200, "status": "Success", "districtList": []}),
        ("ulb_list", {"disid": 1}, {"code": 200, "status": "Success", "ulbList": []}),
        ("zone_list", None, []),
        ("citizen_details", {"Id": 5}, {"code": 200, "status": "Success", "citizen": None}),
    ],
    ids=IDS,
)
def test_empty_response(monkeypatch, name, params, empty):
    mock_http(monkeypatch, lambda r: httpx.Response(200, json=empty))
    assert call(name, params) == empty


# 6: errors raise the exceptions that chat.py already catches
@pytest.mark.parametrize("name,params", [(c[0], c[1]) for c in CASES], ids=IDS)
def test_http_error(monkeypatch, name, params):
    body = {"code": 401, "status": "error", "message": "Api Key was not provided"}
    mock_http(monkeypatch, lambda r: httpx.Response(401, json=body))
    with pytest.raises(httpx.HTTPStatusError):
        call(name, params)


@pytest.mark.parametrize("name,params", [(c[0], c[1]) for c in CASES], ids=IDS)
def test_network_error(monkeypatch, name, params):
    def fail(request):
        raise httpx.ConnectError("connection refused", request=request)

    mock_http(monkeypatch, fail)
    with pytest.raises(httpx.RequestError):
        call(name, params)


@pytest.mark.parametrize("name,params", [(c[0], c[1]) for c in CASES], ids=IDS)
def test_non_json_response(monkeypatch, name, params):
    mock_http(monkeypatch, lambda r: httpx.Response(200, text="API Key is missing"))
    with pytest.raises(ValueError):
        call(name, params)


def counting_api(monkeypatch, status=200, body=None):
    calls = []

    def handler(request):
        calls.append(request.url.path)
        return httpx.Response(status, json=body if body is not None else DISTRICT_SAMPLE)

    mock_http(monkeypatch, handler)
    return calls


def test_rarely_changing_answer_is_cached(monkeypatch):
    calls = counting_api(monkeypatch)
    async def twice():
        first = await api_client.call_api("district_list")
        first["districtList"].clear()  # a caller changing its copy must not change the cache
        return await api_client.call_api("district_list")
    second = asyncio.run(twice())
    assert len(calls) == 1
    assert second["districtList"], "cached copy was changed by the first caller"


def test_citizen_specific_answer_is_never_cached(monkeypatch):
    calls = counting_api(monkeypatch)
    async def twice():
        await api_client.call_api("citizen_details", {"Id": 5})
        await api_client.call_api("citizen_details", {"Id": 5})
    asyncio.run(twice())
    assert len(calls) == 2
    assert api_client.CACHE_SECONDS["grievance_status"] == 0


def test_errors_are_not_cached(monkeypatch):
    calls = counting_api(monkeypatch, status=401, body={"message": "API Key is missing"})
    async def twice():
        for _ in range(2):
            with pytest.raises(httpx.HTTPStatusError):
                await api_client.call_api("district_list")
    asyncio.run(twice())
    assert len(calls) == 2


def test_many_requests_at_once_make_one_api_call(monkeypatch):
    calls = counting_api(monkeypatch)
    async def burst():
        return await asyncio.gather(*(api_client.call_api("district_list") for _ in range(50)))
    results = asyncio.run(burst())
    assert len(calls) == 1 and all(r["districtList"] for r in results)


def test_cache_can_be_turned_off(monkeypatch):
    monkeypatch.setenv("CITIZEN_API_CACHE", "false")
    calls = counting_api(monkeypatch)
    async def twice():
        await api_client.call_api("district_list")
        await api_client.call_api("district_list")
    asyncio.run(twice())
    assert len(calls) == 2
