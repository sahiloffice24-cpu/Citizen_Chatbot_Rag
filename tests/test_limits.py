"""Limits per person (app/limits.py): over one, the citizen gets a "please wait" reply."""
import pytest
from fastapi.testclient import TestClient

from app import ai_check, limits
from app.main import app

A, B = {"X-Device-Id": "a" * 32}, {"X-Device-Id": "b" * 32}
PHOTO = {"photo": ("p.jpg", b"\xff\xd8\xff" + b"0" * 50, "image/jpeg")}


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    limits._times.clear()
    limits._days.clear()
    for name, value in (("PER_MINUTE", 3), ("PER_DAY", 0), ("PHOTOS_PER_HOUR", 2), ("IP_PER_MINUTE", 100)):
        monkeypatch.setenv("RATE_LIMIT_" + name, str(value))
    clock = {"now": 1_800_000_000.0}
    monkeypatch.setattr(limits.time, "time", lambda: clock["now"])
    yield clock
    limits._times.clear()
    limits._days.clear()


client = TestClient(app)


def send(headers=A, message="hello", **body):
    return client.post("/chat", json={"message": message, **body}, headers=headers)


def test_too_fast_gets_a_friendly_reply_and_waiting_helps(fresh):
    assert [send().status_code for _ in range(4)] == [200, 200, 200, 429]
    over = send()
    assert over.json()["answer_guide"] == "rate_limited" and "wait 60 seconds" in over.json()["answer"]
    assert over.json()["detail"] == over.json()["answer"] and over.headers["Retry-After"] == "60"
    fresh["now"] += 61
    assert send().status_code == 200


def test_another_phone_on_the_same_network_is_not_blocked():
    for _ in range(4):
        send(A)
    assert send(A).status_code == 429 and send(B).status_code == 200


def test_changing_the_id_does_not_get_round_the_network_limit(monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_IP_PER_MINUTE", "5")
    codes = [send({"X-Device-Id": f"{n:032d}"}).status_code for n in range(7)]
    assert codes == [200] * 5 + [429] * 2


def test_without_a_valid_id_the_address_is_counted():
    assert [send({"X-Device-Id": f"x{n}"}).status_code for n in range(4)][-1] == 429


def test_day_limit_ends_at_midnight(fresh, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_PER_DAY", "2")
    send(), send()
    over = send()
    assert over.status_code == 429 and "tomorrow" in over.json()["answer"]
    fresh["now"] += over.json()["retry_after"]
    assert send().status_code == 200


@pytest.mark.parametrize("lang, word", [("bn", "সেকেন্ড"), ("hi", "सेकंड")])
def test_reply_is_in_the_citizens_language(lang, word):
    for _ in range(3):
        send()
    body = send(lang=lang).json()
    assert word in body["answer"] and body["lang"] == lang


def test_photos_have_their_own_limit(monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "50")
    codes = [client.post("/chat/photo", data={"message": "x", "state": "s"}, files=PHOTO, headers=A).status_code for _ in range(3)]
    assert codes[2] == 429 and 429 not in codes[:2]
    assert send().status_code == 200


def test_someone_in_danger_is_always_answered():
    for _ in range(4):
        send()
    reply = send(message="i want to kill myself")
    assert reply.status_code == 200 and "14416" in reply.json()["answer"]


def test_zero_switches_a_limit_off(monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "0")
    assert {send().status_code for _ in range(10)} == {200}


def test_questions_are_not_limited_by_default(monkeypatch):
    for name in ("PER_MINUTE", "PER_DAY", "IP_PER_MINUTE", "PHOTOS_PER_HOUR"):
        monkeypatch.delenv("RATE_LIMIT_" + name)
    assert all(limits.check("a" * 32, "1.2.3.4") is None for _ in range(5000))
    assert [limits.check("a" * 32, "1.2.3.4", photo=True) is None for _ in range(11)] == [True] * 10 + [False]


def test_huge_requests_are_refused():
    assert client.post("/chat", content=b"x" * 70_000).status_code == 413
    assert client.post("/chat/photo", content=b"x" * 5_700_000).status_code == 413


def test_memory_is_bounded(monkeypatch):
    monkeypatch.setattr(limits, "MAX_KEYS", 10)
    monkeypatch.setenv("RATE_LIMIT_PER_DAY", "5")
    for n in range(50):
        limits.check(f"{n:032d}", f"10.0.0.{n}")
    assert len(limits._times) <= 10 and len(limits._days) <= 10


def test_one_ipv6_connection_counts_as_one():
    assert limits._network("2001:db8:1:2::5") == limits._network("2001:db8:1:2:ffff::9") != limits._network("2001:db8:1:3::5")


def test_one_person_cannot_use_up_the_ai(monkeypatch):
    monkeypatch.setenv("LLM_DAILY_LIMIT_PER_PERSON", "2")
    limits.check("a" * 32, "1.2.3.4")
    assert [ai_check._within_limit() for _ in range(3)] == [True, True, False]
    limits.check("b" * 32, "1.2.3.4")
    assert ai_check._within_limit()
