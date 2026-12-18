"""Waste-sorting quiz (app/quiz.py, data/iec/waste_items.json)."""
import asyncio
import json
import random
from pathlib import Path

import pytest

from app import chat, flows, i18n, quiz
from app.questions import other_games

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


def right_answer(reply):
    """The button that is right for this question: a bin, or an item ("Which of these goes in...")."""
    item = current_item(reply)
    return item["name"]["en"] if reply["quiz"]["type"] == "pick_item" else button_for(item["bin"])


def wrong_answer(reply):
    item = current_item(reply)
    if reply["quiz"]["type"] == "pick_item":
        return next(o["value"] for o in reply["quiz"]["options"] if o["id"] != item["id"])
    return button_for(wrong_bin(item))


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
        reply = say(right_answer(reply), reply.get("state"))
        assert reply["answer"].count("✅") == 1
    assert reply["answer_guide"] == "flow:quiz:finished"
    assert "Your score: 10 / 10" in reply["answer"] and "Perfect" in reply["answer"]
    assert reply["quiz_score"] == {"score": 10, "total": 10}
    assert "state" not in reply and "input" not in reply
    assert reply["suggestions"] == [quiz.START_MESSAGE, *other_games(quiz.START_MESSAGE)]


def test_wrong_answer_explains_the_right_bin_and_scores_nothing():
    reply = say("play waste quiz")
    item = current_item(reply)
    reply = say(button_for(wrong_bin(item)), reply["state"])
    assert reply["answer"].startswith(f"❌ Not quite. {item['name']['en']} → ")
    assert quiz.why_of(item)["en"] in reply["answer"]
    assert flows.read_state(reply["state"])["score"] == 0
    assert "Question 2 of 10" in reply["answer"]


def test_all_wrong_game_scores_zero():
    reply = say("play waste quiz")
    for _ in range(quiz.QUIZ_LENGTH):
        reply = say(wrong_answer(reply), reply.get("state"))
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
        "✅ Correct! {item} → {bin}",
        "❌ Not quite. {item} → {bin}",
        "Please tap one of the bins, or tap Stop quiz.",
        "Quiz stopped. Your score: {score} / {total}",
        "Which of these goes in the {bin}?", "Please tap one of the pictures, or tap Stop quiz.",
        "The right answer was: {item}.", "🔥 {n} in a row!", "🔥 Best streak: {n} in a row", "Your badge: {badge}",
        "Remember these:", *[name for _, _, name in quiz.BADGES],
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


# ---------- game card: pictures, "which of these", streaks, badge (16 Dec 2026) ----------

def play_to(number, answer=None):
    """The reply that asks question `number`, after answering the earlier ones."""
    reply = say("play waste quiz")
    while reply["quiz"]["number"] < number:
        reply = say((answer or right_answer)(reply), reply["state"])
    return reply


def test_card_has_pictures_for_all_bins():
    card = say("play waste quiz")["quiz"]
    assert card["type"] == "pick_bin" and (card["number"], card["total"]) == (1, 10)
    assert [o["id"] for o in card["options"]] == list(quiz.catalogue()["bins"])
    assert all(o["image"] == f"/static/quiz/bins/{o['id']}.webp" for o in card["options"])


def test_every_picture_is_served_and_belongs_to_an_item():
    from fastapi.testclient import TestClient
    from app.main import app
    ids = {i["id"] for i in ITEMS["items"]}
    from app import pictures
    files = list((pictures.PICTURES_DIR / "items").glob("*.svg"))
    assert files and {f.stem for f in files} <= ids
    client = TestClient(app)
    for f in files:
        response = client.get(f"/static/quiz/items/{f.name}")
        assert response.status_code == 200 and response.headers["content-type"].startswith("image/svg+xml")


def test_item_without_a_picture_keeps_its_emoji():
    card = quiz._item_card({"id": "no_such_picture", "emoji": "🧺", "name": {"en": "X"}})
    assert card["image"] is None and card["emoji"] == "🧺"


def test_a_photo_replaces_the_drawing(tmp_path, monkeypatch):
    (tmp_path / "items").mkdir()
    for name in ("battery.svg", "battery.png"):
        (tmp_path / "items" / name).write_bytes(b"x")
    from app import pictures
    monkeypatch.setattr(pictures, "PICTURES_DIR", tmp_path)
    pictures._files.cache_clear()
    try:
        assert quiz.picture("items", "battery") == "/static/quiz/items/battery.png"
    finally:
        pictures._files.cache_clear()


def test_which_of_these_has_exactly_one_right_item():
    by_id = quiz.catalogue()["by_id"]
    for seed in range(50):
        quiz._rng = random.Random(seed)
        state = flows.read_state(quiz.start()["state"])
        assert set(state["picks"]) == {"3", "7"}
        for n, ids in state["picks"].items():
            right = by_id[state["items"][int(n)]]
            assert len(set(ids)) == quiz.PICK_OPTIONS
            assert [i for i in ids if by_id[i]["bin"] == right["bin"]] == [right["id"]]


@pytest.mark.parametrize("by", ["name", "bengali", "number"])
def test_which_of_these_can_be_answered(by):
    reply = play_to(4)
    item = current_item(reply)
    assert reply["quiz"]["type"] == "pick_item" and "Which of these goes in the" in reply["answer"]
    assert reply["input"]["options"][:-1] == [o["value"] for o in reply["quiz"]["options"]]
    position = [o["id"] for o in reply["quiz"]["options"]].index(item["id"]) + 1
    said = {"name": item["name"]["en"], "bengali": item["name"]["bn"], "number": str(position)}[by]
    assert say(said, reply["state"])["quiz"]["last"]["correct"] is True


def test_wrong_pick_says_where_it_goes_and_what_was_right():
    reply = play_to(4)
    item, said = current_item(reply), wrong_answer(reply)
    after = say(said, reply["state"])
    assert after["answer"].startswith(f"❌ Not quite. {said} → ")
    assert f"The right answer was: {quiz._named(item)}." in after["answer"]


def test_which_of_these_asks_again_stops_and_leaves():
    reply = play_to(4)
    assert say("hmm", reply["state"])["answer"].startswith("Please tap one of the pictures")
    assert say(quiz.STOP, reply["state"])["answer_guide"] == "flow:quiz:stopped"
    assert say("where is the nearest public toilet", reply["state"])["answer_guide"].startswith("toilets")


def test_streak_is_announced_from_three_and_reset_by_a_wrong_answer():
    reply = play_to(3)
    assert "streak_text" not in reply["quiz"]["last"]
    reply = say(right_answer(reply), reply["state"])
    assert "🔥 3 in a row!" in reply["answer"] and reply["quiz"]["streak"] == 3
    reply = say(wrong_answer(reply), reply["state"])
    assert reply["quiz"]["streak"] == 0 and "in a row" not in reply["answer"]


def test_result_has_badge_streak_and_missed_items():
    reply = play_to(10)
    missed = current_item(reply)
    reply = say(wrong_answer(reply), reply["state"])
    card = reply["quiz"]
    assert card["badge"]["name"] == "Swachh Champion" and card["best_streak"] == 9
    assert [m["id"] for m in card["missed"]] == [missed["id"]] and card["missed"][0]["bin"]["id"] == missed["bin"]
    assert "Remember these:" in reply["answer"]


def test_state_stays_within_the_request_limit():
    for seed in range(50):
        quiz._rng = random.Random(seed)
        reply = quiz.start()
        for _ in range(quiz.QUIZ_LENGTH - 1):
            reply = say(wrong_answer(reply), reply["state"])
            assert len(reply["state"]) < 2500  # ChatRequest.state allows 4000


def test_one_medical_item_per_game():
    by_id = quiz.catalogue()["by_id"]
    for seed in range(50):
        quiz._rng = random.Random(seed)
        ids = quiz._choose_items(quiz.catalogue()["items"])
        assert len(ids) == quiz.QUIZ_LENGTH and [by_id[i]["bin"] for i in ids].count("yellow") == 1


# ---------- the whole department list is in the quiz (16 Dec 2026) ----------

def test_every_item_with_a_bin_is_asked_with_its_lines():
    cat = quiz.catalogue()
    with_bin = {i["id"] for i in ITEMS["items"] if CATEGORIES["categories"][i["category"]]["bin"]}
    assert with_bin - {i["id"] for i in cat["items"]} == {"condom"}
    shown = set()
    for seed in range(1500):
        quiz._rng = random.Random(seed)
        ids = quiz._choose_items(cat["items"])
        assert len({i.partition("#")[0] for i in ids}) == quiz.QUIZ_LENGTH  # never two names of one item
        shown |= set(ids)
    assert len(shown) > 700 and {i.partition("#")[0] for i in shown} == {i["id"] for i in cat["items"]}


def test_a_line_keeps_its_items_bin_and_picture():
    by_id = quiz.catalogue()["by_id"]
    line = next(i for i in by_id.values() if i["name"]["en"] == "Banana processing waste")
    assert line["bin"] == "green" and line["name"]["bn"] == by_id["banana_peel"]["name"]["bn"]
    assert quiz.picture("items", line["id"]) == quiz.picture("items", "banana_peel")
