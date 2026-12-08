"""Fixed API responses for TESTS ONLY, so no test calls the live API or files anything.

tests/fixtures/api/<api>.json is what that API returns (names and numbers are made up).
The chatbot itself has no dummy mode: it always uses the live API.
"""
import json
from pathlib import Path
from typing import Any

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "api"

# A made-up logged-in citizen, for tests of the registration flows. The first fields
# follow GetCitizenById in the API document (section 4.1 E).
TEST_PROFILE = {
    "name": "Demo Citizen", "mobile": "9000000001", "email": "demo.citizen@example.com",
    "dob": "15-06-1990", "gender": "M", "houseId": "HID-1001",
    "address": "12 Example Lane, Park Street, Kolkata", "wardName": "", "zoneName": "Kolkata",
    "areaName": "Park Street", "ulbName": "West Bengal Testing ULB",
    "districtId": 1, "pincode": "700016", "zoneId": "13", "wardId": "", "walletId": "DEMO-WALLET-1001",
}


def response(api_name: str) -> Any:
    path = FIXTURES / f"{api_name}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


async def call_api(api_name: str, params: dict | None = None) -> Any:
    """Stands in for app.api_client.call_api in tests."""
    data = response(api_name)
    if data is None:
        raise ValueError(f"no test fixture for {api_name}")
    return data


# What the submit APIs were sent during a test (filled by the fake_submit fixture).
SENT: list[dict] = []

SUBMIT_RESPONSES = {
    # Shaped like the API document's successful responses; the numbers are made up.
    "grievance_submit": {
        "code": 200, "status": "Success",
        "message": "Complaint submitted successfully. Your grievance will be resolved within 24 Hours.",
        "data": {"complaintId": 12345, "complaintNo": "SWM20261208120000123", "currentLevel": "ULB",
                 "dueDate": "2026-12-09T12:00:00"},
    },
    "blood_donor_registration": {"code": 200, "status": "Success", "message": "Blood Donor Registration Successfully Done"},
    "city_idea_submit": {"code": 200, "status": "Success", "message": "Submitted successfully"},
    "toilet_feedback_submit": {"code": 200, "status": "Success", "message": "Submitted successfully"},
}


async def submit_api(api_name: str, *, form: dict | None = None, files: dict | None = None,
                     json_body: dict | None = None) -> Any:
    """Stands in for app.api_client.submit_api in tests: records the request, files nothing."""
    SENT.append({"api": api_name, "form": form, "files": files, "json": json_body})
    return SUBMIT_RESPONSES[api_name]
