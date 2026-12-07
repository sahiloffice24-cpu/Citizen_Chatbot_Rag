"""Waste-sorting quiz (app/quiz.py, data/iec/waste_items.json)."""
import asyncio
import json
import random
from pathlib import Path

import pytest

from app import chat, flows, i18n, quiz

ITEMS = json.loads((Path(__file__).resolve().parent.parent / "data/iec/waste_items.json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def dummy_mode(monkeypatch):
    monkeypatch.setenv("USE_DUMMY_DATA", "true")
    monkeypatch.setattr(quiz, "_rng", random.Random(7))


def say(message, state=None, lang=None):
    return asyncio.run(chat.process_chat(message, state=state, lang=lang))


def current_item(reply):
    state = flows.read_state(reply["state"])
    return quiz.catalogue()["by_id"][state["items"][state["i"]]]


def button_for(bin_key):
    return quiz.catalogue()["bins"][bin_key]["button"]["en"]


def wrong_bin(item):
    return next(k for k in quiz.catalogue()["bins"] if k != item["bin"])


# ---------- starting ----------

@pytest.mark.parametrize("message", [
    "play waste quiz", "Quiz", "start the quiz", "waste sorting game", "I want to play a garbage game",
    "বর্জ্য কুইজ খেলব", "কুইজ", "कचरा क्विज़", "क्विज खेलना है",
])
def test_quiz_starts_on_quiz_words(message):
    reply = say(message)
    assert reply["answer_guide"] == "flow:quiz:question"
    assert "Question 1 of 10" in reply["answer"] or "1/10" in reply["answer"]
    assert reply["input"]["type"] == "choice"
    assert reply["input"]["options"][-1] == quiz.STOP
    assert reply["sample_content"] is True and reply["note"]


@pytest.mark.parametrize("message", ["play cricket game", "which bin for plastic", "garbage van", "games"])
def test_other_messages_do_not_start_the_quiz(message):
    assert not quiz.is_start(message)


def test_every_bin_is_asked_and_items_are_not_repeated():
    state = flows.read_state(say("play waste quiz")["state"])
    by_id = quiz.catalogue()["by_id"]
    assert len(state["items"]) == quiz.QUIZ_LENGTH == len(set(state["items"]))
    assert {by_id[i]["bin"] for i in state["items"]} == set(quiz.catalogue()["bins"])


# ---------- playing ----------

def test_perfect_game_scores_ten():
    reply = say("play waste quiz")
    for _ in range(quiz.QUIZ_LENGTH):
        reply = say(button_for(current_item(reply)["bin"]), reply.get("state"))
        assert reply["answer"].count("✅") == 1
    assert reply["answer_guide"] == "flow:quiz:finished"
    assert "Your score: 10 / 10" in reply["answer"] and "Perfect" in reply["answer"]
    assert reply["quiz_score"] == {"score": 10, "total": 10}
    assert "state" not in reply and "input" not in reply
    assert reply["suggestions"] == [quiz.START_MESSAGE]


def test_wrong_answer_explains_the_right_bin_and_scores_nothing():
    reply = say("play waste quiz")
    item = current_item(reply)
    reply = say(button_for(wrong_bin(item)), reply["state"])
    assert reply["answer"].startswith(f"❌ Not quite. {item['name']['en']} goes in the")
    assert item["why"]["en"] in reply["answer"]
    assert flows.read_state(reply["state"])["score"] == 0
    assert "Question 2 of 10" in reply["answer"]


def test_all_wrong_game_scores_zero():
    reply = say("play waste quiz")
    for _ in range(quiz.QUIZ_LENGTH):
        reply = say(button_for(wrong_bin(current_item(reply))), reply.get("state"))
    assert "Your score: 0 / 10" in reply["answer"] and "Keep learning" in reply["answer"]


@pytest.mark.parametrize("typed", ["green", "Green bin", "wet", "1", "সবুজ", "हरा"])
def test_typed_colour_or_number_counts_as_an_answer(typed):
    reply = say("play waste quiz")
    item = current_item(reply)
    reply = say(typed, reply["state"])
    assert ("✅" in reply["answer"]) == (item["bin"] == "green")
    # Typing in Bengali or Hindi switches the reply to that language: "প্রশ্ন 2/10".
    assert "Question 2 of 10" in reply["answer"] or "2/10" in reply["answer"]


def test_unclear_short_answer_asks_again():
    first = say("play waste quiz")
    reply = say("hmm", first["state"])
    assert reply["answer"].startswith("Please tap one of the bins")
    assert flows.read_state(reply["state"])["i"] == 0


def test_stop_ends_with_the_score_so_far():
    reply = say("play waste quiz")
    reply = say(button_for(current_item(reply)["bin"]), reply["state"])
    reply = say(quiz.STOP, reply["state"])
    assert reply["answer_guide"] == "flow:quiz:stopped"
    assert reply["quiz_score"] == {"score": 1, "total": 1}
    assert "state" not in reply


def test_a_question_during_the_quiz_leaves_it_and_is_answered():
    reply = say("play waste quiz")
    reply = say("where is the nearest public toilet", reply["state"])
    assert reply["answer_guide"].startswith("toilets")
    assert "state" not in reply


def test_edited_score_is_rejected():
    reply = say("play waste quiz")
    payload, signature = reply["state"].rsplit(".", 1)
    state = flows.read_state(reply["state"])
    state["score"] = 99
    forged = flows.sign(state).rsplit(".", 1)[0] + "." + signature
    result = say("green", forged)
    assert result["answer_guide"] == "flow:quiz:expired"


def test_quiz_in_bengali():
    reply = say("play waste quiz", lang="bn")
    item = current_item(reply)
    assert item["name"]["bn"] in reply["answer"]
    assert "সবুজ" in " ".join(reply["input"]["labels"])
    assert reply["input"]["options"][0] == button_for("green")  # buttons still send English


# ---------- the data file ----------

def test_catalogue_is_complete():
    bins = ITEMS["bins"]
    ids = [i["id"] for i in ITEMS["items"]]
    assert len(ids) == len(set(ids)) and len(ids) >= quiz.QUIZ_LENGTH
    for item in ITEMS["items"]:
        assert item["bin"] in bins, item["id"]
        assert item["source"] in ITEMS["sources"], item["id"]
        for field in ("name", "why"):
            assert all(item[field].get(lang) for lang in i18n.LANGS), (item["id"], field)
    for key, b in bins.items():
        assert any(i["bin"] == key for i in ITEMS["items"]), key
        assert all(b["button"].get(lang) and b["name"].get(lang) for lang in i18n.LANGS), key


def test_sample_status_is_shown_until_approved():
    assert ITEMS["status"] != "approved"
    assert quiz.catalogue()["sample"] is True


@pytest.mark.parametrize("lang", ["bn", "hi"])
def test_quiz_texts_are_translated(lang):
    texts = [quiz.SAMPLE_NOTE, quiz.STOP, "Play again"] + [text for _, text in quiz.RATINGS]
    texts += [
        "♻️ Waste Sorting Quiz: {total} items. Which bin does each one go in?",
        "Question {n} of {total}: {item}",
        "✅ Correct! {item} goes in the {bin}.",
        "❌ Not quite. {item} goes in the {bin}.",
        "Please tap one of the bins, or tap Stop quiz.",
        "Quiz stopped. Your score: {score} / {total}",
        "🎉 Quiz finished! Your score: {score} / {total}",
    ]
    missing = [t for t in texts if t not in i18n.catalog(lang)]
    assert not missing, missing
