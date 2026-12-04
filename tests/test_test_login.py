"""TEST_CITIZEN_ID: act as one real citizen for testing, from this computer only.

HTTP is mocked: no real profile is loaded and nothing is submitted.
"""
import asyncio

import pytest

from app import chat, flows, test_login

PROFILE = {"code": 200, "status": "Success", "message": "Citizen Details Found",
           "citizen": {"name": "Test Person", "mobile": "9000000009", "email": "t@example.com",
                       "houseId": "HID-9", "address": "1 Test Road", "wardName": None, "ulbName": "Test ULB"}}


@pytest.fixture(autouse=True)
def live_with_test_citizen(monkeypatch):
    monkeypatch.setenv("USE_DUMMY_DATA", "false")
    monkeypatch.setenv("TEST_CITIZEN_ID", "42")
    monkeypatch.setenv("TEST_WALLET_ID", "W-42")
    flows._submitted.clear()
    calls = []

    async def fake_call_api(name, params=None):
        calls.append((name, params))
        if name == "citizen_details":
            return PROFILE
        from app.mock_data import mock_response
        return mock_response(name)

    monkeypatch.setattr(test_login, "call_api", fake_call_api)
    monkeypatch.setattr(chat, "call_api", fake_call_api)
    return calls


def say(message, host, state=None):
    test_login.mark_request(host)
    return asyncio.run(chat.process_chat(message, state=state))


def test_my_info_from_this_computer_shows_the_test_citizen(live_with_test_citizen):
    result = say("my info", "127.0.0.1")
    assert "Name: Test Person" in result["answer"] and "House ID: HID-9" in result["answer"]
    assert "Ward" not in result["answer"]  # empty fields are left out
    assert "citizen ID 42" in result["note"]
    assert ("citizen_details", {"Id": "42"}) in live_with_test_citizen


def test_other_devices_never_see_the_test_citizen(live_with_test_citizen):
    result = say("my info", "192.168.1.20")
    assert "Test Person" not in result["answer"]
    assert "logged-in citizen" in result["answer"]
    assert not live_with_test_citizen  # no profile API call at all


def test_no_test_citizen_id_means_no_login(monkeypatch, live_with_test_citizen):
    monkeypatch.setenv("TEST_CITIZEN_ID", "")
    assert "logged-in citizen" in say("my info", "127.0.0.1")["answer"]


def test_complaint_status_uses_the_profile_mobile(live_with_test_citizen):
    say("What is my complaint status?", "127.0.0.1")
    assert ("grievance_status", {"mobileNo": "9000000009"}) in live_with_test_citizen


def test_blood_donor_flow_starts_with_test_login():
    result = say("I want to register as a blood donor", "127.0.0.1")
    assert result["answer_guide"].startswith("flow:blood_donor:")


# The live status API's own format (checked 2026-12-04): "data", complaintNo, complaintType...
LIVE_STATUS = {"code": 200, "status": "Success", "data": [
    {"complaintNo": "SWM3", "complaintDate": "19-11-2026 11:31 AM", "complaintType": "Waste not collected",
     "complaintTypeMar": "বর্জ্য সংগ্রহ করা হয়নি", "status": "Pending", "remarks": "Assigned"},
    {"complaintNo": "SWM2", "complaintDate": "12-11-2026 03:10 PM", "complaintType": "Drain is choked",
     "complaintTypeMar": "নর্দমা", "status": "Rejected", "remarks": "Duplicate"},
    {"complaintNo": "SWM1", "complaintDate": "20-08-2026 11:01 AM", "complaintType": "Dead animal",
     "complaintTypeMar": "মৃত পশু", "status": "Resolved", "remarks": "Done"},
]}


@pytest.fixture
def live_status(monkeypatch):
    async def fake(name, params=None):
        return PROFILE if name == "citizen_details" else LIVE_STATUS
    monkeypatch.setattr(test_login, "call_api", fake)
    monkeypatch.setattr(chat, "call_api", fake)


def test_live_status_format_is_shown(live_status):
    answer = say("What is my complaint status?", "127.0.0.1")["answer"]
    assert "SWM3" in answer and "Waste not collected" in answer and "Pending" in answer
    assert "19-11-2026" in answer and "Assigned" in answer


def test_rejected_complaint_is_not_pending(live_status):
    answer = say("Is my complaint still pending?", "127.0.0.1")["answer"]
    assert "SWM3" in answer and "SWM2" not in answer and "SWM1" not in answer


def test_rejected_complaint_is_not_called_resolved(live_status):
    answer = say("Has my complaint been resolved?", "127.0.0.1")["answer"]
    assert "closed as Rejected" in answer and "Yes, resolved" in answer


def test_live_status_in_bengali_uses_the_api_bengali_name(live_status):
    test_login.mark_request("127.0.0.1")
    answer = asyncio.run(chat.process_chat("What is my complaint status?", lang="bn"))["answer"]
    assert "বর্জ্য সংগ্রহ করা হয়নি" in answer


# ---------- the "Test login" box (TEST_LOGIN_PIN), through the real endpoints ----------
# TestClient's address is "testclient", so these requests count as another device.

from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("TEST_LOGIN_PIN", "246810")
    monkeypatch.setenv("TEST_CITIZEN_ID", "")
    test_login._failed.clear()
    with TestClient(app) as c:
        yield c


def test_login_box_is_offered_only_with_a_pin(client, monkeypatch):
    assert client.get("/test-login").json()["enabled"] is True
    monkeypatch.setenv("TEST_LOGIN_PIN", "")
    assert client.get("/test-login").json()["enabled"] is False
    assert client.post("/test-login", json={"citizen_id": "42", "pin": "x"}).status_code == 404


def test_login_then_my_info_on_another_device(client):
    response = client.post("/test-login", json={"citizen_id": "42", "pin": "246810"})
    assert response.status_code == 200 and response.json()["name"] == "Test Person"
    token = response.json()["token"]
    answer = client.post("/chat", json={"message": "my info"}, headers={"X-Test-Login": token}).json()["answer"]
    assert "Name: Test Person" in answer
    # Without the token the same device is not logged in.
    assert "logged-in citizen" in client.post("/chat", json={"message": "my info"}).json()["answer"]


def test_wrong_pin_is_refused_and_rate_limited(client):
    for _ in range(test_login.MAX_FAILED_PINS):
        assert client.post("/test-login", json={"citizen_id": "42", "pin": "000000"}).status_code == 401
    # Locked out now, even with the right PIN.
    assert client.post("/test-login", json={"citizen_id": "42", "pin": "246810"}).status_code == 429


def test_unknown_citizen_is_refused(client, monkeypatch):
    async def no_citizen(name, params=None):
        return {"code": 400, "message": "Please provide a valid citizen Id", "citizen": None}
    monkeypatch.setattr(test_login, "call_api", no_citizen)
    assert client.post("/test-login", json={"citizen_id": "999", "pin": "246810"}).status_code == 404


def test_edited_token_is_ignored(client):
    token = client.post("/test-login", json={"citizen_id": "42", "pin": "246810"}).json()["token"]
    forged = token.replace("42.", "43.", 1)  # try to switch to another citizen
    assert client.get("/test-login", headers={"X-Test-Login": forged}).json()["citizen_id"] is None


def test_changing_the_pin_logs_everyone_out(client, monkeypatch):
    token = client.post("/test-login", json={"citizen_id": "42", "pin": "246810"}).json()["token"]
    monkeypatch.setenv("TEST_LOGIN_PIN", "135790")
    assert client.get("/test-login", headers={"X-Test-Login": token}).json()["citizen_id"] is None
