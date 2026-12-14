"""Waste-sorting quiz (app/quiz.py, data/iec/waste_items.json)."""
import asyncio
import json
import random
from pathlib import Path

import pytest

from app import chat, flows, i18n, quiz

IEC_DIR = Path(__file__).resolve().parent.parent / "data/iec"
ITEMS = json.loads((IEC_DIR / "waste_items.json").read_text(encoding="utf-8"))
CATEGORIES = json.loads((IEC_DIR / "waste_categories.json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def fixed_random(monkeypatch):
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
    assert "sample_content" not in reply  # approved guidance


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
    assert quiz.why_of(item)["en"] in reply["answer"]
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
    categories = CATEGORIES["categories"]
    ids = [i["id"] for i in ITEMS["items"]]
    assert len(ids) == len(set(ids)) and len(quiz.catalogue()["items"]) >= quiz.QUIZ_LENGTH
    for item in ITEMS["items"]:
        assert item["category"] in categories, item["id"]
        for field in ("name", "why", "tip"):
            if field == "name" or item.get(field):
                assert all(item[field].get(lang) for lang in i18n.LANGS), (item["id"], field)
    for key, c in categories.items():
        assert c["bin"] in bins or (c["bin"] is None and all(c["where"].get(lang) for lang in i18n.LANGS)), key
        for field in ("title", "what", "how", "why"):
            assert all(c[field].get(lang) for lang in i18n.LANGS), (key, field)
        for ref in c["refs"]:
            assert ref.split(":")[0] in CATEGORIES["sources"], (key, ref)
    for key, b in bins.items():
        assert any(i["bin"] == key for i in quiz.catalogue()["items"]), key
        assert all(b["button"].get(lang) and b["name"].get(lang) for lang in i18n.LANGS), key


def test_sample_status_follows_the_files():
    assert quiz.catalogue()["sample"] is (ITEMS["status"] != "approved")


def test_construction_waste_is_not_in_the_quiz():
    assert not any(i["category"] == "c_and_d" for i in quiz.catalogue()["items"])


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


# ---------- found in the full IEC/quiz test (7 Dec 2026) ----------

@pytest.mark.parametrize("message", ["who won the quiz", "quiz show on tv", "quiz answers"])
def test_mentioning_a_quiz_does_not_start_it(message):
    assert not quiz.is_start(message)


def test_quiz_is_balanced_across_bins():
    """Always tapping the commonest bin (blue) must not score well."""
    cat = quiz.catalogue()
    for seed in range(200):
        quiz._rng = random.Random(seed)
        ids = quiz._choose_items(cat["items"])
        per_bin = [sum(cat["by_id"][i]["bin"] == b for i in ids) for b in cat["bins"]]
        assert max(per_bin) <= 3, per_bin


def test_sanitary_feedback_says_wrapped():
    item = quiz.catalogue()["by_id"]["diaper"]
    assert "wrapped separately" in quiz._feedback(item, "green")


@pytest.mark.parametrize("lang,digit,stop", [("bn", "১", "কুইজ বন্ধ করুন"), ("hi", "१", "क्विज़ बंद करें")])
def test_bengali_hindi_digits_and_stop(lang, digit, stop):
    first = say("play waste quiz", lang=lang)
    answered = say(digit, first["state"], lang=lang)
    assert flows.read_state(answered["state"])["i"] == 1
    assert say(stop, answered["state"], lang=lang)["answer_guide"] == "flow:quiz:stopped"


def test_stop_before_answering_has_no_score():
    reply = say(quiz.STOP, say("play waste quiz")["state"])
    assert reply["answer"].startswith("Quiz stopped.") and "0 / 0" not in reply["answer"]
