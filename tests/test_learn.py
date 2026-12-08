"""Learning new wordings by asking back (app/learn.py, tools/review_learning.py)."""
import asyncio
import json

import pytest

from app import chat, learn
from tools import review_learning

UNSURE = "tell medry waste managemen ttips"


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("LEARN_LOG_PATH", str(tmp_path / "learning.jsonl"))
    monkeypatch.setattr(learn, "APPROVED_PATH", tmp_path / "approved_wordings.json")
    return tmp_path


def say(message, state=None):
    return asyncio.run(chat.process_chat(message, state=state))


def events(tmp_path):
    return review_learning.read_log(tmp_path / "learning.jsonl")


def test_unsure_reply_asks_back_with_none_of_these(isolated):
    reply = say(UNSURE)
    assert reply["answer_guide"] == "not_understood"
    assert reply["state"] and reply["suggestions"][-1] == learn.NONE_OF_THESE
    assert events(isolated)[0]["event"] == "asked"


def test_choosing_an_option_answers_it_and_logs_the_pair(isolated):
    first = say(UNSURE)
    option = first["suggestions"][0]
    reply = say(option, state=first["state"])
    assert reply["answer_guide"] == say(option)["answer_guide"]  # the same answer as asking it directly
    chose = [e for e in events(isolated) if e["event"] == "chose"]
    assert chose == [{**chose[0], "asked": UNSURE, "chose": option}]


def test_choice_by_number(isolated):
    first = say(UNSURE)
    say("2", state=first["state"])
    assert [e["chose"] for e in events(isolated) if e["event"] == "chose"] == [first["suggestions"][1]]


def test_none_of_these_is_logged_for_new_content(isolated):
    first = say(UNSURE)
    reply = say(learn.NONE_OF_THESE, state=first["state"])
    assert reply["answer_guide"] == "flow:clarify:none" and reply["suggestions"]
    assert review_learning.unanswered(events(isolated)) == [(UNSURE, 1)]


def test_a_new_question_instead_of_a_choice_is_answered_as_usual(isolated):
    first = say(UNSURE)
    assert say("nearest toilet", state=first["state"])["answer_guide"] == "toilets_nearest"
    assert not [e for e in events(isolated) if e["event"] == "chose"]


def test_did_you_mean_from_the_faq_also_asks_back():
    reply = say("What is special care waste?")
    assert reply["answer_guide"] == "faq:did_you_mean" and reply["state"]


def test_phone_numbers_are_not_kept(isolated):
    say("my number 9876543210 waste managemen ttips")
    assert "9876543210" not in (isolated / "learning.jsonl").read_text(encoding="utf-8")


def test_nothing_is_learned_until_staff_approve(isolated):
    first = say(UNSURE)
    option = first["suggestions"][0]
    say(option, state=first["state"])
    assert say(UNSURE)["answer_guide"] == "not_understood"  # chosen, but not approved: still asks

    found = review_learning.candidates(events(isolated))
    assert found and found[0][0] == UNSURE
    assert review_learning.main(["--log", str(isolated / "learning.jsonl"), "--approve", "1"]) == 0

    taught = say(UNSURE)
    assert taught["answer_guide"] == say(found[0][1])["answer_guide"] != "not_understood"
    assert json.loads(learn.APPROVED_PATH.read_text(encoding="utf-8"))["wordings"][0]["wording"] == UNSURE


def test_a_wording_with_different_choices_is_not_offered(isolated):
    log = isolated / "learning.jsonl"
    log.write_text("\n".join(json.dumps(e) for e in [
        {"event": "chose", "asked": "bin tips", "chose": "What is dry waste?"},
        {"event": "chose", "asked": "bin tips", "chose": "What is wet waste?"},
    ]), encoding="utf-8")
    assert review_learning.candidates(review_learning.read_log(log)) == []
