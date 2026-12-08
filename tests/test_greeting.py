"""Greeting the logged-in citizen by name (app/chat.py greet, GET /me)."""
import asyncio

from fastapi.testclient import TestClient

from app import chat
from app.main import app


def say(message, lang=None):
    return asyncio.run(chat.process_chat(message, lang=lang))


def test_greet_puts_the_name_before_the_exclamation():
    assert chat.greet("Hello! 👋 I can help.", "Sahil") == "Hello Sahil! 👋 I can help."
    assert chat.greet("নমস্কার! 👋 আমি", "Sahil") == "নমস্কার Sahil! 👋 আমি"
    assert chat.greet("Hello! 👋", None) == "Hello! 👋"


def test_hello_greets_the_logged_in_citizen_by_first_name(logged_in):
    reply = say("hi")
    assert reply["answer_guide"] == "greeting" and reply["answer"].startswith("Hello Demo!")


def test_hello_in_hindi_greets_by_name(logged_in):
    assert "Demo" in say("hi", lang="hi")["answer"].split("👋")[0]


def test_hello_without_login_has_no_name():
    assert say("hi")["answer"].startswith("Hello!")


def test_me_gives_the_first_name_only_when_logged_in(logged_in, monkeypatch):
    client = TestClient(app)
    assert client.get("/me").json() == {"first_name": "Demo"}
    monkeypatch.setattr(chat, "citizen_profile", lambda: None)
    assert client.get("/me").json() == {"first_name": None}
