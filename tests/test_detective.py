"""Bin Detective (app/detective.py): a mystery that can be worked out, next to the unchanged quiz."""
import asyncio
import random

import pytest

from app import chat, detective, flows, quiz


def say(message, state=None, lang="en"):
    return asyncio.run(chat.process_chat(message, state=state, lang=lang))


def play(seed, right=lambda n: True, chase=6, lang="en", accuse=None):
    """One whole game. right(n): whether thing n is answered correctly."""
    detective._rng = random.Random(seed)
    reply, n = say("Play bin detective", lang=lang), 0
    replies = [reply]
    while "state" in reply:
        state, game = flows.read_state(reply["state"]), reply["game"]
        if game["type"] == "intro":
            send = game["options"][0]["value"]
        elif game["type"] == "accuse":
            wanted = state["who"] if accuse is None else next(s for s in accuse if s != state["who"] and s not in state["tries"])
            send = next(o["value"] for o in game["options"] if o["id"] == wanted)
        elif game["type"] == "chase":
            send = f"chase result {chase}"
        else:
            one = state["rounds"][state["i"]]
            item_bin = quiz.catalogue()["by_id"][one["item"]]["bin"]
            answer = {"sort": item_bin, "imposter": one["item"], "liar": "truth" if one.get("says") == item_bin else "lie"}[one["k"]]
            send = next(o["value"] for o in game["options"] if (o["id"] == answer) == right(n))
            n += 1
        reply = say(send, reply["state"], lang)
        assert reply["game"], send
        replies.append(reply)
    return replies


@pytest.mark.parametrize("message", ["Play bin detective", "bin detective", "detective game", "গোয়েন্দা খেলা", "जासूस खेल"])
def test_it_starts(message):
    assert say(message)["answer_guide"] == "flow:detective:intro"


@pytest.mark.parametrize("message", ["who is the best detective in movies", "detective movie", "waste"])
def test_it_does_not_start(message):
    assert not str(say(message)["answer_guide"]).startswith("flow:detective")


def test_the_old_quiz_still_starts_as_before():
    for message in ("Play waste quiz", "waste sorting game", "quiz"):
        assert say(message)["answer_guide"] == "flow:quiz:question"


def test_only_the_culprit_fits_all_the_clues():
    """And not before the sixth thing, so there is something to find out until then."""
    clue_of = detective.content()["clue_of"]
    for seed in range(300):
        detective._rng = random.Random(seed)
        state = flows.read_state(detective.start()["state"])
        items = [one["item"] for one in state["rounds"]]
        assert len(set(items)) == 7
        left = [set(clue_of[i]["fits"]) if i in clue_of else set(detective.content()["by_id"]) for i in items]
        assert set.intersection(*left) == {state["who"]}
        assert len(set.intersection(*left[:5])) > 1


def test_questions_are_about_the_right_bins():
    by_id = quiz.catalogue()["by_id"]
    for seed in range(300):
        detective._rng = random.Random(seed)
        reply = detective.start()
        assert len(reply["state"]) < 3000  # the app sends back at most 4000
        for one in flows.read_state(reply["state"])["rounds"]:
            if one["k"] == "imposter":
                assert len(set(one["show"])) == 4
                assert [i for i in one["show"] if by_id[i]["bin"] != one["in"]] == [one["item"]]


def test_a_perfect_game():
    end = play(1)[-1]
    assert end["answer_guide"] == "flow:detective:finished" and end["game"]["stars"] == 3
    assert end["game"]["caught"] and "missed" not in end["game"]


def test_wrong_answers_smudge_the_clue_and_are_shown_at_the_end():
    replies = play(2, right=lambda n: n > 3)
    assert [c["found"] for c in replies[-3]["game"]["clues"]] == [False] * 4 + [True] * 3
    end = replies[-1]["game"]
    assert len(end["missed"]) == 4 and end["stars"] == 2
    assert all(m["where"] for m in end["missed"])


def test_losing_the_chase_and_accusing_the_wrong_people():
    assert play(3, chase=2)[-1]["game"]["stars"] == 2
    lost = play(4, accuse=["mama", "dada", "guru", "didi"])
    assert "One more try" in lost[-2]["answer"] and lost[-1]["game"]["stars"] == 1 and not lost[-1]["game"]["caught"]


def test_the_chase_has_the_right_bins():
    game = play(5)[-2]["game"]
    by_id = quiz.catalogue()["by_id"]
    assert game["type"] == "chase" and len(game["cards"]) >= 25
    assert all(c["bin"] == by_id[c["id"]]["bin"] for c in game["cards"])


def test_stopping_expiry_and_another_question():
    first = say("Play bin detective")
    assert say("Stop game", first["state"])["answer_guide"] == "flow:detective:stopped"
    assert say("hello", first["state"])["answer_guide"] == "flow:detective:intro"  # asked again
    assert say("where is the nearest public toilet", first["state"])["answer_guide"] == "toilets_nearest"
    assert say("Open the bag", first["state"][:-3] + "abc")["answer_guide"] == "flow:detective:expired"


@pytest.mark.parametrize("lang", ["bn", "hi"])
def test_everything_is_translated(lang):
    from app import i18n
    for seed, right in ((1, lambda n: True), (2, lambda n: n % 2 == 0), (3, lambda n: False)):
        for reply in play(seed, right, lang=lang, accuse=None if seed < 3 else ["mama", "dada", "guru", "didi"]):
            for line in (reply["answer"] + "\n" + "\n".join(reply.get("input", {}).get("labels", []))).splitlines():
                assert not any(w.isascii() and w.isalpha() and w.lower() in {"the", "is", "you", "bag", "case", "clue", "lost", "stop", "which"}
                               for w in line.split()), line
    data = detective.content()
    texts = [s[k] for s in data["suspects"] for k in ("name", "habit", "alibi", "confession")] + [c["text"] for c in data["clues"]] + data["claims"]
    assert all(t.get(lang) for t in [*texts, data["everyday_text"]])
    assert i18n.tr("New case", lang) != "New case"


def test_every_clue_and_decoy_is_a_known_item():
    data, known = detective.content(), quiz.catalogue()["by_id"]
    for item in [c["item"] for c in data["clues"]] + data["everyday"]:
        assert item in known
    for suspect in data["by_id"]:
        assert quiz.picture("suspects", suspect)
