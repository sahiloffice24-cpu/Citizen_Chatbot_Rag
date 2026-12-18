"""LLM fallback (app/llm.py): the last step, grounded in our waste documents.

No real model is called: `fake_llm` replaces llm._call and records every prompt sent.
"""
import asyncio
import json

import pytest

from app import chat, llm

# Waste questions nothing else answers (keyword, FAQ and item matching all miss them).
WASTE_UNKNOWN = "is it ok to bury banana peel in garden pot"


def say(message, state=None, lang=None):
    return asyncio.run(chat.process_chat(message, state=state, lang=lang))


@pytest.fixture(autouse=True)
def fresh_cache():
    llm._cache.clear()
    yield
    llm._cache.clear()


@pytest.fixture
def llm_on(monkeypatch):
    monkeypatch.setenv("LLM_ENABLED", "true")
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setenv("LLM_WRITE_ANSWERS", "true")
    monkeypatch.setattr(chat.ai_check, "needed", lambda *_: False)  # its own tests: tests/test_ai_check.py


@pytest.fixture
def fake_llm(monkeypatch):
    """Set .reply to what the model "says" (a dict is sent as JSON, an exception is raised)."""
    class Fake:
        reply: object = {"answer": NO_ANSWER_TEXT}
        prompts: list = []

    async def call(system, user):
        Fake.prompts.append((system, user))
        if isinstance(Fake.reply, BaseException):
            raise Fake.reply
        return json.dumps(Fake.reply) if isinstance(Fake.reply, dict) else Fake.reply

    Fake.prompts = []
    monkeypatch.setattr(llm, "_call", call)
    return Fake


NO_ANSWER_TEXT = llm.NO_ANSWER


def doc_number(prompt_user, key):
    """D-number of a document in the prompt, found by its first line."""
    blocks = prompt_user.split("[D")[1:]
    for block in blocks:
        number, text = block.split("]", 1)
        if key in text:
            return f"D{number}"
    raise AssertionError(f"{key!r} not in prompt")


# ---------- off: exactly as before ----------

def test_off_by_default_and_never_called(fake_llm):
    reply = say(WASTE_UNKNOWN)
    assert reply["answer_guide"] in llm.FALLBACK_FOR
    assert fake_llm.prompts == []


@pytest.mark.parametrize("missing", ["LLM_API_KEY", "LLM_MODEL", "LLM_PROVIDER"])
def test_blank_setting_keeps_it_off(llm_on, fake_llm, monkeypatch, missing):
    monkeypatch.setenv(missing, "")
    before = say(WASTE_UNKNOWN)
    assert before["answer_guide"] in llm.FALLBACK_FOR
    assert fake_llm.prompts == []


def test_same_reply_as_before_when_model_has_no_answer(llm_on, fake_llm, monkeypatch):
    fake_llm.reply = {"answer": "NO_ANSWER"}
    on = say(WASTE_UNKNOWN)
    assert len(fake_llm.prompts) == 1
    monkeypatch.setenv("LLM_ENABLED", "false")
    off = say(WASTE_UNKNOWN)
    assert on["answer"] == off["answer"]
    assert on["answer_guide"] == off["answer_guide"]
    assert on.get("suggestions") == off.get("suggestions")


# ---------- on: a grounded answer ----------

def test_grounded_answer_is_shown(llm_on, fake_llm):
    fake_llm.reply = {"answer": "Yes. Banana peel rots, so it can be composted at home.", "used": ["D1"], "bins": []}
    reply = say(WASTE_UNKNOWN)
    assert reply["answer_guide"] == "llm_fallback"
    assert reply["answer"].startswith("Yes. Banana peel rots")
    assert reply["sample_content"] is True
    assert reply["note"] == llm.NOTE
    assert "state" not in reply  # answered: no asking back
    system, user = fake_llm.prompts[0]
    assert "ONLY the numbered documents" in system
    assert "Banana peel" in user and WASTE_UNKNOWN in user


def test_bin_from_the_documents_is_allowed(llm_on, fake_llm, monkeypatch):
    fake_llm.reply = {"answer": "placeholder"}
    say(WASTE_UNKNOWN)
    d = doc_number(fake_llm.prompts[0][1], "Item: Banana peel")
    llm._cache.clear()
    fake_llm.reply = {"answer": "Put banana peel in the green bin.", "used": [d], "bins": ["green"]}
    assert say(WASTE_UNKNOWN)["answer_guide"] == "llm_fallback"


def test_answer_in_citizen_language(llm_on, fake_llm):
    say(WASTE_UNKNOWN, lang="bn")
    assert "Reply in Bengali" in fake_llm.prompts[0][0]


def test_same_question_is_asked_once(llm_on, fake_llm):
    fake_llm.reply = {"answer": "Yes, it can be composted.", "used": ["D1"], "bins": []}
    say(WASTE_UNKNOWN)
    say(WASTE_UNKNOWN)
    assert len(fake_llm.prompts) == 1


# ---------- on: replies that are thrown away ----------

@pytest.mark.parametrize("bad", [
    {"answer": "Put it in the black bin.", "used": ["D1"], "bins": []},              # not one of our 4 bins
    {"answer": "Put it in the red bin.", "used": ["D1"], "bins": ["red"]},          # bin not in the document used
    {"answer": "Bury it.", "used": ["D1"], "bins": ["black"]},                      # declared other colour
    {"answer": "As SWM Rule 4 says, bury it.", "used": ["D1"], "bins": []},          # mentions sources
    {"answer": "Bury it in the pot.", "used": ["D99"], "bins": []},                  # document that was not sent
    {"answer": "Bury it in the pot.", "used": [], "bins": []},                       # no document used
    {"answer": "x" * 2000, "used": ["D1"], "bins": []},                              # too long
    "this is not json",
    "",
    TimeoutError(),
    RuntimeError("HTTP 500"),
])
def test_bad_reply_falls_back_to_today(llm_on, fake_llm, monkeypatch, bad):
    fake_llm.reply = bad
    on = say(WASTE_UNKNOWN)
    assert on["answer_guide"] in llm.FALLBACK_FOR
    monkeypatch.setenv("LLM_ENABLED", "false")
    llm._cache.clear()
    assert on["answer"] == say(WASTE_UNKNOWN)["answer"]


# ---------- on: never asked ----------

@pytest.mark.parametrize("message", [
    "tell me about cricket",          # off-topic: no waste documents
    "asdfgh",                         # meaningless
    "Where is the nearest public toilet?",   # answered by the API
    "garbage not collected from my lane",    # a complaint
    "I want to register a complaint",        # a registration flow
    "Where do I throw a banana peel?",       # answered by the waste item guide
    "how long does compost take to be ready",  # answered by the FAQ
])
def test_never_asked_when_something_else_answers(llm_on, fake_llm, message):
    fake_llm.reply = {"answer": "LLM text", "used": ["D1"], "bins": []}
    reply = say(message)
    assert reply["answer_guide"] != "llm_fallback"
    assert fake_llm.prompts == []


def test_numbers_and_emails_are_masked(llm_on, fake_llm):
    message = WASTE_UNKNOWN + " my number 9876543210 mail me@example.com"
    say(message)
    assert fake_llm.prompts == []  # not sent at all (app/ai_check.py)
    asyncio.run(llm.answer(message))  # and masked, should it ever get this far
    user = fake_llm.prompts[0][1]
    assert "9876543210" not in user and "me@example.com" not in user


def test_context_is_only_waste_documents():
    keys = [d["key"] for d in llm.context(WASTE_UNKNOWN)]
    assert keys and all(k.startswith(("faq:", "iec:")) for k in keys)
    assert "iec:item:banana_peel" in keys
    assert "iec:item:metal_can" not in [d["key"] for d in llm.context("can i bury banana peel")]


@pytest.mark.parametrize("number", ["9876543210", "98765 43210", "987 654 3210", "98-76-54-32-10", "+91 (987) 654-3210", "৯৮৭৬৫৪৩২১০"])
def test_phone_numbers_are_masked_however_they_are_typed(number):
    sent = llm.mask(f"my number is {number}, what is compost")
    assert not any(c.isdigit() for c in sent.replace("+91", ""))
    assert "what is compost" in sent
